"""
Clear all data from TimescaleDB and Vector DB
Prepares for fresh data import
"""
import psycopg2
import chromadb
import os

# Disable telemetry
os.environ["ANONYMIZED_TELEMETRY"] = "False"
os.environ["CHROMA_TELEMETRY"] = "False"

def clear_timescaledb():
    """Delete all data from TimescaleDB analytics tables."""
    print("🗑️  Clearing TimescaleDB data...")
    
    conn = psycopg2.connect(
        dbname="nmon_db",
        user="MnsUser",
        password="NMON2026",
        host="localhost",
        port="5432"
    )
    
    cursor = conn.cursor()
    
    tables = [
        'nmon_cpu_analytics',
        'nmon_memory_analytics',
        'nmon_disk_analytics',
        'nmon_network_analytics'
    ]
    
    for table in tables:
        try:
            cursor.execute(f"DELETE FROM {table}")
            deleted = cursor.rowcount
            print(f"   ✅ Deleted {deleted} records from {table}")
        except Exception as e:
            print(f"   ❌ Error deleting from {table}: {e}")
    
    conn.commit()
    cursor.close()
    conn.close()
    
    print("✅ TimescaleDB cleared!\n")


def clear_vectordb():
    """Delete all collections from ChromaDB."""
    print("🗑️  Clearing Vector DB data...")
    
    try:
        client = chromadb.HttpClient(
            host="localhost",
            port=8000,
            settings=chromadb.Settings(anonymized_telemetry=False)
        )
        
        collections = ['performance_patterns', 'incident_knowledge', 'normal_patterns']
        
        for collection_name in collections:
            try:
                client.delete_collection(name=collection_name)
                print(f"   ✅ Deleted collection: {collection_name}")
            except Exception as e:
                print(f"   ⚠️  Collection {collection_name} doesn't exist or error: {e}")
        
        print("✅ Vector DB cleared!\n")
        
    except Exception as e:
        print(f"❌ Error connecting to ChromaDB: {e}")
        print("   Make sure ChromaDB server is running on localhost:8000")


if __name__ == "__main__":
    print("=" * 60)
    print("CLEARING ALL DATA FROM DATABASES")
    print("=" * 60)
    print()
    
    # Clear TimescaleDB
    clear_timescaledb()
    
    # Clear Vector DB
    clear_vectordb()
    
    print("=" * 60)
    print("✅ ALL DATA CLEARED!")
    print("=" * 60)
    print("\nReady for fresh data import.")
