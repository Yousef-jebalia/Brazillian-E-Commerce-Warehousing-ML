from django.conf import settings
from django.contrib.auth.decorators import login_required
from django.shortcuts import render
from django.utils import timezone
from django.utils.dateparse import parse_datetime

from . import anomalies, forecasting, lost_revenue, regression, retention, segmentation, services
from .permissions import role_required
from .services import TARGETS
from .templatetags.figures import num, pct, signed

MONTH_NAMES = ["January", "February", "March", "April", "May", "June", "July", "August",
               "September", "October", "November", "December"]


def figure(title, value, detail, good=None):
    return {"title": title, "value": value, "detail": detail, "good": good}


def filter_context(filters, *keys):
    options = {
        "year": ("Year", "All years", [("2017", "2017"), ("2018", "2018")]),
        "quarter": ("Quarter", "All quarters", [(str(q), f"Q{q}") for q in range(1, 5)]),
        "month": ("Month", "All months", [(str(i), n) for i, n in enumerate(MONTH_NAMES, 1)]),
        "category": ("Category", "All categories", [(c, services.label(c)) for c in services.categories()]),
        "state": ("State", "All states", sorted(services.state_names().items(), key=lambda s: s[1])),
    }
    return {
        "filters": [
            {"key": k, "label": options[k][0], "all": options[k][1], "options": options[k][2], "value": filters[k]}
            for k in keys
        ],
        "filtered": any(filters[k] for k in keys),
    }


@login_required
def home(request):
    demand = services.demand_page(services.clean_filters({}))
    slow = services.slow_page(services.clean_filters({}))
    accuracy = services.forecast_page(services.clean_filters({}))
    models = forecasting.trained()
    return render(request, "dashboard/home.html", {
        "nav": "home", "timeline": services.map_timeline(), "demand": demand, "slow": slow,
        "accuracy": accuracy, "ridge": models["models"]["ridge"]["score"], "baseline": models["baseline"],
    })


@role_required("production")
def demand(request):
    filters = services.clean_filters(request.GET)
    page = services.forecast_page(filters)
    figures = []
    if page:
        p = page
        figures = [
            figure(f"Units ordered, {p['latest']}", num(p["actual"]),
                   f"Forecast {num(p['naive'])} ({signed(p['demand_gap'])})" if p["naive"] else "No earlier month to forecast from",
                   p["demand_gap"] >= 0 if p["demand_gap"] is not None else None),
            figure(f"Forecast accuracy, {p['latest']}", pct(p["accuracy"]), f"Target {pct(p['accuracy_target'])}",
                   p["accuracy"] >= p["accuracy_target"] if None not in (p["accuracy"], p["accuracy_target"]) else None),
            figure("Growth on the same month last year", signed(p["yoy"]),
                   f"{num(p['last_year'])} units a year earlier" if p["last_year"] else "The data has no earlier year to compare",
                   p["yoy"] >= 0 if p["yoy"] is not None else None),
            figure("Forecast bias", signed(p["bias"]), bias_note(p["bias"])),
        ]
    return render(request, "dashboard/demand.html", {
        "nav": "demand", "page": page, "figures": figures,
        **filter_context(filters, "year", "quarter", "month", "category", "state"),
    })


@role_required("distribution")
def delivery(request):
    filters = services.clean_filters(request.GET)
    page = services.delivery_page(filters)
    figures = [
        figure("Late Rate", pct(page["late_share"], 2), f"Target {pct(TARGETS['late_rate'], 0)} or less",
               page["late_share"] <= TARGETS["late_rate"]),
        figure("On Time Rate", pct(page["on_time_share"], 2), f"Target {pct(1 - TARGETS['late_rate'], 0)} or more",
               page["on_time_share"] >= 1 - TARGETS["late_rate"]),
        figure("Avg Delivery days", f"{page['avg_days']:.2f} days", "Purchase to customer"),
        figure("Avg Delivery Gap", f"{page['avg_gap']:+.2f} days", "Actual minus estimated days",
               page["avg_gap"] <= 0),
    ] if page else []
    return render(request, "dashboard/delivery.html", {
        "nav": "delivery", "page": page, "figures": figures, "late_target": TARGETS["late_rate"],
        **filter_context(filters, "year", "quarter", "month", "category", "state"),
    })


