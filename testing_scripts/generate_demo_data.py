"""
Synthetic data generator for ServerSense AI demo.

Generates realistic-looking nmon metrics for 10 production servers over a fixed
calendar month: June 1 – June 30, 2026 (every 10 minutes = 6 samples/hour).

Server "personalities":
  - web-prod (01-03)   : day-active, bursty network, moderate CPU
  - db-prod  (04-05)   : steady CPU, high memory, moderate disk
  - cache-prod (06-07) : high memory, low CPU/disk, high network
  - batch-prod (08-09) : nightly CPU+disk spikes
  - app-prod  (10)     : noisy neighbor (random anomalies)

Instead of a single hard-coded anomaly per scenario, every server gets a
SCHEDULE of RECURRING incidents spread across the whole 90-day window, plus
recurring operational patterns:
  - CPU spikes           (every server, every ~5-12 days, midday)
  - Memory-leak episodes (db servers, every ~18-30 days, multi-day climb)
  - Disk-fill episodes   (batch servers, every ~16-28 days) + nightly batch runs
  - Network saturation   (cache servers, every ~6-14 days, afternoon)
  - Noisy-neighbor bursts (app server, recurring unstable windows)
  - Weekly backup surge   (fleet-wide, Sunday 01:00-03:00)
  - Slow degradation      (prod-server-03, sawtooth: climbs ~21 days then resets)
Each occurrence varies in timing, duration and magnitude — nothing is a
copy-paste of another day, and patterns genuinely repeat so the time-series
matcher can recognise "this happened again".

Also seeds the vector DB incident_knowledge collection with representative
incidents, per-server baselines, and ~900 daily-summary vectors.

Run:
    .\\nmonenv\\Scripts\\python.exe testing_scripts\\generate_demo_data.py
"""
import os
import sys
import math
import random
import zlib
import psycopg2
from psycopg2.extras import execute_values
from datetime import datetime, timedelta
from decimal import Decimal

# Make Django settings importable so we can talk to ChromaDB too
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
os.environ.setdefault('DJANGO_SETTINGS_MODULE', 'nmon_project.settings')

# Ensure non-ASCII console output doesn't crash under Windows cp1252 redirection.
try:
    sys.stdout.reconfigure(encoding='utf-8', errors='replace')
    sys.stderr.reconfigure(encoding='utf-8', errors='replace')
except Exception:
    pass

# DB connection (matches settings.py)
DB_CONFIG = {
    'dbname': 'nmon_db',
    'user': 'MnsUser',
    'password': 'NMON2026',
    'host': 'localhost',
    'port': '5432',
}

# ─── Date window: fixed calendar month (June 2026) ─────────────────────────
START_DATE = datetime(2026, 6, 1, 0, 0, 0)
END_DATE = datetime(2026, 6, 30, 23, 59, 59)
INTERVAL_MIN = 10  # every 10 minutes = 6 samples/hour (realistic "live" cadence)

# Reproducible randomness
random.seed(42)


def _stable_seed(*parts) -> int:
    """Deterministic 32-bit seed from arbitrary parts (independent of PYTHONHASHSEED)."""
    return zlib.crc32('|'.join(str(p) for p in parts).encode()) & 0xFFFFFFFF

# ─── Server fleet ───────────────────────────────────────────────────────────
# Names follow user's convention: prod-server-01 .. prod-server-10
# Roles assigned internally to give each server a distinct "personality".
SERVERS = [
    # name,                role,       cpu_base, mem_base, disk_base, net_base_kbs
    ('prod-server-01',     'web',      28,       55,       18,         3500),
    ('prod-server-02',     'web',      32,       60,       22,         4200),  # CPU spike target
    ('prod-server-03',     'web',      30,       58,       20,         3800),  # slow degradation
    ('prod-server-04',     'db',       45,       72,       38,         1200),  # memory leak target
    ('prod-server-05',     'db',       42,       70,       36,         1100),
    ('prod-server-06',     'cache',    18,       80,       12,         8500),  # network saturation
    ('prod-server-07',     'cache',    16,       78,       11,         7800),
    ('prod-server-08',     'batch',    22,       45,       28,         900),
    ('prod-server-09',     'batch',    20,       42,       30,         850),   # disk fill target
    ('prod-server-10',     'app',      35,       62,       24,         2800),  # noisy neighbor
]

DISK_NAME = 'sda'
NIC_NAME = 'eth0'


# ─── Pattern helpers ────────────────────────────────────────────────────────
def diurnal_factor(t: datetime) -> float:
    """Returns multiplier 0.5..1.5 based on hour-of-day.

    Peak around 2pm, trough around 4am, weekend dip 10%.
    """
    hour = t.hour + t.minute / 60.0
    # Sine curve, peak at 14:00
    base = 1.0 + 0.5 * math.sin((hour - 8) * math.pi / 12)
    base = max(0.5, min(1.5, base))
    if t.weekday() >= 5:  # Saturday=5, Sunday=6
        base *= 0.85
    return base


# Per-(server, day) baseline multiplier cache so every day has its own "character"
# instead of every weekday looking identical. Combines a slow random walk, mild
# weekly seasonality, and occasional busy/quiet days.
_DAY_FACTOR_CACHE: dict = {}


