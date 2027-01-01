"""Expected values come from the Power BI model and the objective 4 notebook."""

import mimetypes
import tempfile
from io import StringIO
from pathlib import Path
from unittest.mock import patch

import numpy as np
import pandas as pd
from django.core.management import call_command
from django.contrib.auth import get_user_model
from django.test import SimpleTestCase, TestCase, override_settings

from . import anomalies, forecasting, lost_revenue, retention, segmentation, services


def filters(**values):
    return services.clean_filters({k: str(v) for k, v in values.items()})


class PowerBIFigures(SimpleTestCase):
    def test_forecast_error_and_target(self):
        page = services.forecast_page(filters())
        self.assertAlmostEqual(page["baseline"], 0.169316, places=5)
        self.assertAlmostEqual(page["target"], 0.143918, places=5)

    def test_july_matches_the_kpi_cards(self):
        page = services.forecast_page(filters(year=2018, month=7))
        self.assertEqual((page["actual"], page["naive"], page["last_year"]), (7039, 7060, 4493))
        self.assertAlmostEqual(page["accuracy"], 0.859, places=3)
        self.assertAlmostEqual(page["yoy"], 0.5667, places=4)

    def test_august_is_the_latest_month(self):
        page = services.forecast_page(filters())
        self.assertEqual((page["latest"], page["actual"], page["naive"]), ("Aug 2018", 7216, 7039))
        self.assertAlmostEqual(page["bias"], -0.0245, places=4)

    def test_black_friday_bias(self):
        self.assertAlmostEqual(services.forecast_page(filters(year=2017, month=11))["bias"], -0.3856, places=4)

    def test_concentration(self):
        page = services.demand_page(filters())
        self.assertEqual((page["units"], page["categories_80"]), (111752, 16))
        self.assertAlmostEqual(page["top_category_share"], 0.099229, places=5)
        self.assertAlmostEqual(page["top_state_share"], 0.420860, places=5)

    def test_sales_by_category_page_aggregates_sales_and_orders(self):
        page = retention.sales_by_category_page(filters(year=2018, quarter=1))
        rows = retention.sales()[retention.sales()["month"].isin(["2018-01", "2018-02", "2018-03"])]
        demand = services.demand()
        demand = demand[demand["month"].isin(["2018-01", "2018-02", "2018-03"])]
        self.assertEqual(page["orders"], rows["order"].nunique())
        self.assertEqual(page["units"], int(demand["units"].sum()))
        self.assertAlmostEqual(page["revenue"], float(demand["revenue"].sum()))
        self.assertEqual(len(page["monthly"]["labels"]), 3)
        self.assertEqual(len(page["category_chart"]["labels"]), 25)
        self.assertEqual(len(page["scatter"]), len(demand["category"].unique()))

    def test_july_concentration_matches_the_kpi_cards(self):
        page = services.demand_page(filters(year=2018, month=7))
        self.assertAlmostEqual(page["top_category_share"], 0.111, places=3)
        self.assertAlmostEqual(page["top_state_share"], 0.445, places=3)
        self.assertEqual(page["categories_80"], 16)

    def test_slow_products(self):
        page = services.slow_page(filters())
        self.assertEqual((page["products"], page["slow"], page["active"]), (32951, 26239, 16813))
        self.assertEqual((page["slow_target"], page["active_target"]), (24713, 18494))
        self.assertAlmostEqual(page["slow_share"], 0.796304, places=5)
        self.assertAlmostEqual(page["single_share"], 0.600785, places=5)

    def test_delivery_kpis_use_aggregated_csv_totals(self):
        rows = pd.DataFrame([
            {"month": "2017-01", "state": "SP", "orders": 2, "days_total": 20, "gap_total": -4, "late_orders": 0},
            {"month": "2017-01", "state": "RJ", "orders": 3, "days_total": 48, "gap_total": 9, "late_orders": 2},
        ])
        with patch.object(services, "delivery", return_value=rows):
            page = services.delivery_page(filters())

        self.assertEqual(page["orders"], 5)
        self.assertAlmostEqual(page["avg_days"], 13.6)
        self.assertAlmostEqual(page["avg_estimate"], 12.6)
        self.assertAlmostEqual(page["avg_gap"], 1.0)
        self.assertAlmostEqual(page["late_share"], 0.4)
        self.assertAlmostEqual(page["on_time_share"], 0.6)

    def test_delivery_category_filter_uses_distinct_category_orders(self):
        category = services.categories()[0]
        rows = pd.DataFrame([
            {
                "month": "2017-01", "state": "SP", "category": category, "distance_band": "0-100 km",
                "orders": 2, "days_total": 20, "gap_total": -4, "late_orders": 0,
            },
        ])
        with patch.object(services, "delivery_by_category", return_value=rows):
            page = services.delivery_page(filters(category=category))

        self.assertEqual(page["orders"], 2)
        self.assertAlmostEqual(page["avg_days"], 10.0)
        self.assertAlmostEqual(page["avg_estimate"], 12.0)


