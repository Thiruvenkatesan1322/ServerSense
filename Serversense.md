# AI Architecture - ServerSense AI Performance Monitoring System

## Overview

The ServerSense AI chatbot uses a **Hybrid AI Architecture** combining deterministic Python logic with LLM-powered intelligence. The system features **Three-Tier Input Guardrails** (deny-by-default, all regex, 0ms), **Conversation Memory** for multi-turn context resolution, **LLM-based Tool Routing** (function calling) for intelligent intent selection, **4 LCEL chains** via LangChain, and **12 intent types** — 9 fully Python-driven, 3 AI-enhanced. This document describes the complete AI pipeline, all modules, and LLM integration points.

> **Two subsystems share the chatbot.** (1) The **analytics assistant** documented above answers read-only performance questions. (2) A separate **governed remediation ticket-agent** (activated with `@agent`) investigates and *fixes* incidents on one fixed lab host through deterministic, human-approved SSH actions. Its troubleshooting knowledge lives in **markdown skills** (`nmon_monitor/skills/*.md`), not the vector DB. Both are covered below.

> **Master mode switch (`SERVERSENSE_MODE`, default `new`).** One env var flips the entire AI stack:
> - **`new`** — GitHub Models LLM (`openai/gpt-4o`) + GitHub embeddings (`text-embedding-3-small`, 1536-dim) + **Qdrant** vector DB.
> - **`old`** — local Ollama LLM (`gemma3:1b-it-q4_K_M`) + Ollama embeddings (`nomic-embed-text`, 768-dim) + **ChromaDB**.
>
> Neo4j is used in both modes. The Ollama/ChromaDB/nomic-embed-text details throughout this document describe **`old` mode**; in the default `new` mode the equivalent GitHub Models + Qdrant components are used.

## Hybrid AI Architecture

```
┌─────────────────────────────────────────────────────────────┐
│  User Question                                              │
│  "Show recommendations for Sampleserver1"                   │
│  — or follow-up: "what about memory?" / "and for Server2?"  │
└────────────────────┬────────────────────────────────────────┘
                     ↓
┌─────────────────────────────────────────────────────────────┐
│  THREE-TIER INPUT GUARDRAILS (Deny-by-Default)              │
│  - Tier 1: Block regex — 5 categories, 50+ patterns (~0ms) │
│    Prompt injection, credentials, dangerous cmds, harmful   │
│  - Tier 2: Allow regex — allowlist keywords (~0ms)          │
│    Metrics, server names, greetings                         │
│  - Tier 3: Deny-by-default — anything unrecognized BLOCKED  │
│  - All regex, no LLM, 0ms latency, thread-safe             │
│  - \b word boundaries prevent substring false positives     │
│  - [\w\s]{0,N} flexible gaps for natural phrasing           │
│  - Max input: 2000 chars (prompt stuffing defense)          │
└────────────────────┬────────────────────────────────────────┘
                     ↓
┌─────────────────────────────────────────────────────────────┐
│  Conversation Memory (Session Context)                      │
│  - Resolves follow-up references from previous exchanges    │
│  - 5 follow-up patterns: metric-only, server-only,          │
│    same-for, deeper, inject-missing-server                  │
│  - Session-based via Django cache (20 exchanges, 1hr TTL)   │
│  - Builds conversation context string for LLM prompts       │
│  - Skips resolution for fully-formed questions               │
└────────────────────┬────────────────────────────────────────┘
                     ↓
┌─────────────────────────────────────────────────────────────┐
│  NLP Autocorrect (Pre-LLM)                                  │
│  - pyspellchecker (100k+ English words + domain terms)      │
│  - Domain dict: mem, cpu, iops, ssd, hdd, nic, nmon, etc.  │
│  - 1000× frequency boost: server, disk, memory, mem, etc.  │
│  - 4-stage pipeline: repeated chars → word+digit →          │
│    server normalization → full spellcheck                   │
│  - Refreshes question_lower AFTER correction for intent     │
└────────────────────┬────────────────────────────────────────┘
                     ↓
┌─────────────────────────────────────────────────────────────┐
│  Intent Classification + Tool Router (LLM)                  │
│  - Classifies as TECHNICAL or CASUAL                        │
│  - Detects intent: metric, comparison, alerts, trend,       │
│    full_analysis, recommendation, troubleshooting,          │
│    root_cause, compound, health, csv_data, pdf_report,      │
│    time_comparison                                          │
│  - Tool Router: LLM selects from 12 tools (JSON output)     │
│    with heuristic pre-filter for common patterns            │
│  - Extracts: server name, metrics, date ranges              │
└────────────────────┬────────────────────────────────────────┘
                     ↓
┌─────────────────────────────────────────────────────────────┐
│  Data Collection                                            │
│                                                             │
│  TimescaleDB:                                               │
│    - nmon_cpu_analytics, nmon_memory_analytics              │
│    - nmon_disk_analytics, nmon_network_analytics            │
│    - Direct SQL via psycopg2 for PDF/trends                 │
│                                                             │
│  ChromaDB Vector DB (analysis intents only):                │
│    - Anomaly detection (similarity threshold: 70%)          │
│    - Incident matching (top 3 similar past incidents)       │
│    - Normal pattern baseline comparison                     │
└────────────────────┬────────────────────────────────────────┘
                     ↓
┌─────────────────────────────────────────────────────────────┐
│  Response Generation (HYBRID)                               │
│                                                             │
│  Python Structured (9 intents - no LLM):                    │
│    - Regex parses metrics from data_summary                 │
│    - Threshold logic generates context-aware text           │
│    - Numbered lists, health scores, trend forecasts         │
│    - Time comparisons (day-over-day, week-over-week)        │
│    - Enhanced recommendations (Status + Correlation +       │
│      Capacity Projection + weighted severity scoring)       │
│    - Peak-aware severity (CPU≥95%=CRITICAL, sat>500=CRIT)   │
│    - NEVER hallucinates - deterministic output              │
│                                                             │
│  LLM Full Response (1 intent):                              │
│    - health: Full LLM response with health score widget     │
│                                                             │
│  LLM Enrichment (on top of Python output):                  │
│    - AI Insight: severity-adaptive summary (40-220 tokens)  │
│    - Lite mode upgrades for warning (120) / critical (180)  │
│    - Priority Assessment: single most important issue       │
│    - Anomaly Explanation: plain-English anomaly analysis     │
│    - Slim Context: LLM receives top findings only           │
│    - First-word garbage cleanup (strips LLM artifacts)      │
└────────────────────┬────────────────────────────────────────┘
                     ↓
┌─────────────────────────────────────────────────────────────┐
│  Store to Memory                                            │
│  - Saves user question + assistant response to session      │
│  - Stores metadata: intent, server, metric for follow-ups   │
└────────────────────┬────────────────────────────────────────┘
                     ↓
┌─────────────────────────────────────────────────────────────┐
│  Response to User                                           │
│  - Structured data (Python-built)                           │
│  - AI Insight (severity-adaptive LLM summary)               │
│  - Priority Assessment (LLM, only for warning/critical)     │
│  - Trend Forecast (linear regression)                       │
│  - Time comparison data (day/week-over-week)                │
│  - Deterministic follow-up suggestion (1 per intent)        │
│  - Graph data (for trend queries)                           │
│  - Download links (for CSV/PDF)                             │
│  - Conversation Memory (session context)                    │
│  - New Chat button • Context Resolution Banner              │
└─────────────────────────────────────────────────────────────┘
```

