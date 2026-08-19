"""Inspect stored temporal trend combinations for one server."""
import os
import sys
from collections import Counter
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
os.environ.setdefault("DJANGO_SETTINGS_MODULE", "nmon_project.settings")

import django

django.setup()

from qdrant_client import models
from vector_store import get_vector_store

store = get_vector_store()
points, _ = store.client.scroll(
    collection_name=store._cname("timeseries_patterns"),
    scroll_filter=models.Filter(must=[
        models.FieldCondition(
            key="hostname", match=models.MatchValue(value="prod-server-04")
        )
    ]),
    limit=1000,
    with_payload=True,
)
counts = Counter(
    (point.payload.get("cpu_trend"), point.payload.get("memory_trend"))
    for point in points
)
print(f"points={len(points)}")
for combination, count in sorted(counts.items(), key=lambda item: (-item[1], str(item[0]))):
    print(f"cpu={combination[0]} memory={combination[1]} count={count}")
