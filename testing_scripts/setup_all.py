"""
MASTER SETUP SCRIPT
Runs all steps to set up 5 servers with 10 days of data
"""
import subprocess
import sys

def run_script(script_name, description):
    """Run a Python script and display output."""
    print("\n" + "=" * 70)
    print(f"▶️  {description}")
    print("=" * 70)
    
    try:
        result = subprocess.run(
            [sys.executable, script_name],
            capture_output=False,
            text=True,
            check=True
        )
        print(f"✅ {description} - COMPLETE!\n")
        return True
    except subprocess.CalledProcessError as e:
        print(f"❌ {description} - FAILED!")
        print(f"Error: {e}")
        return False

def main():
    print("=" * 70)
    print("🚀 SERVERSENSE AI MONITORING SYSTEM - COMPLETE SETUP")
    print("=" * 70)
    print("\nThis will:")
    print("  1. Clear all old data from databases")
    print("  2. Generate 10 days of data for 5 servers (Jan 1-10, 2026)")
    print("  3. Populate Vector DB with patterns and incidents")
    print("\n⏱️  Estimated time: 6-8 minutes")
    print("\nPress Enter to continue or Ctrl+C to cancel...")
    input()
    
    # Step 1: Clear data
    if not run_script("clear_all_data.py", "Step 1/3: Clearing old data"):
        print("\n❌ Setup failed at step 1!")
        return
    
    # Step 2: Generate data
    if not run_script("generate_5_servers_10_days.py", "Step 2/3: Generating 5 servers × 10 days data"):
        print("\n❌ Setup failed at step 2!")
        return
    
    # Step 3: Populate Vector DB
    if not run_script("populate_vectordb_5servers.py", "Step 3/3: Populating Vector DB"):
        print("\n❌ Setup failed at step 3!")
        return
    
    # Success!
    print("\n" + "=" * 70)
    print("✅ SETUP COMPLETE!")
    print("=" * 70)
    print("\n📊 Your system now has:")
    print("   • 5 servers: Sampleserver1, 2, 3, 4, 5")
    print("   • 10 days: January 1-10, 2026")
    print("   • 288,000 time-series records in TimescaleDB")
    print("   • 58 vector patterns in ChromaDB")
    print("   • Interactive charts for trend queries")
    print("\n🤖 Start using your AI chatbot:")
    print("   http://localhost:8080/chatbot/")
    print("\n📝 Try these queries:")
    print("   • 'How is Sampleserver2 doing?'")
    print("   • 'Show me CPU of server3 from jan 2 to 5' (with chart!)")
    print("   • 'Are there any anomalies?'")
    print("   • 'Compare all servers'")
    print("\n" + "=" * 70)

if __name__ == "__main__":
    try:
        main()
    except KeyboardInterrupt:
        print("\n\n❌ Setup cancelled by user.")
        sys.exit(1)