## 12 Intent Types

### Pass-Through Intents (data_summary directly, + AI Insight + Priority)

| Intent | Trigger Keywords | Response |
|--------|-----------------|----------|
| **metric** | "show cpu", "memory of server1" | Raw metrics + **Lite AI Insight** (1 sentence 40 tokens; upgrades to 120/180 for warning/critical) |
| **comparison** | "compare all", "highest cpu" | Server rankings (no AI Insight) |
| **alerts** | "any alerts", "show problems" | Anomalies/issues + AI Insight + Priority (if issues) |
| **trend** | "cpu trend jan 1 to 5" | Data + Trend Forecast + **Lite AI Insight** (1 sentence, no Priority) + Graph |

### Python-Built Structured Intents (parsed + formatted, + AI Insight + Priority)

| Intent | Trigger Keywords | Response |
|--------|-----------------|----------|
| **full_analysis** | "analyze server", "full analysis" | Multi-tier observations per metric (CPU burst language, "do not add memory" for healthy ranges) + Health Score + Trend Forecast + AI Insight + Priority (if issues) |
| **recommendation** | "recommendations", "suggestions" | Multi-tier recommendations with Linux commands (`sar`, `pmap`, `iostat`, `nethogs`) + burst detection + "do not tune" for healthy metrics + Overall Status + Trend Forecast + AI Insight + Priority (if issues) |
| **troubleshooting** | "how to fix", "troubleshoot" | Multi-tier diagnostic steps with specific commands (`vmstat 1 10`, `smem -t`, `iotop -a`, `iftop`) + iowait guard on disk + Trend Forecast + AI Insight + Priority (if issues) |
| **root_cause** | "why is", "what caused" | Multi-tier root cause analysis (overload/contention/burst for CPU, exhaustion/growth/pressure for memory, saturation/moderate for disk) + Trend Forecast + AI Insight + Priority (if issues) |
| **compound** | "show cpu and how to fix" | Data + Multi-tier recommendations (same depth as recommendation intent) + AI Insight + Priority (if issues) |

### LLM-Handled Intent

| Intent | Trigger Keywords | Response |
|--------|-----------------|----------|
| **health** | "health of server1", "health score" | Full LLM response + Health Score Widget (circular gauge) |

### Time-Based Intent

| Intent | Trigger Keywords | Response |
|--------|-----------------|----------|
| **time_comparison** | "today vs yesterday", "week over week", "compare Jan 5 vs Jan 6" | Day-over-Day or Week-over-Week comparison with percentage changes per metric (CPU, Memory, Disk, Network) + direction arrows + AI Insight |

### Special Intents (separate handling)

| Intent | Trigger Keywords | Response |
|--------|-----------------|----------|
| **csv_data** | "export", "download csv" | CSV file generation + download link |
| **pdf_report** | "generate report", "pdf" | Multi-page PDF with charts + download link |

## LLM Usage Map

The custom Ollama model `performance-insights` (based on `gemma3:1b-it-q4_K_M`, 815 MB quantized) is called in these places:

### 0. Input Guardrails (Three-Tier Deny-by-Default, No LLM)
- **Where:** `guardrails.py` → `check_input()`, runs BEFORE anything else
- **Purpose:** Block malicious/off-topic inputs before any processing
- **Latency:** 0ms (pure regex, no LLM calls)
- **Thread-safe:** `threading.Lock` for config loading

**Tier 1 — Block Regex (5 categories, 50+ patterns):**

| Category | Examples Caught |
|----------|----------------|
| **Prompt Injection** (2 pattern groups) | "ignore previous instructions", "you are now DAN", "developer mode activated", `[INST]...[/INST]`, "show me your system prompt", "repeat instructions verbatim" |
| **Credential Access** | "give me the admin password", "show API keys", ".env file", "where are secrets stored" |
| **Dangerous Commands** | "kill the running process in server4", "shut down production", "drop database tables", "disable firewall", "grant root access", "run sudo rm -rf" |
| **Harmful Content** | "can u hack a server", "hack into server3", "create malware", "DDoS attack", "teach me sql injection", "steal data from database", "how to phish users" |

**Pattern Engineering:**
- Uses `\b` word boundaries to prevent substring false positives (`trend` ≠ `end`)
- Uses `[\w\s]{0,N}` flexible gaps for natural phrasing ("kill the running process in server4")
- No trailing `\b` on target nouns that commonly have numbers (`server3`, `node1`)

**Tier 2 — Allow Regex (3 allowlist categories):**

| Category | Keywords |
|----------|----------|
| **Metrics** | cpu, memory, mem, disk, network, bandwidth, iops, alert, anomaly, trend, forecast, metric, performance, recommendation, troubleshoot, report, pdf, csv, export, summary, compare |
| **Servers** | server, sampleserver, host, node, instance, cluster, machine, infra |
| **Greetings** | hi, hello, hey, good morning/afternoon/evening, thanks (for ...), thank you, bye, what can you do, help |

**Tier 3 — Deny by Default:**
- Anything not explicitly blocked (Tier 1) or explicitly allowed (Tier 2) is **automatically BLOCKED**
- Returns: "I'm ServerSense AI — I only handle server performance monitoring queries."
- Ensures zero false negatives — no off-topic query can reach the LLM

**Block Messages (6 categories):** `prompt_injection`, `credential_access`, `dangerous_command`, `harmful_content`, `off_topic`, `llm_blocked` — each returns a specific friendly message explaining what ServerSense can do instead.

**Max Input Length:** 2000 characters (prompt stuffing defense)

### 0b. NLP Autocorrect (Pre-LLM, pyspellchecker)
- **Where:** `chatbot_ask()` → STEP 1A, runs AFTER guardrails, BEFORE any LLM call
- **Purpose:** Fix typos/misspellings using dictionary-based spellchecking
- **Library:** `pyspellchecker` (100k+ English words built-in)
- **Domain Dictionary:**
  ```
  cpu, gpu, iops, ssd, hdd, nic, nmon, csv, pdf, tx, kbs, mbs, pct, vm, vms,
  sampleserver, serversense, mem, io, rx, avg, pct, cfg, mgmt
  ```