class NotebookModels(SimpleTestCase):
    def test_scores(self):
        trained = forecasting.trained()
        self.assertEqual(round(trained["baseline"]["mae"], 1), 196.0)
        self.assertEqual(round(trained["models"]["linear"]["score"]["mae"], 1), 222.9)
        self.assertEqual(round(trained["models"]["ridge"]["score"]["mae"], 1), 192.8)
        self.assertEqual(trained["alpha"], 1000)

    def test_four_week_forecast(self):
        self.assertEqual([p["orders"] for p in forecasting.forecast("ridge", 4)], [1835, 1830, 1827, 1823])

    def test_scenario_changes_the_forecast(self):
        self.assertGreater(forecasting.forecast("ridge", 1, 3000)[0]["orders"], 2500)


class AuthenticatedPageTestCase(TestCase):
    @classmethod
    def setUpTestData(cls):
        cls.owner = get_user_model().objects.create_user(
            username="owner",
            password="test-password",
            role="owner",
        )

    def setUp(self):
        self.client.force_login(self.owner)


class Pages(AuthenticatedPageTestCase):
    def test_pages_load(self):
        for url in [
            "/", "/demand/", "/delivery/", "/categories/", "/sales-by-category/", "/slow-products/", "/forecast/",
            "/optimized-random-forest/", "/delivery-delay-model/", "/customer-segmentation/", "/unusual-orders/", "/customer-retention/",
            "/lost-revenue/", "/report/",
        ]:
            self.assertEqual(self.client.get(url).status_code, 200, url)

    def test_sales_by_category_page_renders_its_kpis_and_charts(self):
        response = self.client.get("/sales-by-category/")
        for text in [
            "Sales by category", "Revenue", "Orders", "Items sold", "Items sold and revenue by category",
            "Revenue and cumulative revenue share by category", "Revenue by month",
            'id="sales-category-scatter"', 'id="sales-category-revenue"', 'id="sales-category-monthly"',
            'aria-current="page">Sales by category',
        ]:
            self.assertContains(response, text)
        self.assertGreater(response.context["page"]["revenue"], 0)

    def test_optimized_random_forest_page_shows_only_its_two_test_charts(self):
        response = self.client.get("/optimized-random-forest/")
        self.assertContains(response, 'id="rf-all"')
        self.assertContains(response, 'id="rf-zoom"')
        self.assertContains(response, "Mean absolute error")
        self.assertContains(response, "6.47 days")
        self.assertContains(response, "8.07 days")
        self.assertContains(response, "-0.215")
        self.assertContains(response, "5.75 days")
        self.assertNotContains(response, "Weekly order forecast")
        results = response.context["results"]
        self.assertEqual(results["metrics"], {"mae": 6.465, "rmse": 8.071, "r2": -0.215})
        self.assertEqual(len(results["points"]), 14993)
        self.assertEqual(sum(point["x"] <= 60 for point in results["points"]), 14975)

    def test_delivery_delay_model_page_shows_knn_classifier_and_evaluation(self):
        response = self.client.get("/delivery-delay-model/")
        for text in [
            "Predict delivery delay", "Predict late or on time", "Estimated distance (km)",
            "Shipping cost (R$)", "Promised delivery time (days)", "K-nearest-neighbors",
            "35 features", "not calibrated real-world probabilities", "Test outcome",
        ]:
            self.assertContains(response, text)
        distance = next(
            field for field in response.context["profile"]["fields"]
            if field["key"] == "distance_km"
        )
        self.assertContains(response, f'value="{distance["value"]}"')
        days = next(
            field for field in response.context["profile"]["fields"]
            if field["key"] == "estimated_days"
        )
        self.assertEqual(days["step"], "any")
        metrics = response.context["profile"]["metrics"]
        self.assertEqual(metrics["train_orders"], 57146)
        self.assertEqual(metrics["test_orders"], 19049)
        self.assertEqual(metrics["neighbors"], 75)
        self.assertGreater(metrics["recall"], 0.2)
        self.assertLess(metrics["recall"], 0.4)
        distributions = response.context["profile"]["distributions"]
        self.assertEqual(len(distributions), 4)
        self.assertEqual(
            distributions[0]["percentiles"],
            ["5th", "25th", "Median", "75th", "95th"],
        )
        self.assertTrue(all(
            len(chart["on_time"]) == len(chart["late"]) == 5
            for chart in distributions
        ))
        self.assertContains(response, 'id="delivery-delay-distributions"')
        self.assertContains(response, 'id="delivery-delay-estimated_days"')

    def test_delivery_delay_model_predicts_a_class_and_rejects_out_of_range_inputs(self):
        response = self.client.post("/delivery-delay-model/", {
            "estimated_days": "15",
            "distance_km": "200",
            "total_freight": "20",
            "seller_past_late_rate_pct": "5",
        })
        self.assertEqual(response.status_code, 200)
        prediction = response.context["prediction"]
        self.assertIsNotNone(prediction)
        self.assertIn(prediction["is_late"], (True, False))
        self.assertAlmostEqual(prediction["late_percent"] + prediction["on_time_percent"], 100.0)
        self.assertContains(response, "Late neighbor share")
        self.assertContains(response, "On-time neighbor share")

        invalid = self.client.post("/delivery-delay-model/", {
            "estimated_days": "15",
            "distance_km": "99999",
            "total_freight": "20",
            "seller_past_late_rate_pct": "5",
        })
        self.assertContains(invalid, "Estimated distance (km) must be between")
        self.assertContains(invalid, 'name="distance_km"')
        self.assertContains(invalid, 'value="99999"')
        self.assertIsNone(invalid.context["prediction"])

    def test_optimized_random_forest_predicts_with_states_and_captures_category(self):
        response = self.client.post("/optimized-random-forest/", {
            "customer_state": "SP",
            "seller_state": "MG",
            "category": "bed_bath_table",
            "purchase_at": "2026-12-28T09:19:20.021Z",
        })
        self.assertEqual(response.status_code, 200)
        self.assertIsNotNone(response.context["scenario"])
        self.assertGreaterEqual(response.context["scenario"]["delivery_days"], 0)
        self.assertEqual(response.context["scenario"]["purchase_at"].year, 2026)
        self.assertEqual(response.context["scenario"]["category"], "Bed bath table")
        self.assertContains(response, 'id="rf-all"')
        self.assertContains(response, 'id="rf-zoom"')
        self.assertContains(response, "orange marker in the charts")
        self.assertContains(response, f'{response.context["scenario"]["delivery_days"]:.1f} days predicted')
        self.assertNotContains(response, "does not affect this prediction")
        self.assertNotContains(response, "included for context only")
        self.assertNotContains(response, "(informational)")
        other_category = self.client.post("/optimized-random-forest/", {
            "customer_state": "SP",
            "seller_state": "MG",
            "category": "health_beauty",
            "purchase_at": "2026-12-28T09:19:20.021Z",
        })
        self.assertEqual(
            response.context["scenario"]["delivery_days"],
            other_category.context["scenario"]["delivery_days"],
        )

    def test_optimized_random_forest_rejects_invalid_scenario_choices(self):
        response = self.client.post("/optimized-random-forest/", {
            "customer_state": "XX",
            "seller_state": "MG",
            "category": "bed_bath_table",
        })
        self.assertContains(response, "Choose a buyer state, seller state, and category")
        self.assertIsNone(response.context["scenario"])

    def test_every_filter_value_loads(self):
        for category in services.categories():
            for url in ["/demand/", "/categories/", "/sales-by-category/", "/slow-products/"]:
                self.assertEqual(self.client.get(url, {"category": category}).status_code, 200, (url, category))
            self.assertEqual(self.client.get("/delivery/", {"category": category}).status_code, 200, category)
        for state in services.state_names():
            for url in ["/demand/", "/categories/"]:
                self.assertEqual(self.client.get(url, {"state": state}).status_code, 200, (url, state))
            self.assertEqual(self.client.get("/delivery/", {"state": state}).status_code, 200, state)
        for year in ["", "2017", "2018"]:
            for month in range(1, 13):
                for url in ["/demand/", "/categories/", "/sales-by-category/"]:
                    self.assertEqual(self.client.get(url, {"year": year, "month": month}).status_code, 200)
        for month in range(1, 13):
            self.assertEqual(self.client.get("/delivery/", {"month": month}).status_code, 200, month)

    def test_delivery_page_shows_empty_state_without_data(self):
        with patch.object(services, "delivery", return_value=pd.DataFrame()):
            self.assertContains(self.client.get("/delivery/"), "No orders match these filters")

    def test_delivery_page_renders_aggregated_kpis_and_charts(self):
        rows = pd.DataFrame([
            {"month": "2017-01", "state": "SP", "orders": 2, "days_total": 20, "gap_total": -4, "late_orders": 0},
            {"month": "2017-01", "state": "RJ", "orders": 3, "days_total": 48, "gap_total": 9, "late_orders": 2},
        ])
        distance_rows = pd.DataFrame([
            {"month": "2017-01", "state": "SP", "distance_band": "0-100 km", "orders": 2, "days_total": 20, "late_orders": 0},
            {"month": "2017-01", "state": "RJ", "distance_band": "100-500 km", "orders": 3, "days_total": 48, "late_orders": 2},
        ])
        with patch.object(services, "delivery", return_value=rows), patch.object(
            services, "delivery_distance", return_value=distance_rows
        ):
            response = self.client.get("/delivery/")

        self.assertContains(response, "Late Rate")
        self.assertContains(response, "40.00%")
        self.assertContains(response, "On Time Rate")
        self.assertContains(response, "60.00%")
        self.assertContains(response, "13.60 days")
        self.assertContains(response, "+1.00 days")
        self.assertContains(response, "delivery-line")
        self.assertContains(response, "delivery-states")
        self.assertContains(response, "delivery-distance")

    def test_module_scripts_are_served_as_javascript(self):
        self.assertEqual(mimetypes.guess_type("segments.js")[0], "text/javascript")

    def test_report_page_keeps_the_sign_in_window_connected(self):
        self.assertEqual(self.client.get("/report/")["Cross-Origin-Opener-Policy"], "unsafe-none")
        self.assertEqual(self.client.get("/")["Cross-Origin-Opener-Policy"], "same-origin")

    def test_empty_period_explains_itself(self):
        self.assertContains(self.client.get("/demand/?year=2018&quarter=4"), "No orders match these filters")

    def test_bad_input_falls_back(self):
        response = self.client.get("/forecast/", {"model": "x", "weeks": "99", "last_week": "abc"})
        self.assertContains(response, "Ridge regression")
        self.assertContains(self.client.get("/demand/?category=<script>&year=1900"), "Aug 2018")