def bias_note(bias):
    if bias is None:
        return "Needs two months of data"
    if abs(bias) < 0.0005:
        return "The forecast matched demand"
    return "Forecast too low: risk of stockouts" if bias < 0 else "Forecast too high: risk of overstock"


@role_required("stocks")
def categories(request):
    filters = services.clean_filters(request.GET)
    page = services.demand_page(filters)
    figures = []
    if page:
        p = page
        figures = [
            figure("Units ordered in this period", num(p["units"]),
                   f"{signed(p['growth'])} on a year earlier, {p['compared']}" if p["growth"] is not None else "The data has no earlier year to compare",
                   p["growth"] >= 0 if p["growth"] is not None else None),
            figure("Largest category", pct(p["top_category_share"]), f"{p['top_category']}. Limit {pct(TARGETS['top_category'], 0)}",
                   p["top_category_share"] <= TARGETS["top_category"]),
            figure("Largest state", pct(p["top_state_share"]), f"{p['top_state']}. Limit {pct(TARGETS['top_state'], 0)}",
                   p["top_state_share"] <= TARGETS["top_state"]),
            figure("Categories behind 80% of demand", num(p["categories_80"]),
                   f"Out of {p['category_count']}. Target {TARGETS['categories_80']} or more",
                   p["categories_80"] >= TARGETS["categories_80"]),
        ]
    query = request.GET.copy()
    query.pop("state", None)
    return render(request, "dashboard/categories.html", {
        "nav": "categories", "page": page, "figures": figures, "state": filters["state"],
        "query": "&".join(f"{k}={v}" for k, v in filters.items() if v and k != "state"),
        **filter_context(filters, "year", "quarter", "month", "category", "state"),
    })


@role_required("stocks")
def sales_by_category(request):
    filters = services.clean_filters(request.GET)
    page = retention.sales_by_category_page(filters)
    figures = [
        figure("Revenue", f"R$ {num(page['revenue'])}", page["period"]),
        figure("Orders", num(page["orders"]), "Distinct orders in the selected period"),
        figure("Items sold", num(page["units"]), "Units in the selected period"),
    ] if page else []
    return render(request, "dashboard/sales_by_category.html", {
        "nav": "sales_by_category", "page": page, "figures": figures,
        **filter_context(filters, "year", "category", "quarter", "month"),
    })


@role_required("production")
def slow_products(request):
    filters = services.clean_filters(request.GET)
    page = services.slow_page(filters)
    p = page
    figures = [
        figure("Slow share of the catalogue", pct(p["slow_share"]), f"Target {pct(TARGETS['slow_catalog'], 0)} or less",
               p["slow_share"] <= TARGETS["slow_catalog"]),
        figure("Active products that sold one unit", pct(p["single_share"]), f"Target {pct(TARGETS['slow_active'], 0)} or less",
               p["single_share"] <= TARGETS["slow_active"] if p["single_share"] is not None else None),
        figure("Slow products", num(p["slow"]), f"Out of {num(p['products'])}. Target {num(p['slow_target'])} or fewer",
               p["slow"] <= p["slow_target"]),
        figure("Products that sold in six months", num(p["active"]), f"Target {num(p['active_target'])}, 10% more than today"),
    ] if p else []
    return render(request, "dashboard/slow.html", {
        "nav": "slow", "page": page, "figures": figures, **filter_context(filters, "category"),
    })


