"""
Generate 10 days of server data for 5 servers (Jan 1-10, 2026)
Parses Sampleserver1.nmon and creates variations for all servers
"""
import re
from datetime import datetime, timedelta
import random
import psycopg2
from psycopg2.extras import execute_batch

# Server names
SERVERS = ['Sampleserver1', 'Sampleserver2', 'Sampleserver3', 'Sampleserver4', 'Sampleserver5']
START_DATE = datetime(2026, 1, 1, 0, 0, 0)
DAYS = 10

def parse_nmon_file(filepath):
    """Parse NMON file and extract metrics."""
    print(f"📄 Parsing {filepath}...")
    
    with open(filepath, 'r') as f:
        lines = f.readlines()
    
    # Extract timestamps
    timestamps = {}
    for line in lines:
        if line.startswith('ZZZZ,T'):
            parts = line.strip().split(',')
            snapshot = parts[1]  # T0001, T0002, etc.
            time_str = parts[2]  # HH:MM:SS
            date_str = parts[3]  # DD-MMM-YYYY
            timestamps[snapshot] = (time_str, date_str)
    
    # Extract CPU data
    cpu_data = []
    for line in lines:
        if line.startswith('CPU_ALL,T') and not line.startswith('CPU_ALL,CPU'):
            parts = line.strip().split(',')
            snapshot = parts[1]
            if snapshot in timestamps:
                cpu_data.append({
                    'snapshot': snapshot,
                    'user': float(parts[2]),
                    'sys': float(parts[3]),
                    'wait': float(parts[4]),
                    'idle': float(parts[5]),
                })
    
    # Extract Memory data
    mem_data = []
    for line in lines:
        if line.startswith('MEM,T') and not line.startswith('MEM,Memory'):
            parts = line.strip().split(',')
            snapshot = parts[1]
            if snapshot in timestamps:
                try:
                    mem_data.append({
                        'snapshot': snapshot,
                        'memtotal': float(parts[2]),
                        'memfree': float(parts[5]),
                        'swaptotal': float(parts[4]),
                        'swapfree': float(parts[8]),
                        'cached': float(parts[10]),
                    })
                except (ValueError, IndexError):
                    pass
    
    # Extract Network data (simplified - just eth0)
    net_data = []
    for line in lines:
        if line.startswith('NET,T') and not line.startswith('NET,Network'):
            parts = line.strip().split(',')
            snapshot = parts[1]
            if snapshot in timestamps:
                try:
                    net_data.append({
                        'snapshot': snapshot,
                        'rx_kbs': float(parts[2]) if parts[2] else 0,  # eth0-read
                        'tx_kbs': float(parts[5]) if parts[5] else 0,  # eth0-write
                    })
                except (ValueError, IndexError):
                    pass
    
    # Extract Disk data (simplified - aggregate all disks)
    disk_data = []
    diskread_snapshots = {}
    diskwrite_snapshots = {}
    diskbusy_snapshots = {}
    
    for line in lines:
        if line.startswith('DISKREAD,T'):
            parts = line.strip().split(',')
            snapshot = parts[1]
            # Sum all disk reads
            total_read = sum(float(p) for p in parts[2:] if p and p.replace('.','').replace('-','').isdigit())
            diskread_snapshots[snapshot] = total_read
        
        elif line.startswith('DISKWRITE,T'):
            parts = line.strip().split(',')
            snapshot = parts[1]
            # Sum all disk writes
            total_write = sum(float(p) for p in parts[2:] if p and p.replace('.','').replace('-','').isdigit())
            diskwrite_snapshots[snapshot] = total_write
        
        elif line.startswith('DISKBUSY,T'):
            parts = line.strip().split(',')
            snapshot = parts[1]
            # Average disk busy
            busy_values = [float(p) for p in parts[2:] if p and p.replace('.','').replace('-','').isdigit()]
            avg_busy = sum(busy_values) / len(busy_values) if busy_values else 0
            diskbusy_snapshots[snapshot] = avg_busy
    
    # Combine disk data
    for snapshot in diskread_snapshots.keys():
        if snapshot in timestamps:
            disk_data.append({
                'snapshot': snapshot,
                'read_kbs': diskread_snapshots.get(snapshot, 0),
                'write_kbs': diskwrite_snapshots.get(snapshot, 0),
                'busy_pct': diskbusy_snapshots.get(snapshot, 0),
            })
    
    print(f"   ✅ Extracted {len(cpu_data)} CPU snapshots")
    print(f"   ✅ Extracted {len(mem_data)} Memory snapshots")
    print(f"   ✅ Extracted {len(net_data)} Network snapshots")
    print(f"   ✅ Extracted {len(disk_data)} Disk snapshots")
    
    return {
        'timestamps': timestamps,
        'cpu': cpu_data,
        'memory': mem_data,
        'network': net_data,
        'disk': disk_data
    }


