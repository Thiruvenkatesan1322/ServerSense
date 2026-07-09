"""
Health score calculation service for ServerSense AI.
Extracted from views.py for modularity.
"""
import psycopg2
from datetime import datetime


def _calculate_health_score(server):
    """Internal helper: Calculate health score for a server. Returns dict or raises Exception."""
    conn = psycopg2.connect(
        dbname="nmon_db",
        user="MnsUser",
        password="NMON2026",
        host="localhost",
        port="5432"
    )
    cursor = conn.cursor()
    
    # Get the latest date available in the database
    cursor.execute("""
        SELECT MAX(DATE(time)) as latest_date
        FROM nmon_cpu_analytics
        WHERE hostname = %s
    """, (server,))
    latest_date_result = cursor.fetchone()
    
    if not latest_date_result or not latest_date_result[0]:
        cursor.close()
        conn.close()
        return None  # No data found
    
    latest_date = latest_date_result[0]
    start_time = datetime.combine(latest_date, datetime.min.time())
    end_time = datetime.combine(latest_date, datetime.max.time())
    
    print(f"[HEALTH SCORE] Calculating for {server} on {latest_date} ({start_time} to {end_time})")
    
    # CPU Score (30% weight) - lower usage is better
    cursor.execute("""
        SELECT AVG((avg_user_pct + avg_sys_pct + avg_wait_pct)) as avg_cpu
        FROM nmon_cpu_analytics
        WHERE hostname = %s AND time >= %s AND time <= %s
    """, (server, start_time, end_time))
    cpu_result = cursor.fetchone()
    cpu_usage = cpu_result[0] if cpu_result and cpu_result[0] is not None else 0
    cpu_score = max(0, 100 - cpu_usage)
    
    # Memory Score (30% weight) - lower usage is better
    cursor.execute("""
        SELECT AVG(avg_mem_used_pct) as avg_mem
        FROM nmon_memory_analytics
        WHERE hostname = %s AND time >= %s AND time <= %s
    """, (server, start_time, end_time))
    mem_result = cursor.fetchone()
    mem_usage = mem_result[0] if mem_result and mem_result[0] is not None else 0
    mem_score = max(0, 100 - mem_usage)
    
    # Disk Score (20% weight) - lower busy% is better
    cursor.execute("""
        SELECT AVG(avg_busy_pct) as avg_disk
        FROM nmon_disk_analytics
        WHERE hostname = %s AND time >= %s AND time <= %s
    """, (server, start_time, end_time))
    disk_result = cursor.fetchone()
    disk_usage = disk_result[0] if disk_result and disk_result[0] is not None else 0
    disk_score = max(0, 100 - disk_usage)
    
    # Network Score (20% weight) - moderate activity is good
    cursor.execute("""
        SELECT AVG((avg_rx_kbs + avg_tx_kbs)) as avg_network
        FROM nmon_network_analytics
        WHERE hostname = %s AND time >= %s AND time <= %s
    """, (server, start_time, end_time))
    net_result = cursor.fetchone()
    net_usage = net_result[0] if net_result and net_result[0] is not None else 0
    # Normalize network (assume 1000 KB/s is 100% utilized)
    net_normalized = min(100, (net_usage / 1000) * 100)
    net_score = max(0, 100 - net_normalized)
    
    cursor.close()
    conn.close()
    
    # Calculate weighted health score
    health_score = round(
        (cpu_score * 0.30) + 
        (mem_score * 0.30) + 
        (disk_score * 0.20) + 
        (net_score * 0.20)
    )
    
    # Determine status and color
    if health_score >= 75:
        status = 'Healthy'
        color = '#22c55e'  # Green
        status_emoji = '✓'
    elif health_score >= 50:
        status = 'Warning'
        color = '#eab308'  # Yellow
        status_emoji = '⚠'
    else:
        status = 'Critical'
        color = '#ef4444'  # Red
        status_emoji = '✗'
    
    return {
        'hostname': server,
        'health_score': health_score,
        'status': status,
        'color': color,
        'status_emoji': status_emoji,
        'breakdown': {
            'cpu': {
                'score': round(cpu_score, 1),
                'usage': round(cpu_usage, 1),
                'weight': '30%'
            },
            'memory': {
                'score': round(mem_score, 1),
                'usage': round(mem_usage, 1),
                'weight': '30%'
            },
            'disk': {
                'score': round(disk_score, 1),
                'usage': round(disk_usage, 1),
                'weight': '20%'
            },
            'network': {
                'score': round(net_score, 1),
                'usage': round(net_usage, 1),
                'weight': '20%'
            }
        },
        'timestamp': datetime.now().isoformat(),
        'data_date': latest_date.strftime('%Y-%m-%d')
    }
