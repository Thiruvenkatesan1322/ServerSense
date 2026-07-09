import psycopg2

conn = psycopg2.connect(
    host='localhost',
    port=5432,
    database='nmon_db',
    user='MnsUser',
    password='NMON2026'
)
cur = conn.cursor()

# Count records
cur.execute('SELECT COUNT(*) FROM nmon_cpu_analytics')
cpu_count = cur.fetchone()[0]

cur.execute('SELECT COUNT(*) FROM nmon_memory_analytics')
mem_count = cur.fetchone()[0]

cur.execute('SELECT COUNT(*) FROM nmon_disk_analytics')
disk_count = cur.fetchone()[0]

cur.execute('SELECT COUNT(*) FROM nmon_network_analytics')
net_count = cur.fetchone()[0]

print('Database Record Counts:')
print(f'  CPU: {cpu_count:,}')
print(f'  Memory: {mem_count:,}')
print(f'  Disk: {disk_count:,}')
print(f'  Network: {net_count:,}')
print(f'  Total: {cpu_count + mem_count + disk_count + net_count:,}')

if cpu_count >= 72000:
    # Validate ranges
    cur.execute('SELECT MIN(avg_cpu), MAX(avg_cpu) FROM (SELECT (avg_user_pct + avg_sys_pct + avg_wait_pct) as avg_cpu FROM nmon_cpu_analytics) as cpu_calc')
    cpu_min, cpu_max = cur.fetchone()
    
    cur.execute('SELECT MIN(avg_mem_used_pct), MAX(avg_mem_used_pct) FROM nmon_memory_analytics')
    mem_min, mem_max = cur.fetchone()
    
    cur.execute('SELECT MIN(avg_busy_pct), MAX(avg_busy_pct) FROM nmon_disk_analytics')
    disk_min, disk_max = cur.fetchone()
    
    cur.execute('SELECT MIN(avg_rx_kbs), MAX(avg_rx_kbs) FROM nmon_network_analytics')
    net_min, net_max = cur.fetchone()
    
    print(f'\nData Validation:')
    print(f'  CPU Range: {cpu_min:.2f}% to {cpu_max:.2f}%')
    print(f'  Memory Range: {mem_min:.2f}% to {mem_max:.2f}%')
    print(f'  Disk Range: {disk_min:.2f}% to {disk_max:.2f}%')
    print(f'  Network RX Range: {net_min:.2f} to {net_max:.2f} KB/s')
    
    valid = (cpu_max <= 100 and cpu_min >= 0 and 
             mem_max <= 100 and mem_min >= 0 and 
             disk_max <= 100 and disk_min >= 0 and 
             net_min >= 0)
    
    print(f'\n✅ All metrics valid (0-100%): {valid}')
else:
    print('\n⚠️ Data generation still in progress...')

conn.close()
