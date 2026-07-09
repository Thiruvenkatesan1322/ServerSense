"""
Populate Vector Database with ServerSense AI Performance Data
Reads data from TimescaleDB and creates embeddings in ChromaDB
"""
import sys
import os
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

import psycopg2
from psycopg2.extras import RealDictCursor
from datetime import datetime, timedelta
from vector_db_service import NmonVectorDB
import random


def get_db_connection():
    """Connect to PostgreSQL/TimescaleDB."""
    return psycopg2.connect(
        dbname="nmon_db",
        user="MnsUser",
        password="NMON2026",
        host="localhost",
        port="5432"
    )


def fetch_performance_snapshots(cursor, hostname, hours_back=168):
    """
    Fetch hourly performance snapshots from the database.
    
    Args:
        cursor: Database cursor
        hostname: Server hostname
        hours_back: How many hours of history to fetch (default: 1 week)
    """
    query = """
    SELECT 
        time,
        hostname,
        avg_user_pct + avg_sys_pct as cpu,
        avg_wait_pct as cpu_wait,
        avg_idle_pct
    FROM nmon_cpu_analytics
    WHERE hostname = %s 
    ORDER BY time DESC
    LIMIT 168
    """
    
    cursor.execute(query, (hostname,))
    cpu_data = {row['time']: row for row in cursor.fetchall()}
    
    # Fetch memory data
    query = """
    SELECT 
        time,
        hostname,
        avg_mem_used_pct as memory,
        avg_swap_used_pct as swap_used
    FROM nmon_memory_analytics
    WHERE hostname = %s 
    ORDER BY time DESC
    LIMIT 168
    """
    
    cursor.execute(query, (hostname,))
    memory_data = {row['time']: row for row in cursor.fetchall()}
    
    # Fetch disk data
    query = """
    SELECT 
        time,
        hostname,
        AVG(avg_busy_pct) as disk_busy,
        SUM(total_read_mb) as disk_read,
        SUM(total_write_mb) as disk_write
    FROM nmon_disk_analytics
    WHERE hostname = %s 
    GROUP BY time, hostname
    ORDER BY time DESC
    LIMIT 168
    """
    
    cursor.execute(query, (hostname,))
    disk_data = {row['time']: row for row in cursor.fetchall()}
    
    # Fetch network data
    query = """
    SELECT 
        time,
        hostname,
        AVG(avg_rx_kbs) as network_rx,
        AVG(avg_tx_kbs) as network_tx,
        SUM(total_rx_mb) as total_rx,
        SUM(total_tx_mb) as total_tx
    FROM nmon_network_analytics
    WHERE hostname = %s 
    GROUP BY time, hostname
    ORDER BY time DESC
    LIMIT 168
    """
    
    cursor.execute(query, (hostname,))
    network_data = {row['time']: row for row in cursor.fetchall()}
    
    # Combine all metrics by timestamp
    snapshots = []
    all_times = set(cpu_data.keys()) | set(memory_data.keys()) | set(disk_data.keys()) | set(network_data.keys())
    
    for timestamp in sorted(all_times, reverse=True):
        cpu_row = cpu_data.get(timestamp, {})
        mem_row = memory_data.get(timestamp, {})
        disk_row = disk_data.get(timestamp, {})
        net_row = network_data.get(timestamp, {})
        
        snapshot = {
            "timestamp": timestamp,
            "hostname": hostname,
            "cpu": float(cpu_row.get('cpu', 0) or 0),
            "cpu_wait": float(cpu_row.get('cpu_wait', 0) or 0),
            "memory": float(mem_row.get('memory', 0) or 0),
            "swap_used": float(mem_row.get('swap_used', 0) or 0),
            "disk_busy": float(disk_row.get('disk_busy', 0) or 0),
            "disk_read": float(disk_row.get('disk_read', 0) or 0),
            "disk_write": float(disk_row.get('disk_write', 0) or 0),
            "network_rx": float(net_row.get('network_rx', 0) or 0),
            "network_tx": float(net_row.get('network_tx', 0) or 0),
        }
        
        snapshots.append(snapshot)
    
    return snapshots


