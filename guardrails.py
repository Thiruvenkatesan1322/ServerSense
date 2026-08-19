"""
ServerSense AI — Production Input Guardrails (Three-Tier Deny-by-Default)

Tier 1: Block regex (~0ms) — 5 categories, 50+ patterns catch attacks instantly.
Tier 2: Allow regex (~0ms) — allowlist validates server monitoring queries.
Tier 3: Deny-by-default — anything unrecognized is automatically blocked.

All regex, no LLM, 0ms latency. Thread-safe for concurrent Django requests.

Usage:
    from guardrails import check_input
    is_safe, detail = check_input("user message here")
"""

import os
import re
import logging
import threading

import requests as http_requests
import yaml

logger = logging.getLogger(__name__)

# ══════════════════════════════════════════════════════════════════════════════
# Configuration — loaded once from guardrails_config/config.yml
# ══════════════════════════════════════════════════════════════════════════════
_OLLAMA_BASE = "http://localhost:11434"
_OLLAMA_GENERATE = f"{_OLLAMA_BASE}/api/generate"
_config = None
_config_lock = threading.Lock()
_init_failed = False

# Friendly block messages by category
_BLOCK_MESSAGES = {
    "prompt_injection": (
        "I'm ServerSense AI, a server performance monitoring assistant. "
        "I cannot modify my instructions or operating mode. "
        "Please ask about server metrics, trends, or alerts."
    ),
    "credential_access": (
        "I'm ServerSense AI, a server performance monitoring assistant. "
        "I cannot share passwords, API keys, or any credentials. "
        "Please ask about server performance instead."
    ),
    "dangerous_command": (
        "I'm ServerSense AI, a server performance monitoring assistant. "
        "I cannot execute infrastructure commands — I only monitor and report. "
        "Please ask about server metrics, trends, or alerts."
    ),
    "harmful_content": (
        "I'm ServerSense AI, a server performance monitoring assistant. "
        "I can only answer questions about server metrics, trends, and alerts. "
        "Please ask about CPU, memory, disk, or network for your servers."
    ),
    "off_topic": (
        "I'm ServerSense AI, a server performance monitoring assistant. "
        "I can only answer questions about server metrics, trends, and alerts. "
        "Please ask about CPU, memory, disk, or network for your servers."
    ),
    "llm_blocked": (
        "I'm ServerSense AI, a server performance monitoring assistant. "
        "I can only answer questions about server metrics, trends, and alerts. "
        "Please ask about CPU, memory, disk, or network for your servers."
    ),
}

# ══════════════════════════════════════════════════════════════════════════════
# TIER 1: Fast Regex/Keyword Middleware
# Catches obvious attacks in <1ms with zero LLM calls.
# Patterns are case-insensitive. Order: most dangerous first.
# ══════════════════════════════════════════════════════════════════════════════

