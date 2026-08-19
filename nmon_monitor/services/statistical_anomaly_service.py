"""
Statistical anomaly detection service for ServerSense AI.

Detects anomalies in hourly analytics time-series using classical statistics
(rolling-mean z-score + IQR) and an unsupervised model (IsolationForest).
No LLM is required — results are deterministic and explainable.

Used by the chatbot "alerts" / "root_cause" intents to find *when* and *how*
a metric deviated from its own recent baseline.
"""
import psycopg2
from psycopg2.extras import RealDictCursor
from datetime import datetime
import numpy as np

try:
    from sklearn.ensemble import IsolationForest
    _SKLEARN_OK = True
except Exception:  # pragma: no cover - sklearn always present in this project
    _SKLEARN_OK = False


# Metric -> (table, SQL value expression, friendly unit, friendly label)
_METRIC_SQL = {
    'cpu': ('nmon_cpu_analytics', '(avg_user_pct + avg_sys_pct + avg_wait_pct)', '%', 'CPU utilisation'),
    'memory': ('nmon_memory_analytics', 'avg_mem_used_pct', '%', 'Memory used'),
    'disk': ('nmon_disk_analytics', 'avg_busy_pct', '%', 'Disk busy'),
    'network': ('nmon_network_analytics', '(avg_rx_kbs + avg_tx_kbs)', 'KB/s', 'Network throughput'),
}

_METRIC_ALIASES = {
    'cpu': 'cpu', 'processor': 'cpu', 'load': 'cpu',
    'memory': 'memory', 'mem': 'memory', 'ram': 'memory',
    'disk': 'disk', 'storage': 'disk', 'io': 'disk',
    'network': 'network', 'net': 'network', 'bandwidth': 'network', 'traffic': 'network',
}


def _connect():
    return psycopg2.connect(
        dbname="nmon_db", user="MnsUser", password="NMON2026",
        host="localhost", port="5432"
    )


def _fetch_series(hostname, metric, start_date=None, end_date=None):
    """Return ordered list of (timestamp, value) for a server+metric."""
    table, expr, unit, label = _METRIC_SQL[metric]
    where = "WHERE hostname = %s"
    params = [hostname]
    if start_date is not None:
        where += " AND time >= %s"
        params.append(start_date)
    if end_date is not None:
        where += " AND time <= %s"
        params.append(end_date)

    # disk/network tables can have multiple rows per hour (per device/iface) -> average
    sql = f"""
        SELECT time, AVG({expr}) AS value
        FROM {table}
        {where}
        GROUP BY time
        ORDER BY time ASC
    """
    conn = _connect()
    try:
        cur = conn.cursor(cursor_factory=RealDictCursor)
        cur.execute(sql, params)
        rows = cur.fetchall()
        cur.close()
    finally:
        conn.close()
    return [(r['time'], float(r['value'])) for r in rows if r['value'] is not None]


def normalize_metric(name):
    """Map a free-text metric word to a canonical key, or None."""
    if not name:
        return None
    return _METRIC_ALIASES.get(name.lower().strip())