def day_factor(server: str, t: datetime) -> float:
    """Return a stable multiplier (~0.7..1.35) unique to this server+calendar-day.

    This injects realistic day-to-day variation: workloads drift over the month,
    some days are busier than others, and there are occasional spikes/lulls —
    rather than every Monday being numerically identical.
    """
    key = (server, t.year, t.month, t.day)
    cached = _DAY_FACTOR_CACHE.get(key)
    if cached is not None:
        return cached

    # Deterministic-but-varied per server+day using a dedicated RNG stream so the
    # value is identical for every sample within the same day.
    seed = _stable_seed(*key)
    rng = random.Random(seed)

    day_index = (datetime(t.year, t.month, t.day) - START_DATE).days

    # 1. Slow random walk across the month (cumulative, smooth drift).
    walk = 0.0
    walk_rng = random.Random(_stable_seed(server, 'walk'))
    for _ in range(day_index + 1):
        walk += walk_rng.gauss(0, 0.012)
    walk = max(-0.18, min(0.18, walk))  # cap drift at ±18%

    # 2. Mild weekly seasonality (e.g. mid-week busier than Mon/Fri).
    weekly = 0.05 * math.sin((t.weekday() / 7.0) * 2 * math.pi)

    # 3. Per-day random wobble + occasional busy/quiet day.
    wobble = rng.gauss(0, 0.06)
    if rng.random() < 0.08:
        wobble += rng.uniform(0.15, 0.30)   # ~8% of days noticeably busier
    elif rng.random() < 0.08:
        wobble -= rng.uniform(0.12, 0.22)   # ~8% of days noticeably quieter

    factor = 1.0 + walk + weekly + wobble
    factor = max(0.65, min(1.4, factor))
    _DAY_FACTOR_CACHE[key] = factor
    return factor


def jitter(value: float, pct: float = 0.08) -> float:
    """Add ±pct% gaussian noise."""
    return max(0.0, value * (1 + random.gauss(0, pct)))


def clamp(v: float, lo=0.0, hi=100.0) -> float:
    return max(lo, min(hi, v))


# ─── Recurring incident model ───────────────────────────────────────────────
# Instead of a single hard-coded anomaly per scenario, every server gets a
# SCHEDULE of recurring incidents spread across the whole 90-day window, plus
# recurring daily/weekly operational patterns. This produces genuine repetition
# ("the afternoon CPU spike happened again on Tuesday") that the time-series
# pattern matcher can learn — while each occurrence still varies in timing,
# duration and magnitude, so nothing is a copy-paste of another day.
_EVENTS: dict = {}


def build_events(start: datetime, end: datetime) -> dict:
    """Generate per-server recurring incident schedules over the window."""
    events = {name: [] for (name, *_rest) in SERVERS}
    span_days = max(1, (end - start).days)

    for name, role, *_rest in SERVERS:
        rng = random.Random(_stable_seed(name, 'events'))

        # A) CPU spikes — every server, recurring every ~5-12 days, midday-ish.
        day = rng.randint(0, 6)
        while day < span_days:
            hour = rng.choice([9, 10, 11, 13, 14, 15, 16])
            st = start + timedelta(days=day, hours=hour, minutes=rng.choice([0, 10, 20, 30, 40]))
            dur_h = rng.choice([1, 1.5, 2, 2.5, 3])
            events[name].append((st, st + timedelta(hours=dur_h), 'cpu_spike', rng.uniform(28, 55)))
            day += rng.randint(5, 12)

        # B) Role-specific recurring incidents.
        if role == 'db':
            # Memory-leak episodes every ~18-30 days, lasting 1.5-3 days.
            day = rng.randint(3, 15)
            while day < span_days:
                st = start + timedelta(days=day, hours=rng.randint(0, 6))
                dur_h = rng.uniform(36, 72)
                events[name].append((st, st + timedelta(hours=dur_h), 'memory_leak', rng.uniform(0.28, 0.5)))
                day += rng.randint(18, 30)

        if role == 'batch':
            # Multi-day disk-fill episodes every ~16-28 days (on top of nightly runs).
            day = rng.randint(5, 20)
            while day < span_days:
                st = start + timedelta(days=day, hours=2)
                dur_h = rng.uniform(20, 40)
                events[name].append((st, st + timedelta(hours=dur_h), 'disk_fill', rng.uniform(45, 72)))
                day += rng.randint(16, 28)

        if role == 'cache':
            # Network saturation bursts every ~6-14 days in the afternoon.
            day = rng.randint(2, 10)
            while day < span_days:
                hour = rng.choice([12, 13, 14, 15, 16, 17])
                st = start + timedelta(days=day, hours=hour, minutes=rng.choice([0, 15, 30]))
                dur_h = rng.choice([2, 3, 4])
                events[name].append((st, st + timedelta(hours=dur_h), 'network_saturation', rng.uniform(5, 13)))
                day += rng.randint(6, 14)

        if role == 'app':
            # Noisy-neighbor clusters: a few multi-hour windows of instability.
            day = rng.randint(1, 8)
            while day < span_days:
                hour = rng.randint(8, 20)
                st = start + timedelta(days=day, hours=hour)
                dur_h = rng.uniform(1, 5)
                events[name].append((st, st + timedelta(hours=dur_h), 'noisy_neighbor', rng.uniform(0.03, 0.10)))
                day += rng.randint(4, 11)

    return events


def _active_events(server: str, t: datetime):
    """Yield (type, magnitude, start) for events active at time t."""
    for st, en, kind, mag in _EVENTS.get(server, ()):  # noqa: E741
        if st <= t <= en:
            yield kind, mag, st


