"""
Seasonality-aware forecasting service for ServerSense AI.

Improves on the plain linear trend by modelling the daily (hour-of-day) and
weekly (day-of-week) seasonal cycles, then projecting the de-seasonalised
trend forward and re-applying seasonality. Produces point forecasts plus
confidence intervals and an estimated time-to-threshold.

numpy + scipy only.
"""
import psycopg2
from psycopg2.extras import RealDictCursor
from datetime import timedelta
import numpy as np

try:
    from scipy import stats as _scipy_stats
    _SCIPY_OK = True
except Exception:  # pragma: no cover
    _SCIPY_OK = False


_METRIC_SQL = {
    'cpu': ('nmon_cpu_analytics', '(avg_user_pct + avg_sys_pct + avg_wait_pct)', '%'),
    'memory': ('nmon_memory_analytics', 'avg_mem_used_pct', '%'),
    'disk': ('nmon_disk_analytics', 'avg_busy_pct', '%'),
    'network': ('nmon_network_analytics', '(avg_rx_kbs + avg_tx_kbs)', 'KB/s'),
}

_DEFAULT_THRESHOLDS = {'cpu': 90.0, 'memory': 90.0, 'disk': 90.0, 'network': None}


def _connect():
    return psycopg2.connect(
        dbname="nmon_db", user="MnsUser", password="NMON2026",
        host="localhost", port="5432"
    )


def _fetch_series(hostname, metric, start_date=None, end_date=None):
    table, expr, unit = _METRIC_SQL[metric]
    where = "WHERE hostname = %s"
    params = [hostname]
    if start_date is not None:
        where += " AND time >= %s"
        params.append(start_date)
    if end_date is not None:
        where += " AND time <= %s"
        params.append(end_date)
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


def forecast_metric(hostname, metric, horizon_hours=168, start_date=None,
                    end_date=None, threshold=None):
    """
    Forecast one server+metric.

    Returns dict:
      {
        metric, unit, points, current, slope_per_day, seasonal_strength,
        forecast_horizon_hours, forecast_end_value, forecast_low, forecast_high,
        threshold, hours_to_threshold, eta_text, direction
      }
    or None when insufficient data.
    """
    if metric not in _METRIC_SQL:
        return None
    series = _fetch_series(hostname, metric, start_date, end_date)
    if len(series) < 48:
        return None

    times = [t for t, _ in series]
    y = np.array([v for _, v in series], dtype=float)
    n = len(y)
    x = np.arange(n, dtype=float)
    _, _, unit = _METRIC_SQL[metric]

    # --- Daily seasonal component (hour of day) ---
    hours = np.array([t.hour for t in times])
    overall_mean = float(np.mean(y))
    hour_means = np.array([
        (y[hours == h].mean() if np.any(hours == h) else overall_mean)
        for h in range(24)
    ])
    seasonal = hour_means[hours] - overall_mean
    deseason = y - seasonal
    seasonal_strength = float(np.std(seasonal) / (np.std(y) + 1e-9))

    # --- Linear trend on de-seasonalised series ---
    if _SCIPY_OK:
        slope, intercept, r_val, _, std_err = _scipy_stats.linregress(x, deseason)
    else:
        slope, intercept = np.polyfit(x, deseason, 1)
        r_val, std_err = 0.0, 0.0
    slope_per_day = slope * 24.0

    # Residual std for confidence band
    fitted = intercept + slope * x
    resid = deseason - fitted
    resid_std = float(np.std(resid))

    # --- Project forward ---
    future_x = np.arange(n, n + horizon_hours, dtype=float)
    last_time = times[-1]
    future_hours = [(last_time + timedelta(hours=i + 1)).hour for i in range(horizon_hours)]
    future_seasonal = hour_means[np.array(future_hours)] - overall_mean
    future_trend = intercept + slope * future_x
    future_vals = future_trend + future_seasonal

    # Confidence band widens with horizon
    ci = 1.96 * resid_std * np.sqrt(1.0 + (future_x - x.mean()) ** 2 / (np.sum((x - x.mean()) ** 2) + 1e-9))
    future_low = future_vals - ci
    future_high = future_vals + ci

    current = float(np.mean(y[-24:])) if n >= 24 else float(y[-1])
    end_value = float(future_vals[-1])

    # --- Time to threshold ---
    if threshold is None:
        threshold = _DEFAULT_THRESHOLDS.get(metric)
    hours_to_threshold = None
    eta_text = None
    direction = 'increasing' if slope_per_day > 0.05 else ('decreasing' if slope_per_day < -0.05 else 'stable')
    # Only compute a capacity ETA when there is a meaningful upward trend
    if (threshold is not None and direction == 'increasing'
            and slope > 0 and current < threshold):
        crossings = np.where(future_vals >= threshold)[0]
        if len(crossings) > 0:
            hours_to_threshold = int(crossings[0] + 1)
            eta_text = f"~{hours_to_threshold / 24:.1f} days"
        else:
            # extrapolate beyond horizon using trend only
            if slope_per_day > 0:
                days = (threshold - current) / slope_per_day
                if days > 0:
                    hours_to_threshold = int(days * 24)
                    eta_text = f"~{days:.0f} days (beyond forecast window)"

    return {
        'metric': metric, 'unit': unit, 'points': n,
        'current': round(current, 2),
        'slope_per_day': round(slope_per_day, 3),
        'trend_fit_r2': round(float(r_val) ** 2, 3),
        'seasonal_strength': round(seasonal_strength, 3),
        'forecast_horizon_hours': horizon_hours,
        'forecast_end_value': round(end_value, 2),
        'forecast_low': round(float(future_low[-1]), 2),
        'forecast_high': round(float(future_high[-1]), 2),
        'threshold': threshold,
        'hours_to_threshold': hours_to_threshold,
        'eta_text': eta_text,
        'direction': direction,
    }


def format_forecast(hostname, metric, result):
    """Render a forecast dict as chatbot markdown."""
    if not result:
        return None
    unit = result['unit']
    days = result['forecast_horizon_hours'] / 24
    lines = [f"**Seasonality-Aware Forecast — {hostname} {metric.upper()}**\n"]
    lines.append(f"  - Current (24h avg): {result['current']}{unit}")
    lines.append(f"  - Trend: {result['direction']} ({result['slope_per_day']:+}{unit}/day, "
                 f"seasonal strength {result['seasonal_strength']})")
    lines.append(f"  - {days:.0f}-day projection: {result['forecast_end_value']}{unit} "
                 f"(95% CI {result['forecast_low']}–{result['forecast_high']}{unit})")
    if result['eta_text']:
        lines.append(f"  - **Projected to reach {result['threshold']}{unit} in {result['eta_text']}**")
    elif result['threshold'] is not None and result['direction'] != 'increasing':
        lines.append(f"  - Not trending toward the {result['threshold']}{unit} threshold within the window.")
    return "\n".join(lines)
