"""
Automated testing script for all chatbot UI example queries.
Tests all 16 examples from the chatbot.html "What You Can Ask" section.
"""
import requests
import json
import time

# Django server URL
BASE_URL = "http://localhost:8080"
CHATBOT_URL = f"{BASE_URL}/api/chatbot/ask/"

# All 16 example queries from chatbot UI
TEST_QUERIES = [
    # 1. Metrics & Values (3 queries)
    {
        "query": "what is cpu of server2",
        "intent": "metric",
        "expected": ["CPU", "Sampleserver2", "%"],
        "should_not_have": ["graph_data", "recommendations"]
    },
    {
        "query": "show memory of server3 on jan 5",
        "intent": "metric",
        "expected": ["Memory", "Sampleserver3", "January 5"],
        "should_not_have": ["graph_data"]
    },
    {
        "query": "cpu and memory of server1",
        "intent": "metric",
        "expected": ["CPU", "Memory", "Sampleserver1"],
        "should_not_have": ["graph_data"]
    },
    
    # 2. Trends & Time Ranges (3 queries)
    {
        "query": "cpu trend from jan 4 to jan 7",
        "intent": "trend",
        "expected": ["graph_data", "CPU"],
        "should_not_have": ["DATE-BY-DATE BREAKDOWN"]
    },
    {
        "query": "memory trend jan 5 from 10am to 2pm",
        "intent": "trend",
        "expected": ["graph_data", "Memory", "10am", "2pm"],
        "should_not_have": ["DATE-BY-DATE BREAKDOWN"]
    },
    {
        "query": "cpu trend jan4 2pm to jan5 6am",
        "intent": "trend",
        "expected": ["graph_data", "CPU"],
        "should_not_have": ["DATE-BY-DATE BREAKDOWN"]
    },
    
    # 3. Comparisons (2 queries)
    {
        "query": "compare all servers",
        "intent": "comparison",
        "expected": ["RANK", "Sampleserver1", "Sampleserver2"],
        "should_not_have": ["graph_data"]
    },
    {
        "query": "which server has highest cpu",
        "intent": "comparison",
        "expected": ["RANK", "HIGHEST", "CPU"],
        "should_not_have": ["graph_data"]
    },
    
    # 4. Recommendations (2 queries)
    {
        "query": "give me recommendations for server2",
        "intent": "recommendation",
        "expected": ["recommendation", "Sampleserver2"],
        "should_not_have": ["CPU PERFORMANCE", "MEMORY PERFORMANCE", "DISK PERFORMANCE"]
    },
    {
        "query": "what should I do about server1",
        "intent": "recommendation",
        "expected": ["recommendation"],
        "should_not_have": ["CPU PERFORMANCE", "MEMORY PERFORMANCE"]
    },
    
    # 5. Troubleshooting (2 queries)
    {
        "query": "how to fix server3",
        "intent": "troubleshooting",
        "expected": ["step", "troubleshoot"],
        "should_not_have": ["CPU PERFORMANCE", "MEMORY PERFORMANCE"]
    },
    {
        "query": "troubleshooting steps for memory",
        "intent": "troubleshooting",
        "expected": ["step", "memory"],
        "should_not_have": []
    },
    
    # 6. Root Cause (2 queries)
    {
        "query": "why is server2 slow",
        "intent": "root_cause",
        "expected": ["cause", "reason", "because"],
        "should_not_have": []
    },
    {
        "query": "explain the cpu issue",
        "intent": "root_cause",
        "expected": ["cpu", "explain"],
        "should_not_have": []
    },
    
    # 7. Alerts & Issues (2 queries)
    {
        "query": "show me problems on server1",
        "intent": "alerts",
        "expected": ["alert", "issue", "problem", "Sampleserver1"],
        "should_not_have": []
    },
    {
        "query": "any alerts for server3",
        "intent": "alerts",
        "expected": ["alert", "Sampleserver3"],
        "should_not_have": []
    },
    
    # 8. Full Analysis (2 queries)
    {
        "query": "analyze server1 performance",
        "intent": "full_analysis",
        "expected": ["analysis", "CPU", "Memory", "Sampleserver1"],
        "should_not_have": []
    },
    {
        "query": "give me full server3 analysis",
        "intent": "full_analysis",
        "expected": ["analysis", "Sampleserver3"],
        "should_not_have": []
    }
]

def test_query(test_case):
    """Test a single query and validate response."""
    query = test_case["query"]
    intent = test_case["intent"]
    expected = test_case["expected"]
    should_not_have = test_case["should_not_have"]
    
    print(f"\n{'='*80}")
    print(f"Testing: {query}")
    print(f"Expected Intent: {intent}")
    print(f"{'='*80}")
    
    try:
        # Send POST request
        response = requests.post(
            CHATBOT_URL,
            json={"question": query},
            headers={"Content-Type": "application/json"},
            timeout=30
        )
        
        if response.status_code != 200:
            print(f"❌ FAILED - Status Code: {response.status_code}")
            print(f"Response: {response.text}")
            return False
        
        data = response.json()
        answer = data.get("answer", "")
        answer_lower = answer.lower()
        
        # Check for expected content
        passed = True
        for item in expected:
            if item.lower() not in answer_lower and item not in data:
                print(f"❌ Missing expected: '{item}'")
                passed = False
        
        # Check for content that shouldn't be there
        for item in should_not_have:
            if item.lower() in answer_lower or item in data:
                print(f"❌ Should NOT have: '{item}'")
                passed = False
                
        # Print summary
        if passed:
            print(f"✅ PASSED")
            print(f"Answer preview: {answer[:200]}...")
        else:
            print(f"❌ FAILED")
            print(f"Full answer:\n{answer}\n")
            if "graph_data" in data:
                print(f"Graph data present: {len(data['graph_data'])} datasets")
        
        return passed
        
    except Exception as e:
        print(f"❌ ERROR: {e}")
        return False

def run_all_tests():
    """Run all test cases."""
    print("\n" + "="*80)
    print("CHATBOT UI EXAMPLES - AUTOMATED TEST SUITE")
    print("="*80)
    print(f"Testing {len(TEST_QUERIES)} queries from chatbot.html\n")
    
    results = []
    for i, test_case in enumerate(TEST_QUERIES, 1):
        print(f"\n[Test {i}/{len(TEST_QUERIES)}]")
        passed = test_query(test_case)
        results.append({
            "query": test_case["query"],
            "intent": test_case["intent"],
            "passed": passed
        })
        time.sleep(0.5)  # Avoid overwhelming the server
    
    # Print summary
    print("\n" + "="*80)
    print("TEST SUMMARY")
    print("="*80)
    
    passed_count = sum(1 for r in results if r["passed"])
    failed_count = len(results) - passed_count
    
    print(f"\n✅ Passed: {passed_count}/{len(results)}")
    print(f"❌ Failed: {failed_count}/{len(results)}")
    
    if failed_count > 0:
        print("\nFailed queries:")
        for r in results:
            if not r["passed"]:
                print(f"  - [{r['intent']}] {r['query']}")
    
    print("\n" + "="*80)

if __name__ == "__main__":
    print("Starting test suite...")
    print("Make sure Django server is running on http://localhost:8000\n")
    run_all_tests()