class AuthenticationAndRoles(TestCase):
    def make_user(self, role):
        return get_user_model().objects.create_user(
            username=role,
            password="safe-test-password",
            role=role,
        )

    def test_login_redirects_to_the_shared_homepage_and_logout_clears_session(self):
        self.make_user("production")
        response = self.client.post("/login/", {"username": "production", "password": "safe-test-password"})
        self.assertRedirects(response, "/", fetch_redirect_response=False)
        self.assertEqual(self.client.get("/").status_code, 200)
        self.assertEqual(self.client.get("/demand/").status_code, 200)

        self.client.post("/logout/")
        self.assertRedirects(self.client.get("/demand/"), "/login/?next=/demand/")

    def test_signup_creates_and_logs_in_a_role_scoped_user(self):
        response = self.client.post("/signup/", {
            "username": "new-production",
            "role": "production",
            "password1": "safe-test-password",
            "password2": "safe-test-password",
        })

        self.assertRedirects(response, "/", fetch_redirect_response=False)
        user = get_user_model().objects.get(username="new-production")
        self.assertEqual(user.role, "production")
        self.assertNotEqual(user.password, "safe-test-password")
        self.assertEqual(self.client.get("/demand/").status_code, 200)

    def test_signup_can_create_owner_with_access_to_all_pages(self):
        response = self.client.post("/signup/", {
            "username": "new-owner",
            "role": "owner",
            "password1": "safe-test-password",
            "password2": "safe-test-password",
        })

        self.assertRedirects(response, "/", fetch_redirect_response=False)
        user = get_user_model().objects.get(username="new-owner")
        self.assertEqual(user.role, "owner")
        self.assertEqual(self.client.get("/report/").status_code, 200)

    def test_login_required_and_role_restrictions(self):
        self.assertRedirects(self.client.get("/demand/"), "/login/?next=/demand/")
        self.make_user("stocks")
        self.client.login(username="stocks", password="safe-test-password")
        self.assertEqual(self.client.get("/sales-by-category/").status_code, 200)
        self.assertEqual(self.client.get("/demand/").status_code, 403)
        self.assertEqual(self.client.get("/report/").status_code, 403)

    def test_each_team_role_can_open_its_assigned_pages(self):
        cases = [
            ("production", "/demand/", "/delivery/"),
            ("distribution", "/delivery/", "/sales-by-category/"),
            ("stocks", "/categories/", "/demand/"),
            ("owner", "/report/", None),
        ]
        for role, allowed_url, forbidden_url in cases:
            with self.subTest(role=role):
                self.client.logout()
                self.make_user(role)
                self.client.login(username=role, password="safe-test-password")
                self.assertEqual(self.client.get("/").status_code, 200)
                self.assertEqual(self.client.get(allowed_url).status_code, 200)
                if forbidden_url:
                    self.assertEqual(self.client.get(forbidden_url).status_code, 403)


