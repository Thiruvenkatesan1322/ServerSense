"""
Populate Vector DB with patterns from new 5-server, 10-day dataset
"""
import psycopg2
from psycopg2.extras import RealDictCursor
from datetime import datetime, timedelta
import os

# Disable telemetry
os.environ["ANONYMIZED_TELEMETRY"] = "False"
os.environ["CHROMA_TELEMETRY"] = "False"

from vector_db_service import NmonVectorDB

SERVERS = ['Sampleserver1', 'Sampleserver2', 'Sampleserver3', 'Sampleserver4', 'Sampleserver5']

def main():
    print("=" * 70)
    print("POPULATING VECTOR DB FROM 5 SERVERS, 10 DAYS DATA")
    print("=" * 70)
    print()
    
    # Initialize Vector DB
    print("🔌 Connecting to Vector DB...")
    vector_db = NmonVectorDB()
    print("   ✅ Connected!\n")
    
    # Connect to TimescaleDB
    print("📊 Connecting to TimescaleDB...")
    conn = psycopg2.connect(
        dbname="nmon_db",
        user="MnsUser",
        password="NMON2026",
        host="localhost",
        port="5432"
    )
    cursor = conn.cursor(cursor_factory=RealDictCursor)
    print("   ✅ Connected!\n")
    
    total_patterns = 0
    total_snapshots = 0
    
    # For each server, create normal patterns and store snapshots
    for server in SERVERS:
        print(f"🖥️  Processing {server}...")
        
        # Get average metrics for normal pattern
        cursor.execute("""
            SELECT 
                AVG(100 - avg_idle_pct) as cpu,
                AVG(avg_wait_pct) as cpu_wait
            FROM nmon_cpu_analytics
            WHERE hostname = %s
        """, (server,))
        cpu_row = cursor.fetchone()
        
        cursor.execute("""
            SELECT 
                AVG(avg_mem_used_pct) as memory,
                AVG(avg_swap_used_pct) as swap_used
            FROM nmon_memory_analytics
            WHERE hostname = %s
        """, (server,))
        mem_row = cursor.fetchone()
        
        cursor.execute("""
            SELECT 
                AVG(avg_busy_pct) as disk_busy,
                AVG(avg_read_kbs) as disk_read,
                AVG(avg_write_kbs) as disk_write
            FROM nmon_disk_analytics
            WHERE hostname = %s
        """, (server,))
        disk_row = cursor.fetchone()
        
        cursor.execute("""
            SELECT 
                AVG(avg_rx_kbs) as network_rx,
                AVG(avg_tx_kbs) as network_tx
            FROM nmon_network_analytics
            WHERE hostname = %s
        """, (server,))
        net_row = cursor.fetchone()
        
        # Store baseline normal pattern
        baseline_metrics = {
            'cpu': float(cpu_row['cpu'] or 0),
            'cpu_wait': float(cpu_row['cpu_wait'] or 0),
            'memory': float(mem_row['memory'] or 0),
            'swap_used': float(mem_row['swap_used'] or 0),
            'disk_busy': float(disk_row['disk_busy'] or 0),
            'disk_read': float(disk_row['disk_read'] or 0),
            'disk_write': float(disk_row['disk_write'] or 0),
            'network_rx': float(net_row['network_rx'] or 0),
            'network_tx': float(net_row['network_tx'] or 0),
            'network_packets_rx': 0,
            'network_packets_tx': 0
        }
        
        vector_db.store_normal_pattern(
            hostname=server,
            pattern_name="baseline_normal",
            metrics=baseline_metrics,
            description=f"Average normal performance for {server} (10 days)"
        )
        total_patterns += 1
        
        # Store 10 performance snapshots (one per day at noon)
        for day in range(10):
            target_time = datetime(2026, 1, day + 1, 12, 0, 0)
            
            cursor.execute("""
                SELECT (100 - avg_idle_pct) as cpu, avg_wait_pct as cpu_wait
                FROM nmon_cpu_analytics
                WHERE hostname = %s AND time >= %s AND time < %s + INTERVAL '1 hour'
                ORDER BY time LIMIT 1
            """, (server, target_time, target_time))
            day_cpu = cursor.fetchone()
            
            cursor.execute("""
                SELECT avg_mem_used_pct as memory, avg_swap_used_pct as swap_used
                FROM nmon_memory_analytics
                WHERE hostname = %s AND time >= %s AND time < %s + INTERVAL '1 hour'
                ORDER BY time LIMIT 1
            """, (server, target_time, target_time))
            day_mem = cursor.fetchone()
            
            cursor.execute("""
                SELECT avg_busy_pct as disk_busy, avg_read_kbs as disk_read, avg_write_kbs as disk_write
                FROM nmon_disk_analytics
                WHERE hostname = %s AND time >= %s AND time < %s + INTERVAL '1 hour'
                ORDER BY time LIMIT 1
            """, (server, target_time, target_time))
            day_disk = cursor.fetchone()
            
            cursor.execute("""
                SELECT avg_rx_kbs as network_rx, avg_tx_kbs as network_tx
                FROM nmon_network_analytics
                WHERE hostname = %s AND time >= %s AND time < %s + INTERVAL '1 hour'
                ORDER BY time LIMIT 1
            """, (server, target_time, target_time))
            day_net = cursor.fetchone()
            
            if day_cpu and day_mem and day_disk and day_net:
                snapshot_metrics = {
                    'cpu': float(day_cpu['cpu'] or 0),
                    'cpu_wait': float(day_cpu['cpu_wait'] or 0),
                    'memory': float(day_mem['memory'] or 0),
                    'swap_used': float(day_mem['swap_used'] or 0),
                    'disk_busy': float(day_disk['disk_busy'] or 0),
                    'disk_read': float(day_disk['disk_read'] or 0),
                    'disk_write': float(day_disk['disk_write'] or 0),
                    'network_rx': float(day_net['network_rx'] or 0),
                    'network_tx': float(day_net['network_tx'] or 0),
                    'network_packets_rx': 0,
                    'network_packets_tx': 0
                }
                
                vector_db.store_performance_snapshot(
                    hostname=server,
                    timestamp=target_time,
                    metrics=snapshot_metrics
                )
                total_snapshots += 1
        
        print(f"   ✅ Stored 1 normal pattern + 10 snapshots\n")
    
    # Store sample incidents
    print("📝 Adding incident knowledge base...")
    
    incidents = [
        {
            'incident_id': 'cpu_saturation_jan2026_001',
            'hostname': 'Sampleserver1',
            'incident_type': 'cpu_saturation',
            'description': 'CPU hit 100% utilization with 11.8% I/O wait during peak load period, causing process scheduling delays',
            'metrics': {'cpu': 100.0, 'memory': 14.5, 'disk_busy': 3.8, 'network_rx': 0.0, 'network_tx': 0.0, 'cpu_wait': 11.8, 'swap_used': 0.0, 'disk_read': 411410.0, 'disk_write': 76801.0, 'network_packets_rx': 0, 'network_packets_tx': 0},
            'solution': 'Identified batch processing job consuming all CPU cores. Implemented CPU affinity limits and staggered batch scheduling across off-peak hours',
            'occurred_at': datetime(2026, 1, 3, 14, 30)
        },
        {
            'incident_id': 'disk_io_spike_jan2026_002',
            'hostname': 'Sampleserver3',
            'incident_type': 'disk_io_spike',
            'description': 'Disk read throughput spiked to 514 MB/s with 10.7% busy and 12.2% CPU I/O wait, degrading application response times',
            'metrics': {'cpu': 65.0, 'memory': 5.0, 'disk_busy': 10.7, 'network_rx': 35.0, 'network_tx': 20.0, 'cpu_wait': 12.2, 'swap_used': 0.0, 'disk_read': 514039.0, 'disk_write': 96033.0, 'network_packets_rx': 0, 'network_packets_tx': 0},
            'solution': 'Found unoptimized database full table scan during reporting job. Added covering index and moved report generation to read replica',
            'occurred_at': datetime(2026, 1, 5, 10, 15)
        },
        {
            'incident_id': 'cpu_wait_high_jan2026_003',
            'hostname': 'Sampleserver4',
            'incident_type': 'high_cpu_iowait',
            'description': 'CPU I/O wait reached 12.3% with sustained 100% CPU during backup window, causing service degradation',
            'metrics': {'cpu': 100.0, 'memory': 16.5, 'disk_busy': 8.8, 'network_rx': 40.0, 'network_tx': 25.0, 'cpu_wait': 12.3, 'swap_used': 0.0, 'disk_read': 481609.0, 'disk_write': 89917.0, 'network_packets_rx': 0, 'network_packets_tx': 0},
            'solution': 'Rescheduled backup job to low-traffic window (2am-4am), enabled incremental backups instead of full backups, and added I/O priority limits using ionice',
            'occurred_at': datetime(2026, 1, 7, 16, 45)
        },
        {
            'incident_id': 'network_disk_correlation_jan2026_004',
            'hostname': 'Sampleserver2',
            'incident_type': 'resource_correlation',
            'description': 'Simultaneous CPU 100%, disk read 403 MB/s, and network TX 30 KB/s spike indicating data transfer bottleneck',
            'metrics': {'cpu': 100.0, 'memory': 6.8, 'disk_busy': 8.4, 'network_rx': 49.9, 'network_tx': 29.9, 'cpu_wait': 11.5, 'swap_used': 0.0, 'disk_read': 402964.0, 'disk_write': 75295.0, 'network_packets_rx': 0, 'network_packets_tx': 0},
            'solution': 'Identified data sync process reading large files from disk and transmitting over network. Implemented compression and rate limiting for sync operations',
            'occurred_at': datetime(2026, 1, 8, 9, 0)
        },
        {
            'incident_id': 'memory_growth_jan2026_005',
            'hostname': 'Sampleserver5',
            'incident_type': 'memory_growth',
            'description': 'Memory usage grew from 7.8% to 17.2% over monitoring period with sustained high disk I/O reads of 562 MB/s',
            'metrics': {'cpu': 85.0, 'memory': 17.2, 'disk_busy': 9.5, 'network_rx': 45.0, 'network_tx': 28.0, 'cpu_wait': 10.0, 'swap_used': 0.0, 'disk_read': 561581.0, 'disk_write': 104774.0, 'network_packets_rx': 0, 'network_packets_tx': 0},
            'solution': 'Found caching layer growing unbounded. Configured max cache size limit and LRU eviction policy. Disk I/O reduced after cache properly utilized',
            'occurred_at': datetime(2026, 1, 9, 11, 30)
        }
    ]
    
    for incident in incidents:
        vector_db.store_incident(
            incident_id=incident['incident_id'],
            hostname=incident['hostname'],
            incident_type=incident['incident_type'],
            description=incident['description'],
            symptoms_metrics=incident['metrics'],
            solution=incident['solution'],
            occurred_at=incident['occurred_at']
        )
    
    print(f"   ✅ Stored {len(incidents)} incidents\n")
    
    cursor.close()
    conn.close()
    
    # Print stats
    stats = vector_db.get_collection_stats()
    
    print("=" * 70)
    print("✅ VECTOR DB POPULATED!")
    print("=" * 70)
    print(f"📊 Statistics:")
    print(f"   • Normal Patterns: {stats['normal_patterns']}")
    print(f"   • Performance Snapshots: {stats['performance_snapshots']}")
    print(f"   • Incidents: {stats['incidents']}")
    total = sum(v for v in stats.values() if isinstance(v, int))
    print(f"   • Total Records: {total}")
    print("=" * 70)


if __name__ == "__main__":
    main()
