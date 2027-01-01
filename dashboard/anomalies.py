"""Unusual orders. Same features, scaling and Isolation Forest settings as the objective 5 notebook."""

from functools import lru_cache

import joblib
import numpy as np
import pandas as pd
from django.conf import settings
from sklearn.decomposition import PCA
from sklearn.ensemble import IsolationForest
from sklearn.preprocessing import StandardScaler

FEATURES = {
    "n_items": "Items",
    "total_price": "Order price",
    "total_freight": "Freight",
    "freight_to_price_ratio": "Freight compared with price",
    "price_zscore_in_category": "Price for its category",
    "total_weight_g": "Weight",
    "total_volume_cm3": "Volume",
    "max_installments": "Installments",
    "n_payments": "Number of payments",
    "voucher_share": "Voucher share",
    "n_payment_types": "Payment types",
    "payment_minus_items": "Paid minus order total",
}
LOGGED = [
    "n_items", "total_price", "total_freight", "freight_to_price_ratio",
    "total_weight_g", "total_volume_cm3", "max_installments", "n_payments",
]
# The rules check the ranking. The model never sees them. Each works on one order or on the full table.
RULES = {
    "payment_mismatch": ("Payment mismatch", lambda o: abs(o["payment_minus_items"]) > 1),
    "full_voucher": ("Paid fully by voucher", lambda o: o["voucher_share"] >= 0.999),
    "freight_above_price": ("Freight above price", lambda o: o["freight_to_price_ratio"] > 1),
    "extreme_price": ("Extreme price", lambda o: abs(o["price_zscore_in_category"]) > 3),
    "implausible_density": ("Impossible density", lambda o: o["total_weight_g"] / o["total_volume_cm3"] > 3),
    "many_payments": ("More than 3 payments", lambda o: o["n_payments"] > 3),
}
MODEL_FILE = "unusual_orders_model.joblib"
TREES = 300
MAX_SAMPLES = 1024
TOP_SHARE = 0.01
PLOT_POINTS = 10_000
TABLE_ROWS = 20


@lru_cache
def orders():
    return pd.read_csv(settings.DATA_DIR / "unusual_orders_features.csv", usecols=["order_id", *FEATURES])


@lru_cache
def category_prices():
    """Mean and standard deviation of ln(1 + item price) per category."""
    return pd.read_csv(settings.DATA_DIR / "unusual_orders_category_prices.csv", index_col="category")


def prepare(frame):
    values = frame[list(FEATURES)].astype(float)
    values[LOGGED] = np.log1p(values[LOGGED])
    return values


def broken_rules(frame):
    return pd.DataFrame({key: rule(frame) for key, (_, rule) in RULES.items()})


def fingerprint(frame):
    """A number that changes when the order data changes."""
    return int(pd.util.hash_pandas_object(frame, index=False).sum())


def train():
    frame = orders()
    values = prepare(frame)
    scaler = StandardScaler().fit(values)
    features = scaler.transform(values)
    forest = IsolationForest(n_estimators=TREES, max_samples=MAX_SAMPLES, random_state=42, n_jobs=-1).fit(features)
    return {
        "data": fingerprint(frame),
        "scaler": scaler,
        "forest": forest,
        "pca": PCA(3, random_state=42).fit(features),
        "scores": -forest.score_samples(features),
    }


def save():
    """Train the model and write it to data/."""
    path = settings.DATA_DIR / MODEL_FILE
    joblib.dump(train(), path, compress=3)
    return path


def load():
    """Read the saved model. Train again only if the file is missing or the order data changed."""
    path = settings.DATA_DIR / MODEL_FILE
    if path.is_file():
        saved = joblib.load(path)
        if saved["data"] == fingerprint(orders()):
            return saved
    return train()