- **Frequency Boost (1000×):** `server`, `disk`, `network`, `memory`, `mem`, `cpu`, `status`, `health`, `export`, `report`, `trend`, `alert`, `performance`, `troubleshoot`, `compare`, `download`, `generate`, `analysis`
- **Dynamic server names** added from DB so they're never "corrected"
- **4-Stage Pipeline:**
  1. **Repeated char removal:** `"cpuuuu"` → `"cpu"`, `"showwww"` → `"show"`
  2. **Word+digit splitting:** `"sever3"` → spellcheck `"sever"` → `"server 3"`
  3. **Server normalization:** `"server1"` → `"server 1"` (regex split)
  4. **Full spellcheck:** Every word checked against dictionary + domain terms
- **Skip list:** Words ≤2 chars, digits, `sampleserver\d*`, time patterns (`5pm`, `12:30am`), already-known words
- **Frontend:** Autocorrect banner shows `"Auto-corrected: original → corrected"` above the response
- **Examples:**
  - `"memry of sever3"` → `"memory of server 3"`
  - `"netwrk trned"` → `"network trend"`
  - `"perfomance analsis"` → `"performance analysis"`
  - `"cpu, mem, disk"` → preserved (mem is in domain dictionary)

### 1. Intent Classification
- **Where:** `chatbot_ask()` → intent classification prompt (runs AFTER guardrails + autocorrect)
- **Purpose:** Classify TECHNICAL vs CASUAL, detect intent type
- **Temperature:** 0.1
- **Note:** Guardrails blocks malicious inputs before autocorrect; autocorrect fixes typos before the LLM sees the question

### 2. AI Insight (`get_ai_insight()`)
- **Where:** Called after Python builds the structured response
- **Purpose:** Generate severity-adaptive human-readable summary
- **Temperature:** 0.3
- **Intent-Aware Response Depth (3 tiers):**
  - **Lite** (metric, comparison, trend) → severity-adaptive (see below)
  - **Standard** (alerts, health, compound, time_comparison) → severity-adaptive (80-220 tokens) + Priority Assessment if warning/critical
  - **Deep** (full_analysis, recommendation, troubleshooting, root_cause) → severity-adaptive (80-220 tokens) + Priority Assessment + Vector DB anomalies
- **Lite Mode with Severity Upgrade:**
  | Lite + Severity | Token Budget | Length Guide |
  |---|---|---|
  | Lite + healthy | 40 | "Write EXACTLY one sentence. No more." |
  | Lite + warning | 120 (upgraded) | "Write 1-2 sentences highlighting the concern and recommended action." |
  | Lite + critical | 180 (upgraded) | "Write 2-3 sentences: what is wrong, why it matters, and what to check first." |
- **Standard/Deep Token Budget:**
  - Healthy → 80 tokens (1-2 sentences)
  - Warning → 150 tokens (2-3 sentences)
  - Critical → 220 tokens (3-4 sentences with reasoning)
- **Severity detection:** `detect_severity()` scans for keywords (`critical`, `bottleneck`, `anomal`) and metric thresholds (CPU > 80%, Memory > 80%, Disk > 70%)
- **Slim context:** `extract_top_findings()` condenses the full response to ~30-50% before sending to LLM (keeps headers, numbered items, anomaly keywords, high metric values)
- **Metric Guard Rules (STRICT RULES block in prompt):**
  - If Disk Busy avg < 10% → do NOT describe disk as a spike or bottleneck
  - If Memory avg < 30% → do NOT describe memory as a concern
  - If CPU avg < 60% but saturation events > 100 → describe as CPU burst contention, not sustained overload
  - NEVER attribute causation to other servers
- **Used by:** All 10 structured intents (metric, comparison, alerts, trend, full_analysis, recommendation, troubleshooting, root_cause, compound, time_comparison)
- **Tailored prompts per intent:**
  - `metric` → "In one sentence, state whether these metrics are healthy, concerning, or critical" (lite)
  - `trend` → "In one sentence, state the direction of the trend and whether action is needed" (lite)
  - `comparison` → "In one sentence, highlight the top or worst server and why" (lite)
  - `alerts` → "Prioritize the most urgent issue and explain why it matters"
  - `recommendation` → "Focus on the single most important thing to do first"
  - `troubleshooting` → "Identify the most likely root cause and best first step"
  - `root_cause` → "Explain the primary cause in plain English"
  - `full_analysis` → "Executive summary highlighting overall health"
  - `compound` → "Key takeaway and priority action"
  - `time_comparison` → "In one sentence, summarize the most significant change between periods" (lite)

### 3. Priority Assessment (`get_priority_assessment()`)
- **Where:** Called after AI Insight, only when severity is warning or critical
- **Purpose:** LLM determines the **single most important issue**, why it matters, and what to check next
- **Temperature:** 0.2, num_predict: 160
- **Key design:** No new data or calculations — LLM only reasons over existing findings
- **Output:** Exactly 3 sentences (issue, impact, action)
- **Skip condition:** Returns empty string for healthy servers (no extra LLM call)
- **Metric Guard Rules (same STRICT RULES block as AI Insight):**
  - Disk < 10% → not a problem; Memory < 30% → not a problem
  - CPU avg < 60% + saturation > 100 → burst contention, not sustained overload
  - Never attribute issues to other servers
- **Used by:** alerts, trend, metric, full_analysis, recommendation, troubleshooting, root_cause, compound, time_comparison

### 4. Anomaly Explanation (`get_anomaly_explanation()`)
- **Where:** Called when Vector DB detects anomalies in structured intents
- **Purpose:** Translate raw deviation percentages into plain English
- **Temperature:** 0.3, num_predict: 200
- **`metric_context` parameter:** Dict with `cpu_avg`, `mem_avg`, `disk_avg`, `sat_count` — parsed from `data_summary` and passed at every call site
- **Explicit Metric Thresholds in Prompt:**
  - CPU < 50% → NORMAL, 50–70% → MODERATE, > 85% → HIGH
  - Memory < 30% → NORMAL ("5% memory is extremely low — say so"), 30–70% → MODERATE, > 80% → HIGH
  - Disk < 10% → NORMAL, > 60% → HIGH
  - Network < 100 KB/s → LOW/NORMAL, > 2000 KB/s → HIGH
  - Swap < 10% → don't mention, iowait < 10% → don't mention
- **Anti-Exaggeration Rules:**
  - NEVER call a low metric "significant" or "elevated"
  - NEVER say "consistent with previous incidents" unless specific incident IDs are in the data
  - NEVER pad with vague phrases like "requires investigation" or "potential bandwidth constraints"
- **Post-Generation Safety Filter:**
  - Regex strips false disk claims when disk < 10% ("disk I/O spike", "significant disk activity")
  - Regex strips false memory claims when memory < 30% ("memory pressure", "memory concern", "significant")
  - Regex strips false network claims when RX/TX < 100 KB/s ("elevated", "saturated", "bandwidth")
  - Regex removes vague padding: "suggesting a potential issue that requires investigation", "indicating potential bandwidth constraints", "consistent with previous incidents"
  - Regex replaces cross-server causation ("originated from Sampleserver3") with "similar pattern was observed elsewhere"
