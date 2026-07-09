import chromadb

# Test ChromaDB directly
print("Testing ChromaDB PersistentClient...")
client = chromadb.PersistentClient(path=r"C:\Users\thiru\chromadb-project\chroma_data")

# Create or get collection
print("\nCreating test collection...")
try:
    test_coll = client.get_or_create_collection("test_collection")
except:
    test_coll = client.create_collection("test_collection")

print(f"Collection count before: {test_coll.count()}")

# Add a test document
print("\nAdding test document...")
test_coll.add(
    ids=["test1"],
    embeddings=[[0.1, 0.2, 0.3]],
    documents=["This is a test document"],
    metadatas=[{"type": "test"}]
)

print(f"Collection count after: {test_coll.count()}")

# Query it back
print("\nQuerying test document...")
results = test_coll.get(ids=["test1"])
print(f"Retrieved: {results}")

# List all collections
print("\nAll collections:")
for coll in client.list_collections():
    print(f"  {coll.name}: {coll.count()} items")
