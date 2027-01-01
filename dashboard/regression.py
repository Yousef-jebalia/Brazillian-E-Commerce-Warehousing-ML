import json
from functools import lru_cache

from django.conf import settings
import pandas as pd
from sklearn.compose import ColumnTransformer
from sklearn.ensemble import RandomForestRegressor
from sklearn.impute import SimpleImputer
from sklearn.metrics import average_precision_score, classification_report, precision_recall_curve, roc_auc_score
from sklearn.model_selection import train_test_split
from sklearn.neighbors import KNeighborsClassifier
from sklearn.pipeline import Pipeline
from sklearn.preprocessing import MinMaxScaler, OrdinalEncoder


@lru_cache
def optimized_forest_results():
    path = settings.DATA_DIR / "optimized_random_forest.json"
    return json.loads(path.read_text(encoding="utf-8"))


@lru_cache
def optimized_forest_model():
    data = pd.read_csv(settings.DATA_DIR / "dataset_regression_model.csv")
    target = "delivery_total_duration_days"
    train = data.loc[(data["split"] == "train") & (data[target] <= 34)].copy()
    train = train.sort_values(["purchase_year", "purchase_month"], kind="stable")
    features = train.drop(columns=["order_id", "split", target])
    labels = train[target]
    categorical = ["customer_state", "seller_state"]
    numerical = [column for column in features.columns if column not in categorical]

    model = Pipeline([
        ("preprocessor", ColumnTransformer([
            ("categorical", OrdinalEncoder(handle_unknown="use_encoded_value", unknown_value=-1), categorical),
            ("numerical", SimpleImputer(strategy="median"), numerical),
        ])),
        ("regression", RandomForestRegressor(
            n_estimators=200,
            max_depth=10,
            max_features=1.0,
            random_state=42,
            n_jobs=-1,
        )),
    ])
    model.fit(features, labels)
    means = features[numerical].mean()
    return model, means, list(features.columns)


LATE_FEATURES = [
    "estimated_days",
    "distance_km",
    "total_freight",
    "seller_past_late_rate",
]
LATE_LABELS = {
    "estimated_days": "Promised delivery time (days)",
    "distance_km": "Estimated distance (km)",
    "total_freight": "Shipping cost (R$)",
    "seller_past_late_rate": "Seller's historical late rate (%)",
}