def create_normal_patterns_for_server(vector_db: NmonVectorDB, hostname: str, snapshots: list):
    """
    Analyze snapshots and create time-aware "normal" pattern baselines.
    Creates separate patterns for morning_peak, afternoon, night_quiet, and weekend
    periods so anomaly detection can compare against the right baseline.
    """
    print(f"  Creating time-aware normal patterns for {hostname}...")
    
    if not snapshots:
        print(f"  No snapshots found for {hostname}")
        return
    
    # ── Helper to compute average metrics from a list of snapshots ──
    metric_keys = [
        "cpu", "memory", "disk_busy", "network_rx", "network_tx",
        "cpu_wait", "swap_used", "disk_read", "disk_write",
    ]
    
    def _avg(subset):
        if not subset:
            return None
        return {k: sum(s[k] for s in subset) / len(subset) for k in metric_keys}
    
    # ── Classify snapshots by time-of-day period ──
    buckets = {
        "morning_peak": [],   # 06:00 – 11:59
        "afternoon":    [],   # 12:00 – 17:59
        "evening":      [],   # 18:00 – 22:59
        "night_quiet":  [],   # 23:00 – 05:59
        "weekend":      [],   # Saturday & Sunday (any hour)
    }
    
    for s in snapshots:
        ts = s["timestamp"]
        hour = ts.hour
        weekday = ts.weekday()  # 0=Monday … 6=Sunday
        
        if weekday >= 5:
            buckets["weekend"].append(s)
        elif 6 <= hour < 12:
            buckets["morning_peak"].append(s)
        elif 12 <= hour < 18:
            buckets["afternoon"].append(s)
        elif 18 <= hour < 23:
            buckets["evening"].append(s)
        else:
            buckets["night_quiet"].append(s)
    
    descriptions = {
        "morning_peak": f"Morning peak-hours baseline for {hostname} (06:00-12:00 weekdays). Typically higher CPU and network from business-hour workloads.",
        "afternoon":    f"Afternoon baseline for {hostname} (12:00-18:00 weekdays). Moderate steady-state activity.",
        "evening":      f"Evening baseline for {hostname} (18:00-23:00 weekdays). Trailing-off activity, lighter loads.",
        "night_quiet":  f"Night quiet-hours baseline for {hostname} (23:00-06:00 weekdays). Minimal user activity, only scheduled jobs.",
        "weekend":      f"Weekend baseline for {hostname} (Saturday-Sunday all hours). Lower user-driven load, batch maintenance windows possible.",
    }
    
    created = 0
    for period, subset in buckets.items():
        avg = _avg(subset)
        if avg is None:
            continue
        vector_db.store_normal_pattern(
            hostname=hostname,
            pattern_name=period,
            metrics=avg,
            description=descriptions[period],
        )
        created += 1
    
    # Also store an overall baseline for fallback matching
    overall = _avg(snapshots)
    if overall:
        vector_db.store_normal_pattern(
            hostname=hostname,
            pattern_name="baseline_overall",
            metrics=overall,
            description=f"Overall average baseline for {hostname} across all hours and days. Use as fallback when time-specific patterns are insufficient.",
        )
        created += 1
    
    print(f"  ✓ Created {created} time-aware normal patterns for {hostname}")


