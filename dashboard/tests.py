"""Expected values come from the Power BI model and the objective 4 notebook."""

from django.test import SimpleTestCase

from . import forecasting, services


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
        for url in ["/", "/demand/", "/categories/", "/slow-products/", "/forecast/", "/report/"]:
            self.assertEqual(self.client.get(url).status_code, 200, url)

    def test_every_filter_value_loads(self):
        for category in services.categories():
            for url in ["/demand/", "/categories/", "/slow-products/"]:
                self.assertEqual(self.client.get(url, {"category": category}).status_code, 200, (url, category))
        for state in services.state_names():
            for url in ["/demand/", "/categories/"]:
                self.assertEqual(self.client.get(url, {"state": state}).status_code, 200, (url, state))
        for year in ["", "2017", "2018"]:
            for month in range(1, 13):
                for url in ["/demand/", "/categories/"]:
                    self.assertEqual(self.client.get(url, {"year": year, "month": month}).status_code, 200)

    def test_report_page_keeps_the_sign_in_window_connected(self):
        self.assertEqual(self.client.get("/report/")["Cross-Origin-Opener-Policy"], "unsafe-none")
        self.assertEqual(self.client.get("/")["Cross-Origin-Opener-Policy"], "same-origin")

    def test_empty_period_explains_itself(self):
        self.assertContains(self.client.get("/demand/?year=2018&quarter=4"), "No orders match these filters")

    def test_bad_input_falls_back(self):
        response = self.client.get("/forecast/", {"model": "x", "weeks": "99", "last_week": "abc"})
        self.assertContains(response, "Ridge regression")
        self.assertContains(self.client.get("/demand/?category=<script>&year=1900"), "Aug 2018")
