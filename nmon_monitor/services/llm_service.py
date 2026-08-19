"""
LLM service functions for ServerSense AI.
Extracted from views.py for modularity.
"""
import re
import llm_client
from django.core.cache import cache
from prompts import (
    build_insight_messages, build_priority_messages,
    build_anomaly_messages, build_followup_messages,
)


def strip_emojis(text):
    """Remove emoji characters from LLM output."""
    return re.sub(
        r'[\U0001F300-\U0001F9FF\U00002702-\U000027B0\U0000FE00-\U0000FE0F\U0000200D\U00002600-\U000026FF\U00002700-\U000027BF\U0001FA00-\U0001FA6F\U0001FA70-\U0001FAFF]+',
        '', text
    )


def is_request_cancelled(request_id):
    """Check if a request has been cancelled by the frontend."""
    if not request_id:
        return False
    return cache.get(f'cancel_req_{request_id}', False)


def extract_top_findings(structured_response):
    """
    Extract only the key findings, anomalies, and critical metrics from a full
    structured response.  Returns a condensed string suitable for LLM context.
    """
    lines = structured_response.split('\n')
    kept = []
    _important = re.compile(
        r'(critical|warning|anomal|saturation|pressure|spike|bottleneck|risk|'
        r'health score|key observation|root cause|finding|recommend|'
        r'trend forecast|forecast|ai insight|anomaly analysis|'
        r'peak cpu|peak memory|average cpu|average memory|average disk|'
        r'cpu wait|disk busy|\d{2,3}\.\d%|\b[89]\d%|\b100%)',
        re.IGNORECASE
    )
    _header = re.compile(r'^\*\*')
    _numbered = re.compile(r'^\d+\.\s')
    for line in lines:
        stripped = line.strip()
        if not stripped:
            continue
        if _header.search(stripped) or _numbered.search(stripped) or _important.search(stripped):
            kept.append(stripped)
    condensed = '\n'.join(kept)
    if not condensed.strip():
        return structured_response[:600]
    return condensed


def detect_severity(structured_response):
    """
    Scan the structured response for severity indicators.
    Returns 'critical', 'warning', or 'healthy'.

    Numeric thresholds are authoritative. Keyword signals (e.g. "bottleneck")
    may only ESCALATE severity when the numbers are not already clearly healthy,
    so descriptive/templated text cannot flag a low-utilisation server as critical.
    """
    text = structured_response.lower()
    cpu_match = re.search(r'(?:average\s+)?cpu\s+(?:usage)?[:\s]+(\d+\.?\d*)%', text)
    mem_match = re.search(r'(?:average\s+)?memory\s+(?:usage)?[:\s]+(\d+\.?\d*)%', text)
    disk_match = re.search(r'(?:average\s+)?disk\s+(?:busy)?[:\s]+(\d+\.?\d*)%', text)
    peak_cpu_match = re.search(r'peak\s+cpu\s+(?:usage)?[:\s]+(\d+\.?\d*)%', text)
    peak_mem_match = re.search(r'peak\s+memory\s+(?:usage)?[:\s]+(\d+\.?\d*)%', text)
    sat_match = re.search(r'saturation\s+events[:\s]+(\d+)', text)
    pressure_match = re.search(r'pressure\s+events[:\s]+(\d+)', text)

    # --- Numeric critical signals (authoritative) ---
    if cpu_match and float(cpu_match.group(1)) > 80:
        return 'critical'
    if mem_match and float(mem_match.group(1)) > 80:
        return 'critical'
    if disk_match and float(disk_match.group(1)) > 70:
        return 'critical'
    if peak_cpu_match and float(peak_cpu_match.group(1)) >= 95:
        return 'critical'
    if peak_mem_match and float(peak_mem_match.group(1)) >= 95:
        return 'critical'
    if sat_match and int(sat_match.group(1)) > 500:
        return 'critical'
    if pressure_match and int(pressure_match.group(1)) > 50:
        return 'critical'

    # Are the parsed numbers clearly healthy? (used to gate keyword escalation)
    metrics_present = any([cpu_match, mem_match, peak_cpu_match, sat_match, pressure_match])
    numbers_clearly_healthy = metrics_present and (
        (not cpu_match or float(cpu_match.group(1)) <= 60) and
        (not mem_match or float(mem_match.group(1)) <= 60) and
        (not peak_cpu_match or float(peak_cpu_match.group(1)) <= 85) and
        (not sat_match or int(sat_match.group(1)) == 0) and
        (not pressure_match or int(pressure_match.group(1)) == 0)
    )

    # --- Keyword critical signals (only when numbers aren't clearly healthy) ---
    # Avoid false positives from words like "bottleneck"/"critical" that appear in
    # headings, tips, or vector-DB incident text on otherwise-idle servers.
    if not numbers_clearly_healthy and any(
        kw in text for kw in ['immediate action', 'risk of oom', 'critical threshold']
    ):
        return 'critical'

    # --- Warning signals ---
    if not numbers_clearly_healthy and any(
        kw in text for kw in ['anomal', 'elevated', 'pressure event', 'saturation event', 'needs attention']
    ):
        return 'warning'
    if cpu_match and float(cpu_match.group(1)) > 60:
        return 'warning'
    if mem_match and float(mem_match.group(1)) > 60:
        return 'warning'
    if sat_match and int(sat_match.group(1)) > 100:
        return 'warning'
    if pressure_match and int(pressure_match.group(1)) > 0:
        return 'warning'
    if peak_cpu_match and float(peak_cpu_match.group(1)) > 85:
        return 'warning'
    return 'healthy'


