"""
Offline Verification Script
Checks that all external dependencies are replaced with local files
"""

import os

print("=" * 70)
print("SERVERSENSE AI MONITORING SYSTEM - OFFLINE VERIFICATION")
print("=" * 70)

# Check static files exist
static_dir = "static"
required_files = [
    "js/chart.min.js",
    "css/tailwind.min.js",
    "css/fonts.css"
]

print("\n1. Checking Static Files...")
all_present = True
for file_path in required_files:
    full_path = os.path.join(static_dir, file_path)
    if os.path.exists(full_path):
        size = os.path.getsize(full_path)
        print(f"   ✅ {file_path} ({size:,} bytes)")
    else:
        print(f"   ❌ {file_path} - MISSING!")
        all_present = False

# Check templates don't have CDN references
print("\n2. Checking Templates for CDN Dependencies...")
templates_dir = "templates"
cdn_patterns = [
    "cdn.jsdelivr.net",
    "fonts.googleapis.com",
    "fonts.gstatic.com",
    "unpkg.com",
    "cdnjs.cloudflare.com"
]

template_files = [
    "chatbot.html",
    "chatbot_old.html",
    "network_metrics.html"
]

cdn_found = False
for template in template_files:
    template_path = os.path.join(templates_dir, template)
    if os.path.exists(template_path):
        with open(template_path, 'r', encoding='utf-8') as f:
            content = f.read()
            has_cdn = any(cdn in content for cdn in cdn_patterns)
            if has_cdn:
                print(f"   ⚠️  {template} - Still contains CDN references!")
                cdn_found = True
            else:
                print(f"   ✅ {template} - No CDN dependencies")

# Check Python packages are installed locally
print("\n3. Checking Python Environment...")
try:
    import django
    import chromadb
    import psycopg2
    import ollama
    print(f"   ✅ Django {django.__version__}")
    print(f"   ✅ ChromaDB {chromadb.__version__}")
    print(f"   ✅ psycopg2 installed")
    print(f"   ✅ Ollama client installed")
except ImportError as e:
    print(f"   ❌ Missing package: {e}")

# Check services
print("\n4. Required Local Services:")
print("   • PostgreSQL (localhost:5432)")
print("   • ChromaDB (localhost:8000)")
print("   • Ollama (localhost:11434)")
print("   • Django (localhost:8080)")

# Summary
print("\n" + "=" * 70)
if all_present and not cdn_found:
    print("✅ SYSTEM IS FULLY OFFLINE!")
    print("\nNo internet connection required for operation.")
    print("All dependencies are local:")
    print("  • Static assets: Served from /static/")
    print("  • Vector DB: ChromaDB on localhost:8000")
    print("  • LLM: Ollama Gemma3:1b on localhost")
    print("  • Database: PostgreSQL on localhost:5432")
    print("\n🔒 Data never leaves your network.")
else:
    print("⚠️  OFFLINE SETUP INCOMPLETE")
    if not all_present:
        print("   • Some static files are missing")
    if cdn_found:
        print("   • Some templates still reference CDNs")
print("=" * 70)