@role_required("production")
def customer_retention(request):
    filters = services.clean_filters(request.GET)
    page = p = retention.page(filters)
    figures = [
        figure(f"Repeat rate, {p['latest']}", pct(p["rate"], 2),
               f"Target {pct(retention.TARGET, 0)} within {retention.TARGET_MONTHS} months", p["rate"] >= retention.TARGET),
        figure("Repeat customers", num(p["repeat"]), f"Target {num(p['target'])}, {num(p['missing'])} more",
               p["repeat"] >= p["target"]),
        figure("Customers to date", num(p["customers"]), "Since September 2016"),
        figure("Sales from returning customers", pct(p["returning_share"]),
               f"R$ {num(p['returning_sales'])} of R$ {num(p['sales'])}"),
    ] if p else []
    return render(request, "dashboard/retention.html", {
        "nav": "retention", "page": page, "figures": figures, "min_customers": retention.MIN_CUSTOMERS,
        "state": filters["state"], "category": filters["category"],
        "query": "&".join(f"{k}={v}" for k, v in filters.items() if v and k != "state"),
        **filter_context(filters, "year", "quarter", "month", "category", "state"),
    })


def whole_number(text, low, high, default):
    try:
        value = int(text)
    except (TypeError, ValueError):
        return default
    return min(max(value, low), high)


@role_required("production")
def forecast(request):
    key = request.GET.get("model") if request.GET.get("model") in forecasting.MODELS else "ridge"
    horizon = whole_number(request.GET.get("weeks"), 1, forecasting.MAX_HORIZON, forecasting.MAX_HORIZON)
    week, known = forecasting.last_known()
    last_week = whole_number(request.GET.get("last_week"), 0, 10000, known)
    trained = forecasting.trained()
    points = forecasting.forecast(key, horizon, last_week)
    history = forecasting.weekly().tail(20)
    baseline = trained["baseline"]
    best = trained["models"]["ridge"]["score"]["mae"]
    scores = [{"name": "Last week repeated", **baseline, "gain": None, "chosen": False}] + [
        {"name": spec["name"], **trained["models"][k]["score"],
         "gain": 1 - trained["models"][k]["score"]["mae"] / baseline["mae"], "chosen": k == key}
        for k, spec in reversed(forecasting.MODELS.items())
    ]
    values = [int(v) for v in history["n_orders"]]
    values[-1] = last_week
    chart = {
        "history": {"labels": [w.strftime("%d %b %Y") for w in history["week_start"]], "values": values},
        "forecast": points,
        "test": {"labels": trained["test"]["labels"], "actual": trained["test"]["actual"],
                 "baseline": trained["test"]["baseline"], "model": trained["test"][key],
                 "name": forecasting.MODELS[key]["name"]},
    }
    return render(request, "dashboard/forecast.html", {
        "nav": "forecast", "models": [(k, s["name"]) for k, s in forecasting.MODELS.items()], "key": key,
        "model_name": forecasting.MODELS[key]["name"], "horizon": horizon, "horizons": range(1, forecasting.MAX_HORIZON + 1),
        "last_week": last_week, "known": known, "changed": last_week != known, "week": week, "points": points,
        "total": sum(p["orders"] for p in points), "margin": trained["models"][key]["score"]["mae"],
        "scores": scores, "chart": chart, "alpha": trained["alpha"], "gain": 1 - best / baseline["mae"],
        "goal": baseline["mae"] * (1 - TARGETS["error_cut"]),
    })