def create_sample_incidents(vector_db: NmonVectorDB):
    """
    Create a realistic incident knowledge base with 20 incidents covering
    diverse real-world server issues. Each incident has plausible metric
    signatures so vector similarity search matches correctly.
    """
    print("\nCreating realistic incident knowledge base (20 incidents)...")
    
    incidents = [
        # ── CPU-dominated issues ──
        {
            "id": "INC-2026-001",
            "hostname": "Sampleserver1",
            "type": "cpu_runaway_process",
            "description": "Single application process consumed 100% of one CPU core for 4 hours. Overall CPU averaged 92% while memory and disk stayed normal. Identified via 'top' showing one PID at 99.9%.",
            "metrics": {"cpu": 92, "memory": 48, "disk_busy": 12, "network_rx": 80, "network_tx": 60, "cpu_wait": 3, "swap_used": 5, "disk_read": 200, "disk_write": 100},
            "solution": "Identified runaway process with 'top -c'. Killed the process (kill -9 PID). Root cause was an infinite retry loop in application code triggered by a misconfigured endpoint.",
            "days_ago": 30,
        },
        {
            "id": "INC-2026-002",
            "hostname": "Sampleserver2",
            "type": "cpu_spike_cron_overlap",
            "description": "Three scheduled cron jobs overlapped at 02:00, each spawning heavy computation. CPU spiked to 95% for 40 minutes. Disk I/O moderately elevated from report generation.",
            "metrics": {"cpu": 95, "memory": 62, "disk_busy": 45, "network_rx": 50, "network_tx": 200, "cpu_wait": 8, "swap_used": 10, "disk_read": 3000, "disk_write": 5000},
            "solution": "Staggered cron schedules: moved jobs to 02:00, 02:30, and 03:00. Added 'flock' locks to prevent overlap. CPU peaks reduced to under 60%.",
            "days_ago": 25,
        },
        # ── I/O wait & disk issues ──
        {
            "id": "INC-2026-003",
            "hostname": "Sampleserver3",
            "type": "high_iowait_low_cpu",
            "description": "CPU user% stayed below 15% but iowait climbed to 45%. Applications became sluggish. Disk busy hit 98%. Caused by a filesystem check running on a degraded RAID array.",
            "metrics": {"cpu": 18, "memory": 55, "disk_busy": 98, "network_rx": 40, "network_tx": 30, "cpu_wait": 45, "swap_used": 8, "disk_read": 25000, "disk_write": 1000},
            "solution": "Identified degraded RAID with 'cat /proc/mdstat'. Replaced failed disk and rebuilt array. Scheduled fsck for maintenance window instead of on-boot.",
            "days_ago": 22,
        },
        {
            "id": "INC-2026-004",
            "hostname": "Sampleserver1",
            "type": "runaway_log_rotation",
            "description": "Logrotate ran on a 50GB log file without compression, generating massive sequential disk writes. Disk busy pegged at 95%, iowait at 30%. Other services timed out on disk I/O.",
            "metrics": {"cpu": 35, "memory": 50, "disk_busy": 95, "network_rx": 60, "network_tx": 40, "cpu_wait": 30, "swap_used": 5, "disk_read": 8000, "disk_write": 20000},
            "solution": "Fixed logrotate config to use 'compress' and 'delaycompress'. Set maxsize 500M with daily rotation. Added 'ionice -c3' wrapper for logrotate cron entry.",
            "days_ago": 20,
        },
        {
            "id": "INC-2026-005",
            "hostname": "Sampleserver4",
            "type": "disk_full_var_log",
            "description": "/var/log partition reached 100%. Applications failed to write logs and started crashing. Disk busy was low (no I/O possible). Errors in syslog about 'No space left on device'.",
            "metrics": {"cpu": 25, "memory": 55, "disk_busy": 8, "network_rx": 70, "network_tx": 50, "cpu_wait": 2, "swap_used": 12, "disk_read": 100, "disk_write": 5},
            "solution": "Cleared old logs with 'find /var/log -name \"*.gz\" -mtime +30 -delete'. Added logrotate rules for all applications. Set up disk usage alerting at 80%.",
            "days_ago": 18,
        },
        # ── Memory & swap issues ──
        {
            "id": "INC-2026-006",
            "hostname": "Sampleserver2",
            "type": "memory_slow_climb",
            "description": "Memory usage climbed from 45% to 92% over 72 hours. Swap usage gradually increased to 35%. No sudden spike — steady 0.6%/hour increase. Application had a slow memory leak.",
            "metrics": {"cpu": 40, "memory": 92, "disk_busy": 30, "network_rx": 150, "network_tx": 100, "cpu_wait": 10, "swap_used": 35, "disk_read": 1500, "disk_write": 800},
            "solution": "Identified leaking process using 'ps aux --sort=-%mem'. Restarted the application. Worked with dev team to fix the leak (unclosed database connections accumulating).",
            "days_ago": 15,
        },
        {
            "id": "INC-2026-007",
            "hostname": "Sampleserver3",
            "type": "swap_thrashing",
            "description": "System entered swap thrashing loop. Memory at 97%, swap oscillated between 60-80%. CPU wait spiked to 25% from paging I/O. Response times went from 200ms to 15s.",
            "metrics": {"cpu": 55, "memory": 97, "disk_busy": 70, "network_rx": 80, "network_tx": 60, "cpu_wait": 25, "swap_used": 72, "disk_read": 12000, "disk_write": 10000},
            "solution": "Emergency: killed largest non-critical process to free RAM. Long-term: increased RAM from 8GB to 16GB. Tuned vm.swappiness from 60 to 10.",
            "days_ago": 12,
        },
        {
            "id": "INC-2026-008",
            "hostname": "Sampleserver5",
            "type": "oom_killer_triggered",
            "description": "Kernel OOM killer terminated the main application process when physical RAM + swap were exhausted. Memory was at 99%, swap at 95%. System recovered after OOM kill but service was down for 8 minutes.",
            "metrics": {"cpu": 30, "memory": 99, "disk_busy": 50, "network_rx": 20, "network_tx": 15, "cpu_wait": 18, "swap_used": 95, "disk_read": 8000, "disk_write": 6000},
            "solution": "Configured systemd MemoryMax for the application. Added swap monitoring alert at 50%. Increased physical RAM. Set up auto-restart on OOM.",
            "days_ago": 10,
        },
        # ── Network issues ──
        {
            "id": "INC-2026-009",
            "hostname": "Sampleserver1",
            "type": "network_tx_spike_backup",
            "description": "Network TX spiked to 50 MB/s during nightly backup window. CPU stayed moderate (backup compression). Other services experienced network latency due to bandwidth saturation.",
            "metrics": {"cpu": 55, "memory": 60, "disk_busy": 65, "network_rx": 200, "network_tx": 50000, "cpu_wait": 12, "swap_used": 8, "disk_read": 15000, "disk_write": 500},
            "solution": "Applied 'tc' traffic shaping to limit backup bandwidth to 20MB/s. Moved backup window from 01:00 to 04:00. Switched to incremental backups to reduce data volume.",
            "days_ago": 8,
        },
        {
            "id": "INC-2026-010",
            "hostname": "Sampleserver4",
            "type": "network_rx_flood",
            "description": "Unexpected high inbound traffic (10x normal). Network RX at 8000 KB/s. CPU elevated from processing incoming connections. Appeared to be a misconfigured load balancer sending too much traffic.",
            "metrics": {"cpu": 75, "memory": 65, "disk_busy": 20, "network_rx": 8000, "network_tx": 3000, "cpu_wait": 5, "swap_used": 10, "disk_read": 500, "disk_write": 400},
            "solution": "Identified misconfigured load balancer health check flooding requests. Fixed LB config to reduce check frequency. Added connection rate limiting with iptables.",
            "days_ago": 6,
        },
        {
            "id": "INC-2026-011",
            "hostname": "Sampleserver5",
            "type": "network_interface_saturation",
            "description": "1 Gbps NIC reached 95% utilization during peak hours. Both RX and TX high. Packet drops observed in 'ifconfig' output. Application timeouts increased.",
            "metrics": {"cpu": 50, "memory": 58, "disk_busy": 25, "network_rx": 55000, "network_tx": 48000, "cpu_wait": 4, "swap_used": 6, "disk_read": 800, "disk_write": 600},
            "solution": "Upgraded to 10 Gbps NIC. Enabled TCP offloading. Implemented application-level caching to reduce network calls between services.",
            "days_ago": 4,
        },
        # ── Mixed / cross-metric issues ──
        {
            "id": "INC-2026-012",
            "hostname": "Sampleserver2",
            "type": "database_index_rebuild",
            "description": "Scheduled database index rebuild consumed heavy disk I/O and moderate CPU for 2 hours. Disk busy at 88%, disk writes extremely high. Query response times degraded during rebuild.",
            "metrics": {"cpu": 60, "memory": 72, "disk_busy": 88, "network_rx": 100, "network_tx": 80, "cpu_wait": 22, "swap_used": 15, "disk_read": 5000, "disk_write": 18000},
            "solution": "Moved index rebuild to weekend maintenance window. Used CONCURRENTLY option for index creation. Limited I/O priority of rebuild process with ionice.",
            "days_ago": 14,
        },
        {
            "id": "INC-2026-013",
            "hostname": "Sampleserver3",
            "type": "nfs_mount_stall",
            "description": "NFS mount became unresponsive. Processes accessing the mount entered 'D' (uninterruptible sleep) state. iowait spiked to 40% while local disk was idle. Load average climbed to 50+.",
            "metrics": {"cpu": 12, "memory": 60, "disk_busy": 5, "network_rx": 30, "network_tx": 20, "cpu_wait": 40, "swap_used": 10, "disk_read": 50, "disk_write": 30},
            "solution": "Identified stale NFS mount with 'mount | grep nfs'. NFS server had crashed. Remounted with 'soft,timeo=30' options. Added NFS server monitoring.",
            "days_ago": 11,
        },
        {
            "id": "INC-2026-014",
            "hostname": "Sampleserver1",
            "type": "fork_bomb_process_explosion",
            "description": "User script accidentally created a fork bomb. Process count went from 200 to 10000+ in seconds. CPU and memory both spiked. System became unresponsive. Had to hard reboot.",
            "metrics": {"cpu": 99, "memory": 95, "disk_busy": 15, "network_rx": 10, "network_tx": 10, "cpu_wait": 5, "swap_used": 60, "disk_read": 300, "disk_write": 200},
            "solution": "Set ulimit -u 1024 for non-root users. Added /etc/security/limits.conf entries: '* hard nproc 2048'. Enabled cgroup process limits for application users.",
            "days_ago": 28,
        },
        {
            "id": "INC-2026-015",
            "hostname": "Sampleserver4",
            "type": "ssl_cert_renewal_storm",
            "description": "Hundreds of SSL certificates renewed simultaneously, causing CPU spike from cryptographic operations. CPU at 88%, mostly user-space. Memory and disk normal.",
            "metrics": {"cpu": 88, "memory": 52, "disk_busy": 18, "network_rx": 500, "network_tx": 400, "cpu_wait": 3, "swap_used": 5, "disk_read": 600, "disk_write": 500},
            "solution": "Staggered certificate renewals using randomized cron offsets. Implemented certificate renewal queue with max 10 concurrent renewals.",
            "days_ago": 9,
        },
        {
            "id": "INC-2026-016",
            "hostname": "Sampleserver5",
            "type": "zombie_process_accumulation",
            "description": "Parent process not reaping child processes. Zombie count grew to 500+ over a week. Did not directly affect CPU/memory but exhausted PID space. New process creation started failing.",
            "metrics": {"cpu": 35, "memory": 55, "disk_busy": 20, "network_rx": 100, "network_tx": 80, "cpu_wait": 5, "swap_used": 8, "disk_read": 400, "disk_write": 300},
            "solution": "Identified zombie parent with 'ps aux | grep Z'. Fixed application to properly wait() on child processes. Restarted parent process to clear existing zombies.",
            "days_ago": 7,
        },
        {
            "id": "INC-2026-017",
            "hostname": "Sampleserver2",
            "type": "high_cpu_steal_virtualization",
            "description": "CPU steal time averaged 25% on this VM. User-space CPU was only 30% but total CPU showed 55%. Performance degraded because hypervisor was overcommitted. Confirmed with 'mpstat' showing %steal.",
            "metrics": {"cpu": 55, "memory": 50, "disk_busy": 22, "network_rx": 120, "network_tx": 90, "cpu_wait": 8, "swap_used": 10, "disk_read": 600, "disk_write": 400},
            "solution": "Migrated VM to less loaded hypervisor host. Worked with infrastructure team to reduce CPU overcommit ratio from 4:1 to 2:1 on the host.",
            "days_ago": 19,
        },
        {
            "id": "INC-2026-018",
            "hostname": "Sampleserver3",
            "type": "memory_cache_not_released",
            "description": "Linux filesystem cache consumed 85% of RAM. 'free -m' showed low 'available' but high 'buff/cache'. Application started using swap despite cache being reclaimable. Misread as memory leak initially.",
            "metrics": {"cpu": 30, "memory": 88, "disk_busy": 15, "network_rx": 80, "network_tx": 60, "cpu_wait": 5, "swap_used": 20, "disk_read": 200, "disk_write": 150},
            "solution": "Verified cache was reclaimable with 'cat /proc/meminfo'. Dropped caches temporarily with 'echo 3 > /proc/sys/vm/drop_caches'. Tuned vm.vfs_cache_pressure to 150.",
            "days_ago": 16,
        },
        {
            "id": "INC-2026-019",
            "hostname": "Sampleserver4",
            "type": "disk_write_burst_application_dump",
            "description": "Application triggered a heap dump on OutOfMemory, writing a 12GB file to disk. Disk writes spiked to 500 MB/s for 25 seconds. Other disk I/O was blocked during the burst.",
            "metrics": {"cpu": 45, "memory": 98, "disk_busy": 100, "network_rx": 50, "network_tx": 40, "cpu_wait": 35, "swap_used": 45, "disk_read": 200, "disk_write": 50000},
            "solution": "Configured heap dump to a separate partition with dedicated I/O. Set HeapDumpPath to /tmp/dumps/ on fast SSD. Added disk I/O alerting threshold at 90% busy.",
            "days_ago": 5,
        },
        {
            "id": "INC-2026-020",
            "hostname": "Sampleserver5",
            "type": "cpu_memory_gradual_degradation",
            "description": "Both CPU and memory slowly climbed over 5 days. CPU went from 25% to 70%, memory from 40% to 82%. No single spike — steady degradation. Turned out to be a growing request queue with no timeout.",
            "metrics": {"cpu": 70, "memory": 82, "disk_busy": 35, "network_rx": 300, "network_tx": 250, "cpu_wait": 10, "swap_used": 25, "disk_read": 1200, "disk_write": 900},
            "solution": "Added request queue timeout of 30 seconds. Implemented circuit breaker pattern. Configured auto-scaling threshold at CPU 60%. Queue depth dropped from 5000 to under 100.",
            "days_ago": 3,
        },
    ]
    
    for inc in incidents:
        vector_db.store_incident(
            incident_id=inc["id"],
            hostname=inc["hostname"],
            incident_type=inc["type"],
            description=inc["description"],
            symptoms_metrics=inc["metrics"],
            solution=inc["solution"],
            occurred_at=datetime.now() - timedelta(days=inc["days_ago"]),
        )
    
    print(f"✓ Created {len(incidents)} realistic incidents in knowledge base")


