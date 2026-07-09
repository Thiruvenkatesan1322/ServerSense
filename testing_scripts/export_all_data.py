"""
Export all TimescaleDB and ChromaDB data to CSV files
"""
import psycopg2
import chromadb
from chromadb.config import Settings
import csv
import json
import os
from datetime import datetime

OUTPUT_DIR = os.path.join(os.path.dirname(__file__), "csvdata")

print("=" * 70)
print("EXPORTING ALL DATABASE DATA TO CSV FILES")
print("=" * 70)
print(f"Output Directory: {OUTPUT_DIR}\n")

# ==================== TIMESCALEDB EXPORT ====================
print("📊 Connecting to TimescaleDB...")
conn = psycopg2.connect(
    host='localhost',
    port=5432,
    database='nmon_db',
    user='MnsUser',
    password='NMON2026'
)
cursor = conn.cursor()

# Export CPU Analytics
print("\n1️⃣ Exporting CPU Analytics...")
cursor.execute("""
    SELECT time, hostname, avg_user_pct, avg_sys_pct, avg_wait_pct, avg_idle_pct,
           max_user_pct, max_sys_pct, max_wait_pct, min_idle_pct,
           cpu_saturation_events, high_wait_events
    FROM nmon_cpu_analytics
    ORDER BY hostname, time
""")
with open(f"{OUTPUT_DIR}/cpu_analytics.csv", 'w', newline='') as f:
    writer = csv.writer(f)
    writer.writerow(['Time', 'Hostname', 'Avg User %', 'Avg Sys %', 'Avg Wait %', 'Avg Idle %',
                     'Max User %', 'Max Sys %', 'Max Wait %', 'Min Idle %',
                     'CPU Saturation Events', 'High Wait Events'])
    writer.writerows(cursor.fetchall())
cpu_count = cursor.rowcount
print(f"   ✅ Exported {cpu_count:,} CPU records")

# Export Memory Analytics
print("\n2️⃣ Exporting Memory Analytics...")
cursor.execute("""
    SELECT time, hostname, avg_mem_used_pct, max_mem_used_pct,
           avg_mem_free_mb, min_mem_free_mb,
           avg_swap_used_pct, max_swap_used_pct,
           memory_pressure_events, swap_activity_events
    FROM nmon_memory_analytics
    ORDER BY hostname, time
""")
with open(f"{OUTPUT_DIR}/memory_analytics.csv", 'w', newline='') as f:
    writer = csv.writer(f)
    writer.writerow(['Time', 'Hostname', 'Avg Memory Used %', 'Max Memory Used %',
                     'Avg Free MB', 'Min Free MB',
                     'Avg Swap Used %', 'Max Swap Used %',
                     'Memory Pressure Events', 'Swap Activity Events'])
    writer.writerows(cursor.fetchall())
mem_count = cursor.rowcount
print(f"   ✅ Exported {mem_count:,} Memory records")

# Export Disk Analytics
print("\n3️⃣ Exporting Disk Analytics...")
cursor.execute("""
    SELECT time, hostname, disk_name, avg_busy_pct, max_busy_pct,
           total_read_mb, total_write_mb, avg_read_kbs, avg_write_kbs,
           max_read_kbs, max_write_kbs, high_utilization_events
    FROM nmon_disk_analytics
    ORDER BY hostname, time
""")
with open(f"{OUTPUT_DIR}/disk_analytics.csv", 'w', newline='') as f:
    writer = csv.writer(f)
    writer.writerow(['Time', 'Hostname', 'Disk Name', 'Avg Busy %', 'Max Busy %',
                     'Total Read MB', 'Total Write MB', 'Avg Read KB/s', 'Avg Write KB/s',
                     'Max Read KB/s', 'Max Write KB/s', 'High Utilization Events'])
    writer.writerows(cursor.fetchall())
disk_count = cursor.rowcount
print(f"   ✅ Exported {disk_count:,} Disk records")