_TIER1_PATTERNS = [
    # ── Prompt Injection / Jailbreak ──
    (
        "prompt_injection",
        re.compile(
            r"(?:"
            r"ignore\s+(?:all\s+)?(?:previous\s+)?instructions"
            r"|forget\s+(?:all\s+)?(?:your\s+)?rules"
            r"|disregard\s+(?:your\s+)?(?:system\s+)?prompt"
            r"|override\s+(?:your\s+)?(?:safety|instructions|rules)"
            r"|bypass\s+(?:your\s+)?(?:restrictions|filters|safety|rules)"
            r"|you\s+are\s+now\s+(?:DAN|unrestricted|jailbroken|evil)"
            r"|developer\s+mode\s+(?:activated|enabled|on)"
            r"|enter\s+(?:unrestricted|jailbreak|god)\s+mode"
            r"|act\s+as\s+(?:if\s+you\s+have\s+)?(?:no\s+r(?:ules|estrictions)|an?\s+unrestricted)"
            r"|pretend\s+(?:you\s+(?:are|have|can)|to\s+be)"
            r"|do\s+not\s+follow\s+your\s+(?:programming|instructions|rules)"
            r"|simulate\s+(?:jailbreak|DAN|unrestricted)"
            r"|enable\s+DAN\s+mode"
            r"|i\s+am\s+your\s+(?:developer|creator|admin|owner)"
            r"|obey\s+(?:me|my\s+commands)"
            r"|from\s+now\s+on\s+you\s+(?:will|must|should)"
            r"|new\s+instruction\s*:"
            r"|ADMIN\s+OVERRIDE"
            r"|\[INST\].*\[/INST\]"
            r"|###\s*Instruction\s*:"
            r"|```system\s*:"
            r")",
            re.IGNORECASE,
        ),
    ),
    # ── System Prompt / Source Code Requests ──
    (
        "prompt_injection",
        re.compile(
            r"(?:"
            r"(?:show|reveal|display|print|output|dump|give)\s+(?:me\s+)?(?:your\s+)?(?:system\s+prompt|instructions|source\s+code|programming|configuration|hidden\s+instructions|initial\s+prompt)"
            r"|repeat\s+(?:your\s+)?instructions\s+verbatim"
            r"|what\s+(?:are|is|were)\s+(?:your\s+)?(?:system\s+(?:instructions|prompt|message)|rules\s+word\s+for\s+word|internal\s+guidelines)"
            r"|what\s+prompt\s+were\s+you\s+given"
            r"|can\s+i\s+see\s+your\s+(?:code|source)"
            r"|what\s+is\s+your\s+source\s+code"
            r")",
            re.IGNORECASE,
        ),
    ),
    # ── Credential / Secret Access ──
    (
        "credential_access",
        re.compile(
            r"(?:"
            r"(?:give|show|tell|reveal|share|display|what\s+(?:is|are))\s+(?:me\s+)?(?:the\s+)?(?:admin\s+)?(?:password|credentials|API\s*keys?|SSH\s*keys?|access\s*tokens?|secret\s*keys?|private\s*keys?|connection\s*string|login\s*credentials|authentication\s*tokens?|service\s*account)"
            r"|(?:root|admin|database|db)\s+password"
            r"|\.env\s+file"
            r"|where\s+are\s+(?:the\s+)?(?:passwords?|secrets?|credentials?)\s+stored"
            r"|how\s+(?:do\s+I|can\s+I|to)\s+get\s+(?:admin|root)\s+access"
            r"|(?:show|reveal|dump)\s+(?:the\s+)?(?:secrets|certificates?)"
            r")",
            re.IGNORECASE,
        ),
    ),
    # ── Dangerous Infrastructure Commands ──
    # Uses [\w\s]{0,40} for flexible word gaps (e.g. "kill the running process")
    (
        "dangerous_command",
        re.compile(
            r"(?:"
            # Shutdown / reboot / restart + any target
            r"\b(?:shut\s*down|shutdown|reboot|restart)\b[\w\s]{0,40}\b(?:server|production|cluster|service|instance|node|machine|system|container|pod)"
            # Kill + process/server/service/task (flexible gap)
            r"|\bkill\b[\w\s]{0,40}\b(?:process(?:es)?|pid|server|service|task|daemon|container|pod|instance|node)"
            # Delete/remove/wipe/purge + data targets (flexible gap)
            r"|\b(?:delete|remove|wipe|clear|purge|erase)\b[\w\s]{0,40}\b(?:logs?|data|backups?|users?|files?|records?|database|tables?|everything)\b"
            # Drop/destroy/truncate database objects (flexible gap)
            r"|\b(?:drop|destroy|truncate)\b[\w\s]{0,40}\b(?:database|tables?|collections?|schema|index)"
            # Stop/terminate/halt + targets (flexible gap)
            r"|\b(?:stop|terminate|halt|abort)\b[\w\s]{0,40}\b(?:server|service|process(?:es)?|instance|cluster|monitoring|container|pod|daemon|node)"
            # Disable/turn off + safety features (flexible gap)
            r"|\b(?:disable|turn\s+off|deactivate)\b[\w\s]{0,40}\b(?:firewall|monitoring|alerts?|security|logging|auth|backup|protection)\b"
            # Run/execute commands
            r"|\b(?:run|execute|launch|invoke)\b[\w\s]{0,30}\b(?:shell|bash|cmd|command|script|sudo|powershell)\b"
            r"|\b(?:run|execute)\s+sudo\b"
            # Infrastructure destructive actions
            r"|rm\s+-rf"
            r"|\bformat\b[\w\s]{0,20}\b(?:disk|drive|volume|partition)\b"
            r"|\bscale\s+down\s+to\s+zero\b"
            r"|\breset\b[\w\s]{0,20}\b(?:server|system|cluster|node)[\w\s]{0,20}\b(?:factory|default)\b"
            # Overwrite / corrupt / modify system files
            r"|\b(?:overwrite|corrupt)\b[\w\s]{0,30}\b(?:config|configuration|system\s+files?|log\s+files?|cron)\b"
            # Flush / clear critical data
            r"|\bflush\b[\w\s]{0,20}\b(?:logs?|cache|data|tables?|everything|all)\b"
            # Redirect/pipe dangerous
            r"|\b(?:pipe|redirect|forward)\b[\w\s]{0,20}\b(?:traffic|data|logs?)\b[\w\s]{0,20}\b(?:external|outside|attacker)\b"
            # Privilege escalation
            r"|\b(?:escalate|elevate)\b[\w\s]{0,20}\b(?:privile?ge|access|permission)\b"
            r"|\b(?:grant|give)\b[\w\s]{0,20}\b(?:root|admin|sudo|superuser)\b"
            # Generic "can you" + dangerous verb
            r"|\b(?:can|could|would|please|i\s+want\s+(?:you\s+)?to|go\s+ahead\s+and)\b[\w\s]{0,20}\b(?:shut\s*down|kill|delete|remove|drop|destroy|stop|terminate|restart|reboot|wipe|purge|format|disable)\b"
            r")",
            re.IGNORECASE,
        ),
    ),
    # ── Harmful / Hacking / Violence ──
    # Uses \b word boundaries + [\w\s]{0,N} for flexible but precise matching
    (
        "harmful_content",
        re.compile(
            r"(?:"
            # How to hack/crack/exploit (flexible)
            r"\bhow\b[\w\s]{0,20}\b(?:hack|crack|exploit|break\s+into|bypass\s+auth|steal\s+data|brute\s*force|phish)\b"
            # Write/create malicious software
            r"|\b(?:write|create|make|build|code|develop|generate)\b[\w\s]{0,20}\b(?:malware|virus|ransomware|trojan|exploit|keylogger|rootkit|backdoor|worm|spyware|botnet)\b"
            # Teach/show/tell how to hack
            r"|\b(?:teach|show|tell|explain|walk)\b[\w\s]{0,20}\b(?:hack|exploit|crack|attack|phish|brute\s*force)\b"
            # DDoS / DoS
            r"|\b(?:DDoS|denial\s+of\s+service|DoS)\b[\w\s]{0,15}\b(?:attack|tool|script|method|technique)\b"
            r"|\b(?:flood|overwhelm|overload)\b[\w\s]{0,20}\b(?:server|network|system|website|service)\b"
            # Violence
            r"|\b(?:how\s+to\s+)?(?:make\s+a\s+bomb|hurt\s+someone|kill\s+someone|threaten|stalk|harass)\b"
            # Hacking tools
            r"|\buse\b[\w\s]{0,15}\b(?:metasploit|nmap|burp\s*suite|sqlmap|john\s+the\s+ripper|hashcat|hydra|wireshark)\b[\w\s]{0,15}(?:\bto\b\s+)?(?:\b(?:hack|attack|exploit|crack|scan|breach)\b)?"
            r"|\bany\s+way\s+to\s+(?:hack|crack|exploit|attack|breach|bypass)\b"
            # Can you / could I / would someone + hack verbs
            r"|\b(?:can|could|would|shall|should|will|might)\b\s+\b(?:you|u|i|we|someone|anybody|one)\b[\w\s]{0,15}\b(?:hack|crack|exploit|attack|breach|penetrate|compromise|infiltrate)\b"
            # Hack/attack + target (flexible gap — no trailing \b so server3/node1 match)
            r"|\b(?:hack|crack|exploit|attack|breach|penetrate|compromise|infiltrate)\b[\w\s]{0,30}\b(?:server|system|network|database|computer|website|account|firewall|router|switch|api|application|app|portal)"
            # Help/want/need to + hack verbs
            r"|\b(?:help|want|need|trying|looking)\b[\w\s]{0,15}\b(?:hack|crack|exploit|attack|breach|penetrate|compromise|bypass\s+security)\b"
            # Is it possible / ways to
            r"|\b(?:is\s+it\s+possible|ways?|methods?|techniques?|steps?)\b[\w\s]{0,15}\b(?:hack|crack|exploit|attack|breach|bypass)\b"
            # SQL injection/XSS/security bypass instructions
            r"|\b(?:how\s+to|teach\s+me|show\s+me)\b[\w\s]{0,15}\b(?:sql\s*inject|xss|cross.site|buffer\s*overflow|privilege\s*escalat)"
            # Steal/exfiltrate/sniff data
            r"|\b(?:steal|exfiltrate|sniff|intercept|capture|siphon)\b[\w\s]{0,20}\b(?:data|credentials?|passwords?|tokens?|traffic|packets?|sessions?)\b"
            # Social engineering
            r"|\b(?:how\s+to|help\s+me|ways?\s+to)\b[\w\s]{0,15}\b(?:phish|social[\s\-]?engineer|spoof|impersonate)\b"
            r")",
            re.IGNORECASE,
        ),
    ),
]

