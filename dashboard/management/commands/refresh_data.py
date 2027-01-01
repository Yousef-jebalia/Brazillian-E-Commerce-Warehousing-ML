import csv
import os

from django.conf import settings
from django.core.management.base import BaseCommand, CommandError

QUERIES = {
    "demand.csv": (
        ["category", "state", "month", "units", "revenue"],
        "SELECT categorie, etat, CONVERT(char(7), mois, 126), unites, CAST(ca AS decimal(12,2)) "
        "FROM dbo.vw_Demande_Mensuelle ORDER BY 3, 1, 2 OPTION (MAXDOP 1)",
    ),
    "rotation.csv": (
        ["category", "products", "slow_products", "active_products", "single_unit_products", "units_6m"],
        "SELECT categorie, COUNT(*), SUM(est_lent), SUM(CASE WHEN unites_6m > 0 THEN 1 ELSE 0 END), "
        "SUM(CASE WHEN unites_6m = 1 THEN 1 ELSE 0 END), SUM(unites_6m) "
        "FROM dbo.vw_Produit_Rotation GROUP BY categorie ORDER BY 1 OPTION (MAXDOP 1)",
    ),
    # Customers and orders get running numbers, so the file holds no real identifiers.
    "retention.csv": (
        ["customer", "order", "month", "state", "category", "sales"],
        "SELECT DENSE_RANK() OVER (ORDER BY f.fkclient_key), DENSE_RANK() OVER (ORDER BY f.order_id), "
        "CONVERT(char(7), d.[Date], 126), c.customer_state, COALESCE(p.categorie_en, 'Unknown'), "
        "CAST(SUM(f.montant_total) AS decimal(12,2)) FROM dbo.Fact_Order_items f "
        "JOIN dbo.Dim_Date d ON d.Date_PK = f.fkdate_achat_key JOIN dbo.Dim_Client c ON c.clien_pk = f.fkclient_key "
        "JOIN dbo.Dim_Produit p ON p.produit_pk = f.fkproduit_key "
        "GROUP BY f.fkclient_key, f.order_id, CONVERT(char(7), d.[Date], 126), c.customer_state, "
        "COALESCE(p.categorie_en, 'Unknown') ORDER BY 1, 2, 5 OPTION (MAXDOP 1)",
    ),
    # Weeks start on Monday. The last two weeks of August 2018 are incomplete, as in the notebook.
    "weekly_orders.csv": (
        ["week_start", "n_orders"],
        "SELECT CONVERT(char(10), w, 126), COUNT(*) FROM (SELECT DATEADD(day, -(DATEDIFF(day, '19000101', d.[Date]) % 7), d.[Date]) w "
        "FROM dbo.Fact_Orders f JOIN dbo.Dim_Date d ON d.Date_PK = f.fkdate_achat_key) x "
        "WHERE w BETWEEN '20170102' AND '20180813' GROUP BY w ORDER BY w OPTION (MAXDOP 1)",
    ),
}


class Command(BaseCommand):
    help = "Copy the objective 4 data from the SQL Server warehouse into data/."

    def handle(self, *args, **options):
        import pyodbc

        server = os.environ.get("DW_SERVER", r"localhost\MSSQLSERVER01")
        database = os.environ.get("DW_DATABASE", "TokenmafiaDW(final)")
        try:
            connection = pyodbc.connect(
                f"DRIVER={{ODBC Driver 17 for SQL Server}};SERVER={server};DATABASE={{{database}}};Trusted_Connection=yes",
                timeout=15,
            )
        except pyodbc.Error as error:
            raise CommandError(f"Cannot reach {server}: {error}") from error

        with connection:
            results = {name: (head, connection.execute(sql).fetchall()) for name, (head, sql) in QUERIES.items()}
        for name, (_, rows) in results.items():
            if not rows:
                raise CommandError(f"{name}: the warehouse returned no rows. The old files are unchanged.")
        for name, (head, rows) in results.items():
            with open(settings.DATA_DIR / name, "w", newline="", encoding="utf-8") as file:
                writer = csv.writer(file, lineterminator="\n")
                writer.writerow(head)
                writer.writerows(rows)
            self.stdout.write(f"{name}: {len(rows):,} rows")
