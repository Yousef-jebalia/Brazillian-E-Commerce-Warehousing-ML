from django.urls import path

from . import views

urlpatterns = [
    path("", views.home, name="home"),
    path("demand/", views.demand, name="demand"),
    path("delivery/", views.delivery, name="delivery"),
    path("categories/", views.categories, name="categories"),
    path("sales-by-category/", views.sales_by_category, name="sales_by_category"),
    path("slow-products/", views.slow_products, name="slow"),
    path("customer-retention/", views.customer_retention, name="retention"),
    path("forecast/", views.forecast, name="forecast"),
    path("optimized-random-forest/", views.optimized_random_forest, name="optimized_random_forest"),
    path("delivery-delay-model/", views.delivery_delay_model, name="delivery_delay_model"),
    path("customer-segmentation/", views.customer_segmentation, name="customer_segmentation"),
    path("unusual-orders/", views.unusual_orders, name="unusual_orders"),
    path("lost-revenue/", views.lost_revenue_page, name="lost_revenue"),
    path("report/", views.report, name="report"),
]
