"""
LLM Tool Router for ServerSense AI Performance Monitoring Chatbot.

Implements function calling / tool use:
- LLM decides WHICH database tools to call based on the user's question
- Replaces hard-coded keyword matching for intent detection
- Falls back to existing keyword-based routing if LLM fails

The LLM receives a list of available "tools" (data fetching functions)
and selects which to invoke. This handles:
- Ambiguous queries the keyword matcher misses
- Complex multi-step questions
- Edge cases and unusual phrasing
"""
import json
import re
import llm_client
from typing import Dict, List, Optional, Tuple


# ─── Tool Definitions ────────────────────────────────────────────────────────
# Each tool represents a data-fetching capability the LLM can invoke.

AVAILABLE_TOOLS = [
    {
        "name": "get_metric_data",
        "description": "Fetch specific performance metric (CPU, memory, disk, or network) for a server on a specific date or date range. Use when user asks about specific numbers, usage percentages, or performance values.",
        "parameters": {
            "server": "Server name (e.g., prod-server-01) or 'all'",
            "metric": "One of: cpu, memory, disk, network",
            "date": "Optional date (e.g., 'Jan 5' or 'Jan 3 to Jan 7')"
        },
        "maps_to_intent": "metric"
    },
    {
        "name": "get_trend_data",
        "description": "Fetch performance trend over time with chart visualization. Use when user asks about trends, patterns over time, or wants to see a graph/chart.",
        "parameters": {
            "server": "Server name or 'all'",
            "metric": "One of: cpu, memory, disk, network",
            "date_range": "Date range (e.g., 'Jan 5 to Jan 10')"
        },
        "maps_to_intent": "trend"
    },
    {
        "name": "compare_servers",
        "description": "Compare performance across multiple servers. Use when user asks to compare, rank, find highest/lowest, or identify best/worst performing servers.",
        "parameters": {
            "metric": "One of: cpu, memory, disk, network, general",
            "date": "Optional date filter"
        },
        "maps_to_intent": "comparison"
    },
    {
        "name": "get_health_score",
        "description": "Get overall health score (0-100) for a server. Use when user asks about server health, status, condition, or 'how is server X doing'.",
        "parameters": {
            "server": "Server name"
        },
        "maps_to_intent": "health"
    },
    {
        "name": "detect_alerts",
        "description": "Find alerts, anomalies, problems, and issues for a server. Use when user asks about problems, issues, alerts, warnings, or anything wrong.",
        "parameters": {
            "server": "Server name or 'all'"
        },
        "maps_to_intent": "alerts"
    },
    {
        "name": "get_recommendations",
        "description": "Generate optimization recommendations for a server. Use when user asks for advice, suggestions, recommendations, or how to improve performance.",
        "parameters": {
            "server": "Server name"
        },
        "maps_to_intent": "recommendation"
    },
    {
        "name": "troubleshoot_server",
        "description": "Generate step-by-step troubleshooting guide. Use when user asks how to fix, resolve, diagnose, or troubleshoot issues.",
        "parameters": {
            "server": "Server name"
        },
        "maps_to_intent": "troubleshooting"
    },
    {
        "name": "analyze_root_cause",
        "description": "Perform root cause analysis to explain WHY issues are happening. Use when user asks 'why', 'what caused', 'reason for', or 'explain' about performance problems.",
        "parameters": {
            "server": "Server name"
        },
        "maps_to_intent": "root_cause"
    },
    {
        "name": "full_server_analysis",
        "description": "Comprehensive analysis of all metrics for a server with health score. Use when user asks to 'analyze', 'tell me about', or wants a complete overview.",
        "parameters": {
            "server": "Server name"
        },
        "maps_to_intent": "full_analysis"
    },
    {
        "name": "export_csv",
        "description": "Export performance data as downloadable CSV file. Use when user says 'export', 'download', 'csv', 'excel', or 'give me the data'.",
        "parameters": {
            "server": "Server name or 'all'",
            "metric": "One of: cpu, memory, disk, network, all",
            "date_range": "Optional date range"
        },
        "maps_to_intent": "csv_data"
    },
    {
        "name": "generate_pdf_report",
        "description": "Generate a PDF executive summary report for a server. Use when user says 'report', 'pdf', 'generate report', or 'executive summary'.",
        "parameters": {
            "server": "Server name or 'all'"
        },
        "maps_to_intent": "pdf_report"
    },
    {
        "name": "compare_time_periods",
        "description": "Compare performance between two time periods (day-over-day, week-over-week). Use when user says 'compare Jan 5 vs Jan 6', 'today vs yesterday', or 'week over week'.",
        "parameters": {
            "server": "Server name",
            "period1": "First time period",
            "period2": "Second time period"
        },
        "maps_to_intent": "time_comparison"
    }
]


