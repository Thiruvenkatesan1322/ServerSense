import psycopg2
from psycopg2.extras import execute_values
from datetime import datetime, timedelta
import re
from typing import Dict, List, Tuple
import os

class NmonParser:
    def __init__(self, db_config: Dict[str, str]):
        """Initialize the ServerSense AI parser with database configuration."""
        self.db_config = db_config
        self.conn = None
        self.cursor = None
        
    def connect_db(self):
        """Connect to PostgreSQL/TimescaleDB."""
        try:
            self.conn = psycopg2.connect(
                host=self.db_config['host'],
                port=self.db_config['port'],
                database=self.db_config['database'],
                user=self.db_config['user'],
                password=self.db_config['password']

                
            )
            self.cursor = self.conn.cursor()
            print("Connected to database successfully")
        except Exception as e:
            print(f"Error connecting to database: {e}")
            raise
    
    def create_tables(self):
        """Create tables for storing server performance data."""
        
        # CPU metrics table
        self.cursor.execute("""
            CREATE TABLE IF NOT EXISTS nmon_cpu (
                time TIMESTAMPTZ NOT NULL,
                hostname VARCHAR(100),
                cpu_id VARCHAR(20),
                user_pct FLOAT,
                sys_pct FLOAT,
                wait_pct FLOAT,
                idle_pct FLOAT
            );
        """)
        
        # Memory metrics table
        self.cursor.execute("""
            CREATE TABLE IF NOT EXISTS nmon_memory (
                time TIMESTAMPTZ NOT NULL,
                hostname VARCHAR(100),
                memtotal FLOAT,
                memfree FLOAT,
                memshared FLOAT,
                cached FLOAT,
                active FLOAT,
                buffers FLOAT,
                swaptotal FLOAT,
                swapfree FLOAT,
                swapcached FLOAT
            );
        """)
        
        # Disk metrics table
        self.cursor.execute("""
            CREATE TABLE IF NOT EXISTS nmon_disk (
                time TIMESTAMPTZ NOT NULL,
                hostname VARCHAR(100),
                disk_name VARCHAR(50),
                busy_pct FLOAT,
                read_kbs FLOAT,
                write_kbs FLOAT,
                xfer_ps FLOAT
            );
        """)
        
        # Network metrics table
        self.cursor.execute("""
            CREATE TABLE IF NOT EXISTS nmon_network (
                time TIMESTAMPTZ NOT NULL,
                hostname VARCHAR(100),
                interface VARCHAR(50),
                read_kbs FLOAT,
                write_kbs FLOAT,
                read_packets FLOAT,
                write_packets FLOAT
            );
        """)
        
        # ============== ANALYTICS TABLES ==============
        
        # CPU Analytics - Hourly aggregates
        self.cursor.execute("""
            CREATE TABLE IF NOT EXISTS nmon_cpu_analytics (
                time TIMESTAMPTZ NOT NULL,
                hostname VARCHAR(100),
                avg_user_pct FLOAT,
                avg_sys_pct FLOAT,
                avg_wait_pct FLOAT,
                avg_idle_pct FLOAT,
                max_user_pct FLOAT,
                max_sys_pct FLOAT,
                max_wait_pct FLOAT,
                min_idle_pct FLOAT,
                cpu_saturation_events INT,
                high_wait_events INT
            );
        """)
        
        # Memory Analytics - Hourly aggregates
        self.cursor.execute("""
            CREATE TABLE IF NOT EXISTS nmon_memory_analytics (
                time TIMESTAMPTZ NOT NULL,
                hostname VARCHAR(100),
                avg_mem_used_pct FLOAT,
                max_mem_used_pct FLOAT,
                avg_mem_free_mb FLOAT,
                min_mem_free_mb FLOAT,
                avg_swap_used_pct FLOAT,
                max_swap_used_pct FLOAT,
                memory_pressure_events INT,
                swap_activity_events INT
            );
        """)
        
        # Disk Analytics - Hourly aggregates per disk
        self.cursor.execute("""
            CREATE TABLE IF NOT EXISTS nmon_disk_analytics (
                time TIMESTAMPTZ NOT NULL,
                hostname VARCHAR(100),
                disk_name VARCHAR(50),
                avg_busy_pct FLOAT,
                max_busy_pct FLOAT,
                total_read_mb FLOAT,
                total_write_mb FLOAT,
                avg_read_kbs FLOAT,
                avg_write_kbs FLOAT,
                max_read_kbs FLOAT,
                max_write_kbs FLOAT,
                high_utilization_events INT
            );
        """)
        
        # Network Analytics - Hourly aggregates per interface
        self.cursor.execute("""
            CREATE TABLE IF NOT EXISTS nmon_network_analytics (
                time TIMESTAMPTZ NOT NULL,
                hostname VARCHAR(100),
                interface VARCHAR(50),
                total_rx_mb FLOAT,
                total_tx_mb FLOAT,
                avg_rx_kbs FLOAT,
                avg_tx_kbs FLOAT,
                max_rx_kbs FLOAT,
                max_tx_kbs FLOAT,
                avg_rx_packets FLOAT,
                avg_tx_packets FLOAT,
                traffic_spike_events INT
            );
        """)
        
        # Daily Summary - Overall system health
        self.cursor.execute("""
            CREATE TABLE IF NOT EXISTS nmon_daily_summary (
                date DATE NOT NULL,
                hostname VARCHAR(100),
                avg_cpu_utilization FLOAT,
                peak_cpu_utilization FLOAT,
                peak_cpu_time TIMESTAMPTZ,
                avg_memory_used_pct FLOAT,
                peak_memory_used_pct FLOAT,
                avg_swap_used_pct FLOAT,
                total_disk_read_gb FLOAT,
                total_disk_write_gb FLOAT,
                total_network_rx_gb FLOAT,
                total_network_tx_gb FLOAT,
                cpu_saturation_count INT,
                memory_pressure_count INT,
                disk_bottleneck_count INT,
                utilization_category VARCHAR(20),
                PRIMARY KEY (date, hostname)
            );
        """)
        
        # Capacity Planning Insights
        self.cursor.execute("""
            CREATE TABLE IF NOT EXISTS nmon_capacity_insights (
                hostname VARCHAR(100),
                metric_type VARCHAR(50),
                current_avg FLOAT,
                current_peak FLOAT,
                trend_7day FLOAT,
                trend_30day FLOAT,
                projected_90day FLOAT,
                recommendation TEXT,
                last_updated TIMESTAMPTZ,
                PRIMARY KEY (hostname, metric_type)
            );
        """)
        
        # Create hypertables for TimescaleDB
        try:
            self.cursor.execute("""
                SELECT create_hypertable('nmon_cpu', 'time', 
                    if_not_exists => TRUE, 
                    chunk_time_interval => INTERVAL '1 day');
            """)
            
            self.cursor.execute("""
                SELECT create_hypertable('nmon_memory', 'time', 
                    if_not_exists => TRUE, 
                    chunk_time_interval => INTERVAL '1 day');
            """)
            
            self.cursor.execute("""
                SELECT create_hypertable('nmon_disk', 'time', 
                    if_not_exists => TRUE, 
                    chunk_time_interval => INTERVAL '1 day');
            """)
            
            self.cursor.execute("""
                SELECT create_hypertable('nmon_network', 'time', 
                    if_not_exists => TRUE, 
                    chunk_time_interval => INTERVAL '1 day');
            """)
            
            self.cursor.execute("""
                SELECT create_hypertable('nmon_cpu_analytics', 'time', 
                    if_not_exists => TRUE, 
                    chunk_time_interval => INTERVAL '1 day');
            """)
            
            self.cursor.execute("""
                SELECT create_hypertable('nmon_memory_analytics', 'time', 
                    if_not_exists => TRUE, 
                    chunk_time_interval => INTERVAL '1 day');
            """)
            
            self.cursor.execute("""
                SELECT create_hypertable('nmon_disk_analytics', 'time', 
                    if_not_exists => TRUE, 
                    chunk_time_interval => INTERVAL '1 day');
            """)
            
            self.cursor.execute("""
                SELECT create_hypertable('nmon_network_analytics', 'time', 
                    if_not_exists => TRUE, 
                    chunk_time_interval => INTERVAL '1 day');
            """)
            
            print("TimescaleDB hypertables created successfully")
        except Exception as e:
            # Tables might already be hypertables
            print(f"Note: {e}")
        
        self.conn.commit()
        print("Tables created successfully")
    
    def parse_nmon_file(self, filepath: str):
        """Parse NMON file and extract metadata and metrics."""
        
        metadata = {}
        snapshots = {}
        timestamps = {}
        headers = {}
        
        with open(filepath, 'r') as f:
            for line in f:
                line = line.strip()
                if not line:
                    continue
                    
                parts = line.split(',')
                tag = parts[0]
                
                # Parse metadata (AAA lines)
                if tag == 'AAA':
                    key = parts[1]
                    value = parts[2] if len(parts) > 2 else ''
                    metadata[key] = value
                
                # Parse ZZZZ timestamp lines
                elif tag == 'ZZZZ':
                    snapshot_id = parts[1]
                    time_str = parts[2]
                    date_str = parts[3]
                    # Parse datetime: HH:MM:SS DD-MMM-YYYY
                    timestamp = datetime.strptime(f"{date_str} {time_str}", "%d-%b-%Y %H:%M:%S")
                    timestamps[snapshot_id] = timestamp
                
                # Parse metric headers (CPU001, MEM, etc.)
                elif tag.startswith(('CPU', 'MEM', 'DISK', 'NET', 'PROC')):
                    # Check if this is a header line (contains column names)
                    if any(col in line for col in ['User%', 'Memory MB', 'Disk %', 'Network']):
                        headers[tag] = parts[2:]  # Store column names
                    # This is a data line with snapshot ID (T0001, etc.)
                    elif parts[1].startswith('T'):
                        snapshot_id = parts[1]
                        if snapshot_id not in snapshots:
                            snapshots[snapshot_id] = {}
                        if tag not in snapshots[snapshot_id]:
                            snapshots[snapshot_id][tag] = []
                        snapshots[snapshot_id][tag] = parts[2:]
        
        return metadata, headers, snapshots, timestamps
    
    def calculate_timestamps(self, metadata: Dict, snapshots: Dict, zzzz_timestamps: Dict) -> Dict:
        """Calculate timestamps for snapshots based on metadata."""
        
        # If we have ZZZZ timestamps, use them
        if zzzz_timestamps:
            return zzzz_timestamps
        
        # Otherwise calculate from base date
        # For this case, use today as specified
        base_date = datetime.now().replace(hour=0, minute=0, second=0, microsecond=0)
        interval = int(metadata.get('interval', 60))
        
        timestamps = {}
        snapshot_ids = sorted([k for k in snapshots.keys() if k.startswith('T')])
        
        for idx, snap_id in enumerate(snapshot_ids):
            timestamps[snap_id] = base_date + timedelta(seconds=idx * interval)
        
        return timestamps
    
    def insert_cpu_metrics(self, hostname: str, timestamps: Dict, snapshots: Dict, headers: Dict):
        """Insert CPU metrics into database."""
        
        cpu_data = []
        
        for snapshot_id, timestamp in timestamps.items():
            if snapshot_id not in snapshots:
                continue
                
            snapshot_data = snapshots[snapshot_id]
            
            # CPU_ALL data
            if 'CPU_ALL' in snapshot_data:
                values = snapshot_data['CPU_ALL']
                if len(values) >= 4:
                    cpu_data.append((
                        timestamp, hostname, 'CPU_ALL',
                        float(values[0]) if values[0] else 0,  # user%
                        float(values[1]) if values[1] else 0,  # sys%
                        float(values[2]) if values[2] else 0,  # wait%
                        float(values[3]) if values[3] else 0   # idle%
                    ))
            
            # Individual CPU data
            for cpu_tag in [k for k in snapshot_data.keys() if k.startswith('CPU') and k != 'CPU_ALL']:
                values = snapshot_data[cpu_tag]
                if len(values) >= 4:
                    cpu_data.append((
                        timestamp, hostname, cpu_tag,
                        float(values[0]) if values[0] else 0,
                        float(values[1]) if values[1] else 0,
                        float(values[2]) if values[2] else 0,
                        float(values[3]) if values[3] else 0
                    ))
        
        if cpu_data:
            execute_values(
                self.cursor,
                "INSERT INTO nmon_cpu (time, hostname, cpu_id, user_pct, sys_pct, wait_pct, idle_pct) VALUES %s",
                cpu_data
            )
            print(f"Inserted {len(cpu_data)} CPU records")
    
    def insert_memory_metrics(self, hostname: str, timestamps: Dict, snapshots: Dict, headers: Dict):
        """Insert memory metrics into database."""
        
        mem_data = []
        
        for snapshot_id, timestamp in timestamps.items():
            if snapshot_id not in snapshots:
                continue
                
            snapshot_data = snapshots[snapshot_id]
            
            if 'MEM' in snapshot_data:
                values = snapshot_data['MEM']
                # MEM format: memtotal, hightotal, lowtotal, swaptotal, memfree, highfree, lowfree, 
                #             swapfree, memshared, cached, active, bigfree, buffers, swapcached, inactive
                if len(values) >= 14:
                    mem_data.append((
                        timestamp, hostname,
                        float(values[0]) if values[0] else 0,   # memtotal
                        float(values[4]) if values[4] else 0,   # memfree
                        float(values[8]) if values[8] else 0,   # memshared
                        float(values[9]) if values[9] else 0,   # cached
                        float(values[10]) if values[10] else 0, # active
                        float(values[12]) if values[12] else 0, # buffers
                        float(values[3]) if values[3] else 0,   # swaptotal
                        float(values[7]) if values[7] else 0,   # swapfree
                        float(values[13]) if values[13] else 0  # swapcached
                    ))
        
        if mem_data:
            execute_values(
                self.cursor,
                """INSERT INTO nmon_memory (time, hostname, memtotal, memfree, memshared, 
                   cached, active, buffers, swaptotal, swapfree, swapcached) VALUES %s""",
                mem_data
            )
            print(f"Inserted {len(mem_data)} memory records")
    
    def insert_disk_metrics(self, hostname: str, timestamps: Dict, snapshots: Dict, headers: Dict):
        """Insert disk metrics into database."""
        
        disk_data = []
        
        # Get disk names from headers
        disk_names = headers.get('DISKBUSY', [])
        
        for snapshot_id, timestamp in timestamps.items():
            if snapshot_id not in snapshots:
                continue
                
            snapshot_data = snapshots[snapshot_id]
            
            # Get metrics for each disk
            busy_values = snapshot_data.get('DISKBUSY', [])
            read_values = snapshot_data.get('DISKREAD', [])
            write_values = snapshot_data.get('DISKWRITE', [])
            xfer_values = snapshot_data.get('DISKXFER', [])
            
            for idx, disk_name in enumerate(disk_names):
                if disk_name and idx < len(busy_values):
                    disk_data.append((
                        timestamp, hostname, disk_name,
                        float(busy_values[idx]) if idx < len(busy_values) and busy_values[idx] else 0,
                        float(read_values[idx]) if idx < len(read_values) and read_values[idx] else 0,
                        float(write_values[idx]) if idx < len(write_values) and write_values[idx] else 0,
                        float(xfer_values[idx]) if idx < len(xfer_values) and xfer_values[idx] else 0
                    ))
        
        if disk_data:
            execute_values(
                self.cursor,
                """INSERT INTO nmon_disk (time, hostname, disk_name, busy_pct, 
                   read_kbs, write_kbs, xfer_ps) VALUES %s""",
                disk_data
            )
            print(f"Inserted {len(disk_data)} disk records")
    
    def insert_network_metrics(self, hostname: str, timestamps: Dict, snapshots: Dict, headers: Dict):
        """Insert network metrics into database."""
        
        net_data = []
        
        # Parse network headers to get interface names
        net_headers = headers.get('NET', [])
        packet_headers = headers.get('NETPACKET', [])
        
        # Extract interface names from headers (format: eth0-read-KB/s, eth0-write-KB/s)
        interfaces = set()
        for header in net_headers:
            match = re.match(r'([^-]+)-(read|write)-KB/s', header)
            if match:
                interfaces.add(match.group(1))
        
        interfaces = sorted(interfaces)
        
        for snapshot_id, timestamp in timestamps.items():
            if snapshot_id not in snapshots:
                continue
                
            snapshot_data = snapshots[snapshot_id]
            
            net_values = snapshot_data.get('NET', [])
            packet_values = snapshot_data.get('NETPACKET', [])
            
            # Process each interface
            for iface in interfaces:
                # Find column indices for this interface
                read_idx = next((i for i, h in enumerate(net_headers) if h == f'{iface}-read-KB/s'), -1)
                write_idx = next((i for i, h in enumerate(net_headers) if h == f'{iface}-write-KB/s'), -1)
                read_pkt_idx = next((i for i, h in enumerate(packet_headers) if h == f'{iface}-read/s'), -1)
                write_pkt_idx = next((i for i, h in enumerate(packet_headers) if h == f'{iface}-write/s'), -1)
                
                net_data.append((
                    timestamp, hostname, iface,
                    float(net_values[read_idx]) if read_idx >= 0 and read_idx < len(net_values) and net_values[read_idx] else 0,
                    float(net_values[write_idx]) if write_idx >= 0 and write_idx < len(net_values) and net_values[write_idx] else 0,
                    float(packet_values[read_pkt_idx]) if read_pkt_idx >= 0 and read_pkt_idx < len(packet_values) and packet_values[read_pkt_idx] else 0,
                    float(packet_values[write_pkt_idx]) if write_pkt_idx >= 0 and write_pkt_idx < len(packet_values) and packet_values[write_pkt_idx] else 0
                ))
        
        if net_data:
            execute_values(
                self.cursor,
                """INSERT INTO nmon_network (time, hostname, interface, read_kbs, 
                   write_kbs, read_packets, write_packets) VALUES %s""",
                net_data
            )
            print(f"Inserted {len(net_data)} network records")
    
    def calculate_cpu_analytics(self, hostname: str):
        """Calculate CPU analytics from raw data."""
        print("Calculating CPU analytics...")
        
        self.cursor.execute("""
            INSERT INTO nmon_cpu_analytics (
                time, hostname, avg_user_pct, avg_sys_pct, avg_wait_pct, avg_idle_pct,
                max_user_pct, max_sys_pct, max_wait_pct, min_idle_pct,
                cpu_saturation_events, high_wait_events
            )
            SELECT 
                time_bucket('1 hour', time) AS hour,
                hostname,
                AVG(user_pct) AS avg_user_pct,
                AVG(sys_pct) AS avg_sys_pct,
                AVG(wait_pct) AS avg_wait_pct,
                AVG(idle_pct) AS avg_idle_pct,
                MAX(user_pct) AS max_user_pct,
                MAX(sys_pct) AS max_sys_pct,
                MAX(wait_pct) AS max_wait_pct,
                MIN(idle_pct) AS min_idle_pct,
                COUNT(*) FILTER (WHERE idle_pct < 10) AS cpu_saturation_events,
                COUNT(*) FILTER (WHERE wait_pct > 20) AS high_wait_events
            FROM nmon_cpu
            WHERE cpu_id = 'CPU_ALL' AND hostname = %s
            GROUP BY hour, hostname
            ON CONFLICT DO NOTHING;
        """, (hostname,))
        
        rows = self.cursor.rowcount
        print(f"  ✓ Calculated {rows} hourly CPU analytics records")
    
    def calculate_memory_analytics(self, hostname: str):
        """Calculate memory analytics from raw data."""
        print("Calculating memory analytics...")
        
        self.cursor.execute("""
            INSERT INTO nmon_memory_analytics (
                time, hostname, avg_mem_used_pct, max_mem_used_pct,
                avg_mem_free_mb, min_mem_free_mb, avg_swap_used_pct, max_swap_used_pct,
                memory_pressure_events, swap_activity_events
            )
            SELECT 
                time_bucket('1 hour', time) AS hour,
                hostname,
                AVG(CASE WHEN memtotal > 0 THEN ((memtotal - memfree) / memtotal * 100) ELSE 0 END) AS avg_mem_used_pct,
                MAX(CASE WHEN memtotal > 0 THEN ((memtotal - memfree) / memtotal * 100) ELSE 0 END) AS max_mem_used_pct,
                AVG(memfree) AS avg_mem_free_mb,
                MIN(memfree) AS min_mem_free_mb,
                AVG(CASE WHEN swaptotal > 0 THEN ((swaptotal - swapfree) / swaptotal * 100) ELSE 0 END) AS avg_swap_used_pct,
                MAX(CASE WHEN swaptotal > 0 THEN ((swaptotal - swapfree) / swaptotal * 100) ELSE 0 END) AS max_swap_used_pct,
                COUNT(*) FILTER (WHERE memtotal > 0 AND ((memtotal - memfree) / memtotal * 100) > 90) AS memory_pressure_events,
                COUNT(*) FILTER (WHERE swaptotal > 0 AND ((swaptotal - swapfree) / swaptotal * 100) > 10) AS swap_activity_events
            FROM nmon_memory
            WHERE hostname = %s
            GROUP BY hour, hostname
            ON CONFLICT DO NOTHING;
        """, (hostname,))
        
        rows = self.cursor.rowcount
        print(f"  ✓ Calculated {rows} hourly memory analytics records")
    
    def calculate_disk_analytics(self, hostname: str):
        """Calculate disk analytics from raw data."""
        print("Calculating disk analytics...")
        
        self.cursor.execute("""
            INSERT INTO nmon_disk_analytics (
                time, hostname, disk_name, avg_busy_pct, max_busy_pct,
                total_read_mb, total_write_mb, avg_read_kbs, avg_write_kbs,
                max_read_kbs, max_write_kbs, high_utilization_events
            )
            SELECT 
                time_bucket('1 hour', time) AS hour,
                hostname,
                disk_name,
                AVG(busy_pct) AS avg_busy_pct,
                MAX(busy_pct) AS max_busy_pct,
                SUM(read_kbs * 60) / 1024 AS total_read_mb,
                SUM(write_kbs * 60) / 1024 AS total_write_mb,
                AVG(read_kbs) AS avg_read_kbs,
                AVG(write_kbs) AS avg_write_kbs,
                MAX(read_kbs) AS max_read_kbs,
                MAX(write_kbs) AS max_write_kbs,
                COUNT(*) FILTER (WHERE busy_pct > 80) AS high_utilization_events
            FROM nmon_disk
            WHERE hostname = %s 
                AND disk_name NOT IN ('fd0', 'sr0')
            GROUP BY hour, hostname, disk_name
            ON CONFLICT DO NOTHING;
        """, (hostname,))
        
        rows = self.cursor.rowcount
        print(f"  ✓ Calculated {rows} hourly disk analytics records")
    
    def calculate_network_analytics(self, hostname: str):
        """Calculate network analytics from raw data."""
        print("Calculating network analytics...")
        
        self.cursor.execute("""
            INSERT INTO nmon_network_analytics (
                time, hostname, interface, total_rx_mb, total_tx_mb,
                avg_rx_kbs, avg_tx_kbs, max_rx_kbs, max_tx_kbs,
                avg_rx_packets, avg_tx_packets, traffic_spike_events
            )
            SELECT 
                time_bucket('1 hour', time) AS hour,
                hostname,
                interface,
                SUM(read_kbs * 60) / 1024 AS total_rx_mb,
                SUM(write_kbs * 60) / 1024 AS total_tx_mb,
                AVG(read_kbs) AS avg_rx_kbs,
                AVG(write_kbs) AS avg_tx_kbs,
                MAX(read_kbs) AS max_rx_kbs,
                MAX(write_kbs) AS max_tx_kbs,
                AVG(read_packets) AS avg_rx_packets,
                AVG(write_packets) AS avg_tx_packets,
                COUNT(*) FILTER (WHERE (read_kbs + write_kbs) > 
                    (SELECT AVG(read_kbs + write_kbs) * 3 FROM nmon_network 
                     WHERE hostname = n.hostname AND interface = n.interface)) AS traffic_spike_events
            FROM nmon_network n
            WHERE hostname = %s
            GROUP BY hour, hostname, interface
            ON CONFLICT DO NOTHING;
        """, (hostname,))
        
        rows = self.cursor.rowcount
        print(f"  ✓ Calculated {rows} hourly network analytics records")
    
    def calculate_daily_summary(self, hostname: str):
        """Calculate daily summary from raw data."""
        print("Calculating daily summary...")
        
        self.cursor.execute("""
            INSERT INTO nmon_daily_summary (
                date, hostname, avg_cpu_utilization, peak_cpu_utilization, peak_cpu_time,
                avg_memory_used_pct, peak_memory_used_pct, avg_swap_used_pct,
                total_disk_read_gb, total_disk_write_gb,
                total_network_rx_gb, total_network_tx_gb,
                cpu_saturation_count, memory_pressure_count, disk_bottleneck_count,
                utilization_category
            )
            WITH cpu_data AS (
                SELECT 
                    DATE(time) AS date,
                    hostname,
                    AVG(100 - idle_pct) AS avg_cpu_util,
                    MAX(100 - idle_pct) AS peak_cpu_util,
                    (ARRAY_AGG(time ORDER BY (100 - idle_pct) DESC))[1] AS peak_time,
                    COUNT(*) FILTER (WHERE idle_pct < 10) AS saturation_count
                FROM nmon_cpu
                WHERE cpu_id = 'CPU_ALL' AND hostname = %s
                GROUP BY DATE(time), hostname
            ),
            mem_data AS (
                SELECT 
                    DATE(time) AS date,
                    hostname,
                    AVG(CASE WHEN memtotal > 0 THEN ((memtotal - memfree) / memtotal * 100) ELSE 0 END) AS avg_mem_pct,
                    MAX(CASE WHEN memtotal > 0 THEN ((memtotal - memfree) / memtotal * 100) ELSE 0 END) AS peak_mem_pct,
                    AVG(CASE WHEN swaptotal > 0 THEN ((swaptotal - swapfree) / swaptotal * 100) ELSE 0 END) AS avg_swap_pct,
                    COUNT(*) FILTER (WHERE memtotal > 0 AND ((memtotal - memfree) / memtotal * 100) > 90) AS pressure_count
                FROM nmon_memory
                WHERE hostname = %s
                GROUP BY DATE(time), hostname
            ),
            disk_data AS (
                SELECT 
                    DATE(time) AS date,
                    hostname,
                    SUM(read_kbs * 60) / 1024 / 1024 AS total_read_gb,
                    SUM(write_kbs * 60) / 1024 / 1024 AS total_write_gb,
                    COUNT(*) FILTER (WHERE busy_pct > 80) AS bottleneck_count
                FROM nmon_disk
                WHERE hostname = %s
                GROUP BY DATE(time), hostname
            ),
            net_data AS (
                SELECT 
                    DATE(time) AS date,
                    hostname,
                    SUM(read_kbs * 60) / 1024 / 1024 AS total_rx_gb,
                    SUM(write_kbs * 60) / 1024 / 1024 AS total_tx_gb
                FROM nmon_network
                WHERE hostname = %s
                GROUP BY DATE(time), hostname
            )
            SELECT 
                c.date,
                c.hostname,
                c.avg_cpu_util,
                c.peak_cpu_util,
                c.peak_time,
                m.avg_mem_pct,
                m.peak_mem_pct,
                m.avg_swap_pct,
                COALESCE(d.total_read_gb, 0),
                COALESCE(d.total_write_gb, 0),
                COALESCE(n.total_rx_gb, 0),
                COALESCE(n.total_tx_gb, 0),
                c.saturation_count,
                m.pressure_count,
                COALESCE(d.bottleneck_count, 0),
                CASE 
                    WHEN c.avg_cpu_util < 20 AND m.avg_mem_pct < 50 THEN 'Under-utilized'
                    WHEN c.avg_cpu_util > 70 OR m.avg_mem_pct > 85 THEN 'Over-utilized'
                    ELSE 'Normal'
                END AS utilization_category
            FROM cpu_data c
            LEFT JOIN mem_data m ON c.date = m.date AND c.hostname = m.hostname
            LEFT JOIN disk_data d ON c.date = d.date AND c.hostname = d.hostname
            LEFT JOIN net_data n ON c.date = n.date AND c.hostname = n.hostname
            ON CONFLICT (date, hostname) DO UPDATE SET
                avg_cpu_utilization = EXCLUDED.avg_cpu_utilization,
                peak_cpu_utilization = EXCLUDED.peak_cpu_utilization,
                peak_cpu_time = EXCLUDED.peak_cpu_time,
                avg_memory_used_pct = EXCLUDED.avg_memory_used_pct,
                peak_memory_used_pct = EXCLUDED.peak_memory_used_pct,
                avg_swap_used_pct = EXCLUDED.avg_swap_used_pct,
                total_disk_read_gb = EXCLUDED.total_disk_read_gb,
                total_disk_write_gb = EXCLUDED.total_disk_write_gb,
                total_network_rx_gb = EXCLUDED.total_network_rx_gb,
                total_network_tx_gb = EXCLUDED.total_network_tx_gb,
                cpu_saturation_count = EXCLUDED.cpu_saturation_count,
                memory_pressure_count = EXCLUDED.memory_pressure_count,
                disk_bottleneck_count = EXCLUDED.disk_bottleneck_count,
                utilization_category = EXCLUDED.utilization_category;
        """, (hostname, hostname, hostname, hostname))
        
        rows = self.cursor.rowcount
        print(f"  ✓ Calculated {rows} daily summary records")
    
    def calculate_capacity_insights(self, hostname: str):
        """Calculate capacity planning insights."""
        print("Calculating capacity insights...")
        
        # CPU capacity insights
        self.cursor.execute("""
            INSERT INTO nmon_capacity_insights (
                hostname, metric_type, current_avg, current_peak, 
                trend_7day, trend_30day, projected_90day, recommendation, last_updated
            )
            SELECT 
                %s AS hostname,
                'CPU_Utilization' AS metric_type,
                AVG(100 - idle_pct) AS current_avg,
                MAX(100 - idle_pct) AS current_peak,
                0 AS trend_7day,
                0 AS trend_30day,
                AVG(100 - idle_pct) * 1.1 AS projected_90day,
                CASE 
                    WHEN AVG(100 - idle_pct) > 70 THEN 'High utilization - consider adding CPU resources'
                    WHEN AVG(100 - idle_pct) < 20 THEN 'Low utilization - resources may be over-provisioned'
                    ELSE 'CPU utilization within normal range'
                END AS recommendation,
                NOW() AS last_updated
            FROM nmon_cpu
            WHERE cpu_id = 'CPU_ALL' AND hostname = %s
            ON CONFLICT (hostname, metric_type) DO UPDATE SET
                current_avg = EXCLUDED.current_avg,
                current_peak = EXCLUDED.current_peak,
                projected_90day = EXCLUDED.projected_90day,
                recommendation = EXCLUDED.recommendation,
                last_updated = EXCLUDED.last_updated;
        """, (hostname, hostname))
        
        # Memory capacity insights
        self.cursor.execute("""
            INSERT INTO nmon_capacity_insights (
                hostname, metric_type, current_avg, current_peak,
                trend_7day, trend_30day, projected_90day, recommendation, last_updated
            )
            SELECT 
                %s AS hostname,
                'Memory_Utilization' AS metric_type,
                AVG(CASE WHEN memtotal > 0 THEN ((memtotal - memfree) / memtotal * 100) ELSE 0 END) AS current_avg,
                MAX(CASE WHEN memtotal > 0 THEN ((memtotal - memfree) / memtotal * 100) ELSE 0 END) AS current_peak,
                0 AS trend_7day,
                0 AS trend_30day,
                AVG(CASE WHEN memtotal > 0 THEN ((memtotal - memfree) / memtotal * 100) ELSE 0 END) * 1.15 AS projected_90day,
                CASE 
                    WHEN AVG(CASE WHEN memtotal > 0 THEN ((memtotal - memfree) / memtotal * 100) ELSE 0 END) > 85 
                        THEN 'High memory usage - consider adding RAM'
                    WHEN AVG(CASE WHEN memtotal > 0 THEN ((memtotal - memfree) / memtotal * 100) ELSE 0 END) < 40 
                        THEN 'Low memory usage - resources may be over-provisioned'
                    ELSE 'Memory utilization within normal range'
                END AS recommendation,
                NOW() AS last_updated
            FROM nmon_memory
            WHERE hostname = %s
            ON CONFLICT (hostname, metric_type) DO UPDATE SET
                current_avg = EXCLUDED.current_avg,
                current_peak = EXCLUDED.current_peak,
                projected_90day = EXCLUDED.projected_90day,
                recommendation = EXCLUDED.recommendation,
                last_updated = EXCLUDED.last_updated;
        """, (hostname, hostname))
        
        rows = self.cursor.rowcount
        print(f"  ✓ Calculated capacity insights")
    
    def process_nmon_file(self, filepath: str):
        """Main method to process an NMON file."""
        
        print(f"Processing NMON file: {filepath}")
        
        # Parse the file
        metadata, headers, snapshots, zzzz_timestamps = self.parse_nmon_file(filepath)
        
        hostname = metadata.get('host', 'unknown')
        print(f"Hostname: {hostname}")
        print(f"Date: {metadata.get('date', 'N/A')}")
        print(f"Interval: {metadata.get('interval', 'N/A')} seconds")
        print(f"Snapshots: {len([k for k in snapshots.keys() if k.startswith('T')])}")
        
        # Calculate timestamps
        timestamps = self.calculate_timestamps(metadata, snapshots, zzzz_timestamps)
        
        # Insert data into database
        self.insert_cpu_metrics(hostname, timestamps, snapshots, headers)
        self.insert_memory_metrics(hostname, timestamps, snapshots, headers)
        self.insert_disk_metrics(hostname, timestamps, snapshots, headers)
        self.insert_network_metrics(hostname, timestamps, snapshots, headers)
        
        self.conn.commit()
        print(f"\n{'='*60}")
        print("Raw data inserted successfully. Calculating analytics...")
        print(f"{'='*60}\n")
        
        # Calculate analytics and insights
        self.calculate_cpu_analytics(hostname)
        self.calculate_memory_analytics(hostname)
        self.calculate_disk_analytics(hostname)
        self.calculate_network_analytics(hostname)
        self.calculate_daily_summary(hostname)
        self.calculate_capacity_insights(hostname)
        
        self.conn.commit()
        print(f"\n{'='*60}")
        print(f"✓ Successfully processed {filepath}")
        print(f"{'='*60}")
    
    def close(self):
        """Close database connection."""
        if self.cursor:
            self.cursor.close()
        if self.conn:
            self.conn.close()
        print("Database connection closed")


def main():
    """Main function to run the NMON parser."""
    
    # Database configuration
    db_config = {
        'host': 'localhost',
        'port': '5432',
        'database': 'nmon_db',
        'user': 'MnsUser',
        'password': 'NMON2026'
    }
    
    # NMON file to process
    nmon_file = r'C:\Users\thiru\OneDrive\Documents\Nmon_Project\Sampleserver1.nmon'
    
    # Create parser instance
    parser = NmonParser(db_config)
    
    try:
        # Connect to database
        parser.connect_db()
        
        # Create tables
        parser.create_tables()
        
        # Process NMON file
        parser.process_nmon_file(nmon_file)
        
    except Exception as e:
        print(f"Error: {e}")
        import traceback
        traceback.print_exc()
    
    finally:
        # Close connection
        parser.close()


if __name__ == "__main__":
    main()
