"""Repopulate just the incident collection with realistic data"""
import os, sys
os.environ['ANONYMIZED_TELEMETRY'] = 'False'
sys.path.insert(0, os.path.join(os.path.dirname(__file__), '..'))

from vector_db_service import NmonVectorDB
from datetime import datetime

vdb = NmonVectorDB()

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

for inc in incidents:
    vdb.store_incident(
        incident_id=inc['incident_id'],
        hostname=inc['hostname'],
        incident_type=inc['incident_type'],
        description=inc['description'],
        symptoms_metrics=inc['metrics'],
        solution=inc['solution'],
        occurred_at=inc['occurred_at']
    )
    print(f"  Stored: {inc['incident_id']} ({inc['hostname']} - {inc['incident_type']})")

stats = vdb.get_collection_stats()
print(f"\nDone! Incidents: {stats['incidents']}, Performance: {stats['performance_snapshots']}, Normal: {stats['normal_patterns']}")