def anomaly_adjust(server: str, role: str, t: datetime,
                   cpu: float, mem: float, disk: float, net_kbs: float):
    """Apply recurring incident + operational-pattern adjustments.

    Returns (cpu, mem, disk, net_kbs, anomaly_label).
    """
    label = None
    hour = t.hour

    # 1) Scheduled recurring incidents for this server.
    for kind, mag, st in _active_events(server, t):
        if kind == 'cpu_spike':
            cpu = clamp(cpu + mag)
            label = 'cpu_spike'
        elif kind == 'memory_leak':
            hours_in = (t - st).total_seconds() / 3600
            mem = clamp(mem + hours_in * mag)
            label = 'memory_leak'
        elif kind == 'disk_fill':
            disk = clamp(disk + mag)
            label = 'disk_fill'
        elif kind == 'network_saturation':
            net_kbs *= mag
            label = 'network_saturation'
        elif kind == 'noisy_neighbor':
            # mag is a per-sample burst probability during the unstable window.
            if random.random() < mag * 5:
                cpu = clamp(cpu + random.uniform(20, 55))
                mem = clamp(mem + random.uniform(5, 18))
                label = 'noisy_neighbor'

    # 2) Recurring OPERATIONAL patterns (repeat every day / week).
    #    Nightly batch window: CPU + disk climb 02:00-04:00 on batch servers.
    if role == 'batch' and 2 <= hour < 4:
        disk = clamp(disk + random.uniform(18, 30))
        cpu = clamp(cpu + random.uniform(10, 20))
        label = label or 'nightly_batch'

    #    Weekly backup: Sunday 01:00-03:00 network + disk surge fleet-wide.
    if t.weekday() == 6 and 1 <= hour < 3:
        net_kbs *= random.uniform(3, 5)
        disk = clamp(disk + random.uniform(12, 25))
        label = label or 'weekly_backup'

    # 3) Slow degradation as a recurring sawtooth on prod-server-03: baseline
    #    creeps up over ~21 days, then a "fix" resets it — and it starts again.
    if server == 'prod-server-03':
        days_in = (t - START_DATE).total_seconds() / 86400
        cycle_pos = days_in % 21
        cpu = clamp(cpu + cycle_pos * 1.1)  # up to ~+23% then resets
        if cycle_pos > 16:
            label = label or 'slow_degradation'

    return cpu, mem, disk, net_kbs, label


# ─── Per-sample metric generation ───────────────────────────────────────────
def gen_sample(server: str, role: str, base: dict, t: datetime):
    """Generate one sample row across all metrics."""
    factor = diurnal_factor(t)
    dfac = day_factor(server, t)          # day-to-day baseline variation
    mem_dfac = 1.0 + (dfac - 1.0) * 0.5   # memory drifts at half the amplitude

    cpu = jitter(base['cpu'] * factor * dfac)
    mem = jitter(base['mem'] * (0.9 + 0.2 * (factor - 1)) * mem_dfac)  # mem less diurnal
    disk = jitter(base['disk'] * factor * dfac)
    net_kbs = jitter(base['net'] * factor * dfac)

    cpu, mem, disk, net_kbs, anomaly = anomaly_adjust(server, role, t, cpu, mem, disk, net_kbs)

    cpu = clamp(cpu, 1, 99.5)
    mem = clamp(mem, 5, 99.5)
    disk = clamp(disk, 0.5, 99.5)
    net_kbs = max(50, net_kbs)

    # Decompose CPU into user/sys/wait/idle
    user_pct = cpu * 0.72
    sys_pct = cpu * 0.20
    wait_pct = cpu * 0.08 if role != 'db' else cpu * 0.18
    idle_pct = clamp(100 - cpu, 0.5, 99.5)

    # Memory components (16 GB total assumed)
    memtotal = 16384.0
    memused_mb = memtotal * mem / 100
    memfree = memtotal - memused_mb
    cached = memused_mb * 0.35
    swaptotal = 4096.0
    swapused_pct = max(0, mem - 80) * 2  # swap kicks in over 80%
    swapfree = swaptotal * (1 - swapused_pct / 100)

    # Disk read/write split (KB/s)
    disk_total_kbs = disk * 1000  # rough
    disk_read = disk_total_kbs * (0.6 if role == 'db' else 0.4)
    disk_write = disk_total_kbs - disk_read

    # Network rx/tx split
    rx_kbs = net_kbs * 0.55
    tx_kbs = net_kbs * 0.45
    rx_pkts = int(rx_kbs * 2)
    tx_pkts = int(tx_kbs * 2)

    return {
        'time': t,
        'cpu': {'user': user_pct, 'sys': sys_pct, 'wait': wait_pct, 'idle': idle_pct},
        'mem': {'total': memtotal, 'free': memfree, 'cached': cached,
                'swaptotal': swaptotal, 'swapfree': swapfree, 'used_pct': mem},
        'disk': {'busy': disk, 'read_kbs': disk_read, 'write_kbs': disk_write},
        'net': {'rx_kbs': rx_kbs, 'tx_kbs': tx_kbs, 'rx_pkts': rx_pkts, 'tx_pkts': tx_pkts},
        'anomaly': anomaly,
    }