@role_required("distribution")
def optimized_random_forest(request):
    results = regression.optimized_forest_results()
    state_names = services.state_names()
    state_options = sorted(state_names.items(), key=lambda state: state[1])
    state_codes = {state: code for code, state in enumerate(sorted(state_names))}
    categories = services.categories()
    category_options = [(category, services.label(category)) for category in categories]
    selected = {
        "customer_state": request.POST.get("customer_state", ""),
        "seller_state": request.POST.get("seller_state", ""),
        "category": request.POST.get("category", ""),
    }
    scenario = None
    scenario_error = None
    if request.method == "POST":
        if (
            selected["customer_state"] not in state_codes
            or selected["seller_state"] not in state_codes
            or selected["category"] not in categories
        ):
            scenario_error = "Choose a buyer state, seller state, and category from the lists."
        else:
            raw_purchase_at = request.POST.get("purchase_at", "")
            purchase_at = parse_datetime(raw_purchase_at) if raw_purchase_at else timezone.now()
            if purchase_at is None:
                scenario_error = "The purchase timestamp was invalid. Please run the prediction again."
            else:
                if timezone.is_naive(purchase_at):
                    purchase_at = timezone.make_aware(purchase_at)
                purchase_at = timezone.localtime(purchase_at)
                delivery_days = regression.predict_delivery_days(
                    state_codes[selected["customer_state"]],
                    state_codes[selected["seller_state"]],
                    purchase_at,
                )
                scenario = {
                    "delivery_days": round(delivery_days, 1),
                    "purchase_at": purchase_at,
                    "category": services.label(selected["category"]),
                    "zoom_visible": delivery_days <= 60,
                }

    figures = [
        figure("Mean absolute error", f"{results['metrics']['mae']:.2f} days", "Target ≤3 days",
               results["metrics"]["mae"] <= 3),
        figure("Root mean squared error", f"{results['metrics']['rmse']:.2f} days", "Larger misses count more"),
        figure("R²", f"{results['metrics']['r2']:.3f}", "Target ≥0.70",
               results["metrics"]["r2"] >= 0.70),
        figure("Test orders", num(results["test_orders"]), f"{num(results['train_orders'])} training orders"),
    ]
    return render(request, "dashboard/optimized_random_forest.html", {
        "nav": "optimized_random_forest", "results": results, "figures": figures,
        "state_options": state_options, "categories": category_options, "selected": selected,
        "scenario": scenario, "scenario_error": scenario_error,
    })


@role_required("distribution")
def delivery_delay_model(request):
    profile = regression.delivery_delay_knn_profile()
    field_specs = {
        field["key"]: (field["label"], field["min"], field["max"])
        for field in profile["fields"]
    }
    source = request.POST if request.method == "POST" else {}
    selected = {
        field["key"]: source.get(field["key"], str(round(field["default"], 2)))
        for field in profile["fields"]
    }
    profile["fields"] = [
        {**field, "value": selected[field["key"]]}
        for field in profile["fields"]
    ]
    prediction = None
    prediction_error = None
    if request.method == "POST":
        values, errors = _read_numbers(selected, field_specs, set())
        if errors:
            prediction_error = " ".join(errors)
        else:
            prediction = regression.predict_late_delivery(**values)

    metrics = profile["metrics"]
    figures = [
        figure("Precision", pct(metrics["precision"], 1), "Late predictions that were actually late"),
        figure("Recall", pct(metrics["recall"], 1), "Actual late orders flagged"),
        figure("F1 score", pct(metrics["f1"], 1), "Balance of precision and recall"),
        figure("Test orders", num(metrics["test_orders"]), f"{num(metrics['late_orders'])} actually late"),
    ]
    return render(request, "dashboard/delivery_delay_model.html", {
        "nav": "delivery_delay_model", "figures": figures, "profile": profile,
        "prediction": prediction, "prediction_error": prediction_error,
    })


SEGMENT_FIELDS = {
    "recency_days": ("Days since last order", 1, 700),
    "total_spent": ("Total spent (R$)", 0.01, 20000),
    "freight_cost": ("Freight cost (R$)", 0, 40000),
    "installments": ("Average number of payments", 1, 30),
    "boleto_orders": ("Orders paid by boleto", 0, 1000000),
    "total_orders": ("Total orders", 1, 1000000),
    "review_score": ("Average review (1–5)", 1, 5),
    "delivery_delay": ("Delivery versus the estimate (days)", -40, 40),
}
SEGMENT_COUNT_FIELDS = {"boleto_orders", "total_orders"}
SEGMENT_DEFAULTS = {
    "recency_days": "221",
    "total_spent": "108.78",
    "freight_cost": "24.43",
    "installments": "3",
    "boleto_orders": "0",
    "total_orders": "1",
    "review_score": "5",
    "delivery_delay": "-11.57",
}