@lru_cache
def _model():
    frame, saved = orders(), load()
    scaler, forest, pca, scores = (saved[key] for key in ("scaler", "forest", "pca", "scores"))
    ranking = np.argsort(-scores, kind="stable")
    top_count = round(TOP_SHARE * len(frame))
    unusual = np.zeros(len(frame), dtype=bool)
    unusual[ranking[:top_count]] = True

    # Every unusual order is drawn. A random sample of the others fills the plot.
    others = np.random.RandomState(42).choice(np.flatnonzero(~unusual), PLOT_POINTS - top_count, replace=False)
    drawn = np.concatenate([others, ranking[:top_count]])
    coords = pca.transform(scaler.transform(prepare(frame.iloc[drawn])))
    points = [
        [round(float(x), 3), round(float(y), 3), round(float(z), 3), int(top)]
        for (x, y, z), top in zip(coords, unusual[drawn])
    ]
    return {
        "scaler": scaler,
        "forest": forest,
        "pca": pca,
        "scores": np.sort(scores),
        "cutoff": float(scores[ranking[top_count - 1]]),
        "ranking": ranking,
        "unusual": unusual,
        "points": points,
    }


@lru_cache
def profile():
    model, frame = _model(), orders()
    unusual, rules = model["unusual"], broken_rules(frame)
    any_rule = rules.any(axis=1)
    top_rate, other_rate = float(any_rule[unusual].mean()), float(any_rule[~unusual].mean())
    top, other = frame[unusual], frame[~unusual]
    first = model["ranking"][:TABLE_ROWS]
    return {
        "orders": len(frame),
        "unusual": int(unusual.sum()),
        "top_rate": top_rate,
        "other_rate": other_rate,
        "lift": top_rate / other_rate,
        "rules": {
            "labels": [label for label, _ in RULES.values()],
            "top": [float(100 * rules.loc[unusual, key].mean()) for key in RULES],
            "other": [float(100 * rules.loc[~unusual, key].mean()) for key in RULES],
        },
        "medians": {key: (float(other[key].median()), float(top[key].median())) for key in FEATURES},
        "points": model["points"],
        "table": [
            {
                "rank": rank,
                **frame.iloc[index].to_dict(),
                "rules": [label for key, (label, _) in RULES.items() if rules[key].iloc[index]],
            }
            for rank, index in enumerate(first, 1)
        ],
    }


def score(
    category, n_items, total_price, total_freight, total_weight_g, total_volume_cm3,
    total_paid, voucher_paid, max_installments, n_payments,
):
    """Rank one order against the scored orders. The category check uses the average item price."""
    model, prices = _model(), category_prices().loc[category]
    voucher_share = voucher_paid / total_paid
    order = {
        "n_items": n_items,
        "total_price": total_price,
        "total_freight": total_freight,
        "freight_to_price_ratio": total_freight / total_price,
        "price_zscore_in_category": (np.log1p(total_price / n_items) - prices["mean"]) / prices["std"],
        "total_weight_g": total_weight_g,
        "total_volume_cm3": total_volume_cm3,
        "max_installments": max_installments,
        "n_payments": n_payments,
        "voucher_share": voucher_share,
        # In the data, an order has two payment types only when a voucher covers part of it.
        "n_payment_types": 2 if 0 < voucher_share < 1 else 1,
        "payment_minus_items": round(total_paid - total_price - total_freight, 2),
    }
    scaled = model["scaler"].transform(prepare(pd.DataFrame([order])))
    value = float(-model["forest"].score_samples(scaled)[0])
    furthest = np.argsort(-np.abs(scaled[0]))[:3]
    labels = list(FEATURES.values())
    return {
        "score": value,
        "cutoff": model["cutoff"],
        "unusual": value >= model["cutoff"],
        "above": float(np.searchsorted(model["scores"], value) / len(model["scores"])),
        "rules": [label for label, rule in RULES.values() if rule(order)],
        "furthest": [{"label": labels[i], "deviation": float(scaled[0][i])} for i in furthest if abs(scaled[0][i]) >= 1],
        "coord": [round(float(v), 3) for v in model["pca"].transform(scaled)[0]],
    }
