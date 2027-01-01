"""Customer retention per category. Definitions follow the Power BI measures.

A repeat customer has placed more than one order up to the end of the period.
A returning customer has placed more than one order in the whole data.
"""

from functools import lru_cache

import pandas as pd
from django.conf import settings

from . import services

TARGET = 0.05
TARGET_MONTHS = 12
# The bar chart hides categories with fewer customers, because their rate moves too much.
# A small selection has almost none left, so it shows its largest categories instead.
MIN_CUSTOMERS = 500
MIN_BARS = 5
MAX_BARS = 15


@lru_cache
def sales():
    """One row per order and category, from September 2016 to the last month the site covers."""
    df = pd.read_csv(settings.DATA_DIR / "retention.csv", keep_default_na=False)
    df = df[df["month"] <= services.months()[-1]]
    returning = df.groupby("customer")["order"].nunique() > 1
    return df.assign(returning=df["customer"].map(returning))


def repeat_customers(rows, *group):
    """Customers and repeat customers, per group."""
    orders = rows.groupby([*group, "customer"])["order"].nunique()
    if not group:
        return len(orders), int((orders > 1).sum())
    return orders.groupby(list(group)).agg(customers="size", repeat=lambda n: int((n > 1).sum()))


def monthly_rate(rows, months):
    """Repeat rate up to the end of each month: second orders over first orders."""
    orders = rows.drop_duplicates(["customer", "order"]).sort_values("month", kind="stable")
    position = orders.groupby("customer").cumcount()
    every_month = sorted(set(orders["month"]) | set(months))
    first, second = (
        orders[position == n]["month"].value_counts().reindex(every_month, fill_value=0).cumsum()[months] for n in (0, 1)
    )
    return [round(100 * s / f, 3) if f else None for f, s in zip(first, second)]


def category_bars(rows, selected):
    """Repeat rate per category. The selected category always shows, next to the others."""
    table = repeat_customers(rows, "category")
    table["rate"] = table["repeat"] / table["customers"]
    shown = table[table["customers"] >= MIN_CUSTOMERS]
    small = len(shown) < MIN_BARS
    shown = table.nlargest(MAX_BARS, "customers") if small else shown.nlargest(MAX_BARS, "rate")
    if selected and selected not in shown.index:
        shown = pd.concat([shown, table.loc[[selected]]])
    shown = shown.sort_values("rate", ascending=False, kind="stable")
    return {
        "small": small,
        "labels": [
            f"{services.label(c)} ({n:,})" if small or n < MIN_CUSTOMERS else services.label(c)
            for c, n in shown["customers"].items()
        ],
        "values": [round(100 * float(v), 2) for v in shown["rate"]],
        "selected": list(shown.index).index(selected) if selected else None,
    }


def page(f):
    months = services.selected_months(f)
    if not months:
        return None
    in_state = services.narrow(sales(), f, "state")
    in_category = services.narrow(sales(), f, "category")
    rows = services.narrow(in_category, f, "state")
    to_date, period = rows[rows["month"] <= months[-1]], rows[rows["month"].isin(months)]
    if period.empty:
        return None

    customers, repeat = repeat_customers(to_date)
    target = round(customers * TARGET)
    total = float(period["sales"].sum())
    from_returning = float(period.loc[period["returning"], "sales"].sum())

    table = repeat_customers(to_date, "category")
    table["sales"] = period.groupby("category")["sales"].sum()
    table["returning"] = period[period["returning"]].groupby("category")["sales"].sum()
    table = table.fillna(0).sort_values("sales", ascending=False)
    table["rate"] = table["repeat"] / table["customers"]

    states = repeat_customers(in_category[in_category["month"] <= months[-1]], "state")
    states["rate"] = states["repeat"] / states["customers"]
    highest = states["rate"].max() or 1

    by_month = period.pivot_table(index="month", columns="returning", values="sales", aggfunc="sum", fill_value=0)
    by_month = by_month.reindex(index=months, columns=[False, True], fill_value=0)
    labels = [services.month_label(m) for m in months]
    return {
        "latest": services.month_label(months[-1]),
        "customers": customers,
        "repeat": repeat,
        "rate": repeat / customers,
        "target": target,
        "missing": max(0, target - repeat),
        "sales": total,
        "returning_sales": from_returning,
        "returning_share": services.share(from_returning, total),
        "charts": {
            "labels": labels,
            "rate": monthly_rate(to_date, months),
            "target": 100 * TARGET,
            "new": [round(float(v)) for v in by_month[False]],
            "returning": [round(float(v)) for v in by_month[True]],
        },
        "bars": category_bars(in_state[in_state["month"] <= months[-1]], f["category"]),
        "map": [
            {
                **shape,
                "path": services.svg_path(shape["rings"]),
                "customers": int(states["customers"].get(shape["code"], 0)),
                "rate": float(states["rate"].get(shape["code"], 0)),
                "shade": round((float(states["rate"].get(shape["code"], 0)) / highest) ** 0.5, 3),
            }
            for shape in services.brazil()
        ],
        "rows": [
            {
                "label": services.label(row.Index),
                "customers": int(row.customers),
                "repeat": int(row.repeat),
                "rate": float(row.rate),
                "sales": float(row.sales),
                "share": services.share(row.sales, total),
                "returning_share": services.share(row.returning, row.sales),
            }
            for row in table.itertuples()
        ],
    }


def sales_by_category_page(f):
    """Revenue, units, and distinct orders for the selected sales period."""
    months = services.selected_months(f)
    if not months:
        return None

    demand = services.narrow(services.demand(), f, "category")
    demand = demand[demand["month"].isin(months)]
    orders = services.narrow(sales(), f, "category")
    orders = orders[orders["month"].isin(months)]
    if demand.empty or orders.empty:
        return None

    monthly = demand.groupby("month")[["units", "revenue"]].sum().reindex(months, fill_value=0)
    monthly_orders = orders.groupby("month")["order"].nunique().reindex(months, fill_value=0)
    total_revenue = float(monthly["revenue"].sum())
    total_units = int(monthly["units"].sum())
    total_orders = int(orders["order"].nunique())

    categories = demand.groupby("category")[["units", "revenue"]].sum()
    category_orders = orders.groupby("category")["order"].nunique()
    categories["orders"] = category_orders
    categories = categories.fillna(0).sort_values("revenue", ascending=False)
    ranked = categories.head(25)
    cumulative = ranked["revenue"].cumsum() / total_revenue if total_revenue else ranked["revenue"] * 0

    return {
        "period": f"{services.month_label(months[0])} to {services.month_label(months[-1])}",
        "revenue": total_revenue,
        "units": total_units,
        "orders": total_orders,
        "monthly": {
            "labels": [services.month_label(month) for month in months],
            "revenue": [round(float(value), 2) for value in monthly["revenue"]],
            "orders": [int(value) for value in monthly_orders],
            "units": [int(value) for value in monthly["units"]],
        },
        "category_chart": {
            "labels": [services.label(category) for category in ranked.index],
            "revenue": [round(float(value), 2) for value in ranked["revenue"]],
            "cumulative": [round(float(value) * 100, 2) for value in cumulative],
        },
        "scatter": [
            {"x": int(row.units), "y": round(float(row.revenue), 2), "label": services.label(row.Index),
             "orders": int(row.orders)}
            for row in categories.itertuples()
        ],
    }