def _clean_llm_first_word(text):
    """Strip broken/garbage first word from LLM output."""
    words = text.split()
    if not words:
        return text
    first_word = words[0]
    valid_starters = {'the', 'a', 'an', 'based', 'server', 'cpu', 'memory', 'disk', 'network',
                      'overall', 'currently', 'this', 'these', 'it', 'for', 'with', 'given',
                      'looking', 'from', 'in', 'on', 'at', 'as', 'if', 'while', 'although',
                      'however', 'we', 'you', 'your', 'there', 'here'}
    if (not first_word[0].isupper() and
            first_word.lower() not in valid_starters and
            not first_word[0].isdigit()):
        text = ' '.join(words[1:])
        if text:
            text = text[0].upper() + text[1:]
        print(f"[LLM] Stripped broken first word: '{first_word}'")
    return text


def _trim_incomplete_sentence(text):
    """Trim to last complete sentence if truncated mid-sentence."""
    if text and text[-1] not in '.!?':
        # Find last sentence-ending period (not a decimal like "41.5%")
        best = -1
        for punct in '.!?':
            pos = text.rfind(punct)
            while pos > 0:
                # Skip periods inside numbers (e.g. 41.5, 3.2)
                if punct == '.' and pos + 1 < len(text) and text[pos + 1].isdigit():
                    pos = text.rfind(punct, 0, pos)
                    continue
                if punct == '.' and pos > 0 and text[pos - 1].isdigit() and pos + 1 < len(text) and text[pos + 1].isdigit():
                    pos = text.rfind(punct, 0, pos)
                    continue
                best = max(best, pos)
                break
        if best > 0:
            text = text[:best + 1]
    return text


# Leading conversational filler the small model sometimes emits before the
# actual insight (e.g. "Okay, let's refine this analysis. CPU is high...").
# Each leading filler clause is short and ends at the first sentence/clause
# boundary (. ! ? : ,) so we never swallow the real first sentence.
_FILLER_PREAMBLE = re.compile(
    r'^\s*(?:'
    r"ok(?:ay)?|sure|alright|all\s+right|right|well|so|now|let'?s|let\s+us|let\s+me|"
    r"here(?:'s| is| are)|understood|got\s+it|certainly|of\s+course|great|good|"
    r'absolutely|as\s+requested|'
    r'i\s+(?:can|will|would|have|see|understand)|'
    r'based\s+on\s+(?:the\s+)?(?:above|provided|your)|'
    r'to\s+(?:summari[sz]e|recap)|in\s+(?:summary|short)|'
    r"here\s+is\s+(?:a\s+)?(?:revised|refined|brief|short)"
    r')\b[^.!?:,\n]*[.!?:,]\s*',
    re.IGNORECASE
)