# ─── DB writers ─────────────────────────────────────────────────────────────
def wipe_tables(cur):
    print('[1/6] Wiping existing data...')
    tables = [
        'nmon_cpu', 'nmon_memory', 'nmon_disk', 'nmon_network',
        'nmon_cpu_analytics', 'nmon_memory_analytics',
        'nmon_disk_analytics', 'nmon_network_analytics',
        'nmon_daily_summary',
    ]
    for t in tables:
        try:
            cur.execute(f'TRUNCATE TABLE {t} CASCADE;')
            print(f'    truncated {t}')
        except Exception as e:
            print(f'    skip {t}: {e}')


def insert_raw_samples(cur, samples_by_server):
    """Insert into nmon_cpu / memory / disk / network."""
    print('[2/6] Inserting raw per-sample rows...')
    cpu_rows, mem_rows, disk_rows, net_rows = [], [], [], []
    for hostname, samples in samples_by_server.items():
        for s in samples:
            cpu_rows.append((s['time'], hostname, 'cpu_avg',
                             s['cpu']['user'], s['cpu']['sys'],
                             s['cpu']['wait'], s['cpu']['idle']))
            mem_rows.append((s['time'], hostname,
                             s['mem']['total'], s['mem']['free'], s['mem']['cached'],
                             s['mem']['swaptotal'], s['mem']['swapfree']))
            disk_rows.append((s['time'], hostname, DISK_NAME,
                              s['disk']['busy'], s['disk']['read_kbs'], s['disk']['write_kbs']))
            net_rows.append((s['time'], hostname, NIC_NAME,
                             s['net']['rx_kbs'], s['net']['tx_kbs'],
                             s['net']['rx_pkts'], s['net']['tx_pkts']))

    execute_values(
        cur,
        'INSERT INTO nmon_cpu (time, hostname, cpu_id, user_pct, sys_pct, wait_pct, idle_pct) VALUES %s',
        cpu_rows, page_size=1000)
    print(f'    nmon_cpu: {len(cpu_rows)} rows')
    execute_values(
        cur,
        'INSERT INTO nmon_memory (time, hostname, memtotal, memfree, cached, swaptotal, swapfree) VALUES %s',
        mem_rows, page_size=1000)
    print(f'    nmon_memory: {len(mem_rows)} rows')
    execute_values(
        cur,
        'INSERT INTO nmon_disk (time, hostname, disk_name, busy_pct, read_kbs, write_kbs) VALUES %s',
        disk_rows, page_size=1000)
    print(f'    nmon_disk: {len(disk_rows)} rows')
    execute_values(
        cur,
        'INSERT INTO nmon_network (time, hostname, interface, read_kbs, write_kbs, read_packets, write_packets) VALUES %s',
        net_rows, page_size=1000)
    print(f'    nmon_network: {len(net_rows)} rows')


def build_and_insert_analytics(cur, samples_by_server):
    """Aggregate samples into hourly analytics buckets and insert."""
    print('[3/6] Building hourly analytics aggregations...')
    cpu_agg, mem_agg, disk_agg, net_agg = {}, {}, {}, {}

    for hostname, samples in samples_by_server.items():
        for s in samples:
            hour_ts = s['time'].replace(minute=0, second=0, microsecond=0)
            key = (hour_ts, hostname)

            cpu_agg.setdefault(key, []).append(s['cpu'])
            mem_agg.setdefault(key, []).append(s['mem'])
            disk_agg.setdefault(key, []).append(s['disk'])
            net_agg.setdefault(key, []).append(s['net'])

    # CPU analytics
    cpu_rows = []
    for (hour_ts, hostname), buckets in cpu_agg.items():
        avg_user = sum(b['user'] for b in buckets) / len(buckets)
        avg_sys = sum(b['sys'] for b in buckets) / len(buckets)
        avg_wait = sum(b['wait'] for b in buckets) / len(buckets)
        avg_idle = sum(b['idle'] for b in buckets) / len(buckets)
        sat_events = sum(1 for b in buckets if (100 - b['idle']) > 80)
        wait_events = sum(1 for b in buckets if b['wait'] > 15)
        cpu_rows.append((hour_ts, hostname, avg_user, avg_sys, avg_wait, avg_idle,
                         sat_events, wait_events))
    cur.executemany(
        'INSERT INTO nmon_cpu_analytics (time, hostname, avg_user_pct, avg_sys_pct, avg_wait_pct, avg_idle_pct, cpu_saturation_events, high_wait_events) VALUES (%s,%s,%s,%s,%s,%s,%s,%s)',
        cpu_rows)
    print(f'    nmon_cpu_analytics: {len(cpu_rows)} rows')

    # Memory analytics
    mem_rows = []
    for (hour_ts, hostname), buckets in mem_agg.items():
        avg_mem_used = sum(b['used_pct'] for b in buckets) / len(buckets)
        max_mem_used = max(b['used_pct'] for b in buckets)
        avg_mem_free = sum(b['free'] for b in buckets) / len(buckets)
        avg_swap = sum(max(0, b['used_pct'] - 80) * 2 for b in buckets) / len(buckets)
        pressure = sum(1 for b in buckets if b['used_pct'] > 85)
        swap_act = sum(1 for b in buckets if b['used_pct'] > 90)
        mem_rows.append((hour_ts, hostname, avg_mem_used, max_mem_used,
                         avg_mem_free, avg_swap, pressure, swap_act))
    cur.executemany(
        'INSERT INTO nmon_memory_analytics (time, hostname, avg_mem_used_pct, max_mem_used_pct, avg_mem_free_mb, avg_swap_used_pct, memory_pressure_events, swap_activity_events) VALUES (%s,%s,%s,%s,%s,%s,%s,%s)',
        mem_rows)
    print(f'    nmon_memory_analytics: {len(mem_rows)} rows')

    # Disk analytics
    disk_rows = []
    for (hour_ts, hostname), buckets in disk_agg.items():
        avg_busy = sum(b['busy'] for b in buckets) / len(buckets)
        max_busy = max(b['busy'] for b in buckets)
        total_read_mb = sum(b['read_kbs'] for b in buckets) * (INTERVAL_MIN * 60) / 1024
        total_write_mb = sum(b['write_kbs'] for b in buckets) * (INTERVAL_MIN * 60) / 1024
        high_util = sum(1 for b in buckets if b['busy'] > 85)
        disk_rows.append((hour_ts, hostname, DISK_NAME, avg_busy, max_busy,
                          total_read_mb, total_write_mb, high_util))
    cur.executemany(
        'INSERT INTO nmon_disk_analytics (time, hostname, disk_name, avg_busy_pct, max_busy_pct, total_read_mb, total_write_mb, high_utilization_events) VALUES (%s,%s,%s,%s,%s,%s,%s,%s)',
        disk_rows)
    print(f'    nmon_disk_analytics: {len(disk_rows)} rows')

    # Network analytics
    net_rows = []
    for (hour_ts, hostname), buckets in net_agg.items():
        avg_rx = sum(b['rx_kbs'] for b in buckets) / len(buckets)
        avg_tx = sum(b['tx_kbs'] for b in buckets) / len(buckets)
        total_rx_mb = sum(b['rx_kbs'] for b in buckets) * (INTERVAL_MIN * 60) / 1024
        total_tx_mb = sum(b['tx_kbs'] for b in buckets) * (INTERVAL_MIN * 60) / 1024
        spike_events = sum(1 for b in buckets if (b['rx_kbs'] + b['tx_kbs']) > 50000)
        net_rows.append((hour_ts, hostname, NIC_NAME, total_rx_mb, total_tx_mb,
                         avg_rx, avg_tx, spike_events))
    cur.executemany(
        'INSERT INTO nmon_network_analytics (time, hostname, interface, total_rx_mb, total_tx_mb, avg_rx_kbs, avg_tx_kbs, traffic_spike_events) VALUES (%s,%s,%s,%s,%s,%s,%s,%s)',
        net_rows)
    print(f'    nmon_network_analytics: {len(net_rows)} rows')