class CustomerSegmentation(AuthenticatedPageTestCase):
    def test_amounts_and_order_counts_become_model_shares(self):
        class CaptureScaler:
            def transform(self, values):
                self.values = values.copy()
                return values

        scaler = CaptureScaler()
        nearest = type("Nearest", (), {"predict": lambda self, values: [0]})()
        pca = type("PCA", (), {"transform": lambda self, values: [[0, 0, 0]]})()
        with patch.object(segmentation, "_model", return_value={
            "scaler": scaler, "nearest": nearest, "pca": pca,
        }):
            customer = segmentation.classify(
                113, 143, 12.87, 9.5, 2, 8, 5, -4.1,
            )

        self.assertAlmostEqual(customer["freight_share_percent"], 9)
        self.assertAlmostEqual(customer["boleto_share_percent"], 25)
        np.testing.assert_allclose(
            scaler.values[0],
            [113, np.log(143), np.log1p(12.87 / 143), np.log(9.5), 0.25, 5, -4.1],
        )

    def test_notebook_groups(self):
        page = segmentation.profile()
        self.assertEqual(page["counts"], {0: 74484, 1: 18177})
        self.assertEqual(page["noise"], 13071)
        self.assertEqual(round(page["silhouette"], 3), 0.240)
        self.assertEqual(len(page["points"]), 10000)

    def test_page_classifies_the_typical_customer(self):
        response = self.client.get("/customer-segmentation/")
        self.assertContains(response, "Customer segmentation")
        self.assertContains(response, "Higher-spend installment card payers")
        self.assertContains(response, "Lower-spend single-payment boleto payers")
        self.assertContains(response, "74,484")
        self.assertContains(response, "18,177")
        self.assertContains(response, "13,071")
        self.assertContains(response, "0.240")
        self.assertIsNotNone(response.context["customer"])
        self.assertEqual(len(response.context["plot"]["points"]), 10000)
        self.assertEqual(len(response.context["plot"]["marker"]), 4)

    def test_form_places_a_customer_and_rejects_bad_input(self):
        response = self.client.post("/customer-segmentation/", {
            "recency_days": "113",
            "total_spent": "143",
            "freight_cost": "12.87",
            "installments": "9.5",
            "boleto_orders": "2",
            "total_orders": "8",
            "review_score": "5",
            "delivery_delay": "-4.1",
        })
        self.assertIn(response.context["customer"]["label"], (0, 1))
        self.assertContains(response, response.context["customer"]["name"])
        self.assertContains(response, "Freight share: 9.0%")
        self.assertContains(response, "boleto order share: 25.0%")
        self.assertContains(response, "not a confidence probability")
        rejected = self.client.post("/customer-segmentation/", {
            "recency_days": "221",
            "total_spent": "0",
            "freight_cost": "22",
            "installments": "3",
            "boleto_orders": "0",
            "total_orders": "1",
            "review_score": "5",
            "delivery_delay": "-11",
        })
        self.assertContains(rejected, "Total spent")
        self.assertIsNone(rejected.context["customer"])

    def test_form_rejects_invalid_order_counts_and_freight_ratio(self):
        response = self.client.post("/customer-segmentation/", {
            "recency_days": "113",
            "total_spent": "10",
            "freight_cost": "21",
            "installments": "3",
            "boleto_orders": "2",
            "total_orders": "1.5",
            "review_score": "5",
            "delivery_delay": "-4",
        })
        self.assertContains(response, "Freight cost cannot exceed 200% of total spent")
        self.assertContains(response, "Total orders must be a whole number")
        self.assertIsNone(response.context["customer"])

        too_many_boleto_orders = self.client.post("/customer-segmentation/", {
            "recency_days": "113",
            "total_spent": "10",
            "freight_cost": "1",
            "installments": "3",
            "boleto_orders": "2",
            "total_orders": "1",
            "review_score": "5",
            "delivery_delay": "-4",
        })
        self.assertContains(too_many_boleto_orders, "cannot exceed total orders")
        self.assertIsNone(too_many_boleto_orders.context["customer"])


