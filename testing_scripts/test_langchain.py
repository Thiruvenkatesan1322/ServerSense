"""
Test LangChain Integration for ServerSense AI Monitoring
Demonstrates advanced features: RAG, prompt chains, semantic search
"""
from langchain_service import NmonLangChainService
from datetime import datetime


def test_langchain_features():
    """Test all LangChain features."""
    
    print("="*70)
    print("ServerSense AI LangChain Integration Test")
    print("="*70)
    
    # Initialize service
    print("\n1. Initializing LangChain service...")
    try:
        lc_service = NmonLangChainService()
        print("✅ LangChain service initialized successfully")
        print(f"   - LLM: Ollama Gemma3:1b")
        print(f"   - ChromaDB: localhost:8000")
        print(f"   - Collections: incident_knowledge, normal_patterns, performance_patterns")
    except Exception as e:
        print(f"❌ Failed to initialize: {e}")
        return
    
    # Test 1: Intent Extraction
    print("\n" + "="*70)
    print("2. Testing Intent Extraction")
    print("="*70)
    
    test_questions = [
        "What's wrong with Sampleserver2?",
        "Show me CPU usage across all servers",
        "Memory is at 95% on server 3, what should I do?",
        "Compare network traffic between servers"
    ]
    
    for q in test_questions:
        print(f"\nQuestion: {q}")
        intent = lc_service.extract_intent(q)
        print(f"  Server: {intent['server']}")
        print(f"  Metric: {intent['metric']}")
        print(f"  Type: {intent['type']}")
    
    # Test 2: Semantic Search for Incidents
    print("\n" + "="*70)
    print("3. Testing Semantic Search for Similar Incidents")
    print("="*70)
    
    search_queries = [
        "High memory usage and system slowdown",
        "CPU usage spikes to 100% randomly",
        "Disk I/O bottleneck",
        "Network packet loss"
    ]
    
    for query in search_queries:
        print(f"\nSearching for: {query}")
        incidents = lc_service.find_similar_incidents(query, k=2)
        
        if incidents:
            for i, inc in enumerate(incidents, 1):
                print(f"  Match {i}: {inc['metadata'].get('incident_type', 'Unknown')}")
                print(f"    Similarity: {inc['similarity']*100:.1f}%")
                print(f"    Content: {inc['content'][:100]}...")
        else:
            print("  No similar incidents found")
    
    # Test 3: Add New Incident to Knowledge Base
    print("\n" + "="*70)
    print("4. Testing Adding Incident to Knowledge Base")
    print("="*70)
    
    print("\nAdding new incident: disk_io_saturation")
    lc_service.add_incident_to_kb(
        incident_type="disk_io_saturation",
        description="Disk busy at 100%, applications experiencing slow response times. Large log files filling disk space.",
        solution="Implemented log rotation policy, moved logs to separate partition, added disk monitoring alerts, cleaned up old backup files.",
        metrics={
            "cpu": 45.3,
            "memory": 67.8,
            "disk_busy": 98.5,
            "network_rx": 125.3,
            "network_tx": 89.7,
            "disk_read": 450.2,
            "disk_write": 380.5,
            "swap_used": 15.2,
            "cpu_wait": 35.8
        },
        hostname="Sampleserver1"
    )
    
    # Test 4: Full Analysis Pipeline (RAG)
    print("\n" + "="*70)
    print("5. Testing Full Analysis Pipeline with RAG")
    print("="*70)
    
    test_question = "Server has 95% memory usage and high CPU wait time, what's happening?"
    print(f"\nQuestion: {test_question}")
    print("\nFetching analysis...")
    
    # Simulate TimescaleDB data
    sample_timescale_data = """
    Current Metrics for Sampleserver2:
    - CPU: 87.3% (Rank #1 - HIGHEST)
    - Memory: 95.2% (Rank #1 - HIGHEST) 
    - Disk Busy: 78.5%
    - Network RX: 234 KB/s
    - CPU Wait: 42.1% (HIGH)
    - Swap Usage: 34.2% (ELEVATED)
    
    Context:
    - Memory pressure events: 45 in last hour
    - CPU saturation events: 23 in last hour
    - Utilization category: CRITICAL
    """
    
    try:
        response = lc_service.analyze_with_retrieval(
            question=test_question,
            timescale_data=sample_timescale_data
        )
        
        print("\n" + "-"*70)
        print("LangChain RAG Response:")
        print("-"*70)
        print(response)
        print("-"*70)
        
    except Exception as e:
        print(f"❌ Analysis failed: {e}")
    
    # Test 5: Create QA Chain
    print("\n" + "="*70)
    print("6. Testing Question-Answering Chain")
    print("="*70)
    
    print("\nCreating QA chain over incident knowledge base...")
    qa_chain = lc_service.create_qa_chain("incident_knowledge")
    
    if qa_chain:
        print("✅ QA chain created successfully")
        
        qa_question = "What should I do when memory usage is above 90%?"
        print(f"\nQA Question: {qa_question}")
        
        try:
            result = qa_chain({"query": qa_question})
            print("\nQA Answer:")
            print(result['result'])
            
            if result.get('source_documents'):
                print(f"\nSources: {len(result['source_documents'])} documents")
        except Exception as e:
            print(f"❌ QA chain error: {e}")
    else:
        print("❌ QA chain not available")
    
    # Summary
    print("\n" + "="*70)
    print("Test Summary")
    print("="*70)
    print("""
✅ LangChain Features Tested:
   1. Intent extraction with structured prompts
   2. Semantic search over incident knowledge
   3. Adding incidents to vector store
   4. Retrieval-Augmented Generation (RAG)
   5. Question-Answering chains

🎯 Benefits of LangChain Integration:
   - Better prompt management with templates
   - Advanced semantic search capabilities
   - Document chunking and text splitting
   - Chain of thought reasoning
   - Easy integration with multiple LLMs
   - Built-in ChromaDB vector store support
   - Retrieval-augmented generation (RAG)
   
📊 Use Cases:
   - Standard chatbot: /api/chatbot/ask/
   - LangChain RAG: /api/chatbot/langchain/
   - Both endpoints available for comparison
    """)


if __name__ == "__main__":
    test_langchain_features()