def build_and_insert_daily_summary(cur, samples_by_server):
    print('[4/6] Building daily summary...')
    by_day = {}
    for hostname, samples in samples_by_server.items():
        for s in samples:
            day = s['time'].date()
            key = (day, hostname)
            by_day.setdefault(key, []).append(s)

    rows = []
    for (day, hostname), samples in by_day.items():
        cpu_vals = [100 - s['cpu']['idle'] for s in samples]
        mem_vals = [s['mem']['used_pct'] for s in samples]
        avg_cpu = sum(cpu_vals) / len(cpu_vals)
        peak_cpu = max(cpu_vals)
        avg_mem = sum(mem_vals) / len(mem_vals)
        total_disk_read_gb = sum(s['disk']['read_kbs'] for s in samples) * (INTERVAL_MIN * 60) / (1024 * 1024)
        total_disk_write_gb = sum(s['disk']['write_kbs'] for s in samples) * (INTERVAL_MIN * 60) / (1024 * 1024)
        total_net_rx_gb = sum(s['net']['rx_kbs'] for s in samples) * (INTERVAL_MIN * 60) / (1024 * 1024)
        total_net_tx_gb = sum(s['net']['tx_kbs'] for s in samples) * (INTERVAL_MIN * 60) / (1024 * 1024)
        cpu_sat = sum(1 for v in cpu_vals if v > 80)
        mem_press = sum(1 for v in mem_vals if v > 85)
        if avg_cpu > 70 or avg_mem > 80:
            cat = 'high'
        elif avg_cpu > 40:
            cat = 'medium'
        else:
            cat = 'low'
        rows.append((day, hostname, avg_cpu, peak_cpu, avg_mem,
                     total_disk_read_gb, total_disk_write_gb,
                     total_net_rx_gb, total_net_tx_gb,
                     cpu_sat, mem_press, cat))
    cur.executemany(
        'INSERT INTO nmon_daily_summary (date, hostname, avg_cpu_utilization, peak_cpu_utilization, avg_memory_used_pct, total_disk_read_gb, total_disk_write_gb, total_network_rx_gb, total_network_tx_gb, cpu_saturation_count, memory_pressure_count, utilization_category) VALUES (%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s)',
        rows)
    print(f'    nmon_daily_summary: {len(rows)} rows')