def _strip_filler_preamble(text):
    """
    Remove leading conversational filler clauses so the insight starts with
    substance. Strips up to three chained leading filler segments (e.g.
    "Sure! Here's a brief summary:"), then re-capitalises.

    If the text is nothing but filler (e.g. "Okay." or "Sure, understood."),
    return "" so the caller can drop it instead of rendering a useless box.
    """
    if not text:
        return text
    cleaned = text.strip()
    for _ in range(3):
        new = _FILLER_PREAMBLE.sub('', cleaned, count=1)
        if not new.strip():
            # Whole string was filler  -  nothing of substance remains.
            return ""
        if new == cleaned:
            break
        cleaned = new.strip()
    if cleaned:
        cleaned = cleaned[0].upper() + cleaned[1:]
        return cleaned
    return ""


# Garbage the tiny model emits that must NEVER reach the user:
#  - leaked threshold rules from the system prompt ("CPU avg < 50% → NORMAL")
#  - conversational rambling ("Let's refine...", "Here's a revised set of...")
#  - meta / assistant chatter ("As an AI", "I hope this helps", "feel free")
_BAD_LLM_OUTPUT = re.compile(
    r'(?:→|->|'
    r'\b(?:cpu|memory|mem|disk|swap|network)\b[^.\n]{0,20}\bavg\b\s*[<>]|'
    r'\bavg\s*[<>]\s*\d|\b(?:saturation|pressure)\s*[<>]\s*\d|'
    r'\bpeak\s*[<>]\s*\d|'
    r'use these exact thresholds|metric severity|mandatory rules|'
    r"let'?s\s+refine|let'?s\s+focus|let'?s\s+(?:take|start|dig)|"
    r"here'?s\s+a\s+(?:revised|refined|breakdown|set\b)|revised\s+set\s+of|"
    r'let me know|i hope this helps|feel free|as an ai|'
    r'i\s+(?:can|could|would)\s+(?:help|assist|provide))',
    re.IGNORECASE
)


def _is_bad_llm_output(text):
    """True if LLM output is empty, too short, or contains leaked rules/rambling."""
    if not text or len(text.strip()) < 15:
        return True
    return bool(_BAD_LLM_OUTPUT.search(text))


def _parse_metric_values(text):
    """
    Robustly pull metric numbers out of a rendered structured response.
    Handles all formats produced by views.py:
      "Average CPU Usage: 51.8%", "CPU:** 51.8% avg", "CPU: 51.8% avg".
    Returns a dict with None for absent metrics; counts default to 0.
    """
    def _find_float(*patterns):
        for p in patterns:
            m = re.search(p, text, re.IGNORECASE)
            if m:
                try:
                    return float(m.group(1))
                except (ValueError, IndexError):
                    continue
        return None

    def _find_int(*patterns):
        for p in patterns:
            m = re.search(p, text, re.IGNORECASE)
            if m:
                try:
                    return int(m.group(1))
                except (ValueError, IndexError):
                    continue
        return 0

    return {
        'cpu': _find_float(
            r'average cpu usage[:\s]+(\d+\.?\d*)%',
            r'cpu[:*\s]+(\d+\.?\d*)%\s*avg',
            r'\bcpu\b[^%\n]{0,14}?(\d+\.?\d*)%',
        ),
        'peak_cpu': _find_float(
            r'peak cpu usage[:\s]+(\d+\.?\d*)%',
            r'cpu[^.\n]{0,40}?peak[:\s]*(\d+\.?\d*)%',
        ),
        'sat': _find_int(
            r'cpu saturation events[:\s]+(\d+)',
            r'(\d+)\s+(?:cpu\s+)?saturation events',
            r'saturation events[:\s]+(\d+)',
        ),
        'mem': _find_float(
            r'average memory usage[:\s]+(\d+\.?\d*)%',
            r'memory[:*\s]+(\d+\.?\d*)%\s*avg',
            r'\bmemory\b[^%\n]{0,14}?(\d+\.?\d*)%',
        ),
        'pressure': _find_int(
            r'memory pressure events[:\s]+(\d+)',
            r'(\d+)\s+(?:memory\s+)?pressure events',
            r'pressure events[:\s]+(\d+)',
        ),
        'disk': _find_float(
            r'average disk busy[:\s]+(\d+\.?\d*)%',
            r'disk[:*\s]+(\d+\.?\d*)%\s*busy',
            r'\bdisk\b[^%\n]{0,18}?(\d+\.?\d*)%',
        ),
    }


