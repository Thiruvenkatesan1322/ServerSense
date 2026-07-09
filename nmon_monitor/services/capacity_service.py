"""
Capacity Planning Service.

Builds on trend_service.calculate_trend_forecast and adds:
- 30-day forecasts at the configured thresholds (CPU 80%, Memory 85%, Disk 90%, Network saturation)
- Right-sizing classification (over / right / under-provisioned)
- What-if scenario projection (multiply current load by 1x..2x)
- Combined risk score across metrics

All calculations are pure Python (no numpy).
"""
import math
from .trend_service import calculate_trend_forecast

# Thresholds per metric
THRESHOLD_CPU = 80
THRESHOLD_MEMORY = 85
THRESHOLD_DISK = 90
THRESHOLD_NETWORK_KBS = 100_000  # ~1 Gbps NIC saturation

# Right-sizing thresholds
OVER_PROVISIONED_AVG = 20  # avg < 20% over the window = over-provisioned
UNDER_PROVISIONED_AVG = 75  # avg > 75% = under-provisioned

# Forecast horizon
FORECAST_DAYS = 30


def _project_breach(current, slope_per_day, threshold, max_days=FORECAST_DAYS):
    """Return days until breach, or None if not projected within horizon."""
    if slope_per_day is None or slope_per_day <= 0.05:
        return None
    if current >= threshold:
        return 0
    days = math.ceil((threshold - current) / slope_per_day)
    if days > max_days * 6:  # >6 months: not a "near" breach
        return None
    return days


def _classify_provisioning(avg_value, threshold):
    """Classify a server's provisioning band based on avg utilization."""
    if avg_value < OVER_PROVISIONED_AVG:
        return 'over'
    if avg_value > UNDER_PROVISIONED_AVG or avg_value >= threshold:
        return 'under'
    return 'right'


def _risk_score(trends):
    """Combine metric-level risks into a 0-100 score."""
    score = 0
    cpu = trends.get('cpu', {})
    mem = trends.get('memory', {})
    disk = trends.get('disk', {})
    net = trends.get('network', {})

    # Current pressure (0-40 points)
    score += min(40, cpu.get('current', 0) * 0.4)
    score += min(20, mem.get('current', 0) * 0.2)
    score += min(15, disk.get('current', 0) * 0.15) if disk else 0

    # Trend pressure (0-25 points)
    cpu_breach = _project_breach(cpu.get('current', 0), cpu.get('slope_per_day', 0), THRESHOLD_CPU)
    mem_breach = _project_breach(mem.get('current', 0), mem.get('slope_per_day', 0), THRESHOLD_MEMORY)
    if cpu_breach is not None and cpu_breach <= 30:
        score += 15
    elif cpu_breach is not None and cpu_breach <= 90:
        score += 8
    if mem_breach is not None and mem_breach <= 30:
        score += 10

    return min(100, round(score, 1))


def _level_from_score(score):
    if score >= 70:
        return 'Critical'
    if score >= 50:
        return 'High'
    if score >= 25:
        return 'Medium'
    return 'Low'