# ─── ChromaDB incident seeding ──────────────────────────────────────────────
INCIDENT_DEFS = [
    {
        'id': 'INC-DEMO-001',
        'hostname': 'prod-server-02',
        'type': 'cpu_spike',
        'occurred_at': datetime(2026, 5, 8, 14, 20),
        'description': 'Sudden 90%+ CPU saturation lasting ~2 hours during midday traffic peak. '
                       'User-mode CPU dominant; no corresponding disk or memory pressure. '
                       'Likely runaway worker process or unbounded request loop.',
        'symptoms': {'cpu': 92, 'memory': 65, 'disk_busy': 24, 'network_rx': 4500, 'network_tx': 3800,
                     'cpu_wait': 4, 'swap_used': 0},
        'solution': 'Identified misbehaving worker thread via `top -H`. Rolled back deployment to '
                    'previous version. Added rate limiter to the affected endpoint.',
    },
    {
        'id': 'INC-DEMO-002',
        'hostname': 'prod-server-04',
        'type': 'memory_leak',
        'occurred_at': datetime(2026, 5, 13, 6, 0),
        'description': 'Memory utilization climbing linearly at ~0.4%/hour over a 60-hour window. '
                       'Free memory drops, swap activity begins around hour 40. Triggered by '
                       'a buffer-cache misconfiguration after the May 11 upgrade.',
        'symptoms': {'cpu': 48, 'memory': 94, 'disk_busy': 42, 'network_rx': 1300, 'network_tx': 1100,
                     'cpu_wait': 18, 'swap_used': 28},
        'solution': 'Restarted the database service to release leaked buffers. Pinned shared_buffers '
                    'to 25% of RAM and capped work_mem. Patch in next release fixes the underlying leak.',
    },
    {
        'id': 'INC-DEMO-003',
        'hostname': 'prod-server-09',
        'type': 'disk_fill',
        'occurred_at': datetime(2026, 5, 18, 3, 0),
        'description': 'Disk busy sustained above 95% for ~36 hours. Heavy write activity from '
                       'overnight batch job overwhelming I/O subsystem. Read latency spikes.',
        'symptoms': {'cpu': 28, 'memory': 50, 'disk_busy': 96, 'network_rx': 900, 'network_tx': 850,
                     'cpu_wait': 22, 'swap_used': 0},
        'solution': 'Throttled concurrent batch jobs from 8 to 3 workers. Moved logs to separate volume. '
                    'Long-term: migrate to NVMe SSD or shard data across two disks.',
    },
    {
        'id': 'INC-DEMO-004',
        'hostname': 'prod-server-06',
        'type': 'network_saturation',
        'occurred_at': datetime(2026, 5, 22, 14, 15),
        'description': 'Network traffic 12x baseline for ~4 hours. Inbound (RX) dominated. '
                       'Triggered by cache miss storm after CDN failover redirected client load '
                       'to origin cache.',
        'symptoms': {'cpu': 24, 'memory': 82, 'disk_busy': 14, 'network_rx': 75000, 'network_tx': 38000,
                     'cpu_wait': 6, 'swap_used': 0},
        'solution': 'Added secondary cache replica behind load balancer. Increased TCP buffer sizes. '
                    'Set CDN warm-up procedure before failover.',
    },
    {
        'id': 'INC-DEMO-005',
        'hostname': 'prod-server-10',
        'type': 'noisy_neighbor',
        'occurred_at': datetime(2026, 5, 14, 11, 0),
        'description': 'Intermittent CPU and memory bursts with no clear pattern. Likely caused by '
                       'co-tenant VM on shared hypervisor consuming bursts of physical resources.',
        'symptoms': {'cpu': 78, 'memory': 75, 'disk_busy': 28, 'network_rx': 3000, 'network_tx': 2600,
                     'cpu_wait': 12, 'swap_used': 0},
        'solution': 'Requested dedicated CPU pinning from infra team. Migrated to instance with '
                    'guaranteed compute reservation.',
    },
    {
        'id': 'INC-DEMO-006',
        'hostname': 'prod-server-03',
        'type': 'slow_degradation',
        'occurred_at': datetime(2026, 5, 25, 14, 0),
        'description': 'CPU baseline climbing slowly throughout the month (~0.8%/day). '
                       'No discrete incident — gradual increase suggests growing request volume '
                       'or accumulating background work (cron jobs, log rotation overhead).',
        'symptoms': {'cpu': 55, 'memory': 60, 'disk_busy': 22, 'network_rx': 4000, 'network_tx': 3500,
                     'cpu_wait': 5, 'swap_used': 0},
        'solution': 'Profiled app to find slow query accumulating in middleware. Optimized DB index. '
                    'Set baseline CPU alert at 60% to catch drift earlier.',
    },
]