def _deterministic_insight(structured_response, intent):
    """
    Build a short, data-grounded insight from the parsed metrics. Used as a
    guaranteed-safe fallback when the tiny model returns garbage. Only states
    numbers actually present in the data — never invents causes.
    """
    m = _parse_metric_values(structured_response)
    cpu, mem, disk = m['cpu'], m['mem'], m['disk']
    sat, pressure = m['sat'], m['pressure']

    critical, warning = [], []
    if cpu is not None and cpu > 80:
        critical.append(f"CPU is critically high at {cpu:.1f}% average")
    elif cpu is not None and cpu > 60:
        warning.append(f"CPU is elevated at {cpu:.1f}% average")
    if sat > 500:
        critical.append(f"{sat} CPU saturation events indicate sustained contention")
    elif sat > 100:
        warning.append(f"{sat} CPU saturation events point to intermittent bursts")
    if mem is not None and mem > 80:
        critical.append(f"memory is critically high at {mem:.1f}%")
    elif mem is not None and mem > 60:
        warning.append(f"memory is elevated at {mem:.1f}%")
    if pressure > 50:
        critical.append(f"{pressure} memory pressure events were recorded")
    elif pressure > 0:
        warning.append(f"{pressure} memory pressure events were recorded")
    if disk is not None and disk > 70:
        critical.append(f"disk I/O is saturated at {disk:.1f}% busy")
    elif disk is not None and disk > 40:
        warning.append(f"disk I/O is moderately active at {disk:.1f}% busy")

    if critical:
        lead = critical[0][0].upper() + critical[0][1:]
        rest = f" Also note {', '.join(critical[1:])}." if len(critical) > 1 else ""
        return f"{lead}. Prioritise the flagged metric — the remaining subsystems are within normal range.{rest}".strip()
    if warning:
        lead = warning[0][0].upper() + warning[0][1:]
        return f"{lead}. Worth monitoring, but no critical action is required yet."

    parts = []
    if cpu is not None:
        parts.append(f"CPU {cpu:.1f}%")
    if mem is not None:
        parts.append(f"memory {mem:.1f}%")
    if disk is not None:
        parts.append(f"disk {disk:.1f}% busy")
    metric_str = ", ".join(parts) if parts else "all observed metrics"
    return (f"All metrics are within healthy thresholds ({metric_str}); "
            f"no action is required and routine monitoring is sufficient.")


