import psycopg2
from psycopg2.extras import RealDictCursor

conn = psycopg2.connect(dbname='nmon_db', user='MnsUser', password='NMON2026', host='localhost', port='5432')
cur = conn.cursor(cursor_factory=RealDictCursor)

# Memory
cur.execute("""
    SELECT DATE(time) as d, AVG(avg_mem_used_pct) as avg_mem
    FROM nmon_memory_analytics WHERE hostname = 'Sampleserver4'
    GROUP BY DATE(time) ORDER BY DATE(time)
""")
rows = cur.fetchall()
print(f"MEMORY ({len(rows)} days):")
mem_vals = []
for r in rows:
    v = float(r['avg_mem'])
    mem_vals.append(v)
    print(f"  {r['d']}: {v:.2f}%")

# Disk
cur.execute("""
    SELECT DATE(time) as d, AVG(avg_busy_pct) as avg_disk
    FROM nmon_disk_analytics WHERE hostname = 'Sampleserver4'
    GROUP BY DATE(time) ORDER BY DATE(time)
""")
rows2 = cur.fetchall()
print(f"\nDISK ({len(rows2)} days):")
disk_vals = []
for r in rows2:
    v = float(r['avg_disk'])
    disk_vals.append(v)
    print(f"  {r['d']}: {v:.2f}%")

# Calculate slopes
def slope(vals):
    n = len(vals)
    if n < 2: return 0
    x = list(range(n))
    xm = sum(x)/n
    ym = sum(vals)/n
    num = sum((x[i]-xm)*(vals[i]-ym) for i in range(n))
    den = sum((x[i]-xm)**2 for i in range(n))
    return num/den if den else 0

ms = slope(mem_vals)
ds = slope(disk_vals)
print(f"\nMem slope: {ms:.4f}/day -> direction: {'up' if ms > 0.3 else ('down' if ms < -0.3 else 'stable')}")
print(f"Disk slope: {ds:.4f}/day -> direction: {'up' if ds > 0.2 else ('down' if ds < -0.2 else 'stable')}")

cur.close()
conn.close()
