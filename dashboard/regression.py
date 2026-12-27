import json
from functools import lru_cache

from django.conf import settings


@lru_cache
def optimized_forest_results():
    path = settings.DATA_DIR / "optimized_random_forest.json"
    return json.loads(path.read_text(encoding="utf-8"))