def _deterministic_priority(structured_response, server_name):
    """
    Build a deterministic 3-part priority assessment (issue / action / monitor)
    from parsed metrics. Returns "" when everything is healthy so the caller can
    drop the box. Used as a safe fallback for the unreliable tiny model.
    """
    m = _parse_metric_values(structured_response)
    cpu, mem, disk = m['cpu'], m['mem'], m['disk']
    sat, pressure, peak_cpu = m['sat'], m['pressure'], m['peak_cpu']

    issue = action = monitor = None

    if cpu is not None and cpu > 80:
        issue = f"CPU is critically high at {cpu:.1f}% average"
        action = "Identify the top CPU consumers with `top -b -n 1 | head -20` and decompose load with `sar -u 1 10`"
        monitor = "Track CPU average and saturation counts hourly until they return below 60%"
    elif mem is not None and mem > 80:
        issue = f"Memory is critically high at {mem:.1f}%, risking OOM kills"
        action = "List top memory consumers with `ps aux --sort=-%mem | head -10` and check swap with `free -h`"
        monitor = "Watch available memory and `dmesg | grep -i oom` for kill events"
    elif disk is not None and disk > 70:
        issue = f"Disk I/O is saturated at {disk:.1f}% busy"
        action = "Find I/O-heavy processes with `iotop -o` and inspect latency with `iostat -x 1 5`"
        monitor = "Track disk %util and await times during peak windows"
    elif sat > 500:
        issue = f"CPU averages are healthy but {sat} saturation events show frequent bursts to peak"
        action = "Capture processes active during spikes with `sar -q 1 10` and `vmstat 1 10`"
        monitor = "Correlate spike timing with scheduled tasks via `crontab -l`"
    elif mem is not None and mem > 60:
        issue = f"Memory is elevated at {mem:.1f}% and approaching the caution zone"
        action = "Track per-process growth with `smem -t -k` and set an alert at 80%"
        monitor = "Watch the memory growth trend over the next several days"
    elif cpu is not None and cpu > 60:
        issue = f"CPU is elevated at {cpu:.1f}% average"
        action = "Review peak-hour workloads and identify top consumers with `top -b -n 1 | head -20`"
        monitor = "Track CPU average and run-queue length with `sar -q 1 10`"
    elif sat > 100:
        issue = f"CPU is healthy on average but {sat} saturation events indicate intermittent spikes"
        action = "Identify the short-lived processes causing spikes with `top` and `sar -u 1 10`"
        monitor = "Watch whether saturation counts trend upward over time"
    elif pressure > 0:
        issue = f"Memory is healthy on average but {pressure} pressure events were recorded"
        action = "Check `dmesg | grep -i oom` and review cgroup limits if containerised"
        monitor = "Track whether pressure events recur or increase"
    elif disk is not None and disk > 40:
        issue = f"Disk I/O is moderately active at {disk:.1f}% busy"
        action = "Check await times with `iostat -x 1 5` and identify writers with `iotop -o`"
        monitor = "Track disk busy percentage during peak hours"
    else:
        return ""

    return f"{issue}. {action}. {monitor}."


def get_ai_insight(structured_response, intent, server_name, request_id=None):
    """
    Generate a short AI insight. Token budget adapts to severity.
    """
    if request_id and is_request_cancelled(request_id):
        return ""
    LITE_INTENTS = {'metric', 'comparison', 'trend'}
    is_lite = intent in LITE_INTENTS
    severity = detect_severity(structured_response)
    if is_lite and severity == 'healthy':
        token_budget = 40
        length_guide = "Write EXACTLY one sentence. No more."
    elif is_lite and severity == 'warning':
        token_budget = 120
        length_guide = "Write 1-2 sentences highlighting the concern and recommended action."
        is_lite = False
    elif is_lite and severity == 'critical':
        token_budget = 180
        length_guide = "Write 2-3 sentences: what is wrong, why it matters, and what to check first."
        is_lite = False
    else:
        token_budget = {'healthy': 80, 'warning': 180, 'critical': 300}[severity]
        length_guide = {
            'healthy': "Write 1-2 sentences confirming healthy status.",
            'warning': "Write 2-3 sentences highlighting the concern and recommended action.",
            'critical': "Write 3-4 sentences: what is wrong, why it matters, and what to check first.",
        }[severity]
    slim_context = extract_top_findings(structured_response)
    messages = build_insight_messages(intent, server_name, slim_context, severity, length_guide)
    try:
        print(f"[AI INSIGHT] Generating insight for {intent} - {server_name} (severity={severity}, tokens={token_budget}, lite={is_lite})")
        response = llm_client.chat(
            model='gemma3:1b-it-q4_K_M',
            messages=messages,
            options={'temperature': 0.3, 'num_predict': token_budget, 'num_ctx': 2048}
        )
        insight = response['message']['content'].strip()
        insight = strip_emojis(insight)
        insight = re.sub(r'<[^>]+>', '', insight)
        if insight.startswith('"') and insight.endswith('"'):
            insight = insight[1:-1]
        insight = insight.replace('**', '').replace('##', '').replace('# ', '')
        insight = _strip_filler_preamble(insight)
        insight = _clean_llm_first_word(insight)
        insight = _trim_incomplete_sentence(insight)
        # Reject leaked prompt rules ("CPU avg < 50% → NORMAL") and conversational
        # rambling from the tiny model — substitute a deterministic, data-grounded
        # insight so the user never sees raw threshold text or chatter.
        if _is_bad_llm_output(insight):
            print(f"[AI INSIGHT] Rejected garbage output, using deterministic fallback")
            insight = _deterministic_insight(structured_response, intent)
        print(f"[AI INSIGHT] Generated: {insight[:80]}...")
        return insight
    except Exception as e:
        print(f"[AI INSIGHT] LLM failed: {e}")
        return _deterministic_insight(structured_response, intent)