def _read_numbers(raw, fields, whole):
    values = {}
    errors = []
    for key, (label, low, high) in fields.items():
        try:
            number = float(str(raw.get(key, "")).replace(",", "."))
        except ValueError:
            errors.append(f"{label} needs a number.")
            continue
        if not low <= number <= high:
            errors.append(f"{label} must be between {low} and {high}.")
            continue
        if key in whole and not number.is_integer():
            errors.append(f"{label} must be a whole number.")
            continue
        values[key] = number
    return values, errors


def _segment_customer(raw):
    values, errors = _read_numbers(raw, SEGMENT_FIELDS, SEGMENT_COUNT_FIELDS)
    if "boleto_orders" in values and "total_orders" in values:
        if values["boleto_orders"] > values["total_orders"]:
            errors.append("Orders paid by boleto cannot exceed total orders.")
    if "freight_cost" in values and "total_spent" in values:
        if values["freight_cost"] > values["total_spent"] * 2:
            errors.append("Freight cost cannot exceed 200% of total spent.")
    if errors:
        return None, " ".join(errors)
    return segmentation.classify(**values), None


@role_required("production")
def customer_segmentation(request):
    source = request.POST if request.method == "POST" else SEGMENT_DEFAULTS
    selected = {key: source.get(key, SEGMENT_DEFAULTS[key]) for key in SEGMENT_FIELDS}
    customer, customer_error = _segment_customer(selected)
    summary = segmentation.profile()
    figures = [
        figure("Cluster 0", num(summary["counts"][0]), summary["names"][0]),
        figure("Cluster 1", num(summary["counts"][1]), summary["names"][1]),
        figure("Silhouette", f"{summary['silhouette']:.3f}", "15,000-customer sample"),
        figure("Noise reassigned", num(summary["noise"]), "Nearest core customer"),
    ]
    plot = {"points": summary["points"], "marker": customer["coord"] + [customer["label"]] if customer else None}
    return render(request, "dashboard/customer_segmentation.html", {
        "nav": "customer_segmentation", "figures": figures, "selected": selected,
        "customer": customer, "customer_error": customer_error, "plot": plot,
    })


ORDER_FIELDS = {
    "n_items": ("Items in the order", 1, 100),
    "total_price": ("Order price (R$)", 0.01, 50000),
    "total_freight": ("Freight (R$)", 0, 10000),
    "total_weight_g": ("Total weight (g)", 1, 1000000),
    "total_volume_cm3": ("Total volume (cm³)", 1, 10000000),
    "total_paid": ("Total paid (R$)", 0.01, 60000),
    "voucher_paid": ("Paid by voucher (R$)", 0, 60000),
    "max_installments": ("Installments", 1, 24),
    "n_payments": ("Number of payments", 1, 50),
}
ORDER_COUNT_FIELDS = {"n_items", "max_installments", "n_payments"}
# The median order in the data
ORDER_DEFAULTS = {
    "category": "bed_bath_table",
    "n_items": "1",
    "total_price": "86.90",
    "total_freight": "17.17",
    "total_weight_g": "750",
    "total_volume_cm3": "7260",
    "total_paid": "104.07",
    "voucher_paid": "0",
    "max_installments": "2",
    "n_payments": "1",
}


def _score_order(raw):
    values, errors = _read_numbers(raw, ORDER_FIELDS, ORDER_COUNT_FIELDS)
    category = raw.get("category", "")
    if category not in anomalies.category_prices().index:
        errors.insert(0, "Choose a category from the list.")
    if "voucher_paid" in values and "total_paid" in values:
        if values["voucher_paid"] > values["total_paid"]:
            errors.append("The voucher amount cannot exceed the total paid.")
        elif 0 < values["voucher_paid"] < values["total_paid"] and values.get("n_payments") == 1:
            errors.append("A voucher that covers part of the order needs at least 2 payments.")
    if errors:
        return None, " ".join(errors)
    return anomalies.score(category, **values), None