def generate_server_variations(base_data, server_name, variation_seed):
    """Create variations for different servers."""
    random.seed(variation_seed)
    
    # Variation factors for each server
    cpu_factor = random.uniform(0.8, 1.3)
    mem_factor = random.uniform(0.85, 1.25)
    net_factor = random.uniform(0.7, 1.5)
    disk_factor = random.uniform(0.75, 1.4)
    
    varied_data = {
        'cpu': [],
        'memory': [],
        'network': [],
        'disk': []
    }
    
    # Vary CPU data
    for item in base_data['cpu']:
        varied_data['cpu'].append({
            'snapshot': item['snapshot'],
            'user': min(100, max(0, item['user'] * cpu_factor + random.uniform(-2, 2))),
            'sys': min(100, max(0, item['sys'] * cpu_factor + random.uniform(-1, 1))),
            'wait': min(100, max(0, item['wait'] * cpu_factor + random.uniform(-0.5, 0.5))),
            'idle': None,  # Will calculate
        })
        # Recalculate idle
        total = varied_data['cpu'][-1]['user'] + varied_data['cpu'][-1]['sys'] + varied_data['cpu'][-1]['wait']
        varied_data['cpu'][-1]['idle'] = max(0, 100 - total)
    
    # Vary Memory data
    for item in base_data['memory']:
        varied_data['memory'].append({
            'snapshot': item['snapshot'],
            'memtotal': item['memtotal'],  # Total doesn't change
            'memfree': max(0, item['memfree'] * mem_factor + random.uniform(-500, 500)),
            'swaptotal': item['swaptotal'],
            'swapfree': max(0, item['swapfree'] * random.uniform(0.9, 1.1)),
            'cached': max(0, item['cached'] * random.uniform(0.95, 1.05)),
        })
    
    # Vary Network data
    for item in base_data['network']:
        varied_data['network'].append({
            'snapshot': item['snapshot'],
            'rx_kbs': max(0, item['rx_kbs'] * net_factor + random.uniform(-50, 50)),
            'tx_kbs': max(0, item['tx_kbs'] * net_factor + random.uniform(-30, 30)),
        })
    
    # Vary Disk data
    for item in base_data['disk']:
        varied_data['disk'].append({
            'snapshot': item['snapshot'],
            'read_kbs': max(0, item['read_kbs'] * disk_factor + random.uniform(-100, 100)),
            'write_kbs': max(0, item['write_kbs'] * disk_factor + random.uniform(-100, 100)),
            'busy_pct': min(100, max(0, item['busy_pct'] * disk_factor + random.uniform(-5, 5))),
        })
    
    return varied_data


