# Objective 4 — Forecast weekly orders (Regression / Time series)

**Goal:** predict the number of orders per week, 4 weeks ahead.

## Files
| File | Content |
|---|---|
| `weekly_orders.csv` | 85 weeks (2017-01-02 → 2018-08-13), columns `week_start`, `n_orders` |
| `objective4_weekly_orders_forecast.ipynb` | Cleaning checks, charts, feature engineering, Linear Regression, 6 improvement steps ending with Ridge, evaluation, 4-week forecast |

## Data source
Exported from the data warehouse **TokenmafiaDW(final)**: `Fact_Orders` joined to `Dim_Date` on the purchase date (`fkdate_achat_key`), grouped by week (weeks start on Monday).
- `Fact_Orders` has one row per order and contains delivered orders only (plus 6 canceled).
- Removed: 2016 (almost no orders) and the last two weeks of August 2018 (incomplete).

## Features
`lag_1`, `rolling_mean_4` (past weeks only, via `shift(1)`), `week_of_year`, `month`, `black_friday_flag`. Target: `n_orders`.

## Results (last 12 weeks as test set)
| Model | MAE | RMSE | MAPE |
|---|---|---|---|
| Baseline (next week = last week) | 196.0 | 267.7 | 13.4% |
| Linear Regression (first model) | 222.9 | 293.9 | 14.4% |
| 1. Without week_of_year / month | 202.7 | 274.0 | 13.1% |
| 2. Holiday flag (instead of Black Friday only) | 203.7 | 278.5 | 13.3% |
| 3. + Event flag (strike, World Cup) — not kept | 476.6 | 564.9 | 34.6% |
| 4. Predict the change | 203.7 | 278.5 | 13.3% |
| 5. + lag_2 (lag_52 not usable: only 33 weeks) | 202.2 | 276.7 | 13.2% |
| **6. Ridge, predict the change (final model)** | **192.8** | **265.9** | **13.2%** |

Final model: Ridge regression on `lag_1`, `lag_2`, `rolling_mean_4`, `holiday_flag`, predicting the weekly change, with `alpha` tuned by `GridSearchCV` + `TimeSeriesSplit` (best alpha = 1000).
It is the only model that beats the naive baseline, but only slightly: the strong penalty shrinks all coefficients close to 0, so it predicts roughly "last week + a small correction".
The limit is the amount of data (~80 usable weeks, a single Black Friday, no World Cup in training), not the model choice.

## How to run (Colab)
Upload the notebook, put `weekly_orders.csv` in the Files panel, then Runtime → Run all.
