import psycopg2
from psycopg2 import sql

def test_connection():
    """Test PostgreSQL/TimescaleDB connection."""
    
    # Database configuration - UPDATE THESE VALUES
    db_config = {
        'host': 'localhost',
        'port': '5432',
        'database': 'nmon_db',
        'user': 'MnsUser',  # Change to your username (e.g., 'MnsUser')
        'password': 'NMON2026'  # Change to your actual password (e.g., 'NMON2026')
    }
    

    
    conn = None
    cursor = None
    
    try:
        # Step 1: Test connection
        print("Step 1: Testing connection...")
        conn = psycopg2.connect(
            host=db_config['host'],
            port=db_config['port'],
            database=db_config['database'],
            user=db_config['user'],
            password=db_config['password']
        )
        cursor = conn.cursor()
        print("✓ Connection successful!")
        
        # Step 2: Check PostgreSQL version
        print("\nStep 2: Checking PostgreSQL version...")
        cursor.execute("SELECT version();")
        version = cursor.fetchone()
        print(f"✓ PostgreSQL version: {version[0][:50]}...")
        
        # Step 3: Check if TimescaleDB extension exists
        print("\nStep 3: Checking TimescaleDB extension...")
        cursor.execute("""
            SELECT extname, extversion 
            FROM pg_extension 
            WHERE extname = 'timescaledb';
        """)
        result = cursor.fetchone()
        
        if result:
            print(f"✓ TimescaleDB is installed: version {result[1]}")
        else:
            print("⚠ TimescaleDB extension not found!")
            print("  To install, run: CREATE EXTENSION IF NOT EXISTS timescaledb;")
        
        # Step 4: List existing tables
        print("\nStep 4: Checking existing tables...")
        cursor.execute("""
            SELECT table_name 
            FROM information_schema.tables 
            WHERE table_schema = 'public' 
            AND table_name LIKE 'nmon_%';
        """)
        tables = cursor.fetchall()
        
        if tables:
            print(f"✓ Found {len(tables)} ServerSense AI tables:")
            for table in tables:
                print(f"  - {table[0]}")
        else:
            print("  No ServerSense AI tables found (this is normal for first run)")
        
        # Step 5: Test write permissions
        print("\nStep 5: Testing write permissions...")
        cursor.execute("""
            CREATE TABLE IF NOT EXISTS test_connection_table (
                id SERIAL PRIMARY KEY,
                test_time TIMESTAMP DEFAULT NOW()
            );
        """)
        cursor.execute("INSERT INTO test_connection_table DEFAULT VALUES;")
        conn.commit()
        print("✓ Write permissions confirmed")
        
        # Cleanup test table
        cursor.execute("DROP TABLE IF EXISTS test_connection_table;")
        conn.commit()
        
        print("\n" + "=" * 60)
        print("✓ ALL TESTS PASSED!")
        print("=" * 60)
        print("\nYour database connection is working correctly.")
        print("You can now run: python nmon_parser.py")
        
    except psycopg2.OperationalError as e:
        print(f"\n✗ Connection failed!")
        print(f"Error: {e}")
        print("\nPossible solutions:")
        print("1. Check if PostgreSQL is running")
        print("2. Verify your username and password")
        print("3. Ensure the database 'nmon_db' exists")
        print("4. Check if PostgreSQL is listening on localhost:5432")
        
    except Exception as e:
        print(f"\n✗ Error: {e}")
        import traceback
        traceback.print_exc()
        
    finally:
        if cursor:
            cursor.close()
        if conn:
            conn.close()
            print("\nConnection closed.")


if __name__ == "__main__":
    test_connection()