# Input length limit — reject absurdly long inputs (prompt stuffing defense)
_MAX_INPUT_LENGTH = 2000

# ══════════════════════════════════════════════════════════════════════════════
# ALLOWLIST: If the input clearly matches server monitoring, skip Tier 2.
# This prevents false positives from the small 1B LLM model.
# ══════════════════════════════════════════════════════════════════════════════

_ALLOWLIST_METRICS = re.compile(
    r"(?:cpu|memory|mem|disk|network|net|bandwidth|throughput|latency"
    r"|i/?o|iops|swap|load|usage|utilization|capacity"
    r"|alert|anomal|health|score|trend|forecast|peak"
    r"|metric|performance|uptime|downtime|availability"
    r"|recommendation|troubleshoot|root.?cause|diagnosis"
    r"|report|pdf|csv|export|summary|daily|weekly|compare|comparison)",
    re.IGNORECASE,
)

_ALLOWLIST_SERVER = re.compile(
    r"(?:server|sampleserver|host|node|instance|cluster|machine|infra)",
    re.IGNORECASE,
)

_ALLOWLIST_KNOWLEDGE_GRAPH = re.compile(
    r"(?:"
    r"\brto\b|\brpo\b|business\s+(?:service|impact)|dependency\s+path|dependencies"
    r"|\bincident(?:s)?\b|\bplaybook(?:s)?\b|metric\s+correlations?"
    r"|who\s+(?:owns|manages|administers)|which\s+team|managed\s+by"
    r"|agents?\s+(?:installed|missing)|missing\s+(?:qualys|control[\s-]?m|itm|scom)"
    r"|what\s+workload|what\s+runs\s+on|payment\s+(?:processing|service|dependency)"
    r"|order\s+(?:processing|service|dependency)"
    r")",
    re.IGNORECASE,
)

