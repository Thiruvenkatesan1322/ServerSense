import psycopg2

conn = psycopg2.connect(
    host="localhost",
    port=5432,
    database="nmon_db",
    user="MnsUser",
    password="NMON2026"
)

cur = conn.cursor()

# Check CPU variation by day for Sampleserver2
cur.execute("""
    SELECT DATE(time) as day, 
           AVG(100 - avg_idle_pct) as avg_cpu,
           MIN(100 - avg_idle_pct) as min_cpu,
           MAX(100 - avg_idle_pct) as max_cpu,
           COUNT(*) as records
    FROM nmon_cpu_analytics 
    WHERE hostname = 'Sampleserver2'
    GROUP BY DATE(time)
    ORDER BY day
""")

print("=== Sampleserver2 CPU by Day ===")
print("Day         | Avg CPU | Min CPU | Max CPU | Records")
print("-" * 60)
for row in cur.fetchall():
    print(f"{row[0]} | {row[1]:.2f}%  | {row[2]:.2f}%  | {row[3]:.2f}%  | {row[4]}")

cur.close()
conn.close()
