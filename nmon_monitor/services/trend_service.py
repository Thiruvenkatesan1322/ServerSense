"""
Trend forecast calculation and formatting service for ServerSense AI.
Extracted from views.py for modularity.
"""
import psycopg2
from psycopg2.extras import RealDictCursor
import math


def calculate_trend_forecast(server_name, start_date=None, end_date=None):
    """
    Calculate performance trend forecast using linear regression on analytics data.
    Returns dict with trend info for each metric.

    Optional start_date / end_date (datetime or date) restrict the analysis window.
    When omitted, all available data is used.
    """
    try:
        conn = psycopg2.connect(
            dbname="nmon_db", user="MnsUser", password="NMON2026",
            host="localhost", port="5432"
        )
        cursor = conn.cursor(cursor_factory=RealDictCursor)

        # Build an optional time-range clause shared by every metric query
        date_clause = ""
        date_params = []
        if start_date is not None:
            date_clause += " AND time >= %s"
            date_params.append(start_date)
        if end_date is not None:
            date_clause += " AND time <= %s"
            date_params.append(end_date)

        # Get daily CPU averages from analytics
        cursor.execute("""
            SELECT DATE(time) as date,
                   AVG(100 - avg_idle_pct) as avg_cpu
            FROM nmon_cpu_analytics
            WHERE hostname = %s""" + date_clause + """
            GROUP BY DATE(time)
            ORDER BY DATE(time) ASC
        """, (server_name, *date_params))
        cpu_rows = cursor.fetchall()

        # Get daily Memory averages from analytics
        cursor.execute("""
            SELECT DATE(time) as date,
                   AVG(avg_mem_used_pct) as avg_mem
            FROM nmon_memory_analytics
            WHERE hostname = %s""" + date_clause + """
            GROUP BY DATE(time)
            ORDER BY DATE(time) ASC
        """, (server_name, *date_params))
        mem_rows = cursor.fetchall()

        # Get daily Disk averages from analytics
        cursor.execute("""
            SELECT DATE(time) as date,
                   AVG(avg_busy_pct) as avg_disk
            FROM nmon_disk_analytics
            WHERE hostname = %s""" + date_clause + """
            GROUP BY DATE(time)
            ORDER BY DATE(time) ASC
        """, (server_name, *date_params))
        disk_rows = cursor.fetchall()

        # Get daily Network averages from analytics
        cursor.execute("""
            SELECT DATE(time) as date,
                   AVG(avg_rx_kbs) as avg_rx,
                   AVG(avg_tx_kbs) as avg_tx
            FROM nmon_network_analytics
            WHERE hostname = %s""" + date_clause + """
            GROUP BY DATE(time)
            ORDER BY DATE(time) ASC
        """, (server_name, *date_params))
        net_rows = cursor.fetchall()
        
        cursor.close()
        conn.close()
        
        if len(cpu_rows) < 3:
            return None  # Need at least 3 days for meaningful trend
        
        # Simple linear regression: y = mx + b
        def linear_regression(values):
            n = len(values)
            if n < 2:
                return 0, values[0] if values else 0
            x = list(range(n))
            x_mean = sum(x) / n
            y_mean = sum(values) / n
            numerator = sum((x[i] - x_mean) * (values[i] - y_mean) for i in range(n))
            denominator = sum((x[i] - x_mean) ** 2 for i in range(n))
            slope = numerator / denominator if denominator != 0 else 0
            intercept = y_mean - slope * x_mean
            return slope, intercept
        
        trends = {}
        
        # CPU trend
        cpu_values = [float(r['avg_cpu']) for r in cpu_rows]
        num_days = len(cpu_values)
        cpu_slope, _ = linear_regression(cpu_values)
        cpu_current = cpu_values[-1]
        cpu_first = cpu_values[0]
        cpu_direction = "up" if cpu_slope > 0.3 else ("down" if cpu_slope < -0.3 else "stable")
        cpu_days_to_80 = None
        if cpu_slope > 0.1 and cpu_current < 80:
            cpu_days_to_80 = math.ceil((80 - cpu_current) / cpu_slope)
        trends['cpu'] = {
            'current': cpu_current,
            'first': cpu_first,
            'slope_per_day': cpu_slope,
            'direction': cpu_direction,
            'days_to_threshold': cpu_days_to_80,
            'threshold': 80,
            'num_days': num_days,
            'total_change': cpu_current - cpu_first
        }
        
        # Memory trend
        mem_values = [float(r['avg_mem']) for r in mem_rows]
        mem_slope, _ = linear_regression(mem_values)
        mem_current = mem_values[-1]
        mem_first = mem_values[0]
        mem_direction = "up" if mem_slope > 0.3 else ("down" if mem_slope < -0.3 else "stable")
        mem_days_to_80 = None
        if mem_slope > 0.1 and mem_current < 80:
            mem_days_to_80 = math.ceil((80 - mem_current) / mem_slope)
        trends['memory'] = {
            'current': mem_current,
            'first': mem_first,
            'slope_per_day': mem_slope,
            'direction': mem_direction,
            'days_to_threshold': mem_days_to_80,
            'threshold': 80,
            'num_days': len(mem_values),
            'total_change': mem_current - mem_first
        }
        
        # Disk trend
        if disk_rows and len(disk_rows) >= 3:
            disk_values = [float(r['avg_disk']) for r in disk_rows]
            disk_slope, _ = linear_regression(disk_values)
            disk_current = disk_values[-1]
            disk_first = disk_values[0]
            disk_direction = "up" if disk_slope > 0.2 else ("down" if disk_slope < -0.2 else "stable")
            disk_days_to_70 = None
            if disk_slope > 0.1 and disk_current < 70:
                disk_days_to_70 = math.ceil((70 - disk_current) / disk_slope)
            trends['disk'] = {
                'current': disk_current,
                'first': disk_first,
                'slope_per_day': disk_slope,
                'direction': disk_direction,
                'days_to_threshold': disk_days_to_70,
                'threshold': 70,
                'num_days': len(disk_values),
                'total_change': disk_current - disk_first
            }
        
        # Network trend (RX + TX combined throughput)
        net_direction = 'stable'
        if net_rows and len(net_rows) >= 3:
            net_rx_values = [float(r['avg_rx']) for r in net_rows]
            net_tx_values = [float(r['avg_tx']) for r in net_rows]
            net_total_values = [rx + tx for rx, tx in zip(net_rx_values, net_tx_values)]
            net_slope, _ = linear_regression(net_total_values)
            net_current = net_total_values[-1]
            net_first = net_total_values[0]
            net_direction = "up" if net_slope > 0.5 else ("down" if net_slope < -0.5 else "stable")
            trends['network'] = {
                'current_rx': net_rx_values[-1],
                'current_tx': net_tx_values[-1],
                'current_total': net_current,
                'first_total': net_first,
                'slope_per_day': net_slope,
                'direction': net_direction,
                'num_days': len(net_total_values),
                'total_change': net_current - net_first,
                'unit': 'KB/s'
            }
        
        # Overall risk assessment
        risk_factors = 0
        if cpu_direction == "up" and cpu_slope > 1.0: risk_factors += 2
        elif cpu_direction == "up": risk_factors += 1
        if mem_direction == "up" and mem_slope > 1.0: risk_factors += 2
        elif mem_direction == "up": risk_factors += 1
        if trends.get('disk', {}).get('direction') == "up": risk_factors += 1
        if net_direction == "up": risk_factors += 1
        if cpu_days_to_80 and cpu_days_to_80 < 30: risk_factors += 2
        if mem_days_to_80 and mem_days_to_80 < 30: risk_factors += 2
        
        if risk_factors >= 4:
            trends['overall_risk'] = "High"
        elif risk_factors >= 2:
            trends['overall_risk'] = "Medium"
        else:
            trends['overall_risk'] = "Low"
        
        print(f"[TREND] {server_name}: CPU slope={cpu_slope:.2f}/day ({cpu_direction}), "
              f"Mem slope={mem_slope:.2f}/day ({mem_direction}), "
              f"Net={net_direction}, Risk={trends['overall_risk']}")
        
        return trends
        
    except Exception as e:
        print(f"[TREND FORECAST] Error calculating trend: {e}")
        return None