def build_capacity_report(server_name):
    """Top-level capacity report for one server.

    Returns dict suitable for JSON response or None if insufficient data.
    """
    trends = calculate_trend_forecast(server_name)
    if not trends:
        return None

    cpu = trends.get('cpu', {})
    mem = trends.get('memory', {})
    disk = trends.get('disk', {})
    net = trends.get('network', {})

    cpu_breach = _project_breach(cpu.get('current', 0), cpu.get('slope_per_day', 0), THRESHOLD_CPU)
    mem_breach = _project_breach(mem.get('current', 0), mem.get('slope_per_day', 0), THRESHOLD_MEMORY)
    disk_breach = _project_breach(disk.get('current', 0), disk.get('slope_per_day', 0), THRESHOLD_DISK) if disk else None

    cpu_class = _classify_provisioning(cpu.get('current', 0), THRESHOLD_CPU)
    mem_class = _classify_provisioning(mem.get('current', 0), THRESHOLD_MEMORY)
    disk_class = _classify_provisioning(disk.get('current', 0), THRESHOLD_DISK) if disk else 'unknown'

    score = _risk_score(trends)

    return {
        'server': server_name,
        'risk_score': score,
        'risk_level': _level_from_score(score),
        'cpu': {
            'current': round(cpu.get('current', 0), 2),
            'slope_per_day': round(cpu.get('slope_per_day', 0), 3),
            'direction': cpu.get('direction'),
            'days_to_breach': cpu_breach,
            'threshold': THRESHOLD_CPU,
            'class': cpu_class,
            'history_days': cpu.get('num_days'),
        },
        'memory': {
            'current': round(mem.get('current', 0), 2),
            'slope_per_day': round(mem.get('slope_per_day', 0), 3),
            'direction': mem.get('direction'),
            'days_to_breach': mem_breach,
            'threshold': THRESHOLD_MEMORY,
            'class': mem_class,
            'history_days': mem.get('num_days'),
        },
        'disk': {
            'current': round(disk.get('current', 0), 2) if disk else None,
            'slope_per_day': round(disk.get('slope_per_day', 0), 3) if disk else 0,
            'direction': disk.get('direction') if disk else 'no-data',
            'days_to_breach': disk_breach,
            'threshold': THRESHOLD_DISK,
            'class': disk_class,
            'history_days': disk.get('num_days') if disk else 0,
        },
        'network': {
            'current_total_kbs': round(net.get('current_total', 0), 1) if net else None,
            'slope_per_day': round(net.get('slope_per_day', 0), 3) if net else 0,
            'direction': net.get('direction') if net else 'no-data',
            'threshold_kbs': THRESHOLD_NETWORK_KBS,
            'utilization_pct': round((net.get('current_total', 0) / THRESHOLD_NETWORK_KBS) * 100, 2) if net else 0,
            'history_days': net.get('num_days') if net else 0,
        },
        'recommendations': _build_recommendations(server_name, trends, cpu_class, mem_class, disk_class,
                                                  cpu_breach, mem_breach, disk_breach),
    }


def _build_recommendations(server, trends, cpu_class, mem_class, disk_class,
                           cpu_breach, mem_breach, disk_breach):
    """Generate right-sizing + capacity recommendations."""
    recs = []
    cpu = trends.get('cpu', {})
    mem = trends.get('memory', {})
    disk = trends.get('disk', {})

    # CPU
    if cpu_class == 'over':
        recs.append({
            'severity': 'info',
            'metric': 'cpu',
            'action': 'Consider downsizing CPU',
            'detail': f"CPU averages {cpu.get('current', 0):.1f}% — well below the 20% threshold. "
                      f"Resources may be over-provisioned."
        })
    elif cpu_class == 'under':
        recs.append({
            'severity': 'critical',
            'metric': 'cpu',
            'action': 'Scale up CPU now',
            'detail': f"CPU at {cpu.get('current', 0):.1f}%; sustained high utilization indicates "
                      f"capacity shortage. Add cores or vertically scale."
        })
    elif cpu_breach is not None and cpu_breach <= 30:
        recs.append({
            'severity': 'warning',
            'metric': 'cpu',
            'action': f'Plan CPU upgrade within {cpu_breach} days',
            'detail': f"CPU trending up by {cpu.get('slope_per_day', 0):.2f}%/day. "
                      f"Will hit 80% in approximately {cpu_breach} days at current rate."
        })

    # Memory
    if mem_class == 'over':
        recs.append({
            'severity': 'info',
            'metric': 'memory',
            'action': 'Memory may be over-provisioned',
            'detail': f"Memory averages {mem.get('current', 0):.1f}% — review allocation if cost matters."
        })
    elif mem_class == 'under':
        recs.append({
            'severity': 'critical',
            'metric': 'memory',
            'action': 'Add RAM or investigate memory leak',
            'detail': f"Memory at {mem.get('current', 0):.1f}% — sustained pressure can trigger OOM."
        })
    elif mem_breach is not None and mem_breach <= 30:
        recs.append({
            'severity': 'warning',
            'metric': 'memory',
            'action': f'Plan memory upgrade within {mem_breach} days',
            'detail': f"Memory trending up by {mem.get('slope_per_day', 0):.2f}%/day. "
                      f"Will hit 85% in approximately {mem_breach} days at current rate."
        })

    # Disk
    if disk:
        if disk_class == 'under':
            recs.append({
                'severity': 'critical',
                'metric': 'disk',
                'action': 'Investigate disk I/O bottleneck',
                'detail': f"Disk busy at {disk.get('current', 0):.1f}% — consider SSD upgrade or sharding."
            })
        elif disk_breach is not None and disk_breach <= 30:
            recs.append({
                'severity': 'warning',
                'metric': 'disk',
                'action': f'Disk capacity warning ({disk_breach} days)',
                'detail': f"Disk busy trending toward 90% utilization."
            })

    if not recs:
        recs.append({
            'severity': 'info',
            'metric': 'overall',
            'action': 'No capacity actions needed',
            'detail': 'Server is operating within healthy ranges with stable trends.'
        })

    return recs


