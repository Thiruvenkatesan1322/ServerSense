import psycopg2

conn = psycopg2.connect(
    dbname="nmon_db",
    user="MnsUser",
    password="NMON2026",
    host="localhost",
    port="5432"
)
cursor = conn.cursor()

print("Checking analytics tables:")
print()

tables = ['nmon_cpu_analytics', 'nmon_memory_analytics', 'nmon_disk_analytics', 'nmon_network_analytics']

for table in tables:
    cursor.execute(f"SELECT COUNT(*), MIN(time), MAX(time) FROM {table}")
    count, min_time, max_time = cursor.fetchone()
    print(f"{table}:")
    print(f"  Rows: {count}")
    print(f"  Time range: {min_time} to {max_time}")
    
    if count > 0:
        cursor.execute(f"SELECT DISTINCT hostname FROM {table}")
        hosts = [row[0] for row in cursor.fetchall()]
        print(f"  Hostnames: {', '.join(hosts)}")
    print()

conn.close()
