"""Quick check of real metric ranges per server"""
import psycopg2
from psycopg2.extras import RealDictCursor

conn = psycopg2.connect(dbname='nmon_db', user='MnsUser', password='NMON2026', host='localhost', port='5432')
cur = conn.cursor(cursor_factory=RealDictCursor)

for srv in ['Sampleserver1','Sampleserver2','Sampleserver3','Sampleserver4','Sampleserver5']:
    cur.execute("""SELECT MIN(100-avg_idle_pct) as min_cpu, AVG(100-avg_idle_pct) as avg_cpu, 
                   MAX(100-avg_idle_pct) as max_cpu, AVG(avg_wait_pct) as avg_wait, MAX(avg_wait_pct) as max_wait
                   FROM nmon_cpu_analytics WHERE hostname=%s""", (srv,))
    r = cur.fetchone()
    cur.execute("""SELECT AVG(avg_mem_used_pct) as avg_mem, MAX(avg_mem_used_pct) as max_mem, 
                   AVG(avg_swap_used_pct) as avg_swap, MAX(avg_swap_used_pct) as max_swap
                   FROM nmon_memory_analytics WHERE hostname=%s""", (srv,))
    m = cur.fetchone()
    cur.execute("""SELECT AVG(avg_busy_pct) as avg_disk, MAX(avg_busy_pct) as max_disk,
                   AVG(avg_read_kbs) as avg_read, MAX(avg_read_kbs) as max_read,
                   AVG(avg_write_kbs) as avg_write, MAX(avg_write_kbs) as max_write
                   FROM nmon_disk_analytics WHERE hostname=%s""", (srv,))
    d = cur.fetchone()
    cur.execute("""SELECT AVG(avg_rx_kbs) as avg_rx, MAX(avg_rx_kbs) as max_rx,
                   AVG(avg_tx_kbs) as avg_tx, MAX(avg_tx_kbs) as max_tx
                   FROM nmon_network_analytics WHERE hostname=%s""", (srv,))
    n = cur.fetchone()
    
    print(f"\n{srv}:")
    print(f"  CPU:  avg={float(r['avg_cpu']):.1f}% max={float(r['max_cpu']):.1f}% wait_avg={float(r['avg_wait']):.1f}% wait_max={float(r['max_wait']):.1f}%")
    print(f"  Mem:  avg={float(m['avg_mem']):.1f}% max={float(m['max_mem']):.1f}% swap_avg={float(m['avg_swap']):.1f}% swap_max={float(m['max_swap']):.1f}%")
    print(f"  Disk: avg={float(d['avg_disk']):.1f}% max={float(d['max_disk']):.1f}% read={float(d['avg_read']):.0f}/{float(d['max_read']):.0f} write={float(d['avg_write']):.0f}/{float(d['max_write']):.0f}")
    print(f"  Net:  rx={float(n['avg_rx']):.1f}/{float(n['max_rx']):.1f} tx={float(n['avg_tx']):.1f}/{float(n['max_tx']):.1f}")

cur.close()
conn.close()