def seed_chromadb_incidents():
    print('[5/6] Seeding ChromaDB collections...')
    try:
        from vector_db_service import NmonVectorDB
        vdb = NmonVectorDB()
    except Exception as e:
        print(f'    SKIP — could not connect to ChromaDB: {e}')
        return

    # Fully drop and recreate all three demo-relevant collections so no
    # stale "Sampleserver*" data lingers and contaminates retrieval.
    for cname in ('performance_patterns', 'incident_knowledge', 'normal_patterns'):
        try:
            vdb.reset_collection(cname)
            print(f'    reset collection: {cname}')
        except Exception as e:
            print(f'    (could not reset {cname}: {e})')

    # ── Seed the 6 demo incidents ────────────────────────────────────────
    inc_count = 0
    for inc in INCIDENT_DEFS:
        try:
            vdb.store_incident(
                incident_id=inc['id'],
                hostname=inc['hostname'],
                incident_type=inc['type'],
                description=inc['description'],
                symptoms_metrics=inc['symptoms'],
                solution=inc['solution'],
                occurred_at=inc['occurred_at'],
            )
            inc_count += 1
        except Exception as e:
            print(f"    failed {inc['id']}: {e}")
    print(f'    incident_knowledge seeded: {inc_count}/{len(INCIDENT_DEFS)}')

    # ── Seed one "normal baseline" per server, pulled from real averages ─
    import psycopg2
    conn = psycopg2.connect(**DB_CONFIG)
    cur = conn.cursor()
    cur.execute('''
        SELECT c.hostname,
               AVG(100 - c.avg_idle_pct)       AS cpu_avg,
               AVG(m.avg_mem_used_pct)         AS mem_avg,
               AVG(d.avg_busy_pct)             AS disk_avg,
               AVG(n.avg_rx_kbs)               AS rx_avg,
               AVG(n.avg_tx_kbs)               AS tx_avg
        FROM nmon_cpu_analytics c
        LEFT JOIN nmon_memory_analytics m  ON m.hostname=c.hostname AND m.time=c.time
        LEFT JOIN nmon_disk_analytics   d  ON d.hostname=c.hostname AND d.time=c.time
        LEFT JOIN nmon_network_analytics n ON n.hostname=c.hostname AND n.time=c.time
        GROUP BY c.hostname
        ORDER BY c.hostname
    ''')
    norm_count = 0
    for hostname, cpu_avg, mem_avg, disk_avg, rx_avg, tx_avg in cur.fetchall():
        try:
            vdb.store_normal_pattern(
                hostname=hostname,
                pattern_name='baseline_90d',
                metrics={
                    'cpu':        float(cpu_avg or 0),
                    'memory':     float(mem_avg or 0),
                    'disk_busy':  float(disk_avg or 0),
                    'network_rx': float(rx_avg or 0),
                    'network_tx': float(tx_avg or 0),
                },
                description=(f'Healthy operating baseline for {hostname} averaged across '
                             f'the trailing 90 days. Use this as the reference point when '
                             f'judging whether current readings are normal.'),
            )
            norm_count += 1
        except Exception as e:
            print(f'    failed baseline for {hostname}: {e}')
    cur.close()
    conn.close()
    print(f'    normal_patterns seeded: {norm_count} baselines')

    # ── Seed daily summaries (~900 vectors = 10 servers × ~90 days) ──────
    print('    seeding daily summary vectors (this takes a few minutes)...')
    seed_daily_summary_vectors(vdb)


def seed_daily_summary_vectors(vdb):
    """Embed one rich daily-summary doc per server per day.

    Result: 10 servers x 31 days = 310 vectors. Each doc describes that
    day's behavior in plain language so semantic search can answer things
    like "show me days that looked unhealthy" or "find days similar to
    May 13" without drowning in per-minute noise.
    """
    import psycopg2
    conn = psycopg2.connect(**DB_CONFIG)
    cur = conn.cursor()
    cur.execute('''
        SELECT date, hostname,
               avg_cpu_utilization, peak_cpu_utilization,
               avg_memory_used_pct,
               total_disk_read_gb, total_disk_write_gb,
               total_network_rx_gb, total_network_tx_gb,
               cpu_saturation_count, memory_pressure_count,
               utilization_category
        FROM nmon_daily_summary
        ORDER BY hostname, date
    ''')
    rows = cur.fetchall()
    cur.close()
    conn.close()

    seeded = 0
    failed = 0
    for (date, hostname, avg_cpu, peak_cpu, avg_mem,
         disk_read_gb, disk_write_gb, net_rx_gb, net_tx_gb,
         cpu_sat, mem_press, cat) in rows:
        try:
            avg_cpu = float(avg_cpu or 0)
            peak_cpu = float(peak_cpu or 0)
            avg_mem = float(avg_mem or 0)

            # Classify the day in human-readable terms
            day_descriptors = []
            if avg_cpu > 75:
                day_descriptors.append('CPU sustained at very high levels')
            elif avg_cpu > 55:
                day_descriptors.append('CPU elevated above normal')
            elif avg_cpu < 15:
                day_descriptors.append('CPU largely idle')
            else:
                day_descriptors.append('CPU within healthy operating range')

            if peak_cpu > 90:
                day_descriptors.append('peak CPU hit saturation (>90%)')

            if avg_mem > 85:
                day_descriptors.append('memory pressure high - low headroom remaining')
            elif avg_mem > 70:
                day_descriptors.append('memory utilization moderate-to-high')
            elif avg_mem < 30:
                day_descriptors.append('memory mostly free')

            if cpu_sat and cpu_sat > 10:
                day_descriptors.append(f'{cpu_sat} CPU saturation events recorded')
            if mem_press and mem_press > 10:
                day_descriptors.append(f'{mem_press} memory pressure events recorded')

            weekday = date.strftime('%A')

            doc = (
                f"Daily performance summary for {hostname} on {date} ({weekday}).\n"
                f"Utilization category: {cat}. {'; '.join(day_descriptors)}.\n\n"
                f"CPU: average {avg_cpu:.1f}%, peak {peak_cpu:.1f}%.\n"
                f"Memory: average used {avg_mem:.1f}%.\n"
                f"Disk I/O: {float(disk_read_gb or 0):.2f} GB read, "
                f"{float(disk_write_gb or 0):.2f} GB written over the day.\n"
                f"Network: {float(net_rx_gb or 0):.2f} GB received, "
                f"{float(net_tx_gb or 0):.2f} GB transmitted.\n"
                f"Events: {cpu_sat or 0} CPU saturation, {mem_press or 0} memory pressure."
            )

            # Build a metrics dict aligned with the embedding text template
            metrics = {
                'cpu':        avg_cpu,
                'memory':     avg_mem,
                'disk_busy':  min(99.0, (float(disk_read_gb or 0) + float(disk_write_gb or 0)) * 2),
                'network_rx': float(net_rx_gb or 0) * 1024,   # GB -> KB rough
                'network_tx': float(net_tx_gb or 0) * 1024,
            }
            context = f"Day summary for {hostname} on {date} ({weekday}). " + '; '.join(day_descriptors)
            embedding = vdb.create_performance_embedding(metrics, context=context)

            doc_id = f"daily_{hostname}_{date.isoformat()}"
            meta = {
                'hostname':            hostname,
                'date':                date.isoformat(),
                'weekday':             weekday,
                'avg_cpu':             avg_cpu,
                'peak_cpu':            peak_cpu,
                'avg_memory':          avg_mem,
                'cpu_saturation':      int(cpu_sat or 0),
                'memory_pressure':     int(mem_press or 0),
                'utilization_category': str(cat),
                'doc_type':            'daily_summary',
            }
            vdb.store.upsert(
                'performance_patterns',
                [doc_id],
                [embedding],
                [doc],
                [meta],
            )
            seeded += 1
            if seeded % 50 == 0:
                print(f'      ... {seeded} daily summaries embedded')
        except Exception as e:
            failed += 1
            print(f'      FAILED daily for {hostname} {date}: {e}')

    print(f'    performance_patterns (daily summaries): {seeded} seeded, {failed} failed')


