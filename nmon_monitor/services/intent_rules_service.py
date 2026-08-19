"""Deterministic high-signal intent rules for ServerSense chatbot routing."""
from __future__ import annotations

import json
import re
from typing import Any, Callable, Dict, Iterable, Optional, Tuple

import llm_client


INTENT_TAXONOMY = (
    "nl_query", "csv_data", "pdf_report", "health", "time_comparison",
    "forecast", "baseline", "historical_search", "recurrence", "episodes", "comparison",
    "alerts", "root_cause", "recommendation", "troubleshooting",
    "compound", "trend", "full_analysis", "metric", "knowledge_graph",
)

UNSUPPORTED_INTENT = "unsupported"
SEMANTIC_CONFIDENCE_THRESHOLD = 0.70
_EXPLICIT_QUERY = re.compile(
    r"^\s*(?:query|run query|sql query|data query|db query)\b",
    re.IGNORECASE,
)

CAPABILITY_REGISTRY = {
    "metric": "Read exact CPU, memory, disk, or network measurements for monitored servers and dates.",
    "health": "Summarize monitored server health from available resource metrics.",
    "comparison": "Compare or rank monitored servers by available performance metrics.",
    "time_comparison": "Compare available performance metrics between two time periods.",
    "trend": "Show historical metric trends and charts.",
    "alerts": "Detect metric anomalies, pressure, saturation, and warning conditions.",
    "baseline": "Compare metrics with time-aware expected ranges.",
    "episodes": "Group metric anomalies into incident episodes.",
    "recurrence": "Find recurring or repeated metric patterns.",
    "historical_search": "Find historical windows matching requested metric behavior.",
    "root_cause": "Analyze metric-level correlations and lead/lag relationships only.",
    "forecast": "Forecast metric capacity and threshold timing.",
    "recommendation": "Provide governed performance recommendations from measured evidence and playbooks.",
    "troubleshooting": "Provide evidence-based server performance troubleshooting steps.",
    "full_analysis": "Summarize all available performance metrics for a monitored server.",
    "compound": "Combine available metric analysis with recommendations or troubleshooting.",
    "nl_query": "Run guarded aggregate queries over supported performance metric tables.",
    "csv_data": "Export supported performance metrics as CSV data.",
    "pdf_report": "Generate performance reports from supported monitoring data.",
    "knowledge_graph": "Answer ownership, team, agent, workload, dependency, business-impact, RTO/RPO, incident, playbook, and mapped metric-relationship questions from Neo4j.",
}

def supported_capabilities() -> Tuple[str, ...]:
    """Return the only intent labels the chatbot is allowed to execute."""
    return tuple(CAPABILITY_REGISTRY)


def build_semantic_intent_messages(question: str) -> list[Dict[str, str]]:
    """Build the closed-world LLM intent-classification prompt."""
    capabilities = "\n".join(
        f"- {intent}: {description}"
        for intent, description in CAPABILITY_REGISTRY.items()
    )
    return [
        {
            "role": "system",
            "content": (
                "Classify the user's meaning against the closed ServerSense capability list.\n"
                "Return JSON only: "
                '{"intent":"<label-or-unsupported>","confidence":<0-to-1>}.\n'
                "Never invent a label. Choose unsupported when the request needs unavailable "
                "process identity, application logs, deployment events, configuration changes, "
                "security investigation, command execution, or unrelated general knowledge.\n\n"
                "Important boundaries:\n"
                "- A direct CPU, memory, disk, or network value for a monitored server/date is metric.\n"
                "- Requests to plot, graph, chart, or show a metric over time or across a date range are trend, not metric.\n"
                "- Normal, abnormal, typical, or expected-range questions are baseline.\n"
                "- Cross-metric correlation, causation, or lead/lag questions are root_cause.\n"
                "- Questions asking whether a spike is happening again, recurring, repeated, or how often it occurred are recurrence; constrained matching windows are historical_search.\n"
                "- Advice is recommendation; diagnostic steps are troubleshooting; asking the system to execute an action is unsupported.\n"
                "- Exact process/query/log/deployment attribution is unsupported.\n\n"
                "- Ownership, team, installed-agent, workload, dependency, business-impact, RTO/RPO, and mapped operational topology questions are knowledge_graph.\n\n"
                "- Inventory/compliance questions asking which servers have or are missing Qualys, Control-M, ITM, or SCOM are knowledge_graph.\n\n"
                f"Supported capabilities:\n{capabilities}"
            ),
        },
        {"role": "user", "content": question},
    ]