def insert_into_timescaledb(conn, server_name, day_offset, data, base_timestamps):
    """Insert data into TimescaleDB for a specific server and day."""
    cursor = conn.cursor()
    
    target_date = START_DATE + timedelta(days=day_offset)
    
    # Add daily variation factor (each day slightly different)
    daily_cpu_factor = 1.0 + (day_offset * 0.03) + random.uniform(-0.05, 0.05)
    daily_mem_factor = 1.0 + (day_offset * 0.02) + random.uniform(-0.03, 0.03)
    
    # Prepare CPU data
    cpu_records = []
    for item in data['cpu']:
        snapshot = item['snapshot']
        if snapshot in base_timestamps:
            time_str = base_timestamps[snapshot][0]  # HH:MM:SS
            hours, minutes, seconds = map(int, time_str.split(':'))
            timestamp = target_date.replace(hour=hours, minute=minutes, second=seconds)
            
            # Apply daily variation
            user_val = max(0, item['user'] * daily_cpu_factor)
            sys_val = max(0, item['sys'] * daily_cpu_factor)
            wait_val = max(0, item['wait'] * daily_cpu_factor)
            
            # Ensure total CPU doesn't exceed 100%
            total = user_val + sys_val + wait_val
            if total > 100:
                # Scale down proportionally
                scale_factor = 100 / total
                user_val *= scale_factor
                sys_val *= scale_factor
                wait_val *= scale_factor
                total = 100
            
            idle_val = max(0, 100 - total)
            
            # Calculate events
            total_busy = 100 - idle_val
            cpu_saturation = 1 if total_busy > 80 else 0
            high_wait = 1 if wait_val > 10 else 0
            
            cpu_records.append((
                timestamp,
                server_name,
                round(user_val, 2),
                round(sys_val, 2),
                round(wait_val, 2),
                round(idle_val, 2),
                round(user_val, 2),  # max_user_pct
                round(sys_val, 2),   # max_sys_pct
                round(wait_val, 2),  # max_wait_pct
                round(idle_val, 2),  # min_idle_pct
                cpu_saturation,
                high_wait
            ))
    
    # Insert CPU data
    if cpu_records:
        execute_batch(cursor, """
            INSERT INTO nmon_cpu_analytics (
                time, hostname, avg_user_pct, avg_sys_pct, avg_wait_pct, avg_idle_pct,
                max_user_pct, max_sys_pct, max_wait_pct, min_idle_pct,
                cpu_saturation_events, high_wait_events
            )
            VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s)
        """, cpu_records)
    
    # Prepare Memory data
    mem_records = []
    for item in data['memory']:
        snapshot = item['snapshot']
        if snapshot in base_timestamps:
            time_str = base_timestamps[snapshot][0]
            hours, minutes, seconds = map(int, time_str.split(':'))
            timestamp = target_date.replace(hour=hours, minute=minutes, second=seconds)
            
            # Apply daily variation to memory
            memfree_varied = item['memfree'] * daily_mem_factor
            # Ensure memfree is valid and doesn't exceed memtotal
            memfree_varied = max(100, min(memfree_varied, item['memtotal'] * 0.95))
            mem_used = max(0, item['memtotal'] - memfree_varied)
            # Ensure mem_pct is always between 0 and 100
            mem_pct = min(100, max(0, (mem_used / item['memtotal'] * 100))) if item['memtotal'] > 0 else 0
            swap_used = max(0, item['swaptotal'] - item['swapfree'])
            # Ensure swap_pct is always between 0 and 100
            swap_pct = min(100, max(0, (swap_used / item['swaptotal'] * 100))) if item['swaptotal'] > 0 else 0
            
            # Calculate events
            memory_pressure = 1 if mem_pct > 90 else 0
            swap_activity = 1 if swap_pct > 10 else 0
            
            mem_records.append((
                timestamp,
                server_name,
                round(mem_pct, 2),
                round(mem_pct, 2),  # max_mem_used_pct
                round(memfree_varied / 1024, 2),  # avg_mem_free_mb in GB
                round(memfree_varied / 1024, 2),  # min_mem_free_mb
                round(swap_pct, 2),
                round(swap_pct, 2),  # max_swap_used_pct
                memory_pressure,
                swap_activity
            ))
    
    if mem_records:
        execute_batch(cursor, """
            INSERT INTO nmon_memory_analytics (
                time, hostname, avg_mem_used_pct, max_mem_used_pct, avg_mem_free_mb, min_mem_free_mb,
                avg_swap_used_pct, max_swap_used_pct, memory_pressure_events, swap_activity_events
            )
            VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s, %s)
        """, mem_records)
    
    # Prepare Network data
    net_records = []
    for item in data['network']:
        snapshot = item['snapshot']
        if snapshot in base_timestamps:
            time_str = base_timestamps[snapshot][0]
            hours, minutes, seconds = map(int, time_str.split(':'))
            timestamp = target_date.replace(hour=hours, minute=minutes, second=seconds)
            
            # Calculate events
            traffic_spike = 1 if (item['rx_kbs'] > 50000 or item['tx_kbs'] > 50000) else 0
            
            # Ensure no negative values
            rx_kbs = max(0, item['rx_kbs'])
            tx_kbs = max(0, item['tx_kbs'])
            
            net_records.append((
                timestamp,
                server_name,
                'eth0',  # interface
                round(rx_kbs / 1024, 4),  # total_rx_mb
                round(tx_kbs / 1024, 4),  # total_tx_mb
                round(rx_kbs, 2),
                round(tx_kbs, 2),
                round(rx_kbs, 2),  # max_rx_kbs
                round(tx_kbs, 2),  # max_tx_kbs
                0,  # avg_rx_packets (not available in NMON data)
                0,  # avg_tx_packets
                traffic_spike
            ))
    
    if net_records:
        execute_batch(cursor, """
            INSERT INTO nmon_network_analytics (
                time, hostname, interface, total_rx_mb, total_tx_mb, avg_rx_kbs, avg_tx_kbs,
                max_rx_kbs, max_tx_kbs, avg_rx_packets, avg_tx_packets, traffic_spike_events
            )
            VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s)
        """, net_records)
    
    # Prepare Disk data
    disk_records = []
    for item in data['disk']:
        snapshot = item['snapshot']
        if snapshot in base_timestamps:
            time_str = base_timestamps[snapshot][0]
            hours, minutes, seconds = map(int, time_str.split(':'))
            timestamp = target_date.replace(hour=hours, minute=minutes, second=seconds)
            
            # Calculate events
            high_utilization = 1 if item['busy_pct'] > 80 else 0
            
            # Ensure no negative values
            read_kbs = max(0, item['read_kbs'])
            write_kbs = max(0, item['write_kbs'])
            busy_pct = max(0, min(100, item['busy_pct']))
            
            disk_records.append((
                timestamp,
                server_name,
                'sda',  # disk_name
                round(busy_pct, 2),
                round(busy_pct, 2),  # max_busy_pct
                round(read_kbs / 1024, 4),  # total_read_mb
                round(write_kbs / 1024, 4),  # total_write_mb
                round(read_kbs, 2),
                round(write_kbs, 2),
                round(read_kbs, 2),  # max_read_kbs
                round(write_kbs, 2),  # max_write_kbs
                high_utilization
            ))
    
    if disk_records:
        execute_batch(cursor, """
            INSERT INTO nmon_disk_analytics (
                time, hostname, disk_name, avg_busy_pct, max_busy_pct, total_read_mb, total_write_mb,
                avg_read_kbs, avg_write_kbs, max_read_kbs, max_write_kbs, high_utilization_events
            )
            VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s)
        """, disk_records)
    
    conn.commit()
    cursor.close()
    
    return len(cpu_records), len(mem_records), len(net_records), len(disk_records)


