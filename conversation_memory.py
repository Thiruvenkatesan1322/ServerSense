"""
Conversation Memory Service for ServerSense AI Performance Monitoring Chatbot.

Provides session-based conversation memory so the chatbot can:
- Remember previous questions and answers within a session
- Resolve follow-up references ("what about memory?", "and for Server2?")
- Maintain context across multi-turn conversations
- Auto-expire old sessions after inactivity

Uses Django's cache backend (in-memory by default, Redis-compatible).
"""
import hashlib
import json
import time
from datetime import datetime
from typing import Dict, List, Optional, Tuple
from django.core.cache import cache


# ─── Configuration ───────────────────────────────────────────────────────────
MAX_HISTORY_PER_SESSION = 20       # Keep last N exchanges per session
SESSION_TTL_SECONDS = 3600         # 1 hour inactivity timeout
CONTEXT_WINDOW_FOR_LLM = 5        # Send last N exchanges to LLM for context
MAX_CONTEXT_CHARS = 2000           # Truncate context string to this length


def _cache_key(session_id: str) -> str:
    """Generate cache key for a session."""
    return f"chat_memory_{session_id}"


# ─── Core Memory Operations ─────────────────────────────────────────────────

def get_conversation_history(session_id: str) -> List[Dict]:
    """
    Retrieve conversation history for a session.
    
    Returns:
        List of dicts: [{"role": "user"|"assistant", "content": str, "timestamp": str, "metadata": dict}, ...]
    """
    if not session_id:
        return []
    
    history = cache.get(_cache_key(session_id))
    return history if history else []


def add_to_history(session_id: str, role: str, content: str, metadata: Optional[Dict] = None):
    """
    Add a message to conversation history.
    
    Args:
        session_id: Unique session identifier
        role: "user" or "assistant"
        content: The message text
        metadata: Optional dict with intent, server, metric, etc.
    """
    if not session_id:
        return
    
    history = get_conversation_history(session_id)
    
    entry = {
        "role": role,
        "content": content[:1000],  # Truncate very long messages
        "timestamp": datetime.now().isoformat(),
        "metadata": metadata or {}
    }
    
    history.append(entry)
    
    # Trim to max history
    if len(history) > MAX_HISTORY_PER_SESSION * 2:  # *2 because user+assistant pairs
        history = history[-(MAX_HISTORY_PER_SESSION * 2):]
    
    cache.set(_cache_key(session_id), history, timeout=SESSION_TTL_SECONDS)


def clear_history(session_id: str):
    """Clear conversation history for a session."""
    if session_id:
        cache.delete(_cache_key(session_id))


def get_last_context(session_id: str) -> Optional[Dict]:
    """
    Get the most recent assistant response metadata.
    Useful for resolving follow-up references.
    
    Returns:
        Dict with last response's metadata (server, metric, intent, etc.) or None
    """
    history = get_conversation_history(session_id)
    
    # Walk backwards to find last assistant message with metadata
    for entry in reversed(history):
        if entry["role"] == "assistant" and entry.get("metadata"):
            return entry["metadata"]
    
    return None


# ─── Context Resolution ─────────────────────────────────────────────────────