def parse_semantic_intent_response(content: str) -> Dict[str, Any]:
    """Validate an LLM classification against the closed registry."""
    raw = (content or "").strip()
    if raw.startswith("```"):
        raw = re.sub(r"^```(?:json)?\s*|\s*```$", "", raw, flags=re.IGNORECASE)
    try:
        payload = json.loads(raw)
    except (TypeError, ValueError, json.JSONDecodeError):
        return {
            "intent": UNSUPPORTED_INTENT,
            "confidence": 0.0,
            "supported": False,
            "source": "invalid_semantic_response",
        }

    intent = str(payload.get("intent", "")).strip().lower()
    try:
        confidence = float(payload.get("confidence", 0.0))
    except (TypeError, ValueError):
        confidence = 0.0
    confidence = max(0.0, min(1.0, confidence))
    supported = (
        intent in CAPABILITY_REGISTRY
        and confidence >= SEMANTIC_CONFIDENCE_THRESHOLD
    )
    return {
        "intent": intent if supported else UNSUPPORTED_INTENT,
        "confidence": confidence,
        "supported": supported,
        "source": "semantic_llm",
    }


def classify_semantic_intent(
    question: str,
    chat: Optional[Callable[..., Dict[str, Any]]] = None,
) -> Dict[str, Any]:
    """Classify intent with the active chat LLM and fail closed on errors."""
    text = (question or "").strip()
    if not text:
        return {
            "intent": UNSUPPORTED_INTENT,
            "confidence": 0.0,
            "supported": False,
            "source": "empty_question",
        }
    try:
        response = (chat or llm_client.chat)(
            messages=build_semantic_intent_messages(text),
            options={"temperature": 0.0, "num_predict": 50},
        )
        content = ((response or {}).get("message") or {}).get("content", "")
        return parse_semantic_intent_response(content)
    except Exception as error:
        return {
            "intent": UNSUPPORTED_INTENT,
            "confidence": 0.0,
            "supported": False,
            "source": "semantic_llm_unavailable",
            "error": str(error),
        }


def unsupported_capability_answer() -> str:
    """Return a deterministic response for unsupported or unverified requests."""
    return (
        "That request is not available in ServerSense with the data and tools currently connected. "
        "I will not infer or invent an answer.\n\n"
        "I can analyze monitored CPU, memory, disk, and network metrics; compare servers and time "
        "periods; detect anomalies and recurring incidents; calculate baselines, correlations, and "
        "forecasts; provide evidence-based playbooks; inspect server ownership, installed agents, "
        "workloads, dependencies, and business impact; and generate supported exports or reports."
    )


_ROOT_CAUSE = (
    r"\bwhy\b", r"\broot\s+cause\b", r"\bwhat\s+caused\b",
    r"\bwhat(?:'s|\s+is)\s+causing\b", r"\bwhat(?:'s|\s+is)\s+driving\b",
    r"\bdriving\b", r"\bresponsible\s+for\b", r"\bsource\s+of\b",
    r"\bled\s+to\b", r"\bexplain\s+(?:the|this|why)\b",
    r"\bdid\b.*\blead\b", r"\bwhich\s+metric\s+changed\s+first\b",
    r"\b(?:increasing|rising|moving|changing)\s+together\b",
    r"\b(?:correlated|correlation|relationship|related)\b.*\b(?:cpu|memory|disk|network|wait)\b",
)

_FORECAST = (
    r"\bforecast\b", r"\bpredict(?:ion|ed)?\b", r"\bprojection\b",
    r"\bwhen\s+will\b", r"\bwill\s+.*\breach\b",
    r"\breach\s+\d+(?:\.\d+)?%", r"\breach\s+threshold\b",
    r"\beta\b", r"\btime\s+to\s+(?:threshold|capacity|saturation)\b",
    r"\bhow\s+long\s+(?:until|before)\b", r"\bcapacity\s+risk\b",
)