MEDIAN_ORDER = {
    "category": "bed_bath_table", "n_items": 1, "total_price": 86.90, "total_freight": 17.17,
    "total_weight_g": 750, "total_volume_cm3": 7260, "total_paid": 104.07, "voucher_paid": 0,
    "max_installments": 2, "n_payments": 1,
}


class UnusualOrdersModel(SimpleTestCase):
    def test_data_has_one_complete_row_per_order(self):
        frame = anomalies.orders()
        self.assertEqual(len(frame), 98646)
        self.assertTrue(frame["order_id"].is_unique)
        self.assertTrue(np.isfinite(frame[list(anomalies.FEATURES)].to_numpy(dtype=float)).all())

    def test_model_never_sees_the_rules(self):
        self.assertEqual(len(anomalies.FEATURES), 12)
        self.assertFalse([name for name in anomalies.FEATURES if "flag" in name])
        self.assertEqual(anomalies._model()["scaler"].n_features_in_, 12)
        self.assertEqual(anomalies._model()["forest"].n_features_in_, 12)

    def test_rules_match_the_notebook_flags(self):
        flags = pd.read_csv(services.settings.DATA_DIR / "unusual_orders_features.csv").filter(like="flag_")
        rules = anomalies.broken_rules(anomalies.orders())
        self.assertEqual(set(flags.columns), {f"flag_{key}" for key in anomalies.RULES})
        for key in anomalies.RULES:
            self.assertTrue((flags[f"flag_{key}"] == rules[key]).all(), key)
        self.assertEqual(int(rules.any(axis=1).sum()), 5724)

    def test_ranking_matches_the_notebook(self):
        page = anomalies.profile()
        self.assertEqual((page["orders"], page["unusual"]), (98646, 986))
        self.assertAlmostEqual(page["top_rate"], 0.415, places=3)
        self.assertAlmostEqual(page["other_rate"], 0.054, places=3)
        self.assertEqual([round(v, 1) for v in page["rules"]["top"]], [1.1, 11.1, 15.3, 4.2, 0.8, 21.0])
        self.assertEqual([round(v, 1) for v in page["rules"]["other"]], [0.2, 1.5, 3.1, 0.6, 0.2, 0.1])

    def test_top_orders_have_the_highest_scores(self):
        model = anomalies._model()
        self.assertEqual(int(model["unusual"].sum()), 986)
        self.assertEqual(int((model["scores"] >= model["cutoff"]).sum()), 986)
        table = anomalies.profile()["table"]
        self.assertEqual([row["rank"] for row in table], list(range(1, 21)))
        self.assertEqual(table[0]["order_id"], "a3725dfe487d359b5be08cac48b64ec5")

    def test_plot_draws_every_unusual_order(self):
        points = anomalies.profile()["points"]
        self.assertEqual(len(points), 10000)
        self.assertEqual(sum(point[3] for point in points), 986)

    def test_category_prices_cover_the_site_categories(self):
        prices = anomalies.category_prices()
        self.assertEqual(len(prices), 74)
        self.assertLessEqual(set(services.categories()), set(prices.index))
        self.assertTrue((prices["std"] > 0).all())

    def test_form_score_equals_the_ranking_score(self):
        """A real one-item order must get the same score from the form as from the full table."""
        frame = anomalies.orders()
        for order in anomalies.profile()["table"]:
            if order["n_items"] > 1:
                continue
            row = frame[frame["order_id"] == order["order_id"]]
            scaler, forest = anomalies._model()["scaler"], anomalies._model()["forest"]
            expected = -forest.score_samples(scaler.transform(anomalies.prepare(row)))[0]
            paid = order["total_price"] + order["total_freight"] + order["payment_minus_items"]
            prices = pd.DataFrame({
                "mean": [np.log1p(order["total_price"]) - order["price_zscore_in_category"]], "std": [1.0],
            }, index=["x"])
            with patch.object(anomalies, "category_prices", return_value=prices):
                result = anomalies.score(
                    "x", 1, order["total_price"], order["total_freight"], order["total_weight_g"],
                    order["total_volume_cm3"], paid, order["voucher_share"] * paid,
                    order["max_installments"], order["n_payments"],
                )
            self.assertAlmostEqual(result["score"], expected, places=9)
            self.assertTrue(result["unusual"])

    def test_median_order_is_normal(self):
        result = anomalies.score(**MEDIAN_ORDER)
        self.assertFalse(result["unusual"])
        self.assertLess(result["above"], 0.10)
        self.assertEqual(result["rules"], [])
        self.assertEqual(len(result["coord"]), 3)

    def test_split_voucher_order_is_unusual(self):
        result = anomalies.score(**{**MEDIAN_ORDER, "voucher_paid": 60, "n_payments": 6})
        self.assertTrue(result["unusual"])
        self.assertGreater(result["above"], 0.99)
        self.assertEqual(result["rules"], ["More than 3 payments"])
        self.assertEqual(result["furthest"][0]["label"], "Number of payments")

    def test_each_rule_fires_alone(self):
        changes = {
            "Payment mismatch": {"total_paid": 110},
            "Paid fully by voucher": {"voucher_paid": 104.07},
            "Freight above price": {"total_freight": 100, "total_paid": 186.90},
            "Extreme price": {"total_price": 5000, "total_paid": 5017.17},
            "Impossible density": {"total_weight_g": 30000},
            "More than 3 payments": {"n_payments": 4},
        }
        self.assertEqual(set(changes), {label for label, _ in anomalies.RULES.values()})
        for label, change in changes.items():
            self.assertEqual(anomalies.score(**{**MEDIAN_ORDER, **change})["rules"], [label])


