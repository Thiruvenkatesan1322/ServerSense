# ServerSense AI — User Guide & Feature Reference

*What this tool does, and the questions you can ask to get grounded answers.*

ServerSense AI is an evidence‑grounded monitoring assistant with two working surfaces:

1. **Chatbot** (`/chatbot/`) — ask questions in plain English about your fleet and get answers grounded in real telemetry (never invented).
2. **Governed remediation agent** (`@agent`) — investigates and *fixes* incidents on one fixed lab host through deterministic, human‑approved SSH actions.

Supporting pages: **Operational Intelligence** (`/analytics/`), metric pages (`/cpu/`, `/memory/`, `/disk/`, `/network/`), **Capacity** (`/capacity/`), **Comparison** (`/comparison/`), and **Architecture** (`/architecture/`).

**Scope:** 10 monitored servers (`prod-server-01` … `prod-server-10`) plus the governed lab host `serversense_lab`. Four metrics everywhere: **CPU, memory, disk, network**.

---

## 1. Ask about metrics & health

| You can ask | Example questions |
|---|---|
| **Exact metrics** | "Show CPU and memory of prod-server-02" · "What is the disk usage of prod-server-05?" · "Network on prod-server-09" |
| **Health score** | "Health of prod-server-01" · "What's the health score of prod-server-08?" |
| **Full analysis** | "Full analysis of prod-server-03" · "Analyze prod-server-06" |

## 2. Compare & trend

| You can ask | Example questions |
|---|---|
| **Compare / rank servers** | "Compare all servers by CPU" · "Which server has the highest memory?" · "Rank servers by disk usage" |
| **Time period comparison** | "Compare Jan 5 vs Jan 6 for prod-server-01" · "Week over week for prod-server-02" · "Today vs yesterday for prod-server-04" |
| **Trends (with charts)** | "Show CPU trend of prod-server-02 from Jan 1 to Jan 10" · "Memory trend for prod-server-07" |

## 3. Anomalies & operational intelligence

| You can ask | Example questions |
|---|---|
| **Alerts / problems** | "Any alerts on prod-server-03?" · "Show problems on prod-server-09" |
| **Time‑aware baselines** | "What is the normal CPU baseline for prod-server-02?" · "Is memory within expected range on prod-server-05?" |
| **Incident episodes** | "Show incident episodes for prod-server-03" · "Group anomalies for prod-server-06" |
| **Recurring patterns** | "Are there recurring CPU spikes on prod-server-02?" · "Recurring patterns for prod-server-04" |
| **Historical search** | "Find afternoon CPU spikes with rising memory" · "When did prod-server-05 have high disk I/O?" |
| **Root cause (correlation)** | "Why is prod-server-03 slow?" · "What caused the CPU spike on prod-server-02?" |
| **Capacity forecast** | "Forecast disk capacity for prod-server-05" · "When will prod-server-02 CPU hit 80%?" |

## 4. Guidance (recommendations & troubleshooting)

| You can ask | Example questions |
|---|---|
| **Recommendations** | "Recommendations for prod-server-03" · "How can I optimize prod-server-06?" |
| **Troubleshooting steps** | "Troubleshoot prod-server-02" · "How to fix high memory on prod-server-05?" |
| **Combined (data + fix)** | "Show CPU and how to fix it for prod-server-03" |

Answers include specific Linux commands (`sar`, `vmstat`, `iostat`, `pmap`, `nethogs`, …) and "what NOT to do" guidance when a metric is actually healthy.

## 5. Ownership & business context (knowledge graph)

| You can ask | Example questions |
|---|---|
| **Ownership / teams** | "Who owns prod-server-07?" · "Which team manages prod-server-02?" |
| **Business impact / RTO / RPO** | "What is the RTO and RPO for Orders?" · "What is the criticality of Payments?" |
| **Dependencies** | "Show the dependency path for Payments" · "What depends on prod-server-05?" |
| **Incidents** | "Which incidents affected Order processing?" |
| **Playbooks** | "What playbook is recommended for a CPU anomaly?" |

## 6. Data, exports & reports

| You can ask | Example questions |
|---|---|
| **Guarded aggregate query** | "Average swap on prod-server-06" · "Max CPU across all servers" |
| **CSV export** | "Export CPU data for prod-server-01 from Jan 1 to Jan 5" |
| **PDF report** | "Generate report for prod-server-01" |

## 7. Follow‑up questions (conversation memory)

You don't have to repeat context — the chat remembers the last server, metric, and intent:

- "Show CPU of prod-server-01" → "what about memory?" → "and for server 2?"
- "Recommend for prod-server-03" → "same for server 5" → "more details"

---

## 8. Governed remediation — `@agent`

A separate, safety‑gated mode that **acts** on incidents (not just answers). It operates **only** on the fixed lab host `serversense_lab` (`thiru@192.168.36.129`).

**How to use:**
1. Type `@agent` in the chatbot to enter agent mode.
2. Ask it to fix a metric: **"Reduce CPU"**, **"high memory"**, **"disk full"**, or **"network spike"**.
3. Review the proposal — it shows the **running applications** and a **graph‑informed risk score** before anything runs.
4. Watch the live flow and **Approve** / **Reject**.

**The visible flow** (updates live as the agent runs):

```
Diagnose → Plan → Approve → Act → Validate
```

- **Diagnose** — confirms the issue with three live samples.
- **Plan** — combines evidence (measured telemetry, similar history, topology), the matching **skill**, and a **risk score**.
- **Approve** — you approve or reject; production / Tier‑1 hosts make approval mandatory.
- **Act** — runs one bounded, allowlisted action over SSH (e.g., pause → SIGTERM → SIGKILL for CPU).
- **Validate** — verifies metric recovery and service health; on failure it escalates or asks for fresh approval for the next attempt.

**Safety guarantees:** the AI recommends; deterministic policy + fixed executors act; every decision is audited; it never runs LLM‑generated shell text; it never touches any other host.

---

## 9. What it will not answer

Input is gated by deny‑by‑default guardrails. The tool politely declines:

- Off‑topic questions (anything unrelated to server performance).
- Requests for credentials or secrets.
- Dangerous or destructive commands (outside the governed `@agent` allowlist).
- Prompt‑injection or "ignore your instructions" attempts.

---

## 10. Pages at a glance

| Page | URL | Purpose |
|---|---|---|
| Home | `/` | Product overview and navigation |
| Chatbot | `/chatbot/` | Ask questions + `@agent` remediation |
| Operational Intelligence | `/analytics/` | Baselines, episodes, recurrence, root‑cause timeline, forecasts, historical search, feedback |
| CPU / Memory / Disk / Network | `/cpu/` `/memory/` `/disk/` `/network/` | Per‑metric views |
| Capacity | `/capacity/` | Capacity planning and what‑if |
| Comparison | `/comparison/` | Cross‑server comparison |
| Architecture | `/architecture/` | Full system architecture, governed agent, RAG evaluation |
| Dashboard | `/dashboard/` | Fleet dashboard (coming soon) |

---

*Every answer is grounded in measured data. When evidence is missing, ServerSense says so rather than guessing.*
