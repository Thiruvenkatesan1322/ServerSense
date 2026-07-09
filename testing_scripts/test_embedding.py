"""Quick test of nomic-embed-text vector DB integration"""
import os, sys
os.environ['ANONYMIZED_TELEMETRY'] = 'False'
sys.path.insert(0, os.path.join(os.path.dirname(__file__), '..'))

from vector_db_service import NmonVectorDB
vdb = NmonVectorDB()

# Test 1: Find similar patterns to a high-CPU scenario
print('=== Test 1: Find similar to high CPU ===')
results = vdb.find_similar_patterns(
    {'cpu': 92, 'memory': 60, 'disk_busy': 20, 'network_rx': 100, 'network_tx': 80,
     'cpu_wait': 5, 'swap_used': 2, 'disk_read': 200, 'disk_write': 150,
     'network_packets_rx': 0, 'network_packets_tx': 0},
    n_results=3
)
for r in results:
    host = r['metadata']['hostname']
    cpu = r['metadata'].get('cpu', '?')
    print(f"  Similarity: {r['similarity']:.4f} - {host} CPU:{cpu}")

# Test 2: Semantic search
print('\n=== Test 2: Semantic search for memory issues ===')
res2 = vdb.semantic_search('high memory usage and swap pressure', n_results=3)
for r in res2:
    print(f"  Relevance: {r['relevance']:.4f} - {r['document'][:80]}")

# Test 3: Match incidents
print('\n=== Test 3: Match incidents for CPU spike ===')
res3 = vdb.find_similar_incidents(
    {'cpu': 94, 'memory': 65, 'disk_busy': 25, 'network_rx': 140, 'network_tx': 110,
     'cpu_wait': 7, 'swap_used': 4, 'disk_read': 450, 'disk_write': 300,
     'network_packets_rx': 0, 'network_packets_tx': 0},
    n_results=2
)
for r in res3:
    itype = r['incident_type']
    sol = (r.get('solution') or '')[:60]
    print(f"  Similarity: {r['similarity']:.4f} - {itype} - {sol}")

# Test 4: Detect anomalies
print('\n=== Test 4: Anomaly detection ===')
is_anomaly, sim_score, closest = vdb.detect_anomaly(
    hostname='Sampleserver1',
    current_metrics={'cpu': 88, 'memory': 75, 'disk_busy': 40, 'network_rx': 200,
                     'network_tx': 180, 'cpu_wait': 10, 'swap_used': 8,
                     'disk_read': 500, 'disk_write': 400,
                     'network_packets_rx': 0, 'network_packets_tx': 0}
)
print(f"  Is anomaly: {is_anomaly}")
print(f"  Similarity to normal: {sim_score:.4f}")
if closest:
    print(f"  Closest pattern: {closest['pattern_name']}")

print('\n=== All tests passed! ===')