def get_priority_assessment(structured_response, server_name, request_id=None):
    """
    Decide the single most important issue, why it matters, and what to check next.
    """
    if request_id and is_request_cancelled(request_id):
        return ""
    severity = detect_severity(structured_response)
    if severity == 'healthy':
        return ""
    slim_context = extract_top_findings(structured_response)
    messages = build_priority_messages(server_name, slim_context)
    try:
        print(f"[PRIORITY] Generating priority assessment for {server_name} (severity={severity})")
        response = llm_client.chat(
            model='gemma3:1b-it-q4_K_M',
            messages=messages,
            options={'temperature': 0.2, 'num_predict': 200, 'num_ctx': 2048}
        )
        assessment = response['message']['content'].strip()
        assessment = strip_emojis(assessment)
        if assessment.startswith('"') and assessment.endswith('"'):
            assessment = assessment[1:-1]
        assessment = assessment.replace('**', '').replace('##', '').replace('# ', '')
        assessment = _strip_filler_preamble(assessment)
        assessment = _clean_llm_first_word(assessment)
        assessment = _trim_incomplete_sentence(assessment)
        # Reject rambling / leaked-rule output and fall back to a deterministic
        # issue/action/monitor assessment built from the actual metrics.
        if _is_bad_llm_output(assessment):
            print(f"[PRIORITY] Rejected garbage output, using deterministic fallback")
            assessment = _deterministic_priority(structured_response, server_name)
        print(f"[PRIORITY] Generated: {assessment[:80]}...")
        return assessment
    except Exception as e:
        print(f"[PRIORITY] LLM failed: {e}")
        return _deterministic_priority(structured_response, server_name)


def get_follow_up_suggestion(question_intent, server_name=None):
    """
    Return ONE deterministic follow-up suggestion based on the current intent.
    No LLM call — pure Python mapping.
    """
    server_part = f" for {server_name}" if server_name and server_name not in ['all', 'comparison', 'general'] else ""
    intent_follow_ups = {
        'alerts':          f"What is the root cause{server_part}?",
        'metric':          f"Show full analysis{server_part}",
        'trend':           f"Any alerts{server_part}?",
        'full_analysis':   f"Generate PDF report{server_part}",
        'recommendation':  f"Show trend{server_part}",
        'troubleshooting': f"What is the root cause{server_part}?",
        'root_cause':      f"Give me recommendations{server_part}",
        'compound':        f"Show troubleshooting steps{server_part}",
        'comparison':      f"Show full analysis for the worst server",
        'health':          f"Show full analysis{server_part}",
        'nl_query':        f"Show full analysis{server_part}",
    }
    suggestion = intent_follow_ups.get(question_intent)
    return [suggestion] if suggestion else []