class UnusualOrdersSavedModel(SimpleTestCase):
    def test_site_loads_the_file_without_training(self):
        with patch.object(anomalies, "train", side_effect=AssertionError("The site trained the model again.")):
            saved = anomalies.load()
        self.assertEqual(len(saved["scores"]), 98646)
        self.assertEqual(len(saved["forest"].estimators_), 300)

    def test_saved_model_equals_a_new_training(self):
        saved, fresh = anomalies.load(), anomalies.train()
        self.assertEqual(saved["data"], fresh["data"])
        np.testing.assert_allclose(saved["scores"], fresh["scores"])

    def test_missing_file_trains_the_model(self):
        anomalies.orders()
        with tempfile.TemporaryDirectory() as folder, override_settings(DATA_DIR=Path(folder)):
            with patch.object(anomalies, "train", return_value="trained") as train:
                self.assertEqual(anomalies.load(), "trained")
        train.assert_called_once()

    def test_changed_orders_train_the_model(self):
        changed = anomalies.orders().copy()
        changed.loc[0, "total_price"] += 1
        with patch.object(anomalies, "orders", return_value=changed), patch.object(anomalies, "train", return_value="trained"):
            self.assertEqual(anomalies.load(), "trained")

    def test_command_writes_a_file_the_site_can_load(self):
        anomalies.orders()
        with tempfile.TemporaryDirectory() as folder, override_settings(DATA_DIR=Path(folder)):
            with patch.object(anomalies, "train", return_value={"data": anomalies.fingerprint(anomalies.orders()), "ok": 1}):
                call_command("train_unusual_orders", stdout=StringIO())
            self.assertTrue((Path(folder) / "unusual_orders_model.joblib").is_file())
            self.assertEqual(anomalies.load()["ok"], 1)