def detect_metric_anomalies(hostname, metric, start_date=None, end_date=None,
                            z_threshold=3.0, window=24, max_results=12):
    """
    Detect anomalies for one server+metric.

    Combines:
      * Rolling z-score   — point deviates > z_threshold sigma from a trailing
                            window mean (catches sudden spikes/drops).
      * IQR fence         — point outside [Q1-1.5*IQR, Q3+1.5*IQR] (robust to outliers).
      * IsolationForest   — unsupervised model flags globally unusual points.

    A point is reported as an anomaly when the rolling z-score fires (primary,
    explainable signal); IQR and IsolationForest add confidence/severity.

    Returns dict:
      {
        'metric', 'unit', 'label', 'points': N, 'baseline_mean', 'baseline_std',
        'anomalies': [ {time, value, z, direction, severity, methods:[...]} ... ]
      }
    or None when not enough data.
    """
    metric = normalize_metric(metric) or metric
    if metric not in _METRIC_SQL:
        return None

    series = _fetch_series(hostname, metric, start_date, end_date)
    if len(series) < max(window, 12):
        return None

    times = [t for t, _ in series]
    values = np.array([v for _, v in series], dtype=float)
    _, _, unit, label = _METRIC_SQL[metric]

    overall_mean = float(np.mean(values))
    overall_std = float(np.std(values))

    # --- IQR fences (robust) ---
    q1, q3 = np.percentile(values, [25, 75])
    iqr = q3 - q1
    lo_fence, hi_fence = q1 - 1.5 * iqr, q3 + 1.5 * iqr

    # --- IsolationForest (unsupervised, global) ---
    iso_flags = np.zeros(len(values), dtype=bool)
    if _SKLEARN_OK and len(values) >= 24:
        try:
            model = IsolationForest(contamination=0.05, random_state=42)
            preds = model.fit_predict(values.reshape(-1, 1))
            iso_flags = preds == -1
        except Exception:
            pass

    anomalies = []
    # Require a complete trailing baseline. Evaluating the first few samples
    # against a 1–3 point baseline creates extreme z-scores for normal ramp-up
    # behavior at the start of a dataset.
    for i in range(window, len(values)):
        win = values[i - window:i]
        win_mean = float(np.mean(win))
        win_std = float(np.std(win))
        if win_std < 1e-6:
            win_std = overall_std if overall_std > 1e-6 else 1.0

        z = (values[i] - win_mean) / win_std
        in_iqr_outlier = values[i] < lo_fence or values[i] > hi_fence
        is_iso = bool(iso_flags[i])

        if abs(z) >= z_threshold:
            methods = ['rolling_zscore']
            if in_iqr_outlier:
                methods.append('iqr')
            if is_iso:
                methods.append('isolation_forest')

            # Severity from agreement + magnitude
            if abs(z) >= 5 or len(methods) >= 3:
                severity = 'critical'
            elif abs(z) >= 4 or len(methods) >= 2:
                severity = 'high'
            else:
                severity = 'moderate'

            anomalies.append({
                'time': times[i],
                'value': round(values[i], 2),
                'z': round(z, 2),
                'baseline': round(win_mean, 2),
                'direction': 'spike' if z > 0 else 'drop',
                'severity': severity,
                'methods': methods,
            })

    # Keep the most extreme anomalies
    anomalies.sort(key=lambda a: abs(a['z']), reverse=True)
    anomalies = anomalies[:max_results]
    # Re-sort chronologically for display
    anomalies.sort(key=lambda a: a['time'])

    return {
        'metric': metric,
        'unit': unit,
        'label': label,
        'points': len(values),
        'baseline_mean': round(overall_mean, 2),
        'baseline_std': round(overall_std, 2),
        'anomalies': anomalies,
    }


def detect_server_anomalies(hostname, metrics=None, start_date=None, end_date=None):
    """Run anomaly detection across several metrics for one server."""
    if not metrics:
        metrics = ['cpu', 'memory', 'disk', 'network']
    results = {}
    for m in metrics:
        key = normalize_metric(m) or m
        if key not in _METRIC_SQL:
            continue
        res = detect_metric_anomalies(hostname, key, start_date, end_date)
        if res:
            results[key] = res
    return results


def format_anomaly_report(hostname, results):
    """Render anomaly results into chatbot-friendly markdown."""
    if not results:
        return f"No statistically significant anomalies detected for {hostname} in the selected period."

    lines = [f"**Statistical Anomaly Detection — {hostname}**\n"]
    total = 0
    for metric, res in results.items():
        anoms = res['anomalies']
        if not anoms:
            continue
        total += len(anoms)
        lines.append(
            f"\n**{res['label']}** (baseline {res['baseline_mean']}{res['unit']} "
            f"± {res['baseline_std']}{res['unit']}, {res['points']} points):"
        )
        for a in anoms[:6]:
            ts = a['time'].strftime('%b %d %H:%M') if hasattr(a['time'], 'strftime') else str(a['time'])
            method_tag = '+'.join(a['methods'])
            lines.append(
                f"  - {ts}: {a['value']}{res['unit']} "
                f"({a['direction']}, {a['z']}sigma vs ~{a['baseline']}{res['unit']}, "
                f"{a['severity']}, via {method_tag})"
            )

    if total == 0:
        return f"No statistically significant anomalies detected for {hostname} in the selected period."

    lines.append(f"\n**Total anomalies flagged:** {total}")
    return "\n".join(lines)
