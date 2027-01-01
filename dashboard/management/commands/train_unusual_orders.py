from django.core.management.base import BaseCommand

from dashboard import anomalies


class Command(BaseCommand):
    help = "Train the Isolation Forest and save it in data/."

    def handle(self, *args, **options):
        path = anomalies.save()
        self.stdout.write(f"{path.name}: {path.stat().st_size / 1_000_000:.1f} MB")
