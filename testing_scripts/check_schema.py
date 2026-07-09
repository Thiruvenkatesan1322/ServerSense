import psycopg2

conn = psycopg2.connect(
    host='localhost',
    port=5432,
    database='nmon_db',
    user='MnsUser',
    password='NMON2026'
)
cursor = conn.cursor()

tables = ['nmon_cpu_analytics', 'nmon_memory_analytics', 'nmon_disk_analytics', 'nmon_network_analytics', 'nmon_daily_summary']

for table in tables:
    print(f"\n{table}:")
    cursor.execute(f"""
        SELECT column_name 
        FROM information_schema.columns 
        WHERE table_name='{table}' 
        ORDER BY ordinal_position
    """)
    rows = cursor.fetchall()
    if rows:
        for row in rows:
            print(f"  - {row[0]}")
    else:
        print("  [Table not found]")

cursor.close()
conn.close()