def _build_tool_selection_prompt(question: str, server_names: List[str], conversation_context: str = "") -> str:
    """Build the prompt for LLM tool selection."""
    
    tools_desc = "\n".join([
        f"  {i+1}. {t['name']}: {t['description']}"
        for i, t in enumerate(AVAILABLE_TOOLS)
    ])
    
    server_list = ", ".join(server_names) if server_names else "prod-server-01, prod-server-02, prod-server-03"
    
    context_section = ""
    if conversation_context:
        context_section = f"\nPrevious conversation:\n{conversation_context}\n"
    
    # System prompt (cached by Ollama across calls)
    system = """You are a tool router for a server monitoring system.
Given the user's question, select the BEST tool. Respond ONLY in JSON: {"tool": "<name>", "server": "<name or all>", "metric": "<cpu|memory|disk|network|general>", "reason": "<why>"}
Rules: server number N → prod-server-NN (zero-padded). No server → "all". No metric → "general". compare/rank → compare_servers. how is server → get_health_score. alerts/problems → detect_alerts. numbers → get_metric_data. changes over time → get_trend_data."""

    user_msg = f"Available servers: {server_list}\nTools:\n{tools_desc}\n{context_section}\nQuestion: \"{question}\""

    return system, user_msg


def select_tool(question: str, server_names: List[str], 
                conversation_context: str = "",
                model: str = "gemma3:1b-it-q4_K_M") -> Optional[Dict]:
    """
    Use LLM to select the appropriate tool for the user's question.
    
    Args:
        question: User's question
        server_names: List of available server names
        conversation_context: Previous conversation for follow-up resolution
        model: Ollama model name
    
    Returns:
        Dict with tool selection: {"tool": str, "server": str, "metric": str, "intent": str}
        or None if LLM fails
    """
    prompt = _build_tool_selection_prompt(question, server_names, conversation_context)
    system_msg, user_msg = prompt
    
    try:
        response = llm_client.chat(
            model=model,
            messages=[
                {'role': 'system', 'content': system_msg},
                {'role': 'user', 'content': user_msg}
            ],
            options={
                'temperature': 0.1,
                'num_predict': 100
            }
        )
        
        raw = response['message']['content'].strip()
        
        # Extract JSON from response (handle markdown wrapping)
        json_match = re.search(r'\{[^{}]+\}', raw)
        if not json_match:
            print(f"[TOOL ROUTER] No JSON found in LLM response: {raw[:200]}")
            return None
        
        parsed = json.loads(json_match.group())
        
        tool_name = parsed.get("tool", "")
        server = parsed.get("server", "all")
        metric = parsed.get("metric", "general")
        reason = parsed.get("reason", "")
        
        # Validate tool name
        valid_tools = {t["name"] for t in AVAILABLE_TOOLS}
        if tool_name not in valid_tools:
            print(f"[TOOL ROUTER] Invalid tool '{tool_name}', falling back")
            return None
        
        # Map tool name to intent
        tool_def = next((t for t in AVAILABLE_TOOLS if t["name"] == tool_name), None)
        intent = tool_def["maps_to_intent"] if tool_def else "metric"
        
        result = {
            "tool": tool_name,
            "server": server,
            "metric": metric,
            "intent": intent,
            "reason": reason,
        }
        
        print(f"[TOOL ROUTER] Selected: {tool_name} → intent={intent}, server={server}, metric={metric}")
        print(f"[TOOL ROUTER] Reason: {reason}")
        
        return result
    
    except json.JSONDecodeError as e:
        print(f"[TOOL ROUTER] JSON parse error: {e}")
        return None
    except Exception as e:
        print(f"[TOOL ROUTER] LLM error: {e}")
        return None


def get_tool_intent(question: str, server_names: List[str],
                    conversation_context: str = "",
                    model: str = "gemma3:1b-it-q4_K_M") -> Tuple[Optional[str], Optional[str], Optional[str]]:
    """
    High-level function: get intent, server, and metric from LLM tool routing.
    
    Returns:
        Tuple of (intent, server_target, metric_target) or (None, None, None) on failure
    """
    result = select_tool(question, server_names, conversation_context, model)
    
    if not result:
        return None, None, None
    
    return result["intent"], result["server"], result["metric"]


def should_use_tool_routing(question: str) -> bool:
    """
    Heuristic to decide if LLM tool routing would add value over keyword matching.
    
    Use tool routing for:
    - Ambiguous questions
    - Questions without clear keywords
    - Complex multi-part questions
    
    Skip tool routing for:
    - Clear keyword matches (saves an LLM call)
    - Very short questions (< 3 words after cleanup)
    """
    question_lower = question.lower().strip()
    
    # Clear keyword patterns that don't need LLM routing
    clear_patterns = [
        r'\bexport\b.*\bcsv\b',
        r'\bdownload\b',
        r'\bpdf\b.*\breport\b',
        r'\bgenerate\b.*\breport\b',
        r'\bcompare\b.*\bserver',
        r'\brank\b.*\bserver',
        r'\btrend\b.*\bjan\b',
    ]
    
    for pattern in clear_patterns:
        if re.search(pattern, question_lower):
            return False  # Keyword matching is sufficient
    
    # Use tool routing for ambiguous questions
    ambiguous_indicators = [
        len(question_lower.split()) <= 3,  # Very short
        '?' in question,  # Questions
        not any(kw in question_lower for kw in ['cpu', 'memory', 'disk', 'network', 'server', 'trend', 'compare', 'export', 'report']),  # No clear keywords
    ]
    
    return any(ambiguous_indicators)