def get_anomaly_explanation(vector_insights, server_name, request_id=None, metric_context=None):
    """
    Send raw vector_insights to LLM for a plain-English explanation.
    """
    if not vector_insights or not vector_insights.strip():
        return ""
    if request_id and is_request_cancelled(request_id):
        return ""
    reality_check = ""
    if metric_context:
        parts = []
        cpu = metric_context.get('cpu_avg')
        disk = metric_context.get('disk_avg')
        mem = metric_context.get('mem_avg')
        sat = metric_context.get('sat_count', 0)
        if cpu is not None:
            parts.append(f"CPU avg={cpu:.1f}%")
        if mem is not None:
            parts.append(f"Memory avg={mem:.1f}%")
        if disk is not None:
            parts.append(f"Disk busy avg={disk:.1f}%")
        if sat:
            parts.append(f"CPU saturation events={sat}")
        if parts:
            reality_check = "ACTUAL METRICS (ground truth, do NOT contradict): " + ", ".join(parts)
    messages = build_anomaly_messages(server_name, vector_insights, reality_check)
    try:
        print(f"[ANOMALY EXPLAIN] Generating explanation for {server_name}")
        response = llm_client.chat(
            model='gemma3:1b-it-q4_K_M',
            messages=messages,
            options={'temperature': 0.3, 'num_predict': 350, 'num_ctx': 4096}
        )
        explanation = response['message']['content'].strip()
        explanation = strip_emojis(explanation)
        if not explanation or '<unused' in explanation or '<start_of_turn>' in explanation:
            print(f"[ANOMALY EXPLAIN] LLM returned garbage tokens, skipping")
            return ""
        if explanation.startswith('"') and explanation.endswith('"'):
            explanation = explanation[1:-1]
        explanation = explanation.replace('**', '').replace('##', '').replace('# ', '')
        if metric_context:
            disk_avg = metric_context.get('disk_avg')
            mem_avg = metric_context.get('mem_avg')
            if disk_avg is not None and disk_avg < 10:
                sentences = re.split(r'(?<=[.!?])\s+', explanation)
                sentences = [s for s in sentences if not re.search(
                    r'disk.{0,30}(spike|bottleneck|sustained|high.{0,10}i/?o|degradat|surge)', s, re.IGNORECASE
                )]
                explanation = ' '.join(sentences)
            if mem_avg is not None and mem_avg < 30:
                sentences = re.split(r'(?<=[.!?])\s+', explanation)
                sentences = [s for s in sentences if not re.search(
                    r'memory.{0,30}(elevated|critical|constrain|pressure|leak|insuffi|significant)', s, re.IGNORECASE
                )]
                explanation = ' '.join(sentences)
            # Filter network exaggeration when values are low
            net_rx = metric_context.get('net_rx') or metric_context.get('network_rx')
            net_tx = metric_context.get('net_tx') or metric_context.get('network_tx')
            if (net_rx is not None and net_rx < 100) or (net_tx is not None and net_tx < 100):
                sentences = re.split(r'(?<=[.!?])\s+', explanation)
                sentences = [s for s in sentences if not re.search(
                    r'network.{0,30}(elevated|constrain|saturat|bandwidth|flood|spike|high)', s, re.IGNORECASE
                )]
                explanation = ' '.join(sentences)
            # Remove vague padding phrases
            explanation = re.sub(
                r',?\s*suggesting a potential issue that requires investigation\.?', '.', explanation, flags=re.IGNORECASE
            )
            explanation = re.sub(
                r',?\s*indicating potential bandwidth constraints\.?', '.', explanation, flags=re.IGNORECASE
            )
            explanation = re.sub(
                r'\s*consistent with (?:the )?previous incidents?[,.]?\s*', ' ', explanation, flags=re.IGNORECASE
            )
            explanation = re.sub(
                r'(?:likely\s+)?originat(?:ed|ing)\s+(?:from|on)\s+\w+',
                'a similar pattern was observed elsewhere',
                explanation, flags=re.IGNORECASE
            )
        explanation = re.sub(r'\n{2,}', '\n', explanation).strip()
        explanation = _trim_incomplete_sentence(explanation)
        print(f"[ANOMALY EXPLAIN] Generated: {explanation[:80]}...")
        return explanation
    except Exception as e:
        print(f"[ANOMALY EXPLAIN] LLM failed: {e}")
        return ""


