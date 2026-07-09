"""
Demo: Vector DB Incident Matching (Works NOW!)
Even without historical data, the incident knowledge base is ready to use!
"""
from vector_db_service import NmonVectorDB

print("=" * 80)
print("DEMO: Vector DB Incident Matching")
print("=" * 80)

# Initialize Vector DB
vector_db = NmonVectorDB()

# Check stats
stats = vector_db.get_collection_stats()
print(f"\nVector DB Status:")
print(f"  Incidents: {stats['incidents']} ✅")
print(f"  Normal Patterns: {stats['normal_patterns']}")
print(f"  Performance Snapshots: {stats['performance_snapshots']}")

# Test Case 1: High CPU Scenario
print("\n" + "=" * 80)
print("TEST CASE 1: High CPU Spike (98%)")
print("=" * 80)

symptoms_high_cpu = {
    "cpu": 98,
    "memory": 55,
    "disk_busy": 15,
    "network_rx": 80,
    "network_tx": 60,
    "cpu_wait": 2,
    "swap_used": 10,
    "disk_read": 200,
    "disk_write": 150,
}

print(f"\nCurrent Symptoms:")
print(f"  CPU: {symptoms_high_cpu['cpu']}%")
print(f"  Memory: {symptoms_high_cpu['memory']}%")
print(f"  Disk: {symptoms_high_cpu['disk_busy']}%")

incidents = vector_db.find_similar_incidents(symptoms_high_cpu, n_results=3)

print(f"\n🎯 SIMILAR INCIDENTS FOUND: {len(incidents)}")
for i, inc in enumerate(incidents, 1):
    print(f"\n  Incident #{i} (Match: {inc['similarity']*100:.1f}%)")
    print(f"  Type: {inc['incident_type']}")
    print(f"  ✅ Solution: {inc['solution'][:100]}...")

# Test Case 2: High Memory Scenario
print("\n" + "=" * 80)
print("TEST CASE 2: High Memory Usage (95%)")
print("=" * 80)

symptoms_high_memory = {
    "cpu": 65,
    "memory": 95,
    "disk_busy": 20,
    "network_rx": 150,
    "network_tx": 120,
    "cpu_wait": 5,
    "swap_used": 80,
    "disk_read": 500,
    "disk_write": 300,
}

print(f"\nCurrent Symptoms:")
print(f"  CPU: {symptoms_high_memory['cpu']}%")
print(f"  Memory: {symptoms_high_memory['memory']}%")
print(f"  Swap: {symptoms_high_memory['swap_used']}%")

incidents = vector_db.find_similar_incidents(symptoms_high_memory, n_results=3)

print(f"\n🎯 SIMILAR INCIDENTS FOUND: {len(incidents)}")
for i, inc in enumerate(incidents, 1):
    print(f"\n  Incident #{i} (Match: {inc['similarity']*100:.1f}%)")
    print(f"  Type: {inc['incident_type']}")
    print(f"  ✅ Solution: {inc['solution'][:100]}...")

# Test Case 3: High Disk I/O
print("\n" + "=" * 80)
print("TEST CASE 3: High Disk I/O (95% busy)")
print("=" * 80)

symptoms_disk_io = {
    "cpu": 45,
    "memory": 70,
    "disk_busy": 95,
    "network_rx": 200,
    "network_tx": 180,
    "cpu_wait": 35,
    "swap_used": 15,
    "disk_read": 15000,
    "disk_write": 8000,
}

print(f"\nCurrent Symptoms:")
print(f"  Disk Busy: {symptoms_disk_io['disk_busy']}%")
print(f"  CPU Wait: {symptoms_disk_io['cpu_wait']}%")
print(f"  Disk Read: {symptoms_disk_io['disk_read']} MB")

incidents = vector_db.find_similar_incidents(symptoms_disk_io, n_results=3)

print(f"\n🎯 SIMILAR INCIDENTS FOUND: {len(incidents)}")
for i, inc in enumerate(incidents, 1):
    print(f"\n  Incident #{i} (Match: {inc['similarity']*100:.1f}%)")
    print(f"  Type: {inc['incident_type']}")
    print(f"  ✅ Solution: {inc['solution'][:100]}...")

# Semantic Search Demo
print("\n" + "=" * 80)
print("DEMO: Semantic Search")
print("=" * 80)

query = "server became slow with high memory"
print(f"\nQuery: '{query}'")

results = vector_db.semantic_search(
    query=query,
    collection_name="incidents",
    n_results=2
)

print(f"\n🔍 SEARCH RESULTS: {len(results)}")
for i, result in enumerate(results, 1):
    print(f"\n  Result #{i} (Relevance: {result['relevance']*100:.1f}%)")
    print(f"  {result['document'][:150]}...")

print("\n" + "=" * 80)
print("✅ DEMO COMPLETE!")
print("=" * 80)
print("\n💡 The incident knowledge base is working!")
print("   Even without historical patterns, you can:")
print("   • Match current symptoms to past incidents")
print("   • Get proven solutions")
print("   • Search by natural language")
print("\n🚀 Run 'python generate_multi_server_data.py' to get full functionality!")
