"""
COMPREHENSIVE Automated testing script for all chatbot UI example queries.
Tests all 18 examples and VALIDATES that output matches expected format.
"""
import requests
import json
import time
import re

BASE_URL = "http://localhost:8080"
CHATBOT_URL = f"{BASE_URL}/api/chatbot/ask/"

def validate_metric_query(answer, data):
    """Validate metric query - should show numbers, NO recommendations."""
    issues = []
    answer_lower = answer.lower()
    
    if not re.search(r'\d+\.?\d*%', answer):
        issues.append("❌ Missing percentage values")
    if any(word in answer_lower for word in ['recommend', 'should', 'consider', 'suggest']):
        issues.append("❌ Contains recommendations (should be metrics only)")
    if data.get('graph_data'):
        issues.append("❌ Has graph (metrics shouldn't have graphs)")
    
    return issues

def validate_trend_query(answer, data):
    """Validate trend query - should have graph, summary, NO day-by-day."""
    issues = []
    answer_lower = answer.lower()
    
    if not data.get('graph_data'):
        issues.append("❌ Missing graph data")
    if 'date-by-date breakdown' in answer_lower:
        issues.append("❌ Has day-by-day breakdown (should be summary + graph only)")
    if not re.search(r'average|avg|peak|from.*to', answer_lower):
        issues.append("❌ Missing summary statistics")
    
    return issues

def validate_comparison_query(answer, data):
    """Validate comparison - should have RANK #1, #2, #3."""
    issues = []
    answer_lower = answer.lower()
    
    if 'rank' not in answer_lower:
        issues.append("❌ Missing RANK labels")
    server_count = sum(1 for s in ['sampleserver1', 'sampleserver2', 'sampleserver3'] if s in answer_lower)
    if server_count < 2:
        issues.append(f"❌ Only {server_count} server(s), should compare multiple")
    
    return issues

def validate_recommendation_query(answer, data):
    """Validate recommendation - should have advice, NO raw metrics."""
    issues = []
    answer_lower = answer.lower()
    
    if not any(w in answer_lower for w in ['recommend', 'should', 'consider', 'suggest', 'advice']):
        issues.append("❌ Missing recommendation keywords")
    if any(s in answer for s in ['CPU PERFORMANCE', 'MEMORY PERFORMANCE', 'DISK PERFORMANCE', 'NETWORK PERFORMANCE']):
        issues.append("❌ HAS RAW METRIC SECTIONS (should be recommendations only)")
    if not re.search(r'[•\-\d+\.]', answer):
        issues.append("❌ Missing bullet points/numbered steps")
    
    return issues

def validate_troubleshooting_query(answer, data):
    """Validate troubleshooting - should have steps, NO raw metrics."""
    issues = []
    answer_lower = answer.lower()
    
    if not any(w in answer_lower for w in ['step', 'check', 'verify', 'fix', 'troubleshoot']):
        issues.append("❌ Missing troubleshooting keywords")
    if any(s in answer for s in ['CPU PERFORMANCE', 'MEMORY PERFORMANCE']):
        issues.append("❌ HAS RAW METRIC SECTIONS (should be steps only)")
    
    return issues

def validate_root_cause_query(answer, data):
    """Validate root cause - should explain WHY."""
    issues = []
    answer_lower = answer.lower()
    
    if not any(w in answer_lower for w in ['because', 'cause', 'reason', 'due to', 'why']):
        issues.append("❌ Missing explanation keywords")
    if len(answer) < 100:
        issues.append("❌ Too short for root cause analysis")
    
    return issues

def validate_alerts_query(answer, data):
    """Validate alerts - should list issues."""
    issues = []
    answer_lower = answer.lower()
    
    if not any(w in answer_lower for w in ['alert', 'issue', 'problem', 'warning']):
        issues.append("❌ Missing alert/issue keywords")
    
    return issues

def validate_full_analysis_query(answer, data):
    """Validate full analysis - should be comprehensive."""
    issues = []
    answer_lower = answer.lower()
    
    metric_count = sum(1 for m in ['cpu', 'memory', 'disk', 'network'] if m in answer_lower)
    if metric_count < 2:
        issues.append(f"❌ Only {metric_count} metric(s), should be comprehensive")
    if len(answer) < 200:
        issues.append("❌ Too short for full analysis")
    
    return issues

