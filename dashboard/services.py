"""KPI calculations for objective 4. Definitions follow the Power BI measures."""

import json
from functools import lru_cache

import numpy as np
import pandas as pd
from django.conf import settings

TARGETS = {
    "error_cut": 0.15,
    "top_category": 0.10,
    "top_state": 0.40,
    "categories_80": 18,
    "slow_active": 0.55,
    "slow_catalog": 0.75,
    "active_growth": 0.10,
    "late_rate": 0.05,
}
BASELINE_MONTHS = [f"2018-0{m}" for m in range(3, 9)]
LABEL_FIXES = {
    "Unknown": "Uncategorised",
    "fashio_female_clothing": "Fashion female clothing",
    "costruction_tools_garden": "Construction tools garden",
    "costruction_tools_tools": "Construction tools",
    "cds_dvds_musicals": "CDs, DVDs, musicals",
    "home_confort": "Home comfort",
    "dvds_blu_ray": "DVDs, Blu-ray",
}


def label(category):
    return LABEL_FIXES.get(category, category.replace("_", " ").capitalize())


def month_label(month):
    return pd.Period(month, "M").strftime("%b %Y")


@lru_cache
def demand():
    return pd.read_csv(settings.DATA_DIR / "demand.csv", keep_default_na=False)


@lru_cache
def rotation():
    return pd.read_csv(settings.DATA_DIR / "rotation.csv", keep_default_na=False)


@lru_cache
def delivery():
    path = settings.DATA_DIR / "delivery.csv"
    if not path.is_file():
        return pd.DataFrame(columns=["month", "state", "orders", "days_total", "gap_total", "late_orders"])
    return pd.read_csv(path, keep_default_na=False)


@lru_cache
def delivery_distance():
    path = settings.DATA_DIR / "delivery_distance.csv"
    if not path.is_file():
        return pd.DataFrame(columns=["month", "state", "distance_band", "orders", "days_total", "late_orders"])
    return pd.read_csv(path, keep_default_na=False)


@lru_cache
def delivery_by_category():
    path = settings.DATA_DIR / "delivery_by_category.csv"
    if not path.is_file():
        return pd.DataFrame(columns=[
            "month", "state", "category", "distance_band", "orders", "days_total", "gap_total", "late_orders",
        ])
    return pd.read_csv(path, keep_default_na=False)


@lru_cache
def brazil():
    return json.loads((settings.DATA_DIR / "brazil.json").read_text(encoding="utf-8"))


@lru_cache
def months():
    return sorted(demand()["month"].unique())


@lru_cache
def categories():
    return sorted(demand()["category"].unique(), key=label)


@lru_cache
def state_names():
    return {s["code"]: s["name"] for s in brazil() if s["code"]}


def share(part, whole):
    return float(part / whole) if whole else None


def clean_filters(params):
    """Keep only known filter values; anything else falls back to 'all'."""
    allowed = {
        "year": {"2017", "2018"},
        "quarter": {"1", "2", "3", "4"},
        "month": {str(m) for m in range(1, 13)},
        "category": set(categories()),
        "state": set(state_names()),
    }
    return {k: params.get(k, "") if params.get(k, "") in ok else "" for k, ok in allowed.items()}