def main():
    """Main execution function."""
    print("=" * 80)
    print("ServerSense AI Vector Database Population Script")
    print("=" * 80)
    
    # Initialize Vector DB
    print("\n1. Initializing Vector Database...")
    vector_db = NmonVectorDB()
    
    # Connect to TimescaleDB
    print("\n2. Connecting to TimescaleDB...")
    conn = get_db_connection()
    cursor = conn.cursor(cursor_factory=RealDictCursor)
    
    servers = ["Sampleserver1", "Sampleserver2", "Sampleserver3", "Sampleserver4", "Sampleserver5"]
    
    # Populate performance snapshots and normal patterns
    for hostname in servers:
        print(f"\n3. Processing {hostname}...")
        
        # Fetch data
        print(f"  Fetching performance snapshots...")
        snapshots = fetch_performance_snapshots(cursor, hostname, hours_back=168)  # 1 week
        print(f"  ✓ Found {len(snapshots)} snapshots")
        
        # Store snapshots in vector DB (every hour for dense similarity matching)
        print(f"  Storing snapshots in Vector DB...")
        stored_count = 0
        for i, snapshot in enumerate(snapshots):
            metrics = {k: v for k, v in snapshot.items() if k not in ['timestamp', 'hostname']}
            
            # Determine workload type based on metrics
            workload_type = "normal"
            if snapshot['cpu'] > 70:
                workload_type = "high_cpu"
            elif snapshot['memory'] > 80:
                workload_type = "high_memory"
            elif snapshot['disk_busy'] > 70:
                workload_type = "high_disk_io"
            elif snapshot['network_rx'] > 1000:
                workload_type = "high_network"
            
            vector_db.store_performance_snapshot(
                hostname=snapshot['hostname'],
                timestamp=snapshot['timestamp'],
                metrics=metrics,
                metadata={"workload_type": workload_type}
            )
            stored_count += 1
        
        print(f"  ✓ Stored {stored_count} snapshots")
        
        # Create normal patterns
        create_normal_patterns_for_server(vector_db, hostname, snapshots)
    
    # Create incident knowledge base
    print("\n4. Creating Incident Knowledge Base...")
    create_sample_incidents(vector_db)
    
    # Display statistics
    print("\n" + "=" * 80)
    print("VECTOR DATABASE POPULATION COMPLETE")
    print("=" * 80)
    stats = vector_db.get_collection_stats()
    print(f"\nStatistics:")
    print(f"  Performance Snapshots: {stats['performance_snapshots']}")
    print(f"  Normal Patterns: {stats['normal_patterns']}")
    print(f"  Incidents: {stats['incidents']}")
    print(f"  Last Updated: {stats['last_updated']}")
    print("\n✅ Vector DB is ready for anomaly detection and pattern matching!")
    
    cursor.close()
    conn.close()


if __name__ == "__main__":
    main()