@lru_cache
def delivery_delay_knn():
    data = pd.read_csv(settings.DATA_DIR / "delivery_delay_knn.csv")
    data = data.dropna(subset=["is_late"])
    features = data[LATE_FEATURES]
    labels = data["is_late"].astype(int)
    train_features, temporary_features, train_labels, temporary_labels = train_test_split(
        features, labels, test_size=0.4, stratify=labels, random_state=10,
    )
    validation_features, test_features, validation_labels, test_labels = train_test_split(
        temporary_features, temporary_labels, test_size=0.5,
        stratify=temporary_labels, random_state=10,
    )

    imputer = SimpleImputer(strategy="median", add_indicator=True)
    scaler = MinMaxScaler()
    train_scaled = scaler.fit_transform(imputer.fit_transform(train_features))
    validation_scaled = scaler.transform(imputer.transform(validation_features))
    test_scaled = scaler.transform(imputer.transform(test_features))
    model = KNeighborsClassifier(n_neighbors=75, n_jobs=-1)
    model.fit(train_scaled, train_labels)

    validation_late_share = model.predict_proba(validation_scaled)[:, 1]
    precision_values, recall_values, thresholds = precision_recall_curve(
        validation_labels, validation_late_share,
    )
    f1_values = (
        2 * precision_values[:-1] * recall_values[:-1]
        / (precision_values[:-1] + recall_values[:-1] + 1e-12)
    )
    threshold = float(thresholds[f1_values.argmax()])

    late_share = model.predict_proba(test_scaled)[:, 1]
    test_predictions = late_share >= threshold
    actual = test_labels.to_numpy().astype(bool)
    true_positive = int((test_predictions & actual).sum())
    false_positive = int((test_predictions & ~actual).sum())
    false_negative = int((~test_predictions & actual).sum())
    true_negative = int((~test_predictions & ~actual).sum())
    late_report = classification_report(
        test_labels, test_predictions.astype(int), output_dict=True, zero_division=0,
    )["1"]
    metrics = {
        "precision": float(late_report["precision"]),
        "recall": float(late_report["recall"]),
        "f1": float(late_report["f1-score"]),
        "average_precision": float(average_precision_score(test_labels, late_share)),
        "roc_auc": float(roc_auc_score(test_labels, late_share)),
        "test_orders": len(test_labels),
        "late_orders": int(actual.sum()),
        "confusion": {
            "true_negative": true_negative,
            "false_positive": false_positive,
            "false_negative": false_negative,
            "true_positive": true_positive,
        },
        "train_orders": len(train_labels),
        "validation_orders": len(validation_labels),
        "neighbors": model.n_neighbors,
        "threshold": threshold,
        "threshold_percent": threshold * 100,
    }
    fields = []
    for column in LATE_FEATURES:
        values = train_features[column]
        if column == "seller_past_late_rate":
            minimum = float(values.min() * 100)
            maximum = float(values.max() * 100)
            default = float(values.median() * 100)
        else:
            minimum = float(values.min())
            maximum = float(values.max())
            default = float(values.median())
        fields.append({
            "key": "seller_past_late_rate_pct" if column == "seller_past_late_rate" else column,
            "label": LATE_LABELS[column],
            "min": minimum,
            "max": maximum,
            "default": default,
            "step": "any" if column == "estimated_days" else "0.1",
        })
    percentiles = [0.05, 0.25, 0.5, 0.75, 0.95]
    percentile_labels = ["5th", "25th", "Median", "75th", "95th"]
    units = {
        "estimated_days": "days",
        "distance_km": "km",
        "total_freight": "R$",
        "seller_past_late_rate": "%",
    }
    distributions = []
    for column in LATE_FEATURES:
        values_by_class = {}
        for label, class_value in (("on_time", 0), ("late", 1)):
            values = train_features.loc[train_labels == class_value, column].dropna()
            if column == "seller_past_late_rate":
                values = values * 100
            values_by_class[label] = [
                float(value) for value in values.quantile(percentiles).tolist()
            ]
        chart_key = "seller_late_rate" if column == "seller_past_late_rate" else column
        distributions.append({
            "id": f"delivery-delay-{chart_key}",
            "title": LATE_LABELS[column],
            "unit": units[column],
            "percentiles": percentile_labels,
            "on_time": values_by_class["on_time"],
            "late": values_by_class["late"],
        })
    return imputer, scaler, model, threshold, metrics, fields, distributions


def delivery_delay_knn_profile():
    _, _, _, _, metrics, fields, distributions = delivery_delay_knn()
    return {"metrics": metrics, "fields": fields, "distributions": distributions}


def predict_late_delivery(estimated_days, distance_km, total_freight, seller_past_late_rate_pct):
    imputer, scaler, model, threshold, _, _, _ = delivery_delay_knn()
    features = pd.DataFrame([{
        "estimated_days": estimated_days,
        "distance_km": distance_km,
        "total_freight": total_freight,
        "seller_past_late_rate": seller_past_late_rate_pct / 100,
    }], columns=LATE_FEATURES)
    scaled_features = scaler.transform(imputer.transform(features))
    late_share = float(model.predict_proba(scaled_features)[0, 1])
    return {
        "is_late": late_share >= threshold,
        "late_percent": round(late_share * 100, 1),
        "on_time_percent": round((1 - late_share) * 100, 1),
        "threshold_percent": round(threshold * 100, 1),
    }


def predict_delivery_days(customer_state, seller_state, purchase_at):
    model, means, feature_columns = optimized_forest_model()
    row = means.to_dict()
    row.update({
        "customer_state": customer_state,
        "seller_state": seller_state,
        "same_state": int(customer_state == seller_state),
        "purchase_year": purchase_at.year,
        "purchase_month": purchase_at.month,
        "purchase_weekday": purchase_at.weekday(),
    })
    prediction = model.predict(pd.DataFrame([row], columns=feature_columns))[0]
    return max(0.0, float(prediction))