_BASELINE = (
    r"\bis\s+\d+(?:\.\d+)?%.*\b(?:normal|typical|expected|high|low|unusual)\b",
    r"\bis\b.*\b(?:spike|peak|usage|value|traffic|load)\b.*\b(?:normal|abnormal|typical|expected)\b",
    r"\b(?:normal|typical|expected)\s+(?:for|at|during)\b",
    r"\b(?:baseline|normal\s+range|expected\s+range)\b",
    r"\bcompared\s+to\s+(?:normal|baseline|typical)\b",
    r"\bis\s+(?:cpu|memory|disk|network|traffic|load).*(?:high|low|normal|abnormal)\b",
)

_EPISODES = (
    r"\bincident\s+episodes?\b", r"\banomal(?:y|ies)\s+episodes?\b",
    r"\bgroup(?:ed)?\s+anomal", r"\bhow\s+long\s+did\s+the\s+.*incident\b",
)

_ALERTS = (
    r"\b(?:unusual|abnormal|anomalous)\b.*\b(?:spike|spikes|behavior|behaviour|activity|traffic|usage)\b",
    r"\b(?:were|was|are|is|show|find|any)\b.*\b(?:anomaly|anomalies|alert|alerts|warning|warnings)\b",
    r"\b(?:spike|spikes)\b.*\b(?:detected|unusual|abnormal|anomalous)\b",
    r"\b(?:saturation|pressure)\s+events?\b",
    r"\b(?:did|has|have|was|were|is|are).*(?:experience|experienced|show|showing|have|had)?\s*\b(?:saturation|pressure|bottleneck)\b",
)

_ACTION = (
    r"\bwhat\s+should\s+i\s+do\b", r"\bwhat\s+should\s+we\s+do\b",
    r"\bwhat\s+action\b", r"\bremediation\s+playbook\b",
    r"\bgive\s+(?:me\s+)?(?:a\s+)?playbook\b", r"\bsafest\s+action\b",
)

_RECURRENCE = (
    r"\bhappen(?:ed|ing)?\s+again\b", r"\bhappen(?:ed)?\s+before\b",
    r"\brecurr(?:ing|ence|ed)?\b", r"\brepeat(?:ed|ing|s)?\b",
    r"\bsame\s+(?:pattern|behavior|behaviour|shape)\b",
    r"\bsimilar\s+(?:pattern|behavior|behaviour|incident|window|spike)\b",
    r"\bhow\s+(?:many|often).*(?:spikes?|patterns?|incidents?|episodes?)\b",
    r"\bfirst\s+and\s+last\s+occur", r"\bbecoming\s+more\s+severe\b",
    r"\bfind\s+(?:days|nights|mornings|afternoons|windows|times)\b",
)

_HISTORICAL_SEARCH = (
    r"\bfind\b.*\b(?:cpu|memory|disk|network|traffic)\b.*\b(?:with|and|while|but)\b",
    r"\b(?:find|show)\s+(?:times|windows|days|nights|mornings|afternoons)\b",
    r"\bwhen\s+did\b.*\b(?:cpu|memory|disk|network|traffic)\b",
    r"\bsearch\s+(?:history|historical|patterns?)\b",
)


def _matches(text: str, patterns) -> bool:
    return any(re.search(pattern, text, re.IGNORECASE) for pattern in patterns)


def detect_high_signal_intent(question: str) -> Optional[str]:
    """Return an explicit operational intent or None for the normal ladder."""
    text = (question or "").strip().lower()
    if not text:
        return None
    if _matches(text, _FORECAST):
        return "forecast"
    if _matches(text, _ROOT_CAUSE):
        return "root_cause"
    if _matches(text, _EPISODES):
        return "episodes"
    if _matches(text, _BASELINE):
        return "baseline"
    if _matches(text, _ALERTS):
        return "alerts"
    if _matches(text, _ACTION):
        return "recommendation"
    if _matches(text, _HISTORICAL_SEARCH):
        return "historical_search"
    if _matches(text, _RECURRENCE):
        return "recurrence"
    return None


