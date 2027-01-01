"""Static Lost Revenue snapshot exported from the Power BI report."""

from functools import lru_cache
import unicodedata

import pandas as pd
from django.conf import settings

from . import services


SNAPSHOT_DIR = settings.DATA_DIR / "lost_revenue"


def _read(name):
    return pd.read_csv(SNAPSHOT_DIR / name, encoding="utf-8-sig", keep_default_na=False)


def _number(value):
    text = str(value).strip().replace("R$", "").replace("%", "").replace(" ", "")
    if "," in text:
        text = text.replace(".", "").replace(",", ".")
    return float(text)


def _month(value):
    text = str(int(value))
    return f"{text[:4]}-{text[4:6]}"


def _normalized_name(value):
    decomposed = unicodedata.normalize("NFKD", value)
    return "".join(char for char in decomposed if not unicodedata.combining(char)).casefold()


@lru_cache(maxsize=1)
def snapshot():
    lost_revenue = {int(row["ID_Mois"]): row for row in _read(
        "monthly_lost_revenue_vs_target.csv"
    ).to_dict("records")}
    lost_rate = {int(row["ID_Mois"]): row for row in _read(
        "monthly_lost_rate_vs_target.csv"
    ).to_dict("records")}
    gap = {int(row["ID_Mois"]): row for row in _read(
        "monthly_gap_vs_target.csv"
    ).to_dict("records")}
    potential = {int(row["ID_Mois"]): row for row in _read(
        "monthly_potential_revenue.csv"
    ).to_dict("records")}

    month_ids = sorted(set(lost_revenue) & set(lost_rate) & set(gap) & set(potential))
    monthly = [
        {
            "id": month_id,
            "label": services.month_label(_month(month_id)),
            "lost_revenue": _number(lost_revenue[month_id]["Lost Revenue"]),
            "target_lost_revenue": _number(lost_revenue[month_id]["Target Lost Revenue"]),
            "lost_rate": _number(lost_rate[month_id]["Lost Revenue %"]),
            "target_lost_rate": _number(lost_rate[month_id]["Target Lost Rate"]),
            "gap_pp": _number(gap[month_id]["Gap vs Target (pp)"]),
            "potential_revenue": _number(potential[month_id]["Potential Revenue"]),
            "target_potential_revenue": _number(potential[month_id]["Target Potential Revenue"]),
        }
        for month_id in month_ids
    ]

    causes = [
        {"name": row["cause_nom"], "lost_revenue": _number(row["Loss by Cause"])}
        for row in _read("cause_totals.csv").to_dict("records")
    ]
    causes.sort(key=lambda row: row["lost_revenue"], reverse=True)

    monthly_causes = {}
    for row in _read("monthly_cause.csv").to_dict("records"):
        month_id = int(row["ID_Mois"])
        monthly_causes.setdefault(month_id, {})[row["cause_nom"]] = _number(row["Loss by Cause"])
    monthly_cause_ids = sorted(monthly_causes)
    monthly_cause_names = set().union(*(set(values) for values in monthly_causes.values()))
    cause_series = [
        {
            "name": cause["name"],
            "values": [monthly_causes.get(month_id, {}).get(cause["name"], 0) for month_id in monthly_cause_ids],
        }
        for cause in causes
        if cause["name"] in monthly_cause_names
    ]

    category_rows = []
    for row in _read("category_top10.csv").to_dict("records"):
        category_rows.append({
            "name": services.label(row["categorie_en"]),
            "potential_revenue": _number(row["Potential Revenue"]),
            "lost_revenue": _number(row["Lost Revenue"]),
            "lost_rate": _number(row["Lost Revenue %"]),
            "gap_pp": _number(row["Gap vs Target (pp)"]),
            "share_of_total_loss": _number(row["Share of Total Loss %"]),
            "revenue_at_risk": _number(row["Revenue at Risk"]),
            "slow_opportunity_gap": _number(row["Slow Opportunity Gap"]),
        })

    state_rows = {
        _normalized_name(row["Etat Nom"]): {
            "lost_revenue": _number(row["Lost Revenue"]),
            "potential_revenue": _number(row["Potential Revenue"]),
            "lost_rate": _number(row["Lost Revenue %"]),
        }
        for row in _read("state_totals.csv").to_dict("records")
    }
    states = []
    max_state_rate = max(row["lost_rate"] for row in state_rows.values())
    for shape in services.brazil():
        if not shape.get("code"):
            continue
        values = state_rows.get(_normalized_name(shape["name"]))
        if values is None:
            raise ValueError(f"No Lost Revenue snapshot row for state {shape['name']}.")
        states.append({
            **shape,
            **values,
            "path": services.svg_path(shape["rings"]),
            "shade": round((values["lost_rate"] / max_state_rate) ** 0.5, 3) if max_state_rate else 0,
        })

    latest = monthly[-1]
    return {
        "latest": latest,
        "monthly": monthly,
        "causes": causes,
        "cause_series": {
            "labels": [services.month_label(_month(month_id)) for month_id in monthly_cause_ids],
            "series": cause_series,
        },
        "monthly_cause_ids": monthly_cause_ids,
        "monthly_cause_only": sorted({row["name"] for row in causes} - monthly_cause_names),
        "categories": category_rows,
        "states": states,
    }


def for_period(data, filters):
    def selected(month_id):
        year, month = divmod(month_id, 100)
        return (
            (not filters["year"] or year == int(filters["year"]))
            and (not filters["month"] or month == int(filters["month"]))
            and (not filters["quarter"] or (month - 1) // 3 + 1 == int(filters["quarter"]))
        )

    monthly = [row for row in data["monthly"] if selected(row["id"])]
    cause_indices = [i for i, month_id in enumerate(data["monthly_cause_ids"]) if selected(month_id)]
    return {
        **data,
        "latest": monthly[-1] if monthly else None,
        "monthly": monthly,
        "cause_series": {
            "labels": [data["cause_series"]["labels"][i] for i in cause_indices],
            "series": [
                {**series, "values": [series["values"][i] for i in cause_indices]}
                for series in data["cause_series"]["series"]
            ],
        },
    }