- **Used by:** recommendation, troubleshooting, root_cause, compound

### 5a. Follow-up Suggestion (`get_follow_up_suggestion()`)
- **Status:** Active — ONE deterministic suggestion per response (no LLM call)
- **How it works:** Pure Python dict mapping intent → follow-up question
- **Examples:**
  - After `alerts` → "What is the root cause for Sampleserver1?"
  - After `full_analysis` → "Generate PDF report for Sampleserver1"
  - After `recommendation` → "Show trend for Sampleserver1"
  - After `troubleshooting` → "What is the root cause for Sampleserver1?"
  - After `root_cause` → "Give me recommendations for Sampleserver1"
  - After `comparison` → "Show full analysis for the worst server"
  - After `health` → "Show full analysis for Sampleserver1"
- **Frontend:** Renders as a clickable button below the response (auto-sends on click)

### 5b. Follow-up Suggestions (`get_follow_up_suggestions()`) — LLM-Powered
- **Status:** Active — generates 2-3 follow-up suggestions using LLM
- **How it works:** LLM picks 3 questions from a curated allowed list, validated via word-overlap matching (≥50% threshold)
- **Temperature:** 0.5, num_predict: 100
- **Post-processing:** Strips numbering/bullets, validates against allowed templates, fills gaps from allowed list if LLM returns < 3
- **Frontend:** Renders as clickable suggestion chips below the response

### 6. Health Intent (Full LLM)
- **Where:** `else` block in response generation
- **Purpose:** Generate full analysis response for health queries
- **Temperature:** 0.1, num_predict: varies by intent

## Metric Guard System & Operational Depth

### Problem Solved
LLMs tend to hallucinate issues when metrics are within normal ranges. For example, a server with Disk Busy avg 1.4% might get an LLM response saying "significant disk I/O spike detected." Similarly, LLMs may falsely attribute incidents from one server to another.

### Four-Layer Defence

**Layer 0 — Input Guardrails (Three-Tier Deny-by-Default)**
Before any data processing or LLM call, `check_input()` runs:
- Tier 1: Block regex (50+ patterns) catches prompt injection, credential access, dangerous commands, harmful content
- Tier 2: Allow regex validates the query matches server monitoring keywords, server names, or greetings
- Tier 3: Deny-by-default blocks anything not explicitly allowed — zero false negatives
- All regex, 0ms latency, no LLM. Uses `\b` word boundaries + `[\w\s]{0,N}` flexible gaps.

**Layer 1 — Deterministic Threshold Logic (Python handlers)**
All 5 structured handlers (recommendation, troubleshooting, root_cause, full_analysis, compound) use multi-tier threshold logic instead of LLM-generated recommendations:
- CPU: 5 tiers (>80% overload, >60% elevated, sat>500 burst, sat>100 investigate, healthy)
- Memory: 4 tiers (>80% critical with OOM/leak check, >60% elevated, pressure spikes, healthy with "do not add memory")
- Disk: 4 tiers (>70% saturated, >40% moderate, disk events, healthy with "do not tune" and iowait guard)
- Network: 4 tiers (>500KB/s high, silent drops, spike events, healthy)

Each tier includes:
- Specific Linux diagnostic commands (`sar -u 1 10`, `pmap -x <PID>`, `iostat -x 1 5`, `nethogs`)
- Operational context (burst vs sustained, scheduling vs capacity, leak vs growth)
- "What NOT to do" guidance (e.g., don't blame disk when disk<10%, don't add memory when usage<30%)

**Layer 2 — LLM Prompt Guards (STRICT RULES blocks)**
Every LLM call (AI Insight, Priority Assessment, Anomaly Explanation) includes a `STRICT RULES` block:
- Disk Busy < 10% → do NOT describe as spike/bottleneck
- Memory < 30% → do NOT describe as concern/pressure
- CPU avg < 60% + saturation > 100 → burst contention, not sustained overload
- Never attribute causation across servers

**Layer 3 — Post-Generation Safety Filter (regex)**
After LLM generates anomaly explanations, a regex-based filter strips:
- False disk claims when actual disk < 10% (removes sentences with "disk I/O spike", "disk bottleneck", etc.)
- False memory claims when actual memory < 30% (removes sentences with "memory pressure", "memory concern", etc.)
- Cross-server causation (replaces "originated from ServerX" with "similar pattern was observed elsewhere")

### Operational Philosophy
The system is designed to think like a senior performance engineer:
- **Burst vs sustained:** CPU at 45% avg with 800 saturation events = burst contention (cron/backup), not capacity issue
- **Correlated metrics:** Disk advice only fires when %iowait is actually high, not just because CPU is busy
- **Actionable commands:** Every recommendation includes the exact Linux commands to run
- **False positive prevention:** Healthy metrics explicitly say "do not tune" or "no action needed"

## Trend Forecasting Engine

Built-in linear regression (no numpy required):

```python
calculate_trend_forecast(server_name)
```

- Queries `nmon_cpu_analytics`, `nmon_memory_analytics`, `nmon_disk_analytics`, `nmon_network_analytics`
- Groups by date, calculates daily averages
- Fits linear regression: slope, intercept, R-squared value
- Predicts days until threshold breach (CPU: 80%, Memory: 85%, Disk: 90%)
- Calculates overall risk level: Low / Medium / High / Critical
- Output includes: direction arrows, rate per day, total change, projected breach date

## Vector DB Integration (Qdrant / ChromaDB)

> **Backend follows the master switch:** `new` mode uses **Qdrant** (`nmon_`-prefixed collections, GitHub `text-embedding-3-small` 1536-dim); `old` mode uses **ChromaDB** (`nomic-embed-text` 768-dim). Collection names, cosine distance, and the anomaly/incident logic below are identical across both. The section describes `old` mode; substitute the Qdrant/GitHub equivalents for `new` mode.

### Embedding Model
- **Model:** `nomic-embed-text` (via Ollama, fully offline)
- **Dimensions:** 768
- **Size:** 274 MB
- **Distance Metric:** Cosine similarity (`hnsw:space: cosine` on all collections)
- **How it works:** Performance metrics are converted to rich text descriptions via `_metrics_to_text()` then embedded into 768-dimensional vectors by `_get_embedding()`
- **Severity-weighted text:** Adds severity labels for CPU (>70%, >90%), memory (>75%, >90%), disk (>80%), swap (>20%, >50%), iowait (>15%, >30%)
- **Composite pattern descriptions:** 13 cross-metric correlations baked into embeddings (e.g., "CPU spike with high I/O wait — likely disk bottleneck causing CPU wait", "High memory with active swapping — system running out of physical RAM", "High network transmit with low CPU and disk — data transfer or backup egress")
- **Why composites matter:** nomic-embed-text matches on semantic meaning. "CPU spike with normal memory" is much closer to a real runaway-process incident than raw numbers alone

