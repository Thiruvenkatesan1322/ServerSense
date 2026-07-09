import chromadb
from chromadb.config import Settings
import sys

def test_chromadb_connection():
    """Test ChromaDB connection and basic operations"""
    
    try:
        # Connect to ChromaDB (default Docker setup runs on localhost:8000)
        print("Attempting to connect to ChromaDB...")
        client = chromadb.HttpClient(host="localhost", port=8000)
        
        # Test heartbeat
        print("Testing heartbeat...")
        heartbeat = client.heartbeat()
        print(f"✓ ChromaDB is running! Heartbeat: {heartbeat}")
        
        # List existing collections
        print("\nListing collections...")
        collections = client.list_collections()
        print(f"✓ Found {len(collections)} collection(s)")
        for col in collections:
            print(f"  - {col.name}")
        
        # Create a test collection
        print("\nCreating test collection...")
        test_collection_name = "test_collection"
        
        # Delete if exists
        try:
            client.delete_collection(test_collection_name)
            print(f"  Deleted existing '{test_collection_name}'")
        except:
            pass
        
        collection = client.create_collection(name=test_collection_name)
        print(f"✓ Created collection: {test_collection_name}")
        
        # Add test documents
        print("\nAdding test documents...")
        collection.add(
            documents=["This is a test document", "This is another test document"],
            metadatas=[{"source": "test1"}, {"source": "test2"}],
            ids=["id1", "id2"]
        )
        print("✓ Added 2 test documents")
        
        # Query the collection
        print("\nQuerying collection...")
        results = collection.query(
            query_texts=["test document"],
            n_results=2
        )
        print(f"✓ Query successful! Found {len(results['ids'][0])} results")
        
        # Get collection count
        count = collection.count()
        print(f"✓ Collection contains {count} documents")
        
        # Cleanup
        print("\nCleaning up...")
        client.delete_collection(test_collection_name)
        print(f"✓ Deleted test collection")
        
        print("\n" + "="*50)
        print("SUCCESS: ChromaDB is running correctly!")
        print("="*50)
        return True
        
    except Exception as e:
        print("\n" + "="*50)
        print(f"ERROR: Failed to connect to ChromaDB")
        print("="*50)
        print(f"\nError details: {str(e)}")
        print("\nTroubleshooting:")
        print("1. Make sure ChromaDB Docker container is running:")
        print("   docker ps | grep chroma")
        print("\n2. Start ChromaDB if not running:")
        print("   docker run -p 8000:8000 chromadb/chroma")
        print("\n3. Check if port 8000 is accessible:")
        print("   curl http://localhost:8000/api/v1/heartbeat")
        return False

if __name__ == "__main__":
    success = test_chromadb_connection()
    sys.exit(0 if success else 1)