def resolve_follow_up(question: str, session_id: str) -> Tuple[str, bool, Dict]:
    """
    Resolve follow-up questions by injecting context from previous conversation.
    
    Detects implicit references like:
    - "what about memory?" → injects last server name
    - "and for Server2?" → injects last metric
    - "show me the trend" → injects last server + metric
    - "more details" → re-queries with deeper analysis
    
    Args:
        question: The current user question
        session_id: Session ID for history lookup
    
    Returns:
        Tuple of (resolved_question, was_modified, context_metadata)
    """
    import re
    
    if not session_id:
        return question, False, {}
    
    last_ctx = get_last_context(session_id)
    if not last_ctx:
        return question, False, {}
    
    question_lower = question.lower().strip()
    original_question = question
    was_modified = False
    
    last_server = last_ctx.get("server", "")
    last_metric = last_ctx.get("metric", "")
    last_intent = last_ctx.get("intent", "")
    
    # Skip resolution for fully-formed questions (already have server + metric)
    has_server = bool(re.search(r'server\s*\d|sampleserver|prod[\s_-]*server', question_lower))
    has_metric = any(m in question_lower for m in ['cpu', 'memory', 'disk', 'network'])
    
    if has_server and has_metric:
        return question, False, last_ctx
    
    # ── Pattern 1: Metric-only follow-up ──
    # "what about memory?" / "show me disk" / "network?" / "and cpu?"
    metric_only_patterns = [
        r'^(?:what about|how about|show me|and|also|now)\s+(cpu|memory|disk|network)\s*\??$',
        r'^(cpu|memory|disk|network)\s*\??$',
        r'^(?:what|how)(?:\'?s| is| about)?\s+(?:the\s+)?(cpu|memory|disk|network)\s*\??$',
    ]
    
    for pattern in metric_only_patterns:
        match = re.match(pattern, question_lower)
        if match:
            new_metric = match.group(1)
            if last_server and last_server not in ['all', 'comparison', 'general']:
                # Re-form the question with previous server + new metric
                intent_verb = {
                    'metric': 'show me',
                    'trend': 'show trend of',
                    'recommendation': 'give recommendations for',
                    'troubleshooting': 'troubleshoot',
                    'alerts': 'show alerts for',
                    'full_analysis': 'analyze',
                    'comparison': 'compare',
                }.get(last_intent, 'show me')
                
                question = f"{intent_verb} {new_metric} for {last_server}"
                was_modified = True
                print(f"[MEMORY] Metric follow-up: '{original_question}' → '{question}' (server from context: {last_server})")
                break
    
    # ── Pattern 2: Server-only follow-up ──
    # "what about Server2?" / "and for server 3?" / "server 5?"
    if not was_modified:
        server_only_patterns = [
            r'^(?:what about|how about|and for|and|also|now)\s+(?:prod[\s_-]*server[\s_-]*0*(\d{1,2})|server\s*0*(\d{1,2})|sampleserver\s*0*(\d{1,2}))\s*\??$',
            r'^(?:prod[\s_-]*server[\s_-]*0*(\d{1,2})|server\s*0*(\d{1,2})|sampleserver\s*0*(\d{1,2}))\s*\??$',
        ]
        
        for pattern in server_only_patterns:
            match = re.match(pattern, question_lower)
            if match:
                server_num = match.group(1) or match.group(2) or match.group(3)
                new_server = f"prod-server-{int(server_num):02d}"
                if last_metric:
                    intent_verb = {
                        'metric': 'show me',
                        'trend': 'show trend of',
                        'recommendation': 'give recommendations for',
                        'troubleshooting': 'troubleshoot',
                        'alerts': 'show alerts for', 
                        'full_analysis': 'analyze',
                    }.get(last_intent, 'show me')
                    
                    question = f"{intent_verb} {last_metric} for {new_server}"
                    was_modified = True
                    print(f"[MEMORY] Server follow-up: '{original_question}' → '{question}' (metric from context: {last_metric})")
                break
    
    # ── Pattern 3: "same for" / "same thing for" follow-ups ──
    if not was_modified:
        same_for_match = re.match(
            r'^(?:same|same thing|do the same|repeat)\s+(?:for|on|with)\s+(?:prod[\s_-]*server[\s_-]*0*(\d{1,2})|server\s*0*(\d{1,2})|sampleserver\s*0*(\d{1,2}))',
            question_lower
        )
        if same_for_match:
            server_num = same_for_match.group(1) or same_for_match.group(2) or same_for_match.group(3)
            new_server = f"prod-server-{int(server_num):02d}"
            if last_metric and last_intent:
                intent_verb = {
                    'metric': 'show me',
                    'trend': 'show trend of',
                    'recommendation': 'give recommendations for',
                    'troubleshooting': 'troubleshoot',
                    'alerts': 'show alerts for',
                    'full_analysis': 'analyze',
                    'health': 'health score of',
                }.get(last_intent, 'show me')
                
                question = f"{intent_verb} {last_metric} for {new_server}"
                was_modified = True
                print(f"[MEMORY] Same-for follow-up: '{original_question}' → '{question}'")
    
    # ── Pattern 4: Implicit context ("more details", "explain more", "go deeper") ──
    if not was_modified:
        deeper_patterns = [
            r'^(?:more details?|explain more|go deeper|elaborate|tell me more|more info)\.?\s*$',
            r'^(?:can you explain|what do you mean|explain that)\.?\s*$',
        ]
        
        for pattern in deeper_patterns:
            if re.match(pattern, question_lower):
                if last_server and last_server not in ['all', 'comparison', 'general']:
                    # Escalate to full_analysis or root_cause
                    if last_intent in ['metric', 'comparison', 'trend']:
                        question = f"give me a full analysis of {last_server}"
                    elif last_intent in ['recommendation', 'alerts']:
                        question = f"why is {last_server} having issues? root cause analysis"
                    elif last_intent == 'full_analysis':
                        question = f"troubleshoot {last_server}"
                    else:
                        question = f"analyze {last_server} in detail"
                    was_modified = True
                    print(f"[MEMORY] Deeper follow-up: '{original_question}' → '{question}'")
                break
    
    # ── Pattern 5: Inject missing server into partial questions ──
    # "show me the cpu trend" → "show me the cpu trend for prod-server-01"
    if not was_modified and not has_server and last_server and last_server not in ['all', 'comparison', 'general']:
        # Only inject if it's a question that would benefit from a server context
        needs_server = any(kw in question_lower for kw in [
            'trend', 'recommend', 'troubleshoot', 'health', 'alert', 'problem',
            'analyze', 'analysis', 'export', 'report', 'fix', 'why'
        ])
        if needs_server:
            question = f"{question} for {last_server}"
            was_modified = True
            print(f"[MEMORY] Injected server: '{original_question}' → '{question}'")
    
    context_metadata = {
        "resolved_from_memory": was_modified,
        "original_question": original_question if was_modified else None,
        "previous_server": last_server,
        "previous_metric": last_metric,
        "previous_intent": last_intent,
    }
    
    return question, was_modified, context_metadata


