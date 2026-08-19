"""
Management command: build multi-resolution time-series pattern embeddings.

Reads raw per-sample metrics from TimescaleDB, aggregates them into a single
per-timestamp metric series per host, then summarises WINDOWS of that series at
several resolutions (hourly, time-of-day segment, daily) and embeds each window
into the vector DB ``timeseries_patterns`` collection.

This is what lets the assistant recall temporal patterns like
"the afternoon CPU spike is happening again" — it matches the SHAPE + TIMING of
a window, not just point-in-time values.

Usage:
    python manage.py build_timeseries_patterns
    python manage.py build_timeseries_patterns --days 30
    python manage.py build_timeseries_patterns --resolutions segment,daily
    python manage.py build_timeseries_patterns --host prod-server-02
"""
import os
import sys
from collections import defaultdict
from datetime import timedelta

from django.core.management.base import BaseCommand
from django.db import connection
from django.utils import timezone

# vector_db_service lives at project root
sys.path.append(os.path.dirname(os.path.dirname(os.path.dirname(
    os.path.dirname(os.path.abspath(__file__))))))

# One aggregated row per (hostname, time) combining all raw metric tables.
_SERIES_SQL = """
WITH cpu AS (
    SELECT time, hostname,
           AVG(user_pct + sys_pct) AS cpu,
           AVG(wait_pct)           AS cpu_wait
    FROM nmon_cpu
    WHERE hostname = %(host)s AND time >= %(start)s AND time <= %(end)s
    GROUP BY time, hostname
),
mem AS (
    SELECT time, hostname,
           AVG(CASE WHEN memtotal > 0
                    THEN (memtotal - memfree - cached) / memtotal * 100 END) AS memory,
           AVG(CASE WHEN swaptotal > 0
                    THEN (swaptotal - swapfree) / swaptotal * 100 END)       AS swap_used
    FROM nmon_memory
    WHERE hostname = %(host)s AND time >= %(start)s AND time <= %(end)s
    GROUP BY time, hostname
),
disk AS (
    SELECT time, hostname, AVG(busy_pct) AS disk_busy
    FROM nmon_disk
    WHERE hostname = %(host)s AND time >= %(start)s AND time <= %(end)s
    GROUP BY time, hostname
),
net AS (
    SELECT time, hostname,
           SUM(read_kbs)  AS network_rx,
           SUM(write_kbs) AS network_tx
    FROM nmon_network
    WHERE hostname = %(host)s AND time >= %(start)s AND time <= %(end)s
    GROUP BY time, hostname
)
SELECT cpu.time,
       cpu.cpu, cpu.cpu_wait,
       mem.memory, mem.swap_used,
       disk.disk_busy,
       net.network_rx, net.network_tx
FROM cpu
LEFT JOIN mem  ON mem.time  = cpu.time
LEFT JOIN disk ON disk.time = cpu.time
LEFT JOIN net  ON net.time  = cpu.time
ORDER BY cpu.time
"""


class Command(BaseCommand):
    help = "Embed multi-resolution time-series pattern windows into the vector DB."

    def add_arguments(self, parser):
        parser.add_argument('--days', type=int, default=30,
                            help='Lookback window in days (default 30).')
        parser.add_argument('--host', type=str, default=None,
                            help='Limit to a single hostname.')
        parser.add_argument('--resolutions', type=str, default='hourly,segment,daily',
                            help='Comma list of window resolutions to build: '
                                 'hourly, segment, daily.')

    def handle(self, *args, **opts):
        try:
            import config
            from vector_db_service import NmonVectorDB, time_of_day_segment
        except Exception as exc:
            self.stderr.write(self.style.ERROR(f"Vector DB unavailable: {exc}"))
            return

        resolutions = {r.strip() for r in opts['resolutions'].split(',') if r.strip()}
        end = timezone.now()
        start = end - timedelta(days=opts['days'])

        vdb = NmonVectorDB()
        self.stdout.write(
            f"Mode={config.SERVERSENSE_MODE} vector_db={config.VECTOR_DB} "
            f"embed={config.EMBED_PROVIDER} dim={config.EMBEDDING_DIM}")

        hosts = [opts['host']] if opts['host'] else self._all_hosts(start, end)
        if not hosts:
            self.stdout.write(self.style.WARNING("No hosts with data in range."))
            return

        total = 0
        for host in hosts:
            series = self._fetch_series(host, start, end)
            if not series:
                continue
            stored = self._build_windows(vdb, host, series, resolutions, time_of_day_segment)
            total += stored
            self.stdout.write(f"  {host}: {len(series)} samples -> {stored} windows")

        stats = vdb.get_collection_stats()
        self.stdout.write(self.style.SUCCESS(
            f"Stored {total} time-series windows. "
            f"timeseries_patterns total = {stats.get('timeseries_patterns')}"))

    # ───────────────────── data access ─────────────────────
    def _all_hosts(self, start, end):
        with connection.cursor() as cur:
            cur.execute(
                "SELECT DISTINCT hostname FROM nmon_cpu "
                "WHERE time >= %s AND time <= %s ORDER BY hostname",
                [start, end])
            return [r[0] for r in cur.fetchall()]

    def _fetch_series(self, host, start, end):
        with connection.cursor() as cur:
            cur.execute(_SERIES_SQL, {"host": host, "start": start, "end": end})
            cols = [c[0] for c in cur.description]
            rows = cur.fetchall()
        series = []
        for row in rows:
            rec = dict(zip(cols, row))
            series.append({
                "timestamp": rec["time"],
                "cpu": float(rec["cpu"] or 0),
                "cpu_wait": float(rec["cpu_wait"] or 0),
                "memory": float(rec["memory"] or 0),
                "swap_used": float(rec["swap_used"] or 0),
                "disk_busy": float(rec["disk_busy"] or 0),
                "network_rx": float(rec["network_rx"] or 0),
                "network_tx": float(rec["network_tx"] or 0),
            })
        return series

    # ───────────────────── windowing ─────────────────────
    def _build_windows(self, vdb, host, series, resolutions, tod_fn):
        buckets = {
            "hourly": defaultdict(list),
            "segment": defaultdict(list),
            "daily": defaultdict(list),
        }
        for point in series:
            ts = point["timestamp"]
            day = ts.date().isoformat()
            if "hourly" in resolutions:
                buckets["hourly"][(day, ts.hour)].append(point)
            if "segment" in resolutions:
                buckets["segment"][(day, tod_fn(ts.hour))].append(point)
            if "daily" in resolutions:
                buckets["daily"][day].append(point)

        # Prepare all window descriptions first (no embedding calls yet), then
        # batch-embed them so we make ~1 provider call per 64 windows instead of
        # one call per window — dramatically faster for 90 days of data.
        prepared = []
        for window_type in ("hourly", "segment", "daily"):
            if window_type not in resolutions:
                continue
            for _key, pts in buckets[window_type].items():
                if not pts:
                    continue
                pts.sort(key=lambda p: p["timestamp"])
                start = pts[0]["timestamp"]
                end = pts[-1]["timestamp"]
                point = vdb.prepare_timeseries_point(host, window_type, start, end, pts)
                if point is not None:
                    prepared.append(point)

        if not prepared:
            return 0
        return vdb.store_timeseries_batch(prepared, batch_size=64)