TEST_QUERIES = [
    {"query": "what is cpu of server2", "validator": validate_metric_query, "intent": "metric"},
    {"query": "show memory of server3 on jan 5", "validator": validate_metric_query, "intent": "metric"},
    {"query": "cpu and memory of server1", "validator": validate_metric_query, "intent": "metric"},
    
    {"query": "cpu trend from jan 4 to jan 7", "validator": validate_trend_query, "intent": "trend"},
    {"query": "memory trend jan 5 from 10am to 2pm", "validator": validate_trend_query, "intent": "trend"},
    {"query": "cpu trend jan4 2pm to jan5 6am", "validator": validate_trend_query, "intent": "trend"},
    
    {"query": "compare all servers", "validator": validate_comparison_query, "intent": "comparison"},
    {"query": "which server has highest cpu", "validator": validate_comparison_query, "intent": "comparison"},
    
    {"query": "give me recommendations for server2", "validator": validate_recommendation_query, "intent": "recommendation"},
    {"query": "what should I do about server1", "validator": validate_recommendation_query, "intent": "recommendation"},
    
    {"query": "how to fix server3", "validator": validate_troubleshooting_query, "intent": "troubleshooting"},
    {"query": "troubleshooting steps for memory", "validator": validate_troubleshooting_query, "intent": "troubleshooting"},
    
    {"query": "why is server2 slow", "validator": validate_root_cause_query, "intent": "root_cause"},
    {"query": "explain the cpu issue", "validator": validate_root_cause_query, "intent": "root_cause"},
    
    {"query": "show me problems on server1", "validator": validate_alerts_query, "intent": "alerts"},
    {"query": "any alerts for server3", "validator": validate_alerts_query, "intent": "alerts"},
    
    {"query": "analyze server1 performance", "validator": validate_full_analysis_query, "intent": "full_analysis"},
    {"query": "give me full server3 analysis", "validator": validate_full_analysis_query, "intent": "full_analysis"}
]

def test_query(test_case):
    query = test_case["query"]
    validator = test_case["validator"]
    intent = test_case["intent"]
    
    print(f"\n{'='*80}")
    print(f"Query: {query}")
    print(f"Expected Intent: {intent}")
    print(f"{'='*80}")
    print("⏳ Sending request... (timeout: 5 minutes)")
    
    try:
        response = requests.post(CHATBOT_URL, json={"question": query}, timeout=300)
        if response.status_code != 200:
            print(f"❌ HTTP {response.status_code}")
            return False
        
        data = response.json()
        answer = data.get("answer", "")
        
        issues = validator(answer, data)
        
        if not issues:
            print(f"✅ PASSED")
            print(f"Preview: {answer[:150]}...")
            return True
        else:
            print(f"❌ FAILED:")
            for issue in issues:
                print(f"  {issue}")
            print(f"\nAnswer: {answer[:500]}...")
            return False
        
    except Exception as e:
        print(f"❌ ERROR: {e}")
        return False

print("\n" + "="*80)
print("COMPREHENSIVE CHATBOT VALIDATION TEST")
print("="*80)
print(f"Testing {len(TEST_QUERIES)} queries\n")

results = []
for i, test in enumerate(TEST_QUERIES, 1):
    print(f"\n[{i}/{len(TEST_QUERIES)}]")
    passed = test_query(test)
    results.append({"query": test["query"], "intent": test["intent"], "passed": passed})
    time.sleep(2)  # 2 second delay between queries

print("\n" + "="*80)
print("SUMMARY")
print("="*80)
passed = sum(1 for r in results if r["passed"])
print(f"\n✅ Passed: {passed}/{len(results)}")
print(f"❌ Failed: {len(results) - passed}/{len(results)}")

if passed < len(results):
    print("\nFailed:")
    for r in results:
        if not r["passed"]:
            print(f"  - [{r['intent']}] {r['query']}")
