import json
from functools import lru_cache

from django.conf import settings
import pandas as pd
from sklearn.compose import ColumnTransformer
from sklearn.ensemble import RandomForestRegressor
from sklearn.impute import SimpleImputer
from sklearn.pipeline import Pipeline
from sklearn.preprocessing import OrdinalEncoder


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