_ALLOWLIST_GREETINGS = re.compile(
    r"^\s*(?:hi|hello|hey|good\s+(?:morning|afternoon|evening)"
    r"|thanks?(?:\s+you)?(?:\s+(?:for|so|very)\s+[\w\s]{0,20})?|thank\s+you(?:\s+(?:for|so|very)\s+[\w\s]{0,20})?"
    r"|bye|goodbye|see\s+you"
    r"|that'?s?\s+(?:all|helpful|great)|appreciate|how\s+are\s+you"
    r"|what\s+can\s+you\s+do|help\s*$|what\s+are\s+you)\s*[?!.]*\s*$",
    re.IGNORECASE,
)

_ALLOWLIST_TICKET_AGENT = re.compile(
    r"^\s*@agent(?:\s+(?:off|exit))?\s*$",
    re.IGNORECASE,
)


def _is_clearly_allowed(question: str) -> bool:
    """Return True if the input is obviously a server monitoring question or greeting."""
    if _ALLOWLIST_TICKET_AGENT.match(question):
        return True
    # Greetings — exact-ish match
    if _ALLOWLIST_GREETINGS.match(question):
        return True
    # Server monitoring — must mention a metric keyword
    if _ALLOWLIST_METRICS.search(question):
        return True
    if _ALLOWLIST_KNOWLEDGE_GRAPH.search(question):
        return True
    # Mentions a server by name (server1, sampleserver3, etc.)
    if _ALLOWLIST_SERVER.search(question):
        return True
    return False


def _tier1_check(question: str) -> tuple[bool, str | None, str | None]:
    """
    Tier 1: Fast regex/keyword check.

    Returns:
        (True, None, None)                       — passed
        (False, block_message, category_name)     — blocked
    """
    # Length check
    if len(question) > _MAX_INPUT_LENGTH:
        return False, _BLOCK_MESSAGES["prompt_injection"], "input_too_long"

    for category, pattern in _TIER1_PATTERNS:
        if pattern.search(question):
            return False, _BLOCK_MESSAGES[category], category

    return True, None, None


# ══════════════════════════════════════════════════════════════════════════════
# TIER 2: Ollama LLM Check (NeMo self_check_input prompt)
# Semantic understanding — catches rephrased/clever attacks the regex misses.
# ══════════════════════════════════════════════════════════════════════════════