def refresh_capacity_insights(cur):
    """Repopulate nmon_capacity_insights from new analytics (best effort)."""
    print('[6/6] Refreshing nmon_capacity_insights...')
    try:
        cur.execute('TRUNCATE TABLE nmon_capacity_insights;')
    except Exception as e:
        print(f'    skip truncate: {e}')
        return

    cur.execute('''
        SELECT hostname,
               AVG(100 - avg_idle_pct) AS avg_cpu,
               MAX(100 - avg_idle_pct) AS peak_cpu
        FROM nmon_cpu_analytics
        GROUP BY hostname
    ''')
    rows = cur.fetchall()
    inserts = []
    for hostname, avg_cpu, peak_cpu in rows:
        avg_cpu = float(avg_cpu or 0)
        peak_cpu = float(peak_cpu or 0)
        projected = min(99.0, avg_cpu * 1.3)
        if avg_cpu > 70:
            rec = 'Scale up — sustained high CPU. Add cores or split workload.'
        elif avg_cpu < 20:
            rec = 'Over-provisioned — consider downsizing.'
        else:
            rec = 'Right-sized — within healthy operating range.'
        inserts.append((hostname, 'cpu', avg_cpu, peak_cpu, projected, rec))
    cur.executemany(
        'INSERT INTO nmon_capacity_insights (hostname, metric_type, current_avg, current_peak, projected_90day, recommendation) VALUES (%s,%s,%s,%s,%s,%s)',
        inserts)
    print(f'    nmon_capacity_insights: {len(inserts)} rows')


# ─── Main ───────────────────────────────────────────────────────────────────
def main():
    print(f'\nServerSense demo data generator')
    print(f'  servers : {len(SERVERS)}')
    print(f'  window  : {START_DATE} -> {END_DATE}  (June 2026)')
    print(f'  interval: every {INTERVAL_MIN} minutes ({60 // INTERVAL_MIN}/hour)')
    print()

    # Build recurring incident schedules ONCE for the whole window.
    global _EVENTS
    _EVENTS = build_events(START_DATE, END_DATE)
    total_events = sum(len(v) for v in _EVENTS.values())
    print(f'  scheduled {total_events} recurring incidents across the fleet\n')

    # Build all samples in-memory first
    samples_by_server = {}
    t_count = 0
    for name, role, cpu_base, mem_base, disk_base, net_base in SERVERS:
        base = {'cpu': cpu_base, 'mem': mem_base, 'disk': disk_base, 'net': net_base}
        samples = []
        t = START_DATE
        while t <= END_DATE:
            samples.append(gen_sample(name, role, base, t))
            t += timedelta(minutes=INTERVAL_MIN)
        samples_by_server[name] = samples
        t_count += len(samples)
        anoms = sum(1 for s in samples if s['anomaly'])
        print(f'  generated {name:18s} samples={len(samples):5d}  anomalous={anoms}')
    print(f'  TOTAL samples in memory: {t_count}\n')

    conn = psycopg2.connect(**DB_CONFIG)
    conn.autocommit = False
    cur = conn.cursor()

    try:
        wipe_tables(cur)
        insert_raw_samples(cur, samples_by_server)
        build_and_insert_analytics(cur, samples_by_server)
        build_and_insert_daily_summary(cur, samples_by_server)
        refresh_capacity_insights(cur)
        conn.commit()
        print('\nPostgreSQL commit OK.')
    except Exception as e:
        conn.rollback()
        print(f'\nERROR — rolled back: {e}')
        raise
    finally:
        cur.close()
        conn.close()

    seed_chromadb_incidents()

    print('\nDone. Try in the chatbot:')
    print('  - "show me the cpu of prod-server-02 on May 8"   (cpu spike)')
    print('  - "memory trend for prod-server-04 in mid-may"   (memory leak)')
    print('  - "disk health of prod-server-09"                (disk fill)')
    print('  - "network status of prod-server-06"             (saturation)')
    print('  - "why is prod-server-10 having issues"          (noisy neighbor)')
    print('  - "is prod-server-03 degrading"                  (slow degradation)')


if __name__ == '__main__':
    main()
