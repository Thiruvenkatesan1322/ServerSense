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
    """Delete all collections from the active vector DB (Qdrant or ChromaDB)."""
    print("🗑️  Clearing Vector DB data...")

    try:
        import sys
        sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
        import config
        from vector_store import get_vector_store

        store = get_vector_store()
        collections = ['performance_patterns', 'incident_knowledge',
                       'normal_patterns', 'knowledge_base', 'timeseries_patterns']

        for collection_name in collections:
            try:
                store.reset_collection(collection_name)
                print(f"   ✅ Reset collection: {collection_name}")
            except Exception as e:
                print(f"   ⚠️  Collection {collection_name} error: {e}")

        print(f"✅ Vector DB ({config.VECTOR_DB}) cleared!\n")

    except Exception as e:
        print(f"❌ Error connecting to vector DB: {e}")
        print("   Make sure the configured vector DB (Qdrant/ChromaDB) is running.")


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