class CustomerRetention(AuthenticatedPageTestCase):
    url = "/customer-retention/"

    def test_july_matches_the_power_bi_cards(self):
        page = retention.page(filters(year=2018, month=7))
        self.assertEqual((page["latest"], page["customers"], page["repeat"], page["target"]), ("Jul 2018", 89182, 2728, 4459))
        self.assertAlmostEqual(page["rate"], 0.0306, places=4)

    def test_latest_month_and_gap_to_the_target(self):
        page = retention.page(filters())
        self.assertEqual((page["latest"], page["customers"], page["repeat"]), ("Aug 2018", 95420, 2912))
        self.assertEqual((page["target"], page["missing"]), (4771, 1859))
        self.assertAlmostEqual(page["returning_share"], 0.0571, places=4)

    def test_categories_match_the_power_bi_matrix(self):
        rows = {row["label"]: row for row in retention.page(filters())["rows"]}
        for name, customers, rate in [
            ("Agro industry and commerce", 181, 0.6), ("Air conditioning", 251, 0.8), ("Arts and craftmanship", 21, 9.5),
            ("Audio", 349, 0.3), ("Auto", 3852, 1.1), ("Baby", 2858, 0.9),
        ]:
            self.assertEqual(rows[name]["customers"], customers, name)
            self.assertAlmostEqual(100 * rows[name]["rate"], rate, delta=0.051, msg=name)
        self.assertAlmostEqual(sum(row["share"] for row in rows.values()), 1)

    def test_rate_to_date_equals_a_direct_count(self):
        rows, page = retention.sales(), retention.page(filters())
        for month, rate in zip(services.months(), page["charts"]["rate"]):
            customers, repeat = retention.repeat_customers(rows[rows["month"] <= month])
            self.assertAlmostEqual(rate, 100 * repeat / customers, places=2, msg=month)

    def test_new_and_returning_sales_add_up(self):
        page = retention.page(filters(year=2018))
        self.assertEqual(len(page["charts"]["labels"]), 8)
        self.assertAlmostEqual(sum(page["charts"]["new"]) + sum(page["charts"]["returning"]), page["sales"], delta=10)

    def test_bars_hide_small_categories(self):
        bars = retention.page(filters())["bars"]
        self.assertEqual(bars["labels"][0], "Home appliances")
        self.assertNotIn("Arts and craftmanship", bars["labels"])
        self.assertFalse(bars["small"])
        self.assertIsNone(bars["selected"])

    def test_bars_keep_the_selected_category_next_to_the_others(self):
        for category, name in [("bed_bath_table", "Bed bath table"), ("arts_and_craftmanship", "Arts and craftmanship (21)")]:
            bars = retention.page(filters(category=category))["bars"]
            self.assertEqual(bars["labels"][bars["selected"]], name)
            self.assertGreaterEqual(len(bars["labels"]), 15)
            self.assertEqual(bars["values"], sorted(bars["values"], reverse=True))

    def test_bars_are_never_empty(self):
        for state in services.state_names():
            bars = retention.page(filters(state=state))["bars"]
            self.assertGreaterEqual(len(bars["labels"]), retention.MIN_BARS, state)
            self.assertEqual(len(bars["labels"]), len(bars["values"]), state)

    def test_every_category_and_state_loads(self):
        for category in services.categories():
            self.assertEqual(self.client.get(self.url, {"category": category}).status_code, 200, category)
        for state in services.state_names():
            self.assertEqual(self.client.get(self.url, {"state": state}).status_code, 200, state)

    def test_page_shows_the_goal(self):
        response = self.client.get(self.url)
        for text in ["3.05%", "Target 5% within 12 months", "2,912", "Target 4,771, 1,859 more", "Off target", "95,420", "5.7%",
                     'id="retention-rate"', 'id="retention-sales"', 'id="bars"', 'aria-current="page">Retention']:
            self.assertContains(response, text)

    def test_small_state_shows_its_largest_categories(self):
        response = self.client.get(self.url, {"state": "RR"})
        self.assertContains(response, 'id="bars"')
        self.assertContains(response, "Few customers make a rate less reliable")
        self.assertEqual(len(response.context["page"]["bars"]["labels"]), 15)
        self.assertIn("Sports leisure (5)", response.context["page"]["bars"]["labels"])

    def test_empty_period_and_bad_filters(self):
        self.assertContains(self.client.get(self.url, {"year": "2018", "quarter": "4"}), "No orders match these filters")
        self.assertContains(self.client.get(self.url, {"category": "<script>", "year": "1900"}), "Aug 2018")