def build_what_if(server_name, multiplier):
    """What-if: project capacity with current load multiplied by `multiplier`.

    multiplier: 1.0..2.0 typically.

    Returns dict with projected current values + days-to-breach.
    """
    if multiplier < 0.1:
        multiplier = 0.1
    if multiplier > 5.0:
        multiplier = 5.0

    trends = calculate_trend_forecast(server_name)
    if not trends:
        return None

    cpu = trends.get('cpu', {})
    mem = trends.get('memory', {})
    disk = trends.get('disk', {})
    net = trends.get('network', {})

    proj_cpu = min(100, cpu.get('current', 0) * multiplier)
    proj_mem = min(100, mem.get('current', 0) * multiplier)
    proj_disk = min(100, (disk.get('current', 0) if disk else 0) * multiplier)
    proj_net = (net.get('current_total', 0) if net else 0) * multiplier

    return {
        'server': server_name,
        'multiplier': round(multiplier, 2),
        'projected': {
            'cpu_pct': round(proj_cpu, 2),
            'memory_pct': round(proj_mem, 2),
            'disk_pct': round(proj_disk, 2),
            'network_kbs': round(proj_net, 1),
            'cpu_breach_threshold': proj_cpu >= THRESHOLD_CPU,
            'memory_breach_threshold': proj_mem >= THRESHOLD_MEMORY,
            'disk_breach_threshold': proj_disk >= THRESHOLD_DISK,
            'network_breach_threshold': proj_net >= THRESHOLD_NETWORK_KBS,
        },
        'current': {
            'cpu_pct': round(cpu.get('current', 0), 2),
            'memory_pct': round(mem.get('current', 0), 2),
            'disk_pct': round(disk.get('current', 0), 2) if disk else None,
            'network_kbs': round(net.get('current_total', 0), 1) if net else None,
        },
        'analysis': _what_if_analysis(multiplier, proj_cpu, proj_mem, proj_disk, proj_net),
    }


def _what_if_analysis(mult, cpu, mem, disk, net):
    issues = []
    if cpu >= THRESHOLD_CPU:
        issues.append(f"CPU would reach {cpu:.1f}% (>{THRESHOLD_CPU}% threshold)")
    if mem >= THRESHOLD_MEMORY:
        issues.append(f"Memory would reach {mem:.1f}% (>{THRESHOLD_MEMORY}% threshold)")
    if disk >= THRESHOLD_DISK:
        issues.append(f"Disk busy would reach {disk:.1f}% (>{THRESHOLD_DISK}% threshold)")
    if net >= THRESHOLD_NETWORK_KBS:
        issues.append(f"Network would reach {net:.0f} KB/s (saturation)")

    if not issues:
        return {
            'status': 'safe',
            'summary': f'Server can absorb {mult:.1f}x current load without breaching thresholds.',
            'issues': [],
        }
    if len(issues) == 1:
        return {
            'status': 'warning',
            'summary': f'At {mult:.1f}x load: {issues[0]}.',
            'issues': issues,
        }
    return {
        'status': 'critical',
        'summary': f'At {mult:.1f}x load: {len(issues)} thresholds would be breached.',
        'issues': issues,
    }