def selected_months(f):
    def keep(m):
        year, month = m.split("-")
        return (
            (not f["year"] or year == f["year"])
            and (not f["month"] or int(month) == int(f["month"]))
            and (not f["quarter"] or (int(month) - 1) // 3 + 1 == int(f["quarter"]))
        )

    return [m for m in months() if keep(m)]


def narrow(df, f, *keys):
    for key in keys:
        if f[key]:
            df = df[df[key] == f[key]]
    return df


def grid(df, index):
    """Units by `index` (rows) and month (columns); months without sales are 0."""
    table = df.pivot_table(index=index, columns="month", values="units", aggfunc="sum", fill_value=0)
    return table.reindex(columns=months(), fill_value=0)


def wape(table, targets):
    """Naive-forecast error: |month - previous month| over units, per category."""
    if not targets or table.empty:
        return None
    previous = table.shift(1, axis=1)
    error = (table[targets] - previous[targets]).abs().to_numpy().sum()
    return share(error, table[targets].to_numpy().sum())


def prior_year(month):
    return f"{int(month[:4]) - 1}{month[4:]}"


def forecast_page(f):
    selection = selected_months(f)
    table = grid(narrow(demand(), f, "category", "state"), "category")
    totals = table.sum()
    if not selection or not totals[selection].sum():
        return None

    baseline = wape(table, BASELINE_MONTHS)
    target = baseline * (1 - TARGETS["error_cut"]) if baseline is not None else None
    latest = selection[-1]
    position = months().index(latest)
    actual = int(totals[latest])
    naive = int(totals.iloc[position - 1]) if position else None
    last_year = int(totals[prior_year(latest)]) if prior_year(latest) in totals else None
    error = wape(table, [latest]) if position else None

    average = totals.rolling(3).mean().shift(1)
    first = table[[f"2017-0{m}" for m in range(1, 9)]].sum(axis=1)
    second = table[[f"2018-0{m}" for m in range(1, 9)]].sum(axis=1)
    change = (second - first).sort_values(key=abs, ascending=False).head(12).sort_values(ascending=False)

    return {
        "latest": month_label(latest),
        "actual": actual,
        "naive": naive,
        "demand_gap": share(actual - naive, naive) if naive else None,
        "accuracy": 1 - error if error is not None else None,
        "accuracy_target": 1 - target if target is not None else None,
        "last_year": last_year,
        "yoy": share(actual - last_year, last_year) if last_year else None,
        "bias": share(naive - actual, actual) if naive is not None and actual else None,
        "baseline": baseline,
        "target": target,
        "line": {
            "labels": [month_label(m) for m in selection],
            "actual": [int(totals[m]) for m in selection],
            "naive": [None if not months().index(m) else int(totals.iloc[months().index(m) - 1]) for m in selection],
            "average": [None if np.isnan(average[m]) else round(average[m]) for m in selection],
        },
        "change": {"labels": [label(c) for c in change.index], "values": [int(v) for v in change]},
    }


def demand_page(f):
    selection = selected_months(f)
    period = demand()[demand()["month"].isin(selection)]
    current = narrow(period, f, "category", "state")
    if current.empty:
        return None
    units = int(current["units"].sum())

    comparable = [m for m in selection if prior_year(m) in months()]
    everything = narrow(demand(), f, "category", "state").groupby("month")["units"].sum()
    now = int(everything.reindex(comparable, fill_value=0).sum())
    before = int(everything.reindex([prior_year(m) for m in comparable], fill_value=0).sum())

    by_category = narrow(period, f, "state").groupby("category")["units"].sum().sort_values(ascending=False)
    by_state = narrow(period, f, "category").groupby("state")["units"].sum().sort_values(ascending=False)
    category_total, state_total = by_category.sum(), by_state.sum()
    needed = int(((by_category.cumsum() - by_category) < 0.8 * category_total).sum())

    table = grid(narrow(period, f, "category", "state"), "category")[selection]
    table = table.loc[table.sum(axis=1).sort_values(ascending=False).index]
    peak = table.to_numpy().max() or 1
    largest = by_state.max()

    return {
        "units": units,
        "compared": f"{month_label(comparable[0])} to {month_label(comparable[-1])}" if len(comparable) > 1
        else month_label(comparable[0]) if comparable else "",
        "before": before,
        "growth": share(now - before, before) if before else None,
        "top_category": label(by_category.index[0]),
        "top_category_share": share(by_category.iloc[0], category_total),
        "top_state": state_names().get(by_state.index[0], by_state.index[0]),
        "top_state_share": share(by_state.iloc[0], state_total),
        "categories_80": needed,
        "category_count": len(by_category),
        "bars": {
            "labels": [label(c) for c in by_category.index[:15]],
            "values": [round(100 * share(v, category_total), 4) for v in by_category.iloc[:15]],
        },
        "lines": {
            "labels": [month_label(m) for m in selection],
            "series": [{"name": label(c), "values": [int(v) for v in table.loc[c]]} for c in table.index[:5]],
        },
        "map": [
            {**s, "units": int(by_state.get(s["code"], 0)), "share": share(by_state.get(s["code"], 0), state_total),
             "shade": round((by_state.get(s["code"], 0) / largest) ** 0.5, 3), "path": svg_path(s["rings"])}
            for s in brazil()
        ],
        "heat_months": [month_label(m) for m in selection],
        "heat": [
            {"label": label(c), "total": int(row.sum()),
             "cells": [{"units": int(v), "shade": round((v / peak) ** 0.5, 3)} for v in row]}
            for c, row in table.iterrows()
        ],
    }


def delivery_page(f):
    df = delivery_by_category() if f["category"] else delivery()
    if df.empty:
        return None

    selection = selected_months(f)
    current = narrow(df[df["month"].isin(selection)], f, "state", "category")
    if current.empty:
        return None

    totals = current[["orders", "days_total", "gap_total", "late_orders"]].sum()
    orders = int(totals["orders"])
    if orders <= 0:
        return None

    avg_days = totals["days_total"] / orders
    avg_gap = totals["gap_total"] / orders
    avg_estimate = (totals["days_total"] - totals["gap_total"]) / orders
    late_share = share(totals["late_orders"], orders)

    monthly = current.groupby("month")[["orders", "days_total", "gap_total", "late_orders"]].sum().reindex(selection)
    actual = monthly["days_total"] / monthly["orders"].replace(0, np.nan)
    monthly_late_share = monthly["late_orders"] / monthly["orders"].replace(0, np.nan)
    states = current.groupby("state")[["orders", "days_total", "gap_total"]].sum()
    states = states[states["orders"] > 0]
    states["avg_days"] = states["days_total"] / states["orders"]
    states["avg_estimate"] = (states["days_total"] - states["gap_total"]) / states["orders"]
    states = states.sort_values("avg_days", ascending=False)

    if f["category"]:
        distances = current[current["distance_band"] != "Unknown"]
        distances = distances.groupby("distance_band")[["orders", "days_total", "late_orders"]].sum()
    else:
        distances = delivery_distance()
        distances = distances[distances["month"].isin(selection)]
        distances = narrow(distances, f, "state")
        distances = distances[distances["distance_band"] != "Unknown"]
        distances = distances.groupby("distance_band")[["orders", "days_total", "late_orders"]].sum()
    distances = distances.reindex(["1000+ km", "500-1000 km", "100-500 km", "0-100 km"])
    distance_days = distances["days_total"] / distances["orders"].replace(0, np.nan)
    distance_late_share = distances["late_orders"] / distances["orders"].replace(0, np.nan)

    def chart_values(values):
        return [None if pd.isna(value) else round(float(value), 1) for value in values]

    def rate_values(values):
        return [None if pd.isna(value) else round(float(value), 4) for value in values]

    scale = 0.15
    return {
        "orders": orders,
        "avg_days": float(avg_days),
        "avg_estimate": float(avg_estimate),
        "avg_gap": float(avg_gap),
        "late_share": late_share,
        "on_time_share": 1 - late_share,
        "late_bar_width": round(min(100, late_share / scale * 100), 1),
        "late_target_width": round(TARGETS["late_rate"] / scale * 100, 1),
        "line": {
            "labels": [month_label(month) for month in selection],
            "actual": chart_values(actual),
            "late_share": rate_values(monthly_late_share),
            "orders": [None if pd.isna(value) else int(value) for value in monthly["orders"]],
        },
        "states": {
            "labels": [state_names().get(code, code) for code in states.index],
            "actual": chart_values(states["avg_days"]),
            "estimate": chart_values(states["avg_estimate"]),
        },
        "distance": {
            "labels": list(distances.index),
            "days": chart_values(distance_days),
            "late_share": rate_values(distance_late_share),
        },
    }


def svg_path(rings):
    return "".join("M" + "L".join(f"{x:.2f} {-y:.2f}" for x, y in ring) + "Z" for ring in rings)


def slow_page(f):
    df = narrow(rotation(), f, "category")
    if df.empty:
        return None
    total = df[["products", "slow_products", "active_products", "single_unit_products", "units_6m"]].sum()
    rows = [
        {
            "label": label(r.category),
            "products": r.products,
            "slow": r.slow_products,
            "slow_share": share(r.slow_products, r.products),
            "active": r.active_products,
            "single_share": share(r.single_unit_products, r.active_products),
            "units": r.units_6m,
        }
        for r in df.itertuples()
    ]
    rows.sort(key=lambda r: r["slow"], reverse=True)
    ranked = sorted((r for r in rows if r["products"] >= 100 or len(rows) == 1), key=lambda r: -r["slow_share"])[:15]
    return {
        "products": int(total["products"]),
        "slow": int(total["slow_products"]),
        "slow_target": round(total["products"] * TARGETS["slow_catalog"]),
        "slow_share": share(total["slow_products"], total["products"]),
        "active": int(total["active_products"]),
        "active_target": round(total["active_products"] * (1 + TARGETS["active_growth"])),
        "single_share": share(total["single_unit_products"], total["active_products"]),
        "rows": rows,
        "bars": {"labels": [r["label"] for r in ranked], "values": [round(100 * r["slow_share"], 1) for r in ranked]},
        "scatter": [
            {"x": int(r["units"]), "y": round(100 * r["single_share"], 1), "products": int(r["products"]), "label": r["label"]}
            for r in rows
            if r["units"]
        ],
    }


@lru_cache
def map_timeline():
    """Units per state and month for the 3D map."""
    table = grid(demand(), "state")
    return {
        "months": [month_label(m) for m in months()],
        "totals": [int(v) for v in table.sum()],
        "units": {code: [int(v) for v in row] for code, row in table.iterrows()},
        "states": brazil(),
    }