def main():
    print("=" * 70)
    print("GENERATING 10 DAYS OF DATA FOR 5 SERVERS (Jan 1-10, 2026)")
    print("=" * 70)
    print()
    
    # Connect to TimescaleDB first to clear tables
    print("📊 Connecting to TimescaleDB...")
    conn = psycopg2.connect(
        dbname="nmon_db",
        user="MnsUser",
        password="NMON2026",
        host="localhost",
        port="5432"
    )
    print("   ✅ Connected!\n")
    
    # Clear existing data
    print("🗑️  Clearing existing data...")
    cursor = conn.cursor()
    cursor.execute("TRUNCATE TABLE nmon_cpu_analytics, nmon_memory_analytics, nmon_network_analytics, nmon_disk_analytics, nmon_daily_summary CASCADE")
    conn.commit()
    cursor.close()
    print("   ✅ All tables cleared!\n")
    
    # Parse base NMON file
    base_data = parse_nmon_file('Sampleserver1.nmon')
    print()
    
    total_records = 0
    
    # Generate data for each server and each day
    for server_idx, server_name in enumerate(SERVERS):
        print(f"🖥️  Processing {server_name}...")
        
        # Generate variations for this server
        if server_name == 'Sampleserver1':
            # Use original data for Sampleserver1
            server_data = base_data
        else:
            # Create variations for other servers
            server_data = generate_server_variations(base_data, server_name, server_idx * 1000)
        
        for day in range(DAYS):
            date_str = (START_DATE + timedelta(days=day)).strftime('%Y-%m-%d')
            
            cpu_count, mem_count, net_count, disk_count = insert_into_timescaledb(
                conn, server_name, day, server_data, base_data['timestamps']
            )
            
            day_total = cpu_count + mem_count + net_count + disk_count
            total_records += day_total
            
            print(f"   ✅ {date_str}: {cpu_count} CPU, {mem_count} Mem, {net_count} Net, {disk_count} Disk")
        
        print()
    
    conn.close()
    
    print("=" * 70)
    print(f"✅ COMPLETE! Generated {total_records:,} total records")
    print(f"   • 5 servers: {', '.join(SERVERS)}")
    print(f"   • 10 days: Jan 1-10, 2026")
    print(f"   • ~1,440 snapshots per server per day")
    print("=" * 70)


if __name__ == "__main__":
    main()
