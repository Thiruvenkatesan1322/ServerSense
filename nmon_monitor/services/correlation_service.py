"""
Root-cause correlation service for ServerSense AI.

Computes cross-metric (and cross-server) correlations over the hourly
analytics tables to surface likely causal chains, e.g. "CPU spikes track
disk-busy with r=0.87 — the CPU pressure is I/O-driven".

Pure numpy/pandas — deterministic and explainable. The chatbot can optionally
hand the structured findings to the LLM for a natural-language narrative.
"""
import psycopg2
from psycopg2.extras import RealDictCursor
import numpy as np
import pandas as pd


_METRIC_SQL = {
    'cpu': ('nmon_cpu_analytics', '(avg_user_pct + avg_sys_pct + avg_wait_pct)'),
    'cpu_wait': ('nmon_cpu_analytics', 'avg_wait_pct'),
    'memory': ('nmon_memory_analytics', 'avg_mem_used_pct'),
    'swap': ('nmon_memory_analytics', 'avg_swap_used_pct'),
    'disk': ('nmon_disk_analytics', 'avg_busy_pct'),
    'network': ('nmon_network_analytics', '(avg_rx_kbs + avg_tx_kbs)'),
}

_METRIC_LABEL = {
    'cpu': 'CPU utilisation', 'cpu_wait': 'CPU I/O wait', 'memory': 'Memory used',
    'swap': 'Swap used', 'disk': 'Disk busy', 'network': 'Network throughput',
}


def _connect():
    return psycopg2.connect(
        dbname="nmon_db", user="MnsUser", password="NMON2026",
        host="localhost", port="5432"
    )


def _fetch_metric_df(hostname, metric, start_date=None, end_date=None):
    table, expr = _METRIC_SQL[metric]
    where = "WHERE hostname = %s"
    params = [hostname]
    if start_date is not None:
        where += " AND time >= %s"
        params.append(start_date)
    if end_date is not None:
        where += " AND time <= %s"
        params.append(end_date)
    sql = f"""
        SELECT time, AVG({expr}) AS {metric}
        FROM {table}
        {where}
        GROUP BY time
        ORDER BY time ASC
    """
    conn = _connect()
    try:
        cur = conn.cursor()
        cur.execute(sql, params)
        rows = cur.fetchall()
        cur.close()
    finally:
        conn.close()
    if not rows:
        return None
    df = pd.DataFrame(rows, columns=['time', metric])
    df['time'] = pd.to_datetime(df['time'])
    df[metric] = pd.to_numeric(df[metric], errors='coerce')
    return df.set_index('time')


def correlate_metrics(hostname, metrics=None, start_date=None, end_date=None,
                      min_abs_r=0.5, lag_hours=3):
    """
    Correlate metrics for a single server.

    Returns dict:
      {
        'hostname', 'points',
        'pairs': [ {a, a_label, b, b_label, r, strength, lead, lead_hours} ... ]
      }
    'lead'/'lead_hours' indicate whether one metric *leads* the other (best
    cross-correlation lag), hinting at causal direction.
    """
    if not metrics:
        metrics = ['cpu', 'cpu_wait', 'memory', 'swap', 'disk', 'network']

    frames = []
    for m in metrics:
        if m not in _METRIC_SQL:
            continue
        df = _fetch_metric_df(hostname, m, start_date, end_date)
        if df is not None:
            frames.append(df)
    if len(frames) < 2:
        return None

    merged = pd.concat(frames, axis=1).dropna()
    if len(merged) < 12:
        return None

    cols = list(merged.columns)
    pairs = []
    for i in range(len(cols)):
        for j in range(i + 1, len(cols)):
            a, b = cols[i], cols[j]
            sa, sb = merged[a].values, merged[b].values
            if np.std(sa) < 1e-6 or np.std(sb) < 1e-6:
                continue
            r = float(np.corrcoef(sa, sb)[0, 1])
            if abs(r) < min_abs_r:
                continue

            # Lead/lag: shift b relative to a, find lag with max |corr|
            best_lag, best_lag_r = 0, r
            for lag in range(-lag_hours, lag_hours + 1):
                if lag == 0:
                    continue
                if lag > 0:
                    x, y = sa[lag:], sb[:-lag]
                else:
                    x, y = sa[:lag], sb[-lag:]
                if len(x) < 8 or np.std(x) < 1e-6 or np.std(y) < 1e-6:
                    continue
                lr = float(np.corrcoef(x, y)[0, 1])
                if abs(lr) > abs(best_lag_r):
                    best_lag, best_lag_r = lag, lr

            if best_lag > 0:
                lead = b   # b's earlier values predict a -> b leads a
            elif best_lag < 0:
                lead = a
            else:
                lead = None

            pairs.append({
                'a': a, 'a_label': _METRIC_LABEL.get(a, a),
                'b': b, 'b_label': _METRIC_LABEL.get(b, b),
                'r': round(r, 3),
                'strength': _strength(r),
                'lead': lead,
                'lead_label': _METRIC_LABEL.get(lead, lead) if lead else None,
                'lead_hours': abs(best_lag),
            })

    pairs.sort(key=lambda p: abs(p['r']), reverse=True)
    return {'hostname': hostname, 'points': len(merged), 'pairs': pairs}


def _strength(r):
    a = abs(r)
    if a >= 0.8:
        return 'very strong'
    if a >= 0.65:
        return 'strong'
    if a >= 0.5:
        return 'moderate'
    return 'weak'


def format_correlation_report(result):
    """Render correlation findings as chatbot markdown."""
    if not result or not result.get('pairs'):
        return None
    lines = [f"**Cross-Metric Correlation — {result['hostname']}** ({result['points']} hourly points):\n"]
    for p in result['pairs'][:6]:
        sign = 'positively' if p['r'] > 0 else 'inversely'
        line = (f"  - {p['a_label']} and {p['b_label']}: r={p['r']} "
                f"({p['strength']}, {sign} correlated)")
        if p['lead'] and p['lead_hours'] > 0:
            line += f" — {p['lead_label']} leads by ~{p['lead_hours']}h (possible driver)"
        lines.append(line)
    return "\n".join(lines)