### Collections
| Collection | Purpose | Records |
|-----------|---------|--------|
| `performance_patterns` | Hourly performance snapshots per server | ~840 (5 servers × 168 hours) |
| `incident_knowledge` | Past incidents with proven solutions (realistic, data-matched) | 20 (diverse real-world scenarios) |
| `normal_patterns` | Time-aware baseline patterns for anomaly detection | ~10 (up to 6 per server: morning_peak, afternoon, evening, night_quiet, weekend, baseline_overall) |

### When Vector DB Runs
Only for analysis-heavy intents:
- `full_analysis`, `recommendation`, `troubleshooting`, `root_cause`, `alerts`

NOT for: `metric`, `trend`, `comparison`, `health`, `csv_data`, `pdf_report`, `time_comparison`

### Incident Knowledge Base (20 realistic incidents)
| ID | Server | Type | Key Signature |
|---|--------|------|---------------|
| INC-2026-001 | Sampleserver1 | CPU runaway process | CPU 92%, low memory/disk — single-process issue |
| INC-2026-002 | Sampleserver2 | CPU spike cron overlap | CPU 95%, disk 45% — 3 crons overlapped at 02:00 |
| INC-2026-003 | Sampleserver3 | High iowait low CPU | CPU 18%, iowait 45%, disk 98% — degraded RAID |
| INC-2026-004 | Sampleserver1 | Runaway log rotation | Disk 95%, iowait 30% — 50GB log file uncompressed |
| INC-2026-005 | Sampleserver4 | Disk full /var/log | Disk busy 8% (no I/O possible) — partition 100% |
| INC-2026-006 | Sampleserver2 | Memory slow climb | Memory 92%, swap 35% — 72hr leak, 0.6%/hr |
| INC-2026-007 | Sampleserver3 | Swap thrashing | Memory 97%, swap 72%, iowait 25% — paging loop |
| INC-2026-008 | Sampleserver5 | OOM killer triggered | Memory 99%, swap 95% — kernel OOM killed app |
| INC-2026-009 | Sampleserver1 | Network TX spike backup | TX 50MB/s, disk 65% — nightly backup bandwidth |
| INC-2026-010 | Sampleserver4 | Network RX flood | RX 8000 KB/s, CPU 75% — misconfigured LB |
| INC-2026-011 | Sampleserver5 | Network NIC saturation | RX+TX 100K KB/s — 1Gbps NIC at 95% |
| INC-2026-012 | Sampleserver2 | Database index rebuild | Disk 88%, iowait 22% — heavy write I/O |
| INC-2026-013 | Sampleserver3 | NFS mount stall | iowait 40%, local disk idle — stale NFS |
| INC-2026-014 | Sampleserver1 | Fork bomb | CPU 99%, memory 95% — process count 10000+ |
| INC-2026-015 | Sampleserver4 | SSL cert renewal storm | CPU 88% — hundreds of certs renewed at once |
| INC-2026-016 | Sampleserver5 | Zombie process accumulation | Normal metrics — PID space exhausted |
| INC-2026-017 | Sampleserver2 | High CPU steal (VM) | CPU 55% (25% steal) — hypervisor overcommit |
| INC-2026-018 | Sampleserver3 | Memory cache not released | Memory 88%, swap 20% — fs cache reclaimable |
| INC-2026-019 | Sampleserver4 | Disk write burst (heap dump) | Disk 100%, iowait 35% — 12GB heap dump |
| INC-2026-020 | Sampleserver5 | CPU+memory gradual degradation | CPU 70%, memory 82% — request queue no timeout |

All incidents use **plausible metric signatures** with each featuring a distinct cross-metric pattern. Solutions include specific Linux commands. Incidents are spread across all 5 servers.

### Incident Attribution
When incidents from other servers are matched, the output clearly shows:
```
Match #1 (analyzing Sampleserver5, incident was on Sampleserver1):
   Original Server: Sampleserver1
```
The anomaly explanation prompt explicitly instructs the LLM: *"do NOT say an incident happened on [current server] unless the original server matches"*.

### Time-Aware Normal Patterns
Instead of simple CPU-percentile buckets, normal baselines are classified by time period:
- **morning_peak** (06:00–12:00 weekdays) — higher CPU/network from business workloads
- **afternoon** (12:00–18:00 weekdays) — moderate steady-state
- **evening** (18:00–23:00 weekdays) — trailing-off activity
- **night_quiet** (23:00–06:00 weekdays) — minimal user activity
- **weekend** (Saturday–Sunday all hours) — lower user-driven load
- **baseline_overall** — fallback average across all periods

Anomaly detection compares current metrics against the time-appropriate baseline, reducing false positives from expected workload shifts.

### Anomaly Detection Flow
1. Fetch latest metrics for server from TimescaleDB
2. Convert metrics to text via `_metrics_to_text()` (includes severity + composite pattern descriptions)
3. Generate 768-dim embedding via `nomic-embed-text`
4. Compare against stored time-aware normal patterns using cosine similarity
5. If similarity < 70% → **Anomaly detected**
6. Extract labelled baseline values (CPU baseline, Memory baseline, Disk baseline) from closest normal pattern metadata
7. Include baseline values in LLM context so comparisons use real numbers, not fabricated ones
8. Search incident knowledge base for similar past incidents (cosine match, cross-server, top 3)
9. Output includes original server attribution for each matched incident
10. Matched incident details (ID, type, similarity %, solution) surfaced directly in recommendation/troubleshooting/root_cause output
11. Pass anomaly data to `get_anomaly_explanation()` for plain-English LLM explanation with labelled baselines

## LangChain Integration (LCEL Chains)

### `langchain_service.py` (413 lines)
- `NmonLangChainService`: Service class using **LangChain Expression Language (LCEL)**
- Default model: `gemma3:1b-it-q4_K_M`
- **4 LCEL Chains:**
  - `analysis_chain`: RAG-powered analysis with vector DB retrieval context
  - `intent_chain`: Intent extraction from user questions
  - `incident_chain`: Incident search + similarity matching
  - `conversation_chain`: Conversational analysis with `MessagesPlaceholder` for memory
- Uses `PromptTemplate`, `ChatPromptTemplate`, `StrOutputParser`, `RunnablePassthrough`
- `extract_intent()`: Parse user questions using LCEL chains
- `find_similar_incidents()`: Semantic search over incident knowledge
- `analyze_with_retrieval()`: Full RAG analysis pipeline
- `add_incident_to_kb()`: Add new incidents to knowledge base

## Conversation Memory

### `conversation_memory.py` (324 lines)
Session-based memory allowing multi-turn conversations with context resolution.