class UnusualOrdersPage(AuthenticatedPageTestCase):
    url = "/unusual-orders/"

    def post(self, **changes):
        return self.client.post(self.url, {**MEDIAN_ORDER, **changes})

    def test_page_shows_the_ranking_and_a_normal_order(self):
        response = self.client.get(self.url)
        for text in ["98,646", "986", "41.5%", "5.4%", "7.6×", "Normal order", "a3725dfe", 'id="rules"', 'id="segment-plot"']:
            self.assertContains(response, text)
        self.assertContains(response, 'aria-current="page">Unusual orders')
        self.assertEqual(len(response.context["plot"]["points"]), 10000)
        self.assertEqual(len(response.context["plot"]["marker"]), 3)
        self.assertEqual(len(response.context["summary"]["table"]), 20)

    def test_every_page_links_to_it(self):
        self.assertContains(self.client.get("/"), 'href="/unusual-orders/"')

    def test_form_flags_an_unusual_order_and_keeps_the_values(self):
        response = self.post(voucher_paid="60", n_payments="6", category="toys")
        self.assertContains(response, "<h2>Unusual order</h2>", html=True)
        self.assertContains(response, "Rules broken: More than 3 payments.")
        self.assertContains(response, 'name="n_payments" value="6"')
        self.assertContains(response, '<option value="toys" selected>')

    def test_form_accepts_a_decimal_comma(self):
        self.assertIsNotNone(self.post(total_price="86,90").context["order"])

    def test_every_category_scores(self):
        for category in anomalies.category_prices().index:
            result = anomalies.score(**{**MEDIAN_ORDER, "category": category})
            self.assertTrue(np.isfinite(result["score"]), category)

    def test_form_rejects_bad_input(self):
        cases = [
            ({"category": "nope"}, "Choose a category from the list."),
            ({"category": "<script>alert(1)</script>"}, "Choose a category from the list."),
            ({"total_price": "abc"}, "Order price (R$) needs a number."),
            ({"total_price": ""}, "Order price (R$) needs a number."),
            ({"total_price": "0"}, "Order price (R$) must be between 0.01 and 50000."),
            ({"total_price": "nan"}, "Order price (R$) must be between"),
            ({"total_paid": "inf"}, "Total paid (R$) must be between"),
            ({"total_freight": "-1"}, "Freight (R$) must be between"),
            ({"total_volume_cm3": "0"}, "must be between 1 and 10000000."),
            ({"n_items": "1.5"}, "Items in the order must be a whole number."),
            ({"max_installments": "25"}, "Installments must be between 1 and 24."),
            ({"voucher_paid": "200"}, "The voucher amount cannot exceed the total paid."),
            ({"voucher_paid": "50"}, "needs at least 2 payments."),
        ]
        for change, message in cases:
            response = self.post(**change)
            self.assertEqual(response.status_code, 200, change)
            self.assertContains(response, message)
            self.assertIsNone(response.context["order"], change)
            self.assertIsNone(response.context["plot"]["marker"], change)
            self.assertNotContains(response, "<script>alert(1)")


class LostRevenuePage(AuthenticatedPageTestCase):
    def test_snapshot_loads_the_exported_period_and_breakdowns(self):
        snapshot = lost_revenue.snapshot()
        self.assertEqual(snapshot["latest"]["label"], "Jul 2018")
        self.assertEqual(snapshot["latest"]["lost_revenue"], 80831)
        self.assertEqual(snapshot["latest"]["target_lost_revenue"], 58308)
        self.assertEqual(len(snapshot["monthly"]), 18)
        self.assertEqual(len(snapshot["causes"]), 4)
        self.assertEqual(len(snapshot["states"]), 27)
        self.assertEqual(len(snapshot["categories"]), 10)
        self.assertEqual(len(snapshot["cause_series"]["labels"]), 20)
        self.assertEqual(snapshot["monthly_cause_only"], ["Slow-moving items"])

    def test_page_renders_snapshot_metrics_and_visuals(self):
        response = self.client.get("/lost-revenue/")
        self.assertEqual(response.status_code, 200)
        self.assertContains(response, "Year, quarter, and month filters update the monthly KPIs")
        self.assertContains(response, "Jul 2018 · target")
        self.assertContains(response, "Lost Revenue by Cause")
        self.assertContains(response, "Monthly Lost Revenue by Cause")
        self.assertContains(response, "Lost Revenue % by State")
        self.assertContains(response, "Category Loss: Top 10")
        self.assertContains(response, "Jul 2018")
        self.assertContains(response, 'name="year"')
        self.assertContains(response, 'name="quarter"')
        self.assertContains(response, 'name="month"')
        self.assertContains(response, 'id="lost-revenue-causes"')
        self.assertContains(response, 'id="lost-revenue-monthly"')

    def test_date_filters_update_monthly_metrics_and_chart_only(self):
        response = self.client.get("/lost-revenue/?year=2017&month=7")
        self.assertContains(response, "Jul 2017 · target")
        self.assertContains(response, "Overall state snapshot; date filters do not apply.")
        page = response.context["snapshot"]
        self.assertEqual([row["label"] for row in page["monthly"]], ["Jul 2017"])
        self.assertEqual(page["cause_series"]["labels"], ["Jul 2017"])
        self.assertEqual(len(page["states"]), 27)
        self.assertEqual(len(page["categories"]), 10)

    def test_period_without_kpi_data_shows_empty_message(self):
        response = self.client.get("/lost-revenue/?year=2017&month=1")
        self.assertContains(response, "No monthly KPI data is available for this period.")
        self.assertEqual(response.context["figures"], [])
