"""Customer segmentation. Same features, DBSCAN settings and noise rule as the notebook."""

from functools import lru_cache

import numpy as np
import pandas as pd
from django.conf import settings
from sklearn.cluster import DBSCAN
from sklearn.decomposition import PCA
from sklearn.metrics import silhouette_score
from sklearn.neighbors import KNeighborsClassifier
from sklearn.preprocessing import StandardScaler

CORE = [
    "recency_days",
    "log_total_spent",
    "log_freight_ratio",
    "log_avg_installments",
    "boleto_share",
    "avg_review_score",
    "avg_delivery_delay",
]
EPS = 1.0
MIN_SAMPLES = 200
PLOT_POINTS = 10_000
SILHOUETTE_SAMPLE = 15_000
NAMES = {
    0: "Higher-spend installment card payers",
    1: "Lower-spend single-payment boleto payers",
}


@lru_cache
def _model():
    frame = pd.read_csv(settings.DATA_DIR / "ml3_features_A_delivered.csv", usecols=CORE)
    scaler = StandardScaler()
    features = scaler.fit_transform(frame[CORE])
    dbscan = DBSCAN(eps=EPS, min_samples=MIN_SAMPLES).fit(features)
    labels = dbscan.labels_.copy()
    noise = labels == -1
    nearest = KNeighborsClassifier(1).fit(
        features[dbscan.core_sample_indices_], labels[dbscan.core_sample_indices_]
    )
    labels[noise] = nearest.predict(features[noise])

    sample = np.random.RandomState(42).choice(len(features), SILHOUETTE_SAMPLE, replace=False)
    silhouette = float(silhouette_score(features[sample], labels[sample]))
    pca = PCA(3, random_state=42).fit(features)
    drawn = np.random.RandomState(42).choice(len(features), PLOT_POINTS, replace=False)
    coords = pca.transform(features[drawn])
    points = [
        [round(float(x), 3), round(float(y), 3), round(float(z), 3), int(label)]
        for (x, y, z), label in zip(coords, labels[drawn])
    ]
    counts = {int(label): int(count) for label, count in zip(*np.unique(labels, return_counts=True))}
    return {
        "scaler": scaler,
        "nearest": nearest,
        "pca": pca,
        "counts": counts,
        "noise": int(noise.sum()),
        "silhouette": silhouette,
        "points": points,
    }


def profile():
    model = _model()
    return {
        "counts": model["counts"],
        "noise": model["noise"],
        "silhouette": model["silhouette"],
        "points": model["points"],
        "names": NAMES,
    }


def classify(
    recency_days, total_spent, freight_cost, installments,
    boleto_orders, total_orders, review_score, delivery_delay,
):
    """Place one customer with the notebook rule: scale, then the nearest core point."""
    model = _model()
    freight_share = freight_cost / total_spent
    boleto_share = boleto_orders / total_orders
    raw = np.array([[
        recency_days,
        np.log(total_spent),
        np.log1p(freight_share),
        np.log(installments),
        boleto_share,
        review_score,
        delivery_delay,
    ]])
    scaled = model["scaler"].transform(raw)
    label = int(model["nearest"].predict(scaled)[0])
    coord = [round(float(value), 3) for value in model["pca"].transform(scaled)[0]]
    return {
        "label": label,
        "name": NAMES[label],
        "coord": coord,
        "freight_share_percent": freight_share * 100,
        "boleto_share_percent": boleto_share * 100,
    }