def classify_question_intent(question: str) -> Optional[str]:
    """Classify explicit operational questions before data processing."""
    text = (question or "").strip().lower()
    if not text:
        return None

    high_signal = detect_high_signal_intent(text)
    if high_signal:
        return high_signal
    if _EXPLICIT_QUERY.match(text):
        return "nl_query"
    if any(term in text for term in (
        "who owns", "who is the owner", "who is the admin", "which team",
        "who manages", "managed by", "agents installed", "missing qualys",
        "missing control-m", "missing control m", "missing itm", "missing scom",
        "business impact", "dependency path", "dependencies", "rto", "rpo",
        "what workload", "what runs on",
    )):
        return "knowledge_graph"
    if any(term in text for term in (
        "pdf report", "generate report", "executive summary", "download report",
        "performance report", "create report", "server report", "summary report",
    )):
        return "pdf_report"
    if any(term in text for term in (
        "export", "download", "csv", "excel", "spreadsheet", "give me data",
    )):
        return "csv_data"
    if any(term in text for term in (
        "today vs yesterday", "yesterday vs today", "week over week",
        "week-over-week", "this week vs last week", "daily comparison",
    )) or re.search(r"\bcompare\b.*\b(?:vs|and)\b", text):
        return "time_comparison"
    if any(term in text for term in (
        "compare", "comparison", "rank", "which server", "highest", "lowest", "best", "worst",
    )):
        return "comparison"
    if any(term in text for term in ("health score", "how healthy", "server health", "overall health")):
        return "health"
    if any(term in text for term in (
        "troubleshoot", "how to fix", "how do i fix", "steps to resolve", "diagnostic steps",
    )):
        return "troubleshooting"
    if any(term in text for term in (
        "recommend", "recommendation", "suggest", "advice", "optimize", "optimise",
    )):
        return "recommendation"
    if any(term in text for term in ("trend", "over time", "graph", "chart", "plot")):
        return "trend"
    if any(term in text for term in ("full analysis", "analyze", "analyse", "tell me about")):
        return "full_analysis"

    has_metric = extract_metric(text) != "general"
    if has_metric and any(term in text for term in (
        "average ", "avg ", "mean ", "sum of", "count of", "how many", "total number",
    )):
        return "nl_query"
    if has_metric:
        return "metric"
    return None


def extract_server(question: str, available_servers: Iterable[str]) -> str:
    """Extract a canonical server name without an LLM."""
    text = (question or "").lower()
    servers = list(available_servers)
    if any(phrase in text for phrase in ("all servers", "across all", "compare servers", "compare all")):
        return "comparison"
    for server in servers:
        if server.lower() in text:
            return server
    match = re.search(
        r"(?:prod[\s_-]*)?(?:server|sever|serve[a-z]?)[\s_-]*0*(\d{1,2})\b",
        text,
    )
    if match:
        candidate = f"prod-server-{int(match.group(1)):02d}"
        return candidate if candidate in servers else candidate
    match = re.search(r"sampleserver\s*0*(\d{1,2})\b", text)
    if match:
        candidate = f"prod-server-{int(match.group(1)):02d}"
        return candidate if candidate in servers else candidate
    return "all"


def extract_metric(question: str) -> str:
    """Extract the primary metric without an LLM."""
    text = (question or "").lower()
    patterns = (
        ("cpu", r"\b(?:cpu|processor|compute|load)\b"),
        ("memory", r"\b(?:memory|mem|ram|heap|swap)\b"),
        ("disk", r"\b(?:disk|storage|iops|volume|ssd|hdd|i/o)\b"),
        ("network", r"\b(?:network|bandwidth|traffic|throughput|latency|packets?|rx|tx)\b"),
        ("health", r"\b(?:health|healthy|health score)\b"),
    )
    for metric, pattern in patterns:
        if re.search(pattern, text):
            return metric
    return "general"


def deterministic_parse(
    question: str, available_servers: Iterable[str]
) -> Tuple[str, str, str]:
    """Return (server, metric, analysis_type) as an LLM fallback."""
    return (
        extract_server(question, available_servers),
        extract_metric(question),
        classify_question_intent(question) or "status",
    )


def semantic_service_unavailable_answer() -> str:
    """Explain a temporary classifier outage without calling the request unsupported."""
    return (
        "ServerSense is temporarily waiting for the AI provider to accept requests. "
        "Your question may be supported, but it could not be classified after the "
        "configured rate-limit retries. Please retry shortly."
    )