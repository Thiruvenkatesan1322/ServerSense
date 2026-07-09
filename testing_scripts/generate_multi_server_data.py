"""
Generate sample server data for Sampleserver2 and Sampleserver3
"""
import psycopg2
from datetime import datetime, timedelta
import random

# Database config
db_config = {
    'host': 'localhost',
    'port': '5432',
    'database': 'nmon_db',
    'user': 'MnsUser',
    'password': 'NMON2026'
}

def generate_server_data(hostname, base_date, num_hours=48):
    """Generate sample server data for a server."""
    
    conn = psycopg2.connect(**db_config)
    cursor = conn.cursor()
    
    print(f"\n📊 Generating data for {hostname}...")
    
    # Different performance profiles for each server
    if hostname == 'Sampleserver2':
        cpu_base = 45  # Medium CPU usage
        mem_base = 70  # High memory usage
        disk_multiplier = 1.5
    else:  # Sampleserver3
        cpu_base = 25  # Low CPU usage
        mem_base = 50  # Medium memory usage
        disk_multiplier = 0.8
    
    # Generate hourly data
    for hour in range(num_hours):
        timestamp = base_date + timedelta(hours=hour)
        
        # CPU data
        for cpu_id in ['CPU000', 'CPU001', 'CPU002', 'CPU003']:
            user_pct = cpu_base + random.uniform(-15, 20)
            sys_pct = random.uniform(5, 15)
            wait_pct = random.uniform(0, 2)
            idle_pct = 100 - user_pct - sys_pct - wait_pct
            
            cursor.execute("""
                INSERT INTO nmon_cpu (time, hostname, cpu_id, user_pct, sys_pct, wait_pct, idle_pct)
                VALUES (%s, %s, %s, %s, %s, %s, %s)
                ON CONFLICT DO NOTHING
            """, (timestamp, hostname, cpu_id, user_pct, sys_pct, wait_pct, idle_pct))
        
        # Memory data
        memtotal = 16384.0  # 16GB
        mem_used_pct = mem_base + random.uniform(-10, 15)
        memfree = memtotal * (1 - mem_used_pct / 100)
        cached = memtotal * 0.15
        swaptotal = 4096.0
        swapfree = swaptotal * 0.9
        
        cursor.execute("""
            INSERT INTO nmon_memory (time, hostname, memtotal, memfree, cached, swaptotal, swapfree)
            VALUES (%s, %s, %s, %s, %s, %s, %s)
            ON CONFLICT DO NOTHING
        """, (timestamp, hostname, memtotal, memfree, cached, swaptotal, swapfree))
        
        # Disk data
        for disk in ['sda1', 'sda2', 'sdb1']:
            busy_pct = random.uniform(10, 60) * disk_multiplier
            read_kbs = random.uniform(1000, 50000) * disk_multiplier
            write_kbs = random.uniform(500, 30000) * disk_multiplier
            
            cursor.execute("""
                INSERT INTO nmon_disk (time, hostname, disk_name, busy_pct, read_kbs, write_kbs)
                VALUES (%s, %s, %s, %s, %s, %s)
                ON CONFLICT DO NOTHING
            """, (timestamp, hostname, disk, busy_pct, read_kbs, write_kbs))
        
        # Network data
        for interface in ['eth0', 'eth1']:
            read_kbs = random.uniform(10000, 500000)
            write_kbs = random.uniform(8000, 400000)
            read_packets = int(read_kbs * 10)
            write_packets = int(write_kbs * 10)
            
            cursor.execute("""
                INSERT INTO nmon_network (time, hostname, interface, read_kbs, write_kbs, read_packets, write_packets)
                VALUES (%s, %s, %s, %s, %s, %s, %s)
                ON CONFLICT DO NOTHING
            """, (timestamp, hostname, interface, read_kbs, write_kbs, read_packets, write_packets))
    
    conn.commit()
    
    # Now calculate analytics
    print(f"  📈 Calculating CPU analytics...")
    cursor.execute("""
        INSERT INTO nmon_cpu_analytics 
        SELECT 
            date_trunc('hour', time) as time,
            hostname,
            ROUND(AVG(user_pct)::numeric, 2) as avg_user_pct,
            ROUND(AVG(sys_pct)::numeric, 2) as avg_sys_pct,
            ROUND(AVG(wait_pct)::numeric, 2) as avg_wait_pct,
            ROUND(AVG(idle_pct)::numeric, 2) as avg_idle_pct,
            SUM(CASE WHEN (user_pct + sys_pct) > 80 THEN 1 ELSE 0 END) as cpu_saturation_events,
            SUM(CASE WHEN wait_pct > 5 THEN 1 ELSE 0 END) as high_wait_events
        FROM nmon_cpu
        WHERE hostname = %s
        GROUP BY date_trunc('hour', time), hostname
        ON CONFLICT DO NOTHING
    """, (hostname,))
    
    print(f"  💾 Calculating Memory analytics...")
    cursor.execute("""
        INSERT INTO nmon_memory_analytics
        SELECT 
            date_trunc('hour', time) as time,
            hostname,
            ROUND(AVG((memtotal - memfree) / memtotal * 100)::numeric, 2) as avg_mem_used_pct,
            ROUND(MAX((memtotal - memfree) / memtotal * 100)::numeric, 2) as max_mem_used_pct,
            ROUND(AVG(memfree)::numeric, 2) as avg_mem_free_mb,
            ROUND(AVG((swaptotal - swapfree) / NULLIF(swaptotal, 0) * 100)::numeric, 2) as avg_swap_used_pct,
            SUM(CASE WHEN ((memtotal - memfree) / memtotal * 100) > 90 THEN 1 ELSE 0 END) as memory_pressure_events,
            SUM(CASE WHEN ((swaptotal - swapfree) / NULLIF(swaptotal, 0) * 100) > 10 THEN 1 ELSE 0 END) as swap_activity_events
        FROM nmon_memory
        WHERE hostname = %s
        GROUP BY date_trunc('hour', time), hostname
        ON CONFLICT DO NOTHING
    """, (hostname,))
    
    print(f"  💿 Calculating Disk analytics...")
    cursor.execute("""
        INSERT INTO nmon_disk_analytics
        SELECT 
            date_trunc('hour', time) as time,
            hostname,
            disk_name,
            ROUND(AVG(busy_pct)::numeric, 2) as avg_busy_pct,
            ROUND(MAX(busy_pct)::numeric, 2) as max_busy_pct,
            ROUND(SUM(read_kbs / 1024.0)::numeric, 2) as total_read_mb,
            ROUND(SUM(write_kbs / 1024.0)::numeric, 2) as total_write_mb,
            SUM(CASE WHEN busy_pct > 70 THEN 1 ELSE 0 END) as high_utilization_events
        FROM nmon_disk
        WHERE hostname = %s
        GROUP BY date_trunc('hour', time), hostname, disk_name
        ON CONFLICT DO NOTHING
    """, (hostname,))
    
    print(f"  🌐 Calculating Network analytics...")
    cursor.execute("""
        INSERT INTO nmon_network_analytics
        SELECT 
            date_trunc('hour', time) as time,
            hostname,
            interface,
            ROUND(SUM(read_kbs / 1024.0)::numeric, 2) as total_rx_mb,
            ROUND(SUM(write_kbs / 1024.0)::numeric, 2) as total_tx_mb,
            ROUND(AVG(read_kbs)::numeric, 2) as avg_rx_kbs,
            ROUND(AVG(write_kbs)::numeric, 2) as avg_tx_kbs,
            SUM(CASE WHEN (read_kbs + write_kbs) > 1000000 THEN 1 ELSE 0 END) as traffic_spike_events
        FROM nmon_network
        WHERE hostname = %s
        GROUP BY date_trunc('hour', time), hostname, interface
        ON CONFLICT DO NOTHING
    """, (hostname,))
    
    print(f"  📅 Calculating Daily summary...")
    # Get dates for this hostname
    cursor.execute("SELECT DISTINCT DATE(time) FROM nmon_cpu_analytics WHERE hostname = %s", (hostname,))
    dates = cursor.fetchall()
    
    for (date_val,) in dates:
        # Get CPU stats
        cursor.execute("""
            SELECT AVG(avg_user_pct + avg_sys_pct), MAX(avg_user_pct + avg_sys_pct), SUM(cpu_saturation_events)
            FROM nmon_cpu_analytics WHERE hostname = %s AND DATE(time) = %s
        """, (hostname, date_val))
        cpu_avg, cpu_peak, cpu_sat = cursor.fetchone()
        cpu_avg = cpu_avg or 0
        cpu_peak = cpu_peak or 0
        cpu_sat = cpu_sat or 0
        
        # Get peak CPU time
        cursor.execute("""
            SELECT time FROM nmon_cpu_analytics 
            WHERE hostname = %s AND DATE(time) = %s 
            ORDER BY (avg_user_pct + avg_sys_pct) DESC LIMIT 1
        """, (hostname, date_val))
        peak_time_row = cursor.fetchone()
        peak_cpu_time = peak_time_row[0] if peak_time_row else date_val
        
        # Get Memory stats
        cursor.execute("""
            SELECT AVG(avg_mem_used_pct), MAX(max_mem_used_pct), AVG(avg_swap_used_pct), SUM(memory_pressure_events)
            FROM nmon_memory_analytics WHERE hostname = %s AND DATE(time) = %s
        """, (hostname, date_val))
        mem_row = cursor.fetchone()
        mem_avg, mem_peak, swap_avg, mem_pressure = (mem_row[0] or 0, mem_row[1] or 0, mem_row[2] or 0, mem_row[3] or 0) if mem_row else (0, 0, 0, 0)
        
        # Get Disk stats
        cursor.execute("""
            SELECT SUM(total_read_mb) / 1024.0, SUM(total_write_mb) / 1024.0, SUM(high_utilization_events)
            FROM nmon_disk_analytics WHERE hostname = %s AND DATE(time) = %s
        """, (hostname, date_val))
        disk_row = cursor.fetchone()
        disk_read, disk_write, disk_bottleneck = (disk_row[0] or 0, disk_row[1] or 0, disk_row[2] or 0) if disk_row else (0, 0, 0)
        
        # Get Network stats
        cursor.execute("""
            SELECT SUM(total_rx_mb) / 1024.0, SUM(total_tx_mb) / 1024.0
            FROM nmon_network_analytics WHERE hostname = %s AND DATE(time) = %s
        """, (hostname, date_val))
        net_row = cursor.fetchone()
        net_rx, net_tx = (net_row[0] or 0, net_row[1] or 0) if net_row else (0, 0)
        
        # Determine category
        if cpu_avg > 70:
            category = 'Over-utilized'
        elif cpu_avg < 30:
            category = 'Under-utilized'
        else:
            category = 'Balanced'
        
        # Insert
        cursor.execute("""
            INSERT INTO nmon_daily_summary VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s)
            ON CONFLICT DO NOTHING
        """, (date_val, hostname, cpu_avg, cpu_peak, peak_cpu_time, mem_avg, mem_peak, swap_avg,
              disk_read, disk_write, net_rx, net_tx, int(cpu_sat), int(mem_pressure), int(disk_bottleneck), category))
    
    print(f"  🎯 Calculating Capacity insights...")
    cursor.execute("""
        INSERT INTO nmon_capacity_insights
        SELECT 
            hostname,
            'CPU' as metric_type,
            AVG(avg_user_pct + avg_sys_pct) as current_avg,
            MAX(avg_user_pct + avg_sys_pct) as current_peak,
            AVG(avg_user_pct + avg_sys_pct) * 1.05 as trend_7day,
            AVG(avg_user_pct + avg_sys_pct) * 1.1 as trend_30day,
            AVG(avg_user_pct + avg_sys_pct) * 1.15 as projected_90day,
            CASE 
                WHEN AVG(avg_user_pct + avg_sys_pct) > 70 THEN 'Consider CPU upgrade or load balancing'
                WHEN AVG(avg_user_pct + avg_sys_pct) < 30 THEN 'CPU resources underutilized'
                ELSE 'CPU capacity adequate'
            END as recommendation
        FROM nmon_cpu_analytics
        WHERE hostname = %s
        GROUP BY hostname
        ON CONFLICT (hostname, metric_type) DO UPDATE SET
            current_avg = EXCLUDED.current_avg,
            current_peak = EXCLUDED.current_peak,
            trend_7day = EXCLUDED.trend_7day,
            trend_30day = EXCLUDED.trend_30day,
            projected_90day = EXCLUDED.projected_90day,
            recommendation = EXCLUDED.recommendation
    """, (hostname,))
    
    cursor.execute("""
        INSERT INTO nmon_capacity_insights
        SELECT 
            hostname,
            'Memory' as metric_type,
            AVG(avg_mem_used_pct) as current_avg,
            MAX(max_mem_used_pct) as current_peak,
            AVG(avg_mem_used_pct) * 1.05 as trend_7day,
            AVG(avg_mem_used_pct) * 1.1 as trend_30day,
            AVG(avg_mem_used_pct) * 1.15 as projected_90day,
            CASE 
                WHEN AVG(avg_mem_used_pct) > 85 THEN 'High memory usage - consider adding RAM'
                WHEN AVG(avg_mem_used_pct) < 40 THEN 'Memory resources underutilized'
                ELSE 'Memory capacity adequate'
            END as recommendation
        FROM nmon_memory_analytics
        WHERE hostname = %s
        GROUP BY hostname
        ON CONFLICT (hostname, metric_type) DO UPDATE SET
            current_avg = EXCLUDED.current_avg,
            current_peak = EXCLUDED.current_peak,
            trend_7day = EXCLUDED.trend_7day,
            trend_30day = EXCLUDED.trend_30day,
            projected_90day = EXCLUDED.projected_90day,
            recommendation = EXCLUDED.recommendation
    """, (hostname,))
    
    conn.commit()
    cursor.close()
    conn.close()
    
    print(f"✅ Data generation complete for {hostname}!")

if __name__ == "__main__":
    print("🚀 Generating sample data for additional servers...\n")
    
    # Start date - same as Sampleserver1
    base_date = datetime(2025, 12, 1, 0, 0, 0)
    
    # Generate data for Sampleserver2
    generate_server_data('Sampleserver2', base_date, num_hours=48)
    
    # Generate data for Sampleserver3
    generate_server_data('Sampleserver3', base_date, num_hours=48)
    
    print("\n🎉 All server data generated successfully!")
    print("\nNow you have data for 3 servers:")
    print("  - Sampleserver1 (existing)")
    print("  - Sampleserver2 (medium load)")
    print("  - Sampleserver3 (light load)")