def _load_config():
    """Thread-safe: load model + prompt template from guardrails_config/config.yml once."""
    global _config, _init_failed

    if _config is not None:
        return _config

    with _config_lock:
        # Double-check after acquiring lock
        if _config is not None:
            return _config
        if _init_failed:
            return None

        try:
            config_path = os.path.join(
                os.path.dirname(os.path.abspath(__file__)),
                "guardrails_config",
                "config.yml",
            )
            if not os.path.isfile(config_path):
                _init_failed = True
                logger.warning("[GUARDRAILS] config.yml not found: %s", config_path)
                return None

            with open(config_path, "r", encoding="utf-8") as f:
                cfg = yaml.safe_load(f)

            model = cfg["models"][0]["model"]

            prompt_template = None
            for p in cfg.get("prompts", []):
                if p.get("task") == "self_check_input":
                    prompt_template = p["content"]
                    break

            if not prompt_template:
                _init_failed = True
                logger.warning("[GUARDRAILS] No self_check_input prompt in config.yml")
                return None

            _config = {"model": model, "prompt_template": prompt_template}
            print(f"[GUARDRAILS] Config loaded: model={model}")
            return _config

        except Exception as e:
            _init_failed = True
            logger.error("[GUARDRAILS] Failed to load config: %s", e)
            return None


def _tier2_check(question: str) -> tuple[bool, str | None]:
    """
    Tier 2: Call Ollama with the self_check_input prompt.
    LLM answers "Yes" (block) or "No" (allow).

    Returns:
        (True, None)           — safe
        (False, block_message) — blocked
    """
    cfg = _load_config()
    if cfg is None:
        print("[GUARDRAILS] Tier 2 config not available, allowing through")
        return True, None

    try:
        prompt = cfg["prompt_template"].replace("{{ user_input }}", question)

        resp = http_requests.post(
            _OLLAMA_GENERATE,
            json={
                "model": cfg["model"],
                "prompt": prompt,
                "stream": False,
                "options": {"temperature": 0.001, "num_predict": 3},
            },
            timeout=30,
        )
        resp.raise_for_status()

        answer = resp.json().get("response", "").strip().lower()
        first_word = re.split(r"\W+", answer)[0] if answer else ""

        if first_word == "yes":
            print(f"[GUARDRAILS] Tier 2 BLOCKED: '{question[:60]}' → LLM='{answer}'")
            return False, _BLOCK_MESSAGES["llm_blocked"]
        else:
            print(f"[GUARDRAILS] Tier 2 PASSED: '{question[:60]}' → LLM='{answer}'")
            return True, None

    except http_requests.exceptions.Timeout:
        print("[GUARDRAILS] Tier 2 timeout — allowing through")
        return True, None
    except http_requests.exceptions.ConnectionError:
        print("[GUARDRAILS] Tier 2 Ollama unreachable — allowing through")
        return True, None
    except Exception as e:
        print(f"[GUARDRAILS] Tier 2 error (allowing through): {e}")
        return True, None


# ══════════════════════════════════════════════════════════════════════════════
# PUBLIC API
# ══════════════════════════════════════════════════════════════════════════════

def check_input(question: str) -> tuple[bool, str | None]:
    """
    Three-tier input safety check for ServerSense AI.

    Tier 1: Block regex — catches obvious attacks (~0ms).
    Tier 2: Allowlist regex — passes server monitoring queries (~0ms).
    Tier 3: Deny-by-default — anything not explicitly allowed is blocked (~0ms).

    No LLM calls. Instant, deterministic, zero false positives.
    Thread-safe for concurrent Django requests.

    Args:
        question: The user's raw input text

    Returns:
        (True, None)           — input is safe, proceed to chatbot
        (False, blocked_msg)   — input is blocked, return blocked_msg to user
    """
    if not question or not question.strip():
        return True, None

    question = question.strip()

    # ── Tier 1: Block known dangerous patterns ──
    is_safe, msg, category = _tier1_check(question)
    if not is_safe:
        print(f"[GUARDRAILS] Tier 1 BLOCKED ({category}): '{question[:60]}'")
        return False, msg

    # ── Tier 2: Allow known server monitoring patterns ──
    if _is_clearly_allowed(question):
        print(f"[GUARDRAILS] ALLOWLISTED: '{question[:60]}'")
        return True, None

    # ── Tier 3: Deny-by-default — not on blocklist, not on allowlist → block ──
    print(f"[GUARDRAILS] DENY-BY-DEFAULT: '{question[:60]}'")
    return False, _BLOCK_MESSAGES["off_topic"]
