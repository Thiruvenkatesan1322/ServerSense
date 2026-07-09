import chromadb
from chromadb.config import Settings

# Connect to ChromaDB
client = chromadb.HttpClient(
    host="localhost",
    port=8000,
    settings=Settings(allow_reset=True, anonymized_telemetry=False)
)

print("ChromaDB Collections:")
print("=" * 60)

collections = client.list_collections()
total_vectors = 0

for collection in collections:
    count = collection.count()
    total_vectors += count
    print(f"\n📦 {collection.name}")
    print(f"   Vectors: {count}")
    
    # Get sample to see metadata
    if count > 0:
        sample = collection.get(limit=1, include=['metadatas'])
        if sample['metadatas']:
            print(f"   Sample metadata: {list(sample['metadatas'][0].keys())}")

print(f"\n{'=' * 60}")
print(f"Total Vectors: {total_vectors}")
print(f"✅ ChromaDB is populated: {total_vectors > 0}")