@role_required("stocks")
def unusual_orders(request):
    source = request.POST if request.method == "POST" else ORDER_DEFAULTS
    selected = {key: source.get(key, default) for key, default in ORDER_DEFAULTS.items()}
    order, order_error = _score_order(selected)
    summary = anomalies.profile()
    figures = [
        figure("Orders ranked", num(summary["orders"]), "12 features per order"),
        figure("Unusual orders", num(summary["unusual"]), f"Top {pct(anomalies.TOP_SHARE, 0)} of the anomaly scores"),
        figure("Unusual orders that break a rule", pct(summary["top_rate"]), f"{pct(summary['other_rate'])} of the other orders"),
        figure("Rule breaks, against other orders", f"{summary['lift']:.1f}×", "The model never sees the rules"),
    ]
    return render(request, "dashboard/unusual_orders.html", {
        "nav": "unusual_orders", "figures": figures, "summary": summary,
        "categories": sorted(((c, services.label(c)) for c in anomalies.category_prices().index), key=lambda c: c[1]),
        "category": selected["category"],
        "fields": [
            {"key": key, "label": label, "low": low, "high": high, "value": selected[key],
             "step": "1" if key in ORDER_COUNT_FIELDS else "0.01"}
            for key, (label, low, high) in ORDER_FIELDS.items()
        ],
        "medians": [
            {"label": label, "other": summary["medians"][key][0], "top": summary["medians"][key][1], "digits": digits}
            for key, label, digits in [
                ("total_price", "Order price (R$)", "2g"), ("total_freight", "Freight (R$)", "2g"),
                ("total_weight_g", "Weight (g)", "0g"), ("total_volume_cm3", "Volume (cm³)", "0g"),
                ("n_payments", "Number of payments", "0g"), ("max_installments", "Installments", "0g"),
            ]
        ] + [{"label": "Voucher share (%)", "digits": "0g",
              "other": 100 * summary["medians"]["voucher_share"][0], "top": 100 * summary["medians"]["voucher_share"][1]}],
        "order": order, "order_error": order_error,
        "plot": {"points": summary["points"], "marker": order["coord"] if order else None},
    })


@role_required("stocks")
def lost_revenue_page(request):
    filters = services.clean_filters(request.GET)
    snapshot = lost_revenue.for_period(lost_revenue.snapshot(), filters)
    latest = snapshot["latest"]
    figures = [
        figure("Potential Revenue", f"R$ {latest['potential_revenue'] / 1_000_000:.2f}M",
               f"{latest['label']} · target R$ {num(latest['target_potential_revenue'])}"),
        figure("Lost Revenue", f"R$ {num(latest['lost_revenue'])}",
               f"{latest['label']} · target R$ {num(latest['target_lost_revenue'])}",
               latest["lost_revenue"] <= latest["target_lost_revenue"]),
        figure("Lost Revenue %", f"{latest['lost_rate']:.2f}%",
               f"{latest['label']} · target {latest['target_lost_rate']:.2f}%",
               latest["lost_rate"] <= latest["target_lost_rate"]),
        figure("Gap vs Target", f"{latest['gap_pp']:+.2f} pp",
               f"{latest['label']} · lower is better", latest["gap_pp"] <= 0),
    ] if latest else []
    return render(request, "dashboard/lost_revenue.html", {
        "nav": "lost_revenue",
        "snapshot": snapshot,
        "latest": latest,
        "figures": figures,
        **filter_context(filters, "year", "quarter", "month"),
        "chart_data": {
            "causes": {
                "labels": [row["name"] for row in snapshot["causes"]],
                "values": [row["lost_revenue"] for row in snapshot["causes"]],
            },
            "monthly": snapshot["cause_series"],
        },
    })


@role_required("owner")
def report(request):
    pages = [
        ("ReportSection", "Demand forecast"),
        ("ReportSectionb92180a9e706e0281999", "Demand by category and state"),
        ("ReportSection45c13fb100e236e80235", "Slow-moving products"),
    ]
    response = render(request, "dashboard/report.html", {
        "nav": "report", "embed": settings.POWERBI_EMBED_URL, "pages": pages,
    })
    # Django's default "same-origin" cuts the Power BI sign-in window off from the embedded report.
    response["Cross-Origin-Opener-Policy"] = "unsafe-none"
    return response