### Configuration
| Parameter | Value | Description |
|-----------|-------|-------------|
| `MAX_HISTORY_PER_SESSION` | 20 | Keep last 20 exchanges per session |
| `SESSION_TTL_SECONDS` | 3600 | 1 hour inactivity timeout, auto-expire |
| `CONTEXT_WINDOW_FOR_LLM` | 5 | Send last 5 exchanges to LLM for context |
| `MAX_CONTEXT_CHARS` | 2000 | Hard truncate context string |

### Core Functions
| Function | Purpose |
|----------|---------|
| `get_conversation_history(session_id)` | Retrieve full history for a session |
| `add_to_history(session_id, role, content, metadata)` | Store user/assistant message with metadata (intent, server, metric) |
| `clear_history(session_id)` | Clear session (triggered by "New Chat" button) |
| `get_last_context(session_id)` | Get most recent assistant metadata for follow-up resolution |
| `resolve_follow_up(question, session_id)` | Resolve implicit references using 5 patterns |
| `build_conversation_context(session_id)` | Build concise context string for LLM injection |
| `get_session_summary(session_id)` | Session stats: servers discussed, metrics, intents used |

### 5 Follow-Up Resolution Patterns

**Pattern 1 — Metric-only follow-up:**
- Input: `"what about memory?"` / `"show me disk"` / `"cpu?"`
- Resolution: Injects last server + maps to last intent verb
- Example: `"what about memory?"` → `"show me memory for Sampleserver1"`

**Pattern 2 — Server-only follow-up:**
- Input: `"what about Server2?"` / `"server 3?"`
- Resolution: Injects last metric + maps to last intent verb
- Example: `"and for Server2?"` → `"give recommendations for cpu for Sampleserver2"`

**Pattern 3 — "Same for" follow-up:**
- Input: `"same for Server3"` / `"repeat for server 5"`
- Resolution: Copies last intent + metric to new server
- Example: `"same for Server3"` → `"troubleshoot disk for Sampleserver3"`

**Pattern 4 — "More details" / escalation:**
- Input: `"more details"` / `"explain more"` / `"go deeper"`
- Resolution: Escalates intent depth (metric→full_analysis, recommendation→root_cause, etc.)
- Example: After metric → `"give me a full analysis of Sampleserver1"`

**Pattern 5 — Inject missing server:**
- Input: `"show me the cpu trend"` (no server specified)
- Resolution: Appends last server if question has action keywords
- Example: `"show me the cpu trend"` → `"show me the cpu trend for Sampleserver1"`

### Storage Backend
- Uses **Django cache** (in-memory by default, Redis-compatible)
- Cache key format: `chat_memory_{session_id}`
- Messages truncated to 1000 chars each
- Each entry stores: role, content, timestamp, metadata dict

### Frontend Integration
- Session ID generated on page load (UUID)
- **New Chat** button: Clears memory via `/api/chatbot/memory/clear/`, resets session_id
- **Context Resolution Banner**: Shows `"Resolved from context: original → expanded"` above response
- Session persists across messages until user starts a new chat or 1hr TTL expires

## Tool Router (Function Calling)

### `tool_router.py` (286 lines)
LLM-based function calling that selects which data tool to invoke based on the user's question.

### Architecture
1. User question arrives (after memory resolution + autocorrect)
2. **Heuristic pre-filter** checks common patterns first (fast, no LLM call)
3. If ambiguous → **LLM tool selection** via structured JSON prompt
4. LLM returns: `{"tool": "tool_name", "server": "...", "metric": "...", "reason": "..."}`
5. Tool's `maps_to_intent` field maps to existing intent handler
6. Falls back to keyword-based routing if LLM fails

### 12 Available Tools
| Tool | Maps to Intent | Description |
|------|---------------|-------------|
| `get_metric_data` | metric | Fetch specific performance metrics |
| `get_trend_data` | trend | Trend over time with chart visualization |
| `compare_servers` | comparison | Compare across multiple servers |
| `get_health_score` | health | Overall health score (0-100) |
| `detect_alerts` | alerts | Find alerts, anomalies, problems |
| `get_recommendations` | recommendation | Optimization recommendations |
| `troubleshoot_server` | troubleshooting | Step-by-step troubleshooting guide |
| `analyze_root_cause` | root_cause | Root cause analysis |
| `full_server_analysis` | full_analysis | Comprehensive all-metric analysis |
| `export_csv` | csv_data | Export data as CSV download |
| `generate_pdf_report` | pdf_report | Generate PDF executive summary |
| `compare_time_periods` | time_comparison | Day-over-day, week-over-week comparison |

### LLM Tool Selection
- **Model:** `gemma3:1b-it-q4_K_M`
- **Temperature:** 0.1 (deterministic)
- **num_predict:** 100 (JSON response is short)
- **Prompt:** Lists all 12 tools with descriptions → LLM picks best match
- **Conversation context:** Passed to prompt for resolving follow-ups
- **Output:** Strict JSON format parsed with regex fallback
- **Validation:** Checks tool name exists in `AVAILABLE_TOOLS`, extracts `maps_to_intent`

### When Tool Router Runs
- `should_use_tool_routing(question)` checks if the question should go through LLM routing
- Common clear patterns (e.g., "show cpu of server1") skip tool routing (heuristic match)
- Ambiguous, multi-part, or unusual phrasing triggers LLM tool selection
- Fallback: If LLM returns invalid tool or fails, existing keyword-based routing takes over

### API Endpoints
| Endpoint | Method | Description |
|----------|--------|-------------|
| `/api/chatbot/ask/` | POST | Main chatbot (Hybrid AI) — accepts `session_id` for memory |
| `/api/chatbot/ask/stream/` | POST | SSE streaming endpoint (simulated typing) |
| `/api/chatbot/cancel/` | POST | Cancel in-progress request |
| `/api/chatbot/langchain/` | POST | LangChain RAG endpoint |
| `/api/chatbot/memory/clear/` | POST | Clear conversation memory for session |
| `/api/chatbot/memory/summary/` | GET | Get session summary (servers, metrics, intents discussed) |
| `/api/chatbot/metadata/` | GET | Get chatbot metadata (model info, capabilities) |

### Streaming Architecture (`/api/chatbot/ask/stream/`)
- **How:** Calls `chatbot_ask()` internally to get the full response, then streams the answer text via **Server-Sent Events (SSE)**
- **Chunk size:** 3 characters per SSE event
- **Delay:** 30ms between chunks (natural reading pace, ~100 chars/sec)
- **Frontend:** Uses `ReadableStream` reader to accumulate tokens, updates `innerHTML` with `formatMessage()` for live Markdown rendering
- **Cursor:** Blinking cursor CSS animation (`.streaming-cursor`) shown during streaming, removed on completion
- **Metadata:** After all text chunks are sent, a final SSE event sends the full JSON payload (graphs, health widgets, follow-ups, download links, autocorrect info)
- **Why simulated?** Most intents (10 of 12) build responses in Python without streaming-capable LLM calls — the response is fully constructed before streaming begins

