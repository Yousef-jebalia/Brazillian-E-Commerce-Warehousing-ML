"""Expected values come from the Power BI model and the objective 4 notebook."""

from unittest.mock import patch

import numpy as np
import pandas as pd
from django.test import SimpleTestCase

from . import forecasting, lost_revenue, segmentation, services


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


class Pages(SimpleTestCase):
    def test_pages_load(self):
        for url in [
            "/", "/demand/", "/delivery/", "/categories/", "/slow-products/", "/forecast/",
            "/optimized-random-forest/", "/customer-segmentation/", "/lost-revenue/", "/report/",
        ]:
            self.assertEqual(self.client.get(url).status_code, 200, url)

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
        self.assertContains(response, "does not affect this prediction")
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
            for url in ["/demand/", "/categories/", "/slow-products/"]:
                self.assertEqual(self.client.get(url, {"category": category}).status_code, 200, (url, category))
            self.assertEqual(self.client.get("/delivery/", {"category": category}).status_code, 200, category)
        for state in services.state_names():
            for url in ["/demand/", "/categories/"]:
                self.assertEqual(self.client.get(url, {"state": state}).status_code, 200, (url, state))
            self.assertEqual(self.client.get("/delivery/", {"state": state}).status_code, 200, state)
        for year in ["", "2017", "2018"]:
            for month in range(1, 13):
                for url in ["/demand/", "/categories/"]:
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

    def test_report_page_keeps_the_sign_in_window_connected(self):
        self.assertEqual(self.client.get("/report/")["Cross-Origin-Opener-Policy"], "unsafe-none")
        self.assertEqual(self.client.get("/")["Cross-Origin-Opener-Policy"], "same-origin")

    def test_empty_period_explains_itself(self):
        self.assertContains(self.client.get("/demand/?year=2018&quarter=4"), "No orders match these filters")

    def test_bad_input_falls_back(self):
        response = self.client.get("/forecast/", {"model": "x", "weeks": "99", "last_week": "abc"})
        self.assertContains(response, "Ridge regression")
        self.assertContains(self.client.get("/demand/?category=<script>&year=1900"), "Aug 2018")


class CustomerSegmentation(SimpleTestCase):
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
        self.assertEqual(len(response.context["plot"]["customer"]), 4)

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


class LostRevenuePage(SimpleTestCase):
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
        self.assertContains(response, "Static snapshot of the Lost Revenue page")
        self.assertContains(response, "The KPI cards show Jul 2018")
        self.assertContains(response, "Lost Revenue by Cause")
        self.assertContains(response, "Monthly Lost Revenue by Cause")
        self.assertContains(response, "Lost Revenue % by State")
        self.assertContains(response, "Category Loss: Top 10")
        self.assertContains(response, "Jul 2018")
        self.assertContains(response, 'id="lost-revenue-causes"')
        self.assertContains(response, 'id="lost-revenue-monthly"')