def format_trend_forecast(trends, metrics_filter=None):
    """
    Format trend forecast data into readable text.
    metrics_filter: optional list like ['cpu', 'memory'] to show only those metrics.
                    If None or empty, show all metrics.
    """
    if not trends:
        return ""
    
    # Normalize filter - map common names to trend keys
    show_all = not metrics_filter
    if metrics_filter:
        metric_map = {
            'cpu': 'cpu', 'processor': 'cpu',
            'memory': 'memory', 'mem': 'memory', 'ram': 'memory',
            'disk': 'disk', 'storage': 'disk',
            'network': 'network', 'net': 'network', 'bandwidth': 'network',
        }
        show_metrics = set()
        for m in metrics_filter:
            mapped = metric_map.get(m.lower())
            if mapped:
                show_metrics.add(mapped)
        # If no valid metrics mapped, show all
        if not show_metrics:
            show_all = True
    else:
        show_metrics = set()
    
    lines = []
    num_days = trends.get('cpu', {}).get('num_days', '?')
    lines.append(f"\n**Trend Forecast ({num_days}-day analysis):**\n")
    
    arrow = {'up': 'Trending UP', 'down': 'Trending DOWN', 'stable': 'Stable'}
    
    # CPU
    cpu = trends.get('cpu')
    if cpu and (show_all or 'cpu' in show_metrics):
        direction_str = arrow[cpu['direction']]
        rate = abs(cpu['slope_per_day'])
        change = cpu['total_change']
        change_str = f"+{change:.1f}%" if change > 0 else f"{change:.1f}%"
        line = f"- CPU: {direction_str}"
        if cpu['direction'] != 'stable':
            line += f" ({rate:.1f}%/day, {change_str} over {num_days} days)"
        if cpu['days_to_threshold']:
            line += f" - Will hit {cpu['threshold']}% in ~{cpu['days_to_threshold']} days"
        elif cpu['direction'] == 'stable':
            line += f" at ~{cpu['current']:.1f}%"
        lines.append(line)
    
    # Memory
    mem = trends.get('memory')
    if mem and (show_all or 'memory' in show_metrics):
        direction_str = arrow[mem['direction']]
        rate = abs(mem['slope_per_day'])
        change = mem['total_change']
        change_str = f"+{change:.1f}%" if change > 0 else f"{change:.1f}%"
        line = f"- Memory: {direction_str}"
        if mem['direction'] != 'stable':
            line += f" ({rate:.1f}%/day, {change_str} over {mem['num_days']} days)"
        if mem['days_to_threshold']:
            line += f" - Will hit {mem['threshold']}% in ~{mem['days_to_threshold']} days"
        elif mem['direction'] == 'stable':
            line += f" at ~{mem['current']:.1f}%"
        lines.append(line)
    
    # Disk
    disk = trends.get('disk')
    if disk and (show_all or 'disk' in show_metrics):
        direction_str = arrow[disk['direction']]
        rate = abs(disk['slope_per_day'])
        change = disk['total_change']
        change_str = f"+{change:.1f}%" if change > 0 else f"{change:.1f}%"
        line = f"- Disk: {direction_str}"
        if disk['direction'] != 'stable':
            line += f" ({rate:.1f}%/day, {change_str} over {disk['num_days']} days)"
        if disk['days_to_threshold']:
            line += f" - Will hit {disk['threshold']}% in ~{disk['days_to_threshold']} days"
        elif disk['direction'] == 'stable':
            line += f" at ~{disk['current']:.1f}%"
        lines.append(line)
    
    # Network
    net = trends.get('network')
    if net and (show_all or 'network' in show_metrics):
        direction_str = arrow[net['direction']]
        rate = abs(net['slope_per_day'])
        change = net['total_change']
        change_str = f"+{change:.1f}" if change > 0 else f"{change:.1f}"
        line = f"- Network: {direction_str}"
        if net['direction'] != 'stable':
            line += f" ({rate:.1f} KB/s/day, {change_str} KB/s over {net['num_days']} days)"
        else:
            line += f" at ~{net['current_total']:.1f} KB/s (RX: {net['current_rx']:.1f}, TX: {net['current_tx']:.1f})"
        lines.append(line)
    
    lines.append(f"- Overall Risk: **{trends.get('overall_risk', 'Unknown')}**")
    
    return "\n".join(lines)