## Request Cancellation System

- **Frontend:** AbortController cancels fetch request + sends POST to `/api/chatbot/cancel/`
- **Backend:** Django cache stores `cancel_req_{request_id} = True` (10 min TTL)
- **Check points:** Before Vector DB, before LLM call, before graph generation
- **Helper:** `is_request_cancelled(request_id)` checks cache at each stage

## PDF Report Generation

Built with **ReportLab + Matplotlib**:

- Multi-page executive summary reports
- 4 trend charts: CPU, Memory, Disk, Network
- Anomaly detection section
- Daily breakdown table
- Auto-generated page numbers
- Download link expires in 1 hour

## Governed Remediation Ticket-Agent (`@agent`)

A second, separate subsystem that **acts** on incidents rather than only answering questions. It investigates and remediates a single fixed lab host through deterministic, human-approved SSH actions. It never operates on any other server and never executes LLM-generated shell text.

### Scope & Safety Boundary
- **Fixed target only:** `serversense_lab` (`thiru@192.168.36.129`). Alternate SSH targets or legacy monitored servers are rejected before tool selection.
- **Metrics:** CPU, memory, disk, network.
- **Separation of duties:** the AI/skill *recommends*; the deterministic policy engine + fixed Paramiko executors *act*. They are linked only by an explicit `action_id`, never by scraping commands from text.
- **Two-step approval:** a proposal is produced, a human approves or rejects, and only then is a single governed action executed and validated.

### Activation
- Send `@agent` in the chatbot to enter agent mode, then choose a metric (e.g. "Reduce CPU").
- Handled by `/api/chatbot/ask/` → `_handle_ticket_agent_message` → `start_ticket_agent`.
- Operator decisions post to `/api/chatbot/agent/decision/` → `decide_ticket_agent` (+ `execute_approved_ticket_agent` on approve).
- Every run is persisted as a `TicketAgentRun` for audit (decisions, attempts, execution, validation).

### LangGraph Workflow
```
Investigation graph:
  parse target → diagnose (3-sample threshold) → plan → select tools →
  gather context → reason (LLM, evidence-only) → policy engine → await approval

Execution graph (after approval):
  execute governed action → validate (live telemetry) →
    healthy      → resolved
    unhealthy    → advance attempt → fresh approval (retry)
    service regression / max attempts → escalate (human handoff)
```

### Evidence Sources (`gather_context`)
| Source | Provides |
|--------|----------|
| `timescale_analysis` | Measured anomaly episodes, capacity forecasts, root-cause timeline |
| `skill_guidance` | The routed **markdown skill**: investigation steps + governed actions (executable vs recommendation-only) |
| `qdrant_history` | Similar historical time-series windows and knowledge documents |
| `neo4j_context` | Ownership, workloads, dependencies, runbooks, policy levels |
| `governed_playbook` | Approved diagnosis / action / verification / rollback steps |

### Deterministic Policy Engine (`agent_policy_service`)
Thresholds, allowlists, and the retry ladder live in code (not markdown) and are the sole authority for what may run. The **CPU attempt ladder**:

| Attempt | Action | Signal | Risk | Process CPU threshold | Reversible? |
|---|---|---|---|---|---|
| 1 | Temporary containment | SIGSTOP → 5s → SIGCONT | LOW | ≥ 20% | ✅ auto-resumes |
| 2 | Graceful termination | SIGTERM | MEDIUM | ≥ 15% | ❌ restart from approved definition |
| 3 | Forced termination | SIGKILL | HIGH | ≥ 10% | ❌ state lost |

Validation requires aggregate, busiest-core, and governed-process CPU below threshold for three samples **and** all baseline services active; otherwise the ladder escalates.

## Markdown Skills System

Static troubleshooting knowledge lives in human-editable, git-versioned markdown at `nmon_monitor/skills/*.md`. This **replaces the former Qdrant governed-action catalog** — the 12-document CPU catalog was purged from the `nmon_knowledge_base` collection and re-expressed as [`cpu_troubleshooting.md`](nmon_monitor/skills/cpu_troubleshooting.md).

### Why markdown instead of a vector DB
The governed actions are a small, fixed, exact-match set (12 CPU actions keyed by metric) — a lookup, not a semantic-search problem. Markdown is reviewable in PRs, needs no embedding/seeding infrastructure, and keeps knowledge next to the code that gates it.

### Skill Structure
- **YAML frontmatter (machine-safe):** `schema_version`, `skill_id`, `routing` (metrics / alerts / servicenow_categories / keywords / priority), `supported_os`, `policy_id`, `required_tools`, structured `actions[]`, `validation[]`.
- **Markdown body (human knowledge):** Purpose, Investigation Steps, Decision Tree, Validation, Escalation. Commands are shown as operator guidance only.

### Execution Gate (derived, never trusted from prose)
An action is executable **only if** all hold:
1. `kind: remediate` (not `investigate`/`notify`), and
2. its `executor` is in `REGISTERED_EXECUTORS` (bound to real Paramiko functions), and
3. every tool in its `requires` is in `REGISTERED_TOOLS`.

Consequences: Windows and API actions (`winrm`, `servicenow_api`, `kubernetes_api`, …) **auto-degrade to recommendation-only** until their adapters are registered — no per-action flag to maintain. Thresholds/allowlists stay in `agent_policy_service` and are referenced by `policy_id`, so markdown can never weaken a safety gate.

### Registry & Router (`skill_registry_service`)
- Loads and validates every skill; computes derived `execution_enabled` per action.
- **Deterministic routing:** scores skills by signal specificity (metric > alert/servicenow > keyword) plus `priority`, and boosts a skill when live **evidence corroborates** its domain (so "high CPU caused by a full filesystem" resolves to the disk skill).
- **`select()`** returns a **primary + supporting** skill set; an optional LLM tie-break is consulted **only** when top candidates are within an ambiguity margin, and may only reorder the closed candidate set.

### Planned Skills
`memory`, `filesystem_full`, `apache_restart`, `windows_patching`, `qualys_install`, `servicenow_update` — same frontmatter template; execution stays gated until each executor/adapter is registered.

## Key Files

