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

## Accounts and access

The site requires an account to view dashboard pages. Set up the database and create
the initial owner account:

```
.venv\Scripts\python manage.py migrate
.venv\Scripts\python manage.py createsuperuser
```

Sign in at `/login/` or create an account at `/signup/`. Public sign-up supports
the `stocks`, `production`, `distribution`, and `owner` roles. Owner accounts can
access every dashboard page. Use `/admin/` with the superuser account to manage
accounts. Passwords are stored using Django's password hashing.

| Role | Dashboard pages |
|---|---|
| `stocks` | Sales by category, lost revenue, categories and states, unusual orders |
| `production` | Demand, order forecast, retention, slow products, segmentation |
| `distribution` | Delivery delay, optimized random forest, prediction delivery delay |
| `owner` | All pages |

## Pages

| Address | Content |
|---|---|
| `/` | 3D map of units per state and month, main findings |
| `/demand/` | Units against forecast, accuracy, bias, growth |
| `/delivery/` | Delivery time and late share by month, state and distance |
| `/categories/` | Share by category and state, monthly heatmap |
| `/sales-by-category/` | Revenue, orders, and items sold by category, with monthly revenue |
| `/slow-products/` | Slow share by category |
| `/customer-retention/` | Repeat rate against the 5% target, sales from returning customers, by category and state |
| `/forecast/` | Linear and ridge regression, one to four weeks ahead |
| `/optimized-random-forest/` | Delivery-time test charts and a state-based prediction scenario |
| `/delivery-delay-model/` | KNN late/on-time prediction from four user-entered order features, trained on the supplied classification data |
| `/customer-segmentation/` | DBSCAN customer groups, form to place one customer |
| `/unusual-orders/` | Isolation Forest ranking of unusual orders, rule check, form to score one order |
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

### Unusual orders

An Isolation Forest (300 trees, 1,024 orders per tree) ranks 98,646 orders on 12 features.
The top 1% (986 orders) count as unusual. The rule flags only check the ranking; the model never sees them.
The site loads the trained model from `data/unusual_orders_model.joblib`. After changing the order data, save it again:

```
.venv\Scripts\python manage.py train_unusual_orders
```

| Orders | Break at least one rule |
|---|---|
| Unusual (top 1%) | 41.5% |
| Others | 5.4% |

## Power BI page

The report needs a Power BI login and access to the report. If it asks you to sign in again,
allow third-party cookies for the site and press "Reload report".
Set `POWERBI_EMBED_URL` to embed another report.

## Code

- `dashboard/services.py`: KPI calculations
- `dashboard/forecasting.py`: model training and forecast
- `dashboard/anomalies.py`: unusual orders model and scoring
- `dashboard/retention.py`: customer retention KPIs
- `dashboard/tests.py`: checks against Power BI and the notebook (`manage.py test`)
- `data/`: snapshot of the warehouse

To update the snapshot on the PC that hosts SQL Server:

```
.venv\Scripts\python -m pip install -r requirements-refresh.txt
.venv\Scripts\python manage.py refresh_data
```

If your server or database has another name, set `DW_SERVER` and `DW_DATABASE` first.

## Deploy

Set these variables on the host, then run `python manage.py migrate` and `python manage.py collectstatic --noinput`:

| Variable | Value |
|---|---|
| `DJANGO_DEBUG` | `0` |
| `DJANGO_SECRET_KEY` | a long random string |
| `DJANGO_ALLOWED_HOSTS` | the site's domain |

Start command on Linux: `gunicorn config.wsgi`
