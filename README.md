# Olist stock planning

Django site for objective 4: demand, slow products and a weekly order forecast.
It joins the Power BI pages and the notebook models in one application.

Version 0.1. We tested it with Python 3.14 on Windows.

## Run it

```
git clone --single-branch --branch site-ml-bi-aziz-V0.1 https://github.com/Yousef-jebalia/Brazillian-E-Commerce-Warehousing-ML.git olist-site
cd olist-site
python -m venv .venv
.venv\Scripts\python -m pip install -r requirements.txt
.venv\Scripts\python manage.py runserver
```

The site reads the files in `data/`, so you need neither SQL Server nor Power BI Desktop.
On Linux or macOS, replace `.venv\Scripts\python` with `.venv/bin/python`.

Open http://127.0.0.1:8000.

## Pages

| Address | Content |
|---|---|
| `/` | 3D map of units per state and month, main findings |
| `/demand/` | Units against forecast, accuracy, bias, growth |
| `/categories/` | Share by category and state, monthly heatmap |
| `/slow-products/` | Slow share by category |
| `/forecast/` | Linear and ridge regression, one to four weeks ahead |
| `/optimized-random-forest/` | Delivery-time test charts and a state-based prediction scenario (category is informational) |
| `/lost-revenue/` | Static Lost Revenue snapshot exported from Power BI |
| `/report/` | Team report from the Power BI service (login required) |

## Models

Both models forecast weekly delivered orders. We tested them on the last 12 of 85 weeks.

| Method | Average miss per week | Error |
|---|---|---|
| Last week repeated | 196.0 orders | 13.4% |
| Linear regression | 222.9 orders | 14.4% |
| Ridge regression | 192.8 orders | 13.2% |

Ridge beats the reference by 1.6%. The objective asks for 15%, so it is still open.

## Power BI page

The report needs a Power BI login and access to the report. If it asks you to sign in again,
allow third-party cookies for the site and press "Reload report".
Set `POWERBI_EMBED_URL` to embed another report.

## Code

- `dashboard/services.py`: KPI calculations
- `dashboard/forecasting.py`: model training and forecast
- `dashboard/tests.py`: checks against Power BI and the notebook (`manage.py test`)
- `data/`: snapshot of the warehouse

To update the snapshot on the PC that hosts SQL Server:

```
.venv\Scripts\python -m pip install -r requirements-refresh.txt
.venv\Scripts\python manage.py refresh_data
```

## Deploy

Set these variables on the host, then run `python manage.py collectstatic --noinput`:

| Variable | Value |
|---|---|
| `DJANGO_DEBUG` | `0` |
| `DJANGO_SECRET_KEY` | a long random string |
| `DJANGO_ALLOWED_HOSTS` | the site's domain |

Start command on Linux: `gunicorn config.wsgi`