# ─── LLM Context Building ───────────────────────────────────────────────────

def build_conversation_context(session_id: str) -> str:
    """
    Build a concise conversation context string for the LLM.
    Includes last N exchanges so the LLM understands conversation flow.
    
    Returns:
        Formatted string for injection into LLM prompts, or empty string.
    """
    history = get_conversation_history(session_id)
    
    if not history or len(history) < 2:
        return ""
    
    # Take last N exchanges (each exchange = user + assistant)
    recent = history[-(CONTEXT_WINDOW_FOR_LLM * 2):]
    
    lines = []
    for entry in recent:
        role_label = "User" if entry["role"] == "user" else "Assistant"
        # Truncate long responses for context
        content = entry["content"]
        if len(content) > 300:
            content = content[:300] + "..."
        lines.append(f"{role_label}: {content}")
    
    context = "\n".join(lines)
    
    # Hard truncate to prevent context overflow
    if len(context) > MAX_CONTEXT_CHARS:
        context = context[-MAX_CONTEXT_CHARS:]
        # Clean up to start at a complete line
        first_newline = context.find("\n")
        if first_newline > 0:
            context = context[first_newline + 1:]
    
    return context


def get_session_summary(session_id: str) -> Dict:
    """
    Get a summary of the current conversation session.
    
    Returns:
        Dict with session stats: message_count, servers_discussed, metrics_discussed, etc.
    """
    history = get_conversation_history(session_id)
    
    if not history:
        return {"message_count": 0, "active": False}
    
    servers = set()
    metrics = set()
    intents = set()
    
    for entry in history:
        meta = entry.get("metadata", {})
        if meta.get("server"):
            servers.add(meta["server"])
        if meta.get("metric"):
            metrics.add(meta["metric"])
        if meta.get("intent"):
            intents.add(meta["intent"])
    
    return {
        "message_count": len(history),
        "active": True,
        "servers_discussed": list(servers),
        "metrics_discussed": list(metrics),
        "intents_used": list(intents),
        "started_at": history[0]["timestamp"] if history else None,
        "last_activity": history[-1]["timestamp"] if history else None,
    }
