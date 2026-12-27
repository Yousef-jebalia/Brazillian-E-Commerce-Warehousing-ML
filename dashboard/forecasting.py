"""Weekly order forecast. Same features, split and models as the objective 4 notebook."""

from functools import lru_cache

import numpy as np
import pandas as pd
from django.conf import settings
from sklearn.linear_model import LinearRegression, Ridge
from sklearn.metrics import mean_absolute_error, mean_squared_error
from sklearn.model_selection import GridSearchCV, TimeSeriesSplit
from sklearn.pipeline import make_pipeline
from sklearn.preprocessing import StandardScaler

TEST_WEEKS = 12
MAX_HORIZON = 4
# Carnival, Mother's Day, Black Friday, Christmas
HOLIDAYS = pd.to_datetime(["2017-02-28", "2018-02-13", "2017-05-14", "2018-05-13", "2017-11-24", "2017-12-25"])

MODELS = {
    "ridge": {
        "name": "Ridge regression",
        "features": ["lag_1", "lag_2", "rolling_mean_4", "holiday_flag"],
        "predicts_change": True,
    },
    "linear": {
        "name": "Linear regression",
        "features": ["lag_1", "rolling_mean_4", "week_of_year", "month", "black_friday_flag"],
        "predicts_change": False,
    },
}


def calendar(week):
    friday = week + pd.Timedelta(days=4)
    return {
        "week_of_year": week.isocalendar().week,
        "month": week.month,
        "black_friday_flag": int(friday.month == 11 and 22 <= friday.day <= 28),
        "holiday_flag": int(((HOLIDAYS >= week) & (HOLIDAYS <= week + pd.Timedelta(days=6))).any()),
    }


@lru_cache
def weekly():
    df = pd.read_csv(settings.DATA_DIR / "weekly_orders.csv", parse_dates=["week_start"])
    df["lag_1"] = df["n_orders"].shift(1)
    df["lag_2"] = df["n_orders"].shift(2)
    df["rolling_mean_4"] = df["n_orders"].shift(1).rolling(4).mean()
    return df.join(pd.DataFrame([calendar(w) for w in df["week_start"]]))


def fit(key, rows, estimator):
    spec = MODELS[key]
    y = rows["n_orders"] - rows["lag_1"] if spec["predicts_change"] else rows["n_orders"]
    return estimator.fit(rows[spec["features"]], y)


def predict(key, estimator, rows):
    spec = MODELS[key]
    values = estimator.predict(rows[spec["features"]])
    return values + rows["lag_1"].to_numpy() if spec["predicts_change"] else values


def score(actual, predicted):
    return {
        "mae": float(mean_absolute_error(actual, predicted)),
        "rmse": float(np.sqrt(mean_squared_error(actual, predicted))),
        "mape": float(np.mean(np.abs((actual - predicted) / actual))),
    }


@lru_cache
def trained():
    """Score each model on the last 12 weeks, then refit it on the full history."""
    rows = weekly().dropna()
    train, test = rows.iloc[:-TEST_WEEKS], rows.iloc[-TEST_WEEKS:]
    actual = test["n_orders"]

    search = GridSearchCV(
        make_pipeline(StandardScaler(), Ridge()),
        {"ridge__alpha": [0.01, 0.1, 1, 10, 100, 1000]},
        cv=TimeSeriesSplit(n_splits=5),
        scoring="neg_mean_absolute_error",
    )
    tested = {"ridge": fit("ridge", train, search), "linear": fit("linear", train, LinearRegression())}
    alpha = search.best_params_["ridge__alpha"]
    result = {
        "alpha": alpha,
        "baseline": score(actual, test["lag_1"]),
        "test": {
            "labels": [w.strftime("%d %b %Y") for w in test["week_start"]],
            "actual": [int(v) for v in actual],
            "baseline": [int(v) for v in test["lag_1"]],
        },
        "models": {},
    }
    final = {"ridge": make_pipeline(StandardScaler(), Ridge(alpha=alpha)), "linear": LinearRegression()}
    for key, estimator in tested.items():
        values = predict(key, estimator, test)
        result["test"][key] = [round(v) for v in values]
        result["models"][key] = {"score": score(actual, values), "final": fit(key, rows, final[key])}
    return result


def last_known():
    row = weekly().iloc[-1]
    return row["week_start"], int(row["n_orders"])


def forecast(key, horizon, last_week_orders=None):
    """Predict one week at a time and feed each prediction into the next week."""
    history = [float(v) for v in weekly()["n_orders"]]
    if last_week_orders is not None:
        history[-1] = float(last_week_orders)
    start, _ = last_known()
    estimator = trained()["models"][key]["final"]
    margin = trained()["models"][key]["score"]["mae"]
    out = []
    for step in range(1, horizon + 1):
        week = start + pd.Timedelta(weeks=step)
        row = pd.DataFrame([{"lag_1": history[-1], "lag_2": history[-2],
                             "rolling_mean_4": np.mean(history[-4:]), **calendar(week)}])
        value = max(0.0, float(predict(key, estimator, row)[0]))
        history.append(value)
        out.append({"week": week.strftime("%d %b %Y"), "orders": round(value),
                    "low": round(max(0, value - margin)), "high": round(value + margin)})
    return out