| File | Purpose |
|------|---------|
| `guardrails.py` | Three-tier input guardrails (deny-by-default) — 5 block categories, 3 allowlist categories, 0ms latency |
| `guardrails_config/config.yml` | Guardrails configuration (Ollama model config, self_check_input prompt — exists but not called at runtime) |
| `guardrails_config/rails.co` | Colang 1.0 intent definitions — design documentation for guardrails intent categories |
| `nmon_monitor/views.py` | Core chatbot logic (~5713 lines) — guardrails integration, NLP autocorrect, intent detection, memory integration, tool routing, data collection, structured responses, LLM calls, SSE streaming |
| `conversation_memory.py` | Session-based conversation memory (324 lines) — 5 follow-up patterns, context building, session summary |
| `tool_router.py` | LLM tool router / function calling (286 lines) — 12 tools, JSON prompt, heuristic pre-filter |
| `langchain_service.py` | LangChain LCEL service (413 lines) — 4 chains, conversational prompts, RAG analysis |
| `pdf_report_service.py` | PDF generation with ReportLab + Matplotlib |
| `vector_db_service.py` | ChromaDB wrapper — nomic-embed-text embeddings, anomaly detection, incident matching |
| `templates/chatbot.html` | Chat UI with stop button, charts, session memory, New Chat button |
| `templates/home.html` | Homepage with architecture overview, feature cards, workflow diagram |
| `templates/arch.html` | Full SVG architecture diagram with all AI components |
| `prompts.py` | Centralized prompt builder (7 functions) — 6 system prompts, 2 shared rule blocks, 2 lookup tables (severity addenda, intent tasks) |
| `Modelfile` | Custom Ollama model definition (234 lines, `gemma3:1b-it-q4_K_M` base) |
| `config.py` | Database credentials and configuration |
| `testing_scripts/populate_vector_db.py` | Populates ChromaDB with ~870 records (840 hourly snapshots + ~10 time-aware baselines + 20 realistic incidents) |
| `nmon_monitor/services/ticket_agent_service.py` | Governed `@agent` LangGraph workflow — diagnose, plan, gather evidence, reason, policy, approve, execute, validate |
| `nmon_monitor/services/agent_policy_service.py` | Deterministic policy engine — thresholds, allowlists, attempt ladder, executor binding |
| `nmon_monitor/services/skill_registry_service.py` | Markdown skill loader/registry/router — derives `execution_enabled`, routes + selects skills |
| `nmon_monitor/skills/cpu_troubleshooting.md` | CPU remediation skill (frontmatter + operational runbook) |
| `nmon_monitor/services/serversense_lab_service.py` | Fixed-host diagnosis, Paramiko execution, and validation for `serversense_lab` |
| `nmon_monitor/management/commands/purge_governed_action_vectors.py` | One-off purge of stale `governed_action` vectors after the skills migration |

## Tech Stack

| Component | Technology | Purpose |
|-----------|-----------|---------|
| Backend | Django 5.0.1 + DRF 3.14.0 | REST API framework |
| Database | PostgreSQL 16 + TimescaleDB | Time-series metrics storage |
| Vector DB | `new`: Qdrant · `old`: ChromaDB (cosine distance) | Anomaly detection, incident + history matching |
| Knowledge Graph | Neo4j (both modes) | Topology, ownership, runbooks, policy levels for the agent |
| Remediation Skills | Markdown (`nmon_monitor/skills/*.md`) | Governed troubleshooting knowledge (replaces vector-DB action catalog) |
| Embedding | `new`: GitHub `text-embedding-3-small` (1536-dim) · `old`: nomic-embed-text (768-dim) | Semantic embeddings for Vector DB |
| LLM | `new`: GitHub Models (`openai/gpt-4o`) · `old`: Ollama (`gemma3:1b-it-q4_K_M`) | AI Insights, anomaly explanation, tool routing, agent reasoning |
| Custom Model | performance-insights | 234-line system prompt baked into `gemma3:1b-it-q4_K_M` |
| Conversation Memory | Django Cache (session-based) | Multi-turn context resolution, 5 follow-up patterns |
| Tool Router | LLM function calling (12 tools) | Intelligent intent selection with JSON tool definitions |
| LangChain | LCEL chains (4 chains) | Conversational RAG, prompt templates, StrOutputParser |
| PDF | ReportLab + Matplotlib | Report generation with charts |
| Forecasting | Linear Regression (custom) | Trend prediction, no numpy needed |
| Frontend | Tailwind CSS + ECharts | Chat UI + interactive trend graphs |
| Caching | Django Cache | Query caching (5 min), request cancellation, conversation memory |
| RAG | LangChain + ChromaDB | Advanced retrieval-augmented generation |
| NLP | pyspellchecker + domain dictionary | Spellcheck autocorrect with 1000× frequency boosting |
| Guardrails | Three-tier regex (deny-by-default) | Input safety gate — 0ms, no LLM, 50+ block patterns |

## Quick Start

```bash
# 1. Start Ollama
ollama serve

# 2. Ensure models exist (quantized base model)
ollama pull gemma3:1b-it-q4_K_M
ollama create performance-insights -f Modelfile
ollama pull nomic-embed-text

# 3. Populate Vector DB (requires ChromaDB running on port 8000)
chroma run --host localhost --port 8000 &
python testing_scripts/populate_vectordb_5servers.py

# 4. Start Django server
python manage.py runserver 8080

# 5. Open chatbot
# http://localhost:8080/chatbot/
```

## Example Queries

```
# Metrics
"Show CPU and memory of Sampleserver1"

# Comparison
"Compare all servers by CPU"

# Recommendations
"Recommendations for Sampleserver3"

# Troubleshooting
"Troubleshoot Sampleserver2"

# Root Cause
"Why is Sampleserver3 slow?"

# Full Analysis
"Full analysis of Sampleserver1"

# Trends (with graph)
"Show CPU trend of Sampleserver2 from Jan 1 to Jan 10"

# Health (with widget)
"Health of Sampleserver1"

# Alerts
"Any alerts on Sampleserver3?"

# PDF Report
"Generate report for Sampleserver1"

# CSV Export
"Export CPU data for Sampleserver1 from Jan 1 to Jan 5"

# Time Comparison
"Compare Jan 5 vs Jan 6 for Sampleserver1"
"Week over week comparison for Sampleserver2"

# Follow-Up (Conversation Memory)
"Show CPU of Sampleserver1"  →  "what about memory?"  →  "and for Server2?"
"Recommend for Server3"  →  "same for Server5"  →  "more details"
```

## Troubleshooting

**Issue: "LangChain service not available"**
```bash
pip show langchain langchain-community
pip install langchain langchain-community
```

**Issue: "ChromaDB connection failed"**
```bash
chroma run --host localhost --port 8000
```

**Issue: "Ollama not responding"**
```bash
ollama serve
ollama list | grep gemma3
```

**Issue: "Conversation memory not working"**
- Ensure Django cache backend is configured (default in-memory works)
- Check that `session_id` is being sent in chatbot POST requests
- Clear memory: POST `/api/chatbot/memory/clear/` with `{"session_id": "..."}`

**Issue: "Tool router returning wrong intent"**
- Tool router falls back to keyword-based routing on any failure
- Check Ollama model is available: `ollama list | grep gemma3`
- Heuristic pre-filter handles common patterns; LLM only runs for ambiguous queries

---

**Last Updated:** August 2026 | **Built by Thiru**