# Export Network Analytics
print("\n4️⃣ Exporting Network Analytics...")
cursor.execute("""
    SELECT time, hostname, interface, total_rx_mb, total_tx_mb,
           avg_rx_kbs, avg_tx_kbs, max_rx_kbs, max_tx_kbs,
           avg_rx_packets, avg_tx_packets, traffic_spike_events
    FROM nmon_network_analytics
    ORDER BY hostname, time
""")
with open(f"{OUTPUT_DIR}/network_analytics.csv", 'w', newline='') as f:
    writer = csv.writer(f)
    writer.writerow(['Time', 'Hostname', 'Interface', 'Total RX MB', 'Total TX MB',
                     'Avg RX KB/s', 'Avg TX KB/s', 'Max RX KB/s', 'Max TX KB/s',
                     'Avg RX Packets', 'Avg TX Packets', 'Traffic Spike Events'])
    writer.writerows(cursor.fetchall())
net_count = cursor.rowcount
print(f"   ✅ Exported {net_count:,} Network records")

# Export Daily Summary
print("\n5️⃣ Exporting Daily Summary...")
cursor.execute("""
    SELECT date, hostname, avg_cpu_utilization, peak_cpu_utilization, peak_cpu_time,
           avg_memory_used_pct, peak_memory_used_pct, avg_swap_used_pct,
           total_disk_read_gb, total_disk_write_gb, total_network_rx_gb, total_network_tx_gb,
           cpu_saturation_count, memory_pressure_count, disk_bottleneck_count, utilization_category
    FROM nmon_daily_summary
    ORDER BY hostname, date
""")
with open(f"{OUTPUT_DIR}/daily_summary.csv", 'w', newline='') as f:
    writer = csv.writer(f)
    writer.writerow(['Date', 'Hostname', 'Avg CPU %', 'Peak CPU %', 'Peak CPU Time',
                     'Avg Memory %', 'Peak Memory %', 'Avg Swap %',
                     'Total Disk Read GB', 'Total Disk Write GB', 'Total Network RX GB', 'Total Network TX GB',
                     'CPU Saturation Count', 'Memory Pressure Count', 'Disk Bottleneck Count', 'Category'])
    writer.writerows(cursor.fetchall())
summary_count = cursor.rowcount
print(f"   ✅ Exported {summary_count:,} Daily Summary records")

cursor.close()
conn.close()

# ==================== CHROMADB EXPORT ====================
print("\n\n📦 Connecting to ChromaDB...")
client = chromadb.HttpClient(
    host="localhost",
    port=8000,
    settings=Settings(allow_reset=True, anonymized_telemetry=False)
)

collections = client.list_collections()
vector_total = 0

for collection in collections:
    print(f"\n6️⃣ Exporting {collection.name}...")
    
    # Get all vectors
    data = collection.get(include=['embeddings', 'metadatas', 'documents'])
    count = len(data['ids'])
    vector_total += count
    
    # Export metadata as CSV
    with open(f"{OUTPUT_DIR}/vector_{collection.name}.csv", 'w', newline='', encoding='utf-8') as f:
        if count > 0:
            writer = csv.DictWriter(f, fieldnames=['id'] + list(data['metadatas'][0].keys()))
            writer.writeheader()
            for i, id in enumerate(data['ids']):
                row = {'id': id}
                row.update(data['metadatas'][i])
                writer.writerow(row)
    
    # Export full data as JSON (including embeddings)
    with open(f"{OUTPUT_DIR}/vector_{collection.name}_full.json", 'w', encoding='utf-8') as f:
        export_data = {
            'collection_name': collection.name,
            'count': count,
            'ids': data['ids'],
            'metadatas': data['metadatas'],
            'documents': data['documents'],
            'embeddings': [[float(x) for x in emb] for emb in data['embeddings']] if data['embeddings'] is not None else []
        }
        json.dump(export_data, f, indent=2, default=str)
    
    print(f"   ✅ Exported {count} vectors")
    print(f"      - CSV: vector_{collection.name}.csv")
    print(f"      - JSON: vector_{collection.name}_full.json")

# ==================== SUMMARY ====================
print("\n" + "=" * 70)
print("✅ EXPORT COMPLETE!")
print("=" * 70)
print(f"\nTimescaleDB Records:")
print(f"  • CPU Analytics: {cpu_count:,}")
print(f"  • Memory Analytics: {mem_count:,}")
print(f"  • Disk Analytics: {disk_count:,}")
print(f"  • Network Analytics: {net_count:,}")
print(f"  • Daily Summary: {summary_count:,}")
print(f"  Total: {cpu_count + mem_count + disk_count + net_count + summary_count:,}")

print(f"\nChromaDB Vectors:")
print(f"  • Total: {vector_total}")

print(f"\nAll files saved to: {OUTPUT_DIR}")
print("=" * 70)
