import psycopg2
from datetime import datetime

def view_insights():
    """View calculated insights from ServerSense AI data."""
    
    db_config = {
        'host': 'localhost',
        'port': '5432',
        'database': 'nmon_db',
        'user': 'MnsUser',
        'password': 'NMON2026'
    }
    
    conn = psycopg2.connect(**db_config)
    cursor = conn.cursor()
    
    print("\n" + "="*80)
    print("SERVERSENSE AI PERFORMANCE INSIGHTS DASHBOARD")
    print("="*80)
    
    # 1. Daily Summary
    print("\n📊 DAILY SUMMARY")
    print("-" * 80)
    cursor.execute("""
        SELECT 
            date,
            hostname,
            ROUND(avg_cpu_utilization::numeric, 2) AS avg_cpu,
            ROUND(peak_cpu_utilization::numeric, 2) AS peak_cpu,
            TO_CHAR(peak_cpu_time, 'HH24:MI') AS peak_time,
            ROUND(avg_memory_used_pct::numeric, 2) AS avg_mem,
            ROUND(peak_memory_used_pct::numeric, 2) AS peak_mem,
            ROUND(total_disk_read_gb::numeric, 2) AS disk_read_gb,
            ROUND(total_disk_write_gb::numeric, 2) AS disk_write_gb,
            cpu_saturation_count,
            memory_pressure_count,
            disk_bottleneck_count,
            utilization_category
        FROM nmon_daily_summary
        ORDER BY date DESC;
    """)
    
    rows = cursor.fetchall()
    for row in rows:
        print(f"Date: {row[0]} | Host: {row[1]}")
        print(f"  CPU: Avg={row[2]}%, Peak={row[3]}% at {row[4]} | Mem: Avg={row[5]}%, Peak={row[6]}%")
        print(f"  Disk I/O: Read={row[7]} GB, Write={row[8]} GB")
        print(f"  Issues: CPU Saturation={row[9]}, Memory Pressure={row[10]}, Disk Bottleneck={row[11]}")
        print(f"  Status: {row[12]}")
        print()
    
    # 2. CPU Analytics - Peak Hours
    print("\n🚨 CPU PEAK HOURS (Top 5)")
    print("-" * 80)
    cursor.execute("""
        SELECT 
            TO_CHAR(time, 'YYYY-MM-DD HH24:00') AS hour,
            ROUND(avg_user_pct::numeric + avg_sys_pct::numeric, 2) AS avg_cpu_used,
            ROUND(max_user_pct::numeric + max_sys_pct::numeric, 2) AS peak_cpu_used,
            ROUND(avg_wait_pct::numeric, 2) AS avg_wait,
            ROUND(min_idle_pct::numeric, 2) AS min_idle,
            cpu_saturation_events,
            high_wait_events
        FROM nmon_cpu_analytics
        ORDER BY avg_user_pct + avg_sys_pct DESC
        LIMIT 5;
    """)
    
    rows = cursor.fetchall()
    for i, row in enumerate(rows, 1):
        print(f"{i}. {row[0]}")
        print(f"   CPU Used: Avg={row[1]}%, Peak={row[2]}%")
        print(f"   Wait%: {row[3]} | Min Idle: {row[4]}%")
        print(f"   Saturation Events: {row[5]} | High Wait Events: {row[6]}")
        print()
    
    # 3. Memory Analytics - Pressure Events
    print("\n⚠️ MEMORY PRESSURE ANALYSIS")
    print("-" * 80)
    cursor.execute("""
        SELECT 
            TO_CHAR(time, 'YYYY-MM-DD HH24:00') AS hour,
            ROUND(avg_mem_used_pct::numeric, 2) AS avg_mem_used,
            ROUND(max_mem_used_pct::numeric, 2) AS peak_mem_used,
            ROUND(avg_mem_free_mb::numeric, 2) AS avg_free_mb,
            ROUND(avg_swap_used_pct::numeric, 2) AS avg_swap,
            memory_pressure_events,
            swap_activity_events
        FROM nmon_memory_analytics
        WHERE memory_pressure_events > 0 OR swap_activity_events > 0
        ORDER BY memory_pressure_events DESC
        LIMIT 5;
    """)
    
    rows = cursor.fetchall()
    if rows:
        for i, row in enumerate(rows, 1):
            print(f"{i}. {row[0]}")
            print(f"   Memory: Avg={row[1]}%, Peak={row[2]}% | Free={row[3]} MB")
            print(f"   Swap Used: {row[4]}%")
            print(f"   Pressure Events: {row[5]} | Swap Activity: {row[6]}")
            print()
    else:
        print("✓ No memory pressure events detected")
        print()
    
    # 4. Disk Analytics - Top Busy Disks
    print("\n💾 TOP BUSY DISKS (by average utilization)")
    print("-" * 80)
    cursor.execute("""
        SELECT 
            disk_name,
            ROUND(AVG(avg_busy_pct)::numeric, 2) AS avg_busy,
            ROUND(MAX(max_busy_pct)::numeric, 2) AS peak_busy,
            ROUND(SUM(total_read_mb)::numeric, 2) AS total_read_mb,
            ROUND(SUM(total_write_mb)::numeric, 2) AS total_write_mb,
            SUM(high_utilization_events) AS high_util_events
        FROM nmon_disk_analytics
        GROUP BY disk_name
        ORDER BY AVG(avg_busy_pct) DESC
        LIMIT 10;
    """)
    
    rows = cursor.fetchall()
    for i, row in enumerate(rows, 1):
        print(f"{i}. Disk: {row[0]}")
        print(f"   Busy: Avg={row[1]}%, Peak={row[2]}%")
        print(f"   I/O: Read={row[3]} MB, Write={row[4]} MB")
        print(f"   High Utilization Events: {row[5]}")
        print()
    
    # 5. Network Analytics - Traffic Overview
    print("\n🌐 NETWORK TRAFFIC OVERVIEW")
    print("-" * 80)
    cursor.execute("""
        SELECT 
            interface,
            ROUND(SUM(total_rx_mb)::numeric, 2) AS total_rx_mb,
            ROUND(SUM(total_tx_mb)::numeric, 2) AS total_tx_mb,
            ROUND(AVG(avg_rx_kbs)::numeric, 2) AS avg_rx_kbs,
            ROUND(AVG(avg_tx_kbs)::numeric, 2) AS avg_tx_kbs,
            ROUND(MAX(max_rx_kbs)::numeric, 2) AS peak_rx_kbs,
            ROUND(MAX(max_tx_kbs)::numeric, 2) AS peak_tx_kbs,
            SUM(traffic_spike_events) AS spike_events
        FROM nmon_network_analytics
        GROUP BY interface
        ORDER BY SUM(total_rx_mb + total_tx_mb) DESC;
    """)
    
    rows = cursor.fetchall()
    for row in rows:
        print(f"Interface: {row[0]}")
        print(f"  Total: RX={row[1]} MB, TX={row[2]} MB")
        print(f"  Average: RX={row[3]} KB/s, TX={row[4]} KB/s")
        print(f"  Peak: RX={row[5]} KB/s, TX={row[6]} KB/s")
        print(f"  Traffic Spike Events: {row[7]}")
        print()
    
    # 6. Hourly Performance Heatmap Data
    print("\n📈 HOURLY PERFORMANCE HEATMAP")
    print("-" * 80)
    cursor.execute("""
        SELECT 
            EXTRACT(HOUR FROM time) AS hour,
            ROUND(AVG(avg_user_pct + avg_sys_pct)::numeric, 2) AS avg_cpu_used,
            ROUND(AVG(avg_wait_pct)::numeric, 2) AS avg_wait,
            COUNT(*) AS samples
        FROM nmon_cpu_analytics
        GROUP BY EXTRACT(HOUR FROM time)
        ORDER BY hour;
    """)
    
    rows = cursor.fetchall()
    print(f"{'Hour':<6} {'Avg CPU Used':<15} {'Avg Wait%':<12} {'Samples':<10}")
    print("-" * 80)
    for row in rows:
        hour = f"{int(row[0]):02d}:00"
        cpu_bar = "█" * int(row[1] / 5) if row[1] else ""
        print(f"{hour:<6} {row[1]:<15} {row[2]:<12} {row[3]:<10} {cpu_bar}")
    
    # 7. Capacity Planning Recommendations
    print("\n\n🧮 CAPACITY PLANNING INSIGHTS")
    print("=" * 80)
    cursor.execute("""
        SELECT 
            metric_type,
            ROUND(current_avg::numeric, 2) AS current_avg,
            ROUND(current_peak::numeric, 2) AS current_peak,
            ROUND(projected_90day::numeric, 2) AS projected_90day,
            recommendation
        FROM nmon_capacity_insights
        ORDER BY metric_type;
    """)
    
    rows = cursor.fetchall()
    for row in rows:
        print(f"\n{row[0]}:")
        print(f"  Current Average: {row[1]}%")
        print(f"  Current Peak: {row[2]}%")
        print(f"  90-Day Projection: {row[3]}%")
        print(f"  📋 Recommendation: {row[4]}")
    
    # 8. Business Hours vs Off-Hours Analysis
    print("\n\n⏰ BUSINESS HOURS vs OFF-HOURS ANALYSIS")
    print("=" * 80)
    cursor.execute("""
        SELECT 
            CASE 
                WHEN EXTRACT(HOUR FROM time) BETWEEN 9 AND 17 THEN 'Business Hours (9-17)'
                ELSE 'Off-Hours'
            END AS period,
            ROUND(AVG(avg_user_pct + avg_sys_pct)::numeric, 2) AS avg_cpu,
            ROUND(MAX(avg_user_pct + avg_sys_pct)::numeric, 2) AS max_cpu,
            COUNT(*) AS samples
        FROM nmon_cpu_analytics
        GROUP BY 
            CASE 
                WHEN EXTRACT(HOUR FROM time) BETWEEN 9 AND 17 THEN 'Business Hours (9-17)'
                ELSE 'Off-Hours'
            END
        ORDER BY period;
    """)
    
    rows = cursor.fetchall()
    for row in rows:
        print(f"{row[0]}:")
        print(f"  Average CPU: {row[1]}%")
        print(f"  Maximum CPU: {row[2]}%")
        print(f"  Samples: {row[3]}")
        print()
    
    cursor.close()
    conn.close()
    
    print("\n" + "="*80)
    print("End of Insights Dashboard")
    print("="*80 + "\n")


if __name__ == "__main__":
    view_insights()