def get_follow_up_suggestions(question_intent, server_name, data_summary, request_id=None):
    """
    Generate 2-3 suggested follow-up questions based on the current intent and data.
    """
    if request_id and is_request_cancelled(request_id):
        return []
    intent_context = {
        'metric': 'The user just asked for server metrics (CPU/memory/disk/network numbers).',
        'comparison': 'The user just compared multiple servers.',
        'alerts': 'The user just checked for alerts and anomalies.',
        'trend': 'The user just viewed performance trends over time.',
        'full_analysis': 'The user just got a full server performance analysis.',
        'recommendation': 'The user just received performance recommendations.',
        'troubleshooting': 'The user just got troubleshooting steps.',
        'root_cause': 'The user just got a root cause analysis.',
        'compound': 'The user just got metrics with recommendations.',
        'health': 'The user just checked server health status.',
    }
    context = intent_context.get(question_intent, 'The user asked a server performance question.')
    allowed_questions_text = """- Show CPU and memory of SERVER
- Show disk metrics of SERVER
- Show network metrics of SERVER
- Show recommendations for SERVER
- Troubleshoot SERVER
- What is the root cause of issues on SERVER?
- Full analysis of SERVER
- Any alerts on SERVER?
- Show CPU trend of SERVER from Jan 1 to Jan 10
- Show memory trend of SERVER from Jan 1 to Jan 10
- Compare all servers by CPU
- Compare all servers by memory
- Health of SERVER
- Generate PDF report for SERVER"""
    messages = build_followup_messages(context, server_name, allowed_questions_text)
    try:
        print(f"[FOLLOW-UP] Generating suggestions for {question_intent} - {server_name}")
        response = llm_client.chat(
            model='gemma3:1b-it-q4_K_M',
            messages=messages,
            options={'temperature': 0.5, 'num_predict': 100, 'num_ctx': 1024}
        )
        raw = response['message']['content'].strip()
        raw = strip_emojis(raw)
        lines = [line.strip() for line in raw.split('\n') if line.strip()]
        cleaned = []
        for line in lines:
            line = re.sub(r'^[\d]+[.)\-]\s*', '', line)
            line = re.sub(r'^[-*]\s*', '', line)
            line = line.strip('"\' ')
            if line and len(line) > 5 and '?' in line or len(line) > 10:
                if not line.endswith('?'):
                    line += '?'
                cleaned.append(line)
        suggestions = cleaned[:3]
        actual_server = server_name if server_name and server_name not in ['all', 'comparison', 'general', ''] else None
        allowed_templates = [
            "Show CPU and memory of SERVER",
            "Show disk metrics of SERVER",
            "Show network metrics of SERVER",
            "Show recommendations for SERVER",
            "Troubleshoot SERVER",
            "What is the root cause of issues on SERVER?",
            "Full analysis of SERVER",
            "Any alerts on SERVER?",
            "Show CPU trend of SERVER from Jan 1 to Jan 10",
            "Show memory trend of SERVER from Jan 1 to Jan 10",
            "Compare all servers by CPU",
            "Compare all servers by memory",
            "Health of SERVER",
            "Generate PDF report for SERVER",
        ]
        if actual_server:
            allowed_questions = [t.replace('SERVER', actual_server) for t in allowed_templates]
        else:
            allowed_questions = [t for t in allowed_templates if 'SERVER' not in t]
        validated = []
        used_indices = set()
        for q in suggestions:
            q_lower = q.lower().rstrip('?').strip()
            best_match = None
            best_score = 0
            best_idx = -1
            for idx, allowed in enumerate(allowed_questions):
                if idx in used_indices:
                    continue
                allowed_lower = allowed.lower().rstrip('?').strip()
                q_words = set(q_lower.split())
                a_words = set(allowed_lower.split())
                common = len(q_words & a_words)
                score = common / max(len(a_words), 1)
                if score > best_score:
                    best_score = score
                    best_match = allowed
                    best_idx = idx
            if best_match and best_score >= 0.5:
                if not best_match.endswith('?'):
                    best_match += '?'
                validated.append(best_match)
                used_indices.add(best_idx)
            else:
                print(f"[FOLLOW-UP] Rejected LLM suggestion (no match): {q}")
        if len(validated) < 3 and actual_server:
            for allowed in allowed_questions:
                if len(validated) >= 3:
                    break
                candidate = allowed if allowed.endswith('?') else allowed + '?'
                if candidate not in validated:
                    validated.append(candidate)
        suggestions = validated[:3]
        print(f"[FOLLOW-UP] Generated {len(suggestions)} suggestions")
        return suggestions
    except Exception as e:
        print(f"[FOLLOW-UP] LLM failed: {e}")
        return []
