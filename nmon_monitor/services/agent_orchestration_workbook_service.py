"""Export the governed ServerSense agent orchestration as an Excel reference."""
from __future__ import annotations

import json
from pathlib import Path
from typing import Any, Dict, Iterable, List

from openpyxl import Workbook
from openpyxl.styles import Alignment, Border, Font, PatternFill, Side
from openpyxl.utils import get_column_letter

from .agent_policy_service import (
    ALLOWED_CACHE_PATHS,
    ALLOWED_USER_SERVICES,
    MAX_ATTEMPTS,
    POLICY_VERSION,
    policy_for,
    sop_documents,
)
from .paramiko_lab_tool import LAB_HOST, LAB_TARGET, LAB_USER
from .serversense_lab_service import (
    DIAGNOSIS_SAMPLE_COUNT,
    DIAGNOSIS_SAMPLE_INTERVAL_SECONDS,
    ISSUE_THRESHOLDS,
)


WORKBOOK_VERSION = "2026.08.3"
METRICS = ("cpu", "memory", "disk", "network")
POWERSHELL_SSH_PREFIX = (
    'ssh -i "$HOME/.ssh/serversense_lab" -o IdentitiesOnly=yes '
    f'-o BatchMode=yes {LAB_TARGET}'
)
BASH_SSH_PREFIX = (
    "ssh -i ~/.ssh/serversense_lab -o IdentitiesOnly=yes "
    f"-o BatchMode=yes {LAB_TARGET}"
)

AGENTS = (
    {
        "agent": "Diagnosis Agent",
        "purpose": "Confirm a real sustained issue before any planning or action.",
        "langgraph_node": "diagnose",
        "tool": "ParamikoLabTool + fixed remote Python snapshot/inventory tools",
        "inputs": "Requested metric; serversense_lab identity; network baseline from TimescaleDB.",
        "outputs": "Three samples, threshold, issue_confirmed, reason, snapshots, complete service inventory.",
        "reads": "Live /proc data, diskstats, net/dev, systemd service inventory, TimescaleDB network baseline.",
        "writes": "LangGraph diagnosis and service_inventory state only.",
        "stop_condition": "Any of the three samples is below threshold, or network baseline is unavailable/zero.",
        "failure_behavior": "Set run status to failed; no planning, approval, or SSH action.",
        "approval": "Not required; read-only.",
    },
    {
        "agent": "Planning Agent",
        "purpose": "Consolidate diagnosis, history, topology, SOP, policy, and service-preservation context.",
        "langgraph_node": "select_tools -> gather_context -> plan -> reason",
        "tool": "Timescale intelligence, Qdrant retrieval, Neo4j fixed queries, governed SOP selector, LLM reasoning.",
        "inputs": "Confirmed diagnosis, service inventory, ticket, metric, current attempt.",
        "outputs": "Plan, evidence, context, bounded reasoning, and immutable policy proposal.",
        "reads": "TimescaleDB episodes/forecasts/correlations; Qdrant SOP/history; Neo4j topology/runbooks/policies.",
        "writes": "LangGraph plan/context/evidence/reasoning/policy/proposed_action state.",
        "stop_condition": "Never executes; pauses at awaiting_approval after policy selection.",
        "failure_behavior": "Individual evidence-source failures are isolated and disclosed; diagnosis evidence remains authoritative.",
        "approval": "Fresh operator approval required for every attempt.",
    },
    {
        "agent": "Action Agent",
        "purpose": "Execute only the current immutable policy action on the single authorized lab server.",
        "langgraph_node": "action",
        "tool": "ParamikoLabTool + fixed _REMOTE_POLICY_ACTION_SCRIPT",
        "inputs": "Approved metric, attempt 1-3, fixed policy parameters, baseline service inventory.",
        "outputs": "Executed/no-op result, action ID, bounded parameters, affected PID/files, exit/error details.",
        "reads": "Eligible processes under ~/serversense_lab_tasks; allowlisted user cache paths; established sockets.",
        "writes": "Only governed process signals or allowlisted user-cache deletion; durable attempt history.",
        "stop_condition": "No eligible process/file means a governed no-op, followed by validation.",
        "failure_behavior": "Capture error as non-executed result, validate, then retry or escalate by policy.",
        "approval": "Mandatory before each attempt; one serversense_lab action lock at a time.",
    },
    {
        "agent": "Validation Agent",
        "purpose": "Prove metric health and preserve every service active before remediation.",
        "langgraph_node": "validate",
        "tool": "ParamikoLabTool + fixed snapshot/inventory tools",
        "inputs": "Metric, original diagnosis threshold, baseline system/user service inventory.",
        "outputs": "Three validation samples, metric_healthy, services_healthy, missing_services, healthy.",
        "reads": "Live metrics and complete post-action system/user service inventory.",
        "writes": "Validation and attempt_history state; no infrastructure changes.",
        "stop_condition": "Resolved only when all samples are below threshold and no baseline service is missing.",
        "failure_behavior": "Service regression escalates immediately; metric failure advances policy; attempt 3 escalates.",
        "approval": "Read-only; next attempt requires a new approval.",
    },
)


def _json(value: Any) -> str:
    return json.dumps(value, sort_keys=True, default=str)


def _agent_detail_rows(agent: Dict[str, str]) -> List[Dict[str, str]]:
    return [{"field": key.replace("_", " ").title(), "details": value} for key, value in agent.items()]


def _diagnosis_threshold(metric: str) -> str:
    if metric == "network":
        return "Combined RX + TX >= 2x time-aware TimescaleDB baseline for every sample"
    return f">= {ISSUE_THRESHOLDS[metric]:.0f}% for every sample"


def _runbook_rows(document: Dict[str, Any]) -> List[Dict[str, Any]]:
    metric = document["metric"]
    steps = [
        (1, "Invoke", f"User requests @agent Reduce {metric}. Scope is forced to serversense_lab."),
        (2, "Diagnose", document["diagnosis"]),
        (3, "Stop gate", "If the issue is not sustained across all samples, return no_issue and perform no action."),
        (4, "Inventory", "Capture all active system services, active user services, lab processes, filesystems, and user caches."),
        (5, "Gather context", "Read TimescaleDB operational evidence, Qdrant history/SOPs, and Neo4j topology/runbook/policy context."),
        (6, "Plan", "Select only the immutable policy for the current attempt; LLM reasoning cannot produce commands."),
        (7, "Approve", "Obtain fresh operator approval for this exact attempt and parameters."),
        (8, "Act", policy_for(metric, 1)["description"]),
        (9, "Validate", policy_for(metric, 1)["verification"]),
        (10, "Resolve", "Mark resolved only when metric and service checks both pass."),
        (11, "Retry", "If metric validation fails, select the next immutable level and request fresh approval."),
        (12, "Escalate", "Stop after attempt 3, or immediately if any baseline service is missing."),
    ]
    return [
        {
            "step": number,
            "phase": phase,
            "instruction": instruction,
            "owner": (
                "Diagnosis Agent" if phase in {"Diagnose", "Stop gate", "Inventory"}
                else "Planning Agent" if phase in {"Gather context", "Plan", "Approve"}
                else "Action Agent" if phase == "Act"
                else "Validation Agent" if phase in {"Validate", "Resolve", "Retry", "Escalate"}
                else "Chatbot"
            ),
        }
        for number, phase, instruction in steps
    ]


def _policy_rows() -> List[Dict[str, Any]]:
    rows = []
    for metric in METRICS:
        for attempt in range(1, MAX_ATTEMPTS + 1):
            policy = policy_for(metric, attempt)
            rows.append({
                "policy_id": policy["policy_id"],
                "version": policy["policy_version"],
                "metric": metric,
                "attempt": attempt,
                "action_id": policy["action_id"],
                "description": policy["description"],
                "parameters": _json(policy["parameters"]),
                "risk": policy["risk"],
                "approval_required": policy["approval_required"],
                "verification": policy["verification"],
                "rollback": policy["rollback"],
                "allowed_services": _json(policy["allowed_user_services"]),
                "allowed_cache_paths": _json(policy["allowed_cache_paths"]),
            })
    return rows


def _command_rows() -> List[Dict[str, str]]:
    return [
        {
            "tool_id": "collect_snapshot",
            "agent": "Diagnosis / Validation",
            "remote_entry": "python3 -",
            "scope": "Read /proc/stat, /proc/meminfo, /proc/diskstats, /proc/net/dev",
            "mutation": "None",
            "timeout": "25 seconds",
            "guard": "Fixed embedded Python; no user or LLM command text",
        },
        {
            "tool_id": "collect_inventory",
            "agent": "Diagnosis / Validation",
            "remote_entry": "python3 -",
            "scope": "systemctl running services, user services, lab-owned processes, df, recognized caches",
            "mutation": "None",
            "timeout": "25 seconds",
            "guard": "Fixed embedded Python; complete pre/post service comparison",
        },
        {
            "tool_id": "temporarily_pause_high_cpu_lab_task",
            "agent": "Action",
            "remote_entry": "python3 - cpu <attempt>",
            "scope": "Highest eligible process whose cwd is below ~/serversense_lab_tasks",
            "mutation": "SIGSTOP, bounded wait, SIGCONT in finally",
            "timeout": "45 seconds",
            "guard": "Threshold and duration come only from policy attempt 1-3",
        },
        {
            "tool_id": "terminate_high_memory_lab_task",
            "agent": "Action",
            "remote_entry": "python3 - memory <attempt>",
            "scope": "Highest eligible process whose cwd is below ~/serversense_lab_tasks",
            "mutation": "SIGTERM only",
            "timeout": "45 seconds",
            "guard": "20/15/10% process-memory ladder; no arbitrary PID",
        },
        {
            "tool_id": "clean_old_user_cache_files",
            "agent": "Action",
            "remote_entry": "python3 - disk <attempt>",
            "scope": "; ".join(ALLOWED_CACHE_PATHS),
            "mutation": "Delete regular, non-symlink files older than 90/60/30 days",
            "timeout": "45 seconds",
            "guard": "Resolved paths must remain below the user's home and an allowlisted root",
        },
        {
            "tool_id": "temporarily_pause_network_lab_task",
            "agent": "Action",
            "remote_entry": "python3 - network <attempt>",
            "scope": "Established-network process whose cwd is below ~/serversense_lab_tasks",
            "mutation": "SIGSTOP, bounded wait, SIGCONT in finally",
            "timeout": "45 seconds",
            "guard": "Connected PID and task-root membership required",
        },
    ]


def _ssh_command_rows() -> List[Dict[str, str]]:
    commands = [
        ("Connection", "Verify SSH access", "Read-only", "printf 'serversense_lab connected\\n'", "Diagnosis", "No", "Connectivity only"),
        ("System", "Hostname", "Read-only", "hostname", "Diagnosis", "No", "Confirm remote identity"),
        ("System", "Current time", "Read-only", "date --iso-8601=seconds", "Diagnosis", "No", "Correlate logs and metrics"),
        ("System", "Uptime and load", "Read-only", "uptime", "Diagnosis", "No", "Includes 1/5/15-minute load averages"),
        ("System", "Kernel and architecture", "Read-only", "uname -a", "Diagnosis", "No", "Kernel, host, and architecture"),
        ("System", "Operating system", "Read-only", "cat /etc/os-release", "Diagnosis", "No", "Distribution metadata"),
        ("System", "Remote identity", "Read-only", "id", "Diagnosis", "No", "Confirms thiru UID/groups; no sudo assumed"),
        ("Files", "Current directory", "Read-only", "pwd", "Diagnosis", "No", "Current remote working directory"),
        ("Files", "List all home files", "Read-only", "ls -la -- \"$HOME\"", "Diagnosis", "No", "Includes hidden files; does not recurse"),
        ("Files", "List lab task files", "Read-only", "ls -la -- \"$HOME/serversense_lab_tasks\"", "Diagnosis / Action", "No", "Eligible process working-directory root"),
        ("Files", "List lab temporary files", "Read-only", "ls -la -- \"$HOME/serversense_lab_tmp\"", "Diagnosis / Action", "No", "Primary cleanup root"),
        ("CPU", "CPU hardware", "Read-only", "lscpu", "Diagnosis", "No", "CPU topology and capabilities"),
        ("CPU", "Logical CPU count", "Read-only", "nproc", "Diagnosis", "No", "Available processing units"),
        ("CPU", "Load average", "Read-only", "cat /proc/loadavg", "Diagnosis / Validation", "No", "Kernel load values"),
        ("CPU", "Top CPU processes", "Read-only", "ps -eo pid,user,pcpu,pmem,stat,comm,args --sort=-pcpu | head -20", "Diagnosis", "No", "Human-readable process ranking"),
        ("CPU", "Top snapshot", "Read-only", "top -b -n 1 | head -30", "Diagnosis", "No", "Non-interactive CPU/process snapshot"),
        ("CPU", "CPU sampling", "Read-only", "vmstat 1 5", "Diagnosis / Validation", "No", "Five one-second CPU/run-queue samples"),
        ("Memory", "Memory summary", "Read-only", "free -m", "Diagnosis / Validation", "No", "RAM and swap in MiB"),
        ("Memory", "Detailed memory", "Read-only", "cat /proc/meminfo", "Diagnosis / Validation", "No", "Kernel memory counters used by the agent"),
        ("Memory", "Top memory processes", "Read-only", "ps -eo pid,user,pcpu,pmem,rss,vsz,stat,comm,args --sort=-pmem | head -20", "Diagnosis", "No", "Human-readable memory ranking"),
        ("Disk", "Filesystem capacity", "Read-only", "df -hT", "Diagnosis / Validation", "No", "Human-readable usage and filesystem types"),
        ("Disk", "Filesystem inodes", "Read-only", "df -ih", "Diagnosis / Validation", "No", "Detect inode exhaustion"),
        ("Disk", "Block devices", "Read-only", "lsblk -o NAME,SIZE,FSTYPE,TYPE,MOUNTPOINTS", "Diagnosis", "No", "Disk and mount topology"),
        ("Disk", "Home directory usage", "Read-only", "du -xhd1 \"$HOME\" 2>/dev/null | sort -h", "Diagnosis", "No", "Top-level user-owned usage"),
        ("Disk", "Lab cache usage", "Read-only", "du -sh \"$HOME/serversense_lab_tmp\" \"$HOME/.cache/pip\" \"$HOME/.cache/thumbnails\" \"$HOME/.npm/_cacache\" 2>/dev/null", "Diagnosis", "No", "Allowlisted cleanup-root sizes"),
        ("Disk", "Preview files older than 90 days", "Read-only", "find \"$HOME/serversense_lab_tmp\" \"$HOME/.cache/pip\" \"$HOME/.cache/thumbnails\" \"$HOME/.npm/_cacache\" -xdev -type f -mtime +90 -printf '%TY-%Tm-%Td %s %p\\n' 2>/dev/null | sort", "Planning", "No", "Preview only; no deletion"),
        ("Network", "Interface addresses", "Read-only", "ip -br addr", "Diagnosis", "No", "Concise interface state and addresses"),
        ("Network", "Routing table", "Read-only", "ip route", "Diagnosis", "No", "Default and specific routes"),
        ("Network", "Network counters", "Read-only", "cat /proc/net/dev", "Diagnosis / Validation", "No", "RX/TX bytes and packets used by the agent"),
        ("Network", "Socket summary", "Read-only", "ss -s", "Diagnosis", "No", "Connection-state summary"),
        ("Network", "Listening sockets", "Read-only", "ss -Htulpn", "Diagnosis", "No", "PID details may be limited to owned processes"),
        ("Network", "Established sockets", "Read-only", "ss -Htpn state established", "Diagnosis / Action", "No", "Used to identify eligible connected lab tasks"),
        ("Services", "Running system services", "Read-only", "systemctl list-units --type=service --state=running --no-legend --no-pager --plain", "Diagnosis / Validation", "No", "Saved before action and compared after action"),
        ("Services", "Running user services", "Read-only", "systemctl --user list-units --type=service --state=running --no-legend --no-pager --plain", "Diagnosis / Validation", "No", "Saved before action and compared after action"),
        ("Services", "Failed services", "Read-only", "systemctl --failed --no-pager", "Diagnosis / Validation", "No", "Shows system-level failures visible to the user"),
        ("Services", "Service status", "Read-only", "systemctl status <allowlisted.service> --no-pager", "Diagnosis", "No", "Replace only with an approved service name"),
        ("Logs", "Service logs", "Read-only", "journalctl -u <allowlisted.service> --since '-30 minutes' --no-pager", "Diagnosis / Planning", "No", "Replace only with an approved service name"),
        ("Logs", "Recent errors", "Read-only", "journalctl -p err --since '-30 minutes' --no-pager", "Diagnosis / Planning", "No", "Access depends on thiru's journal permissions"),
        ("Processes", "User processes", "Read-only", "ps -u thiru -o pid=,pcpu=,pmem=,stat=,comm=,args= --sort=-pcpu", "Diagnosis", "No", "Agent further restricts action candidates by cwd"),
        ("Processes", "Validate process cwd", "Read-only", "readlink -f /proc/<validated_pid>/cwd", "Planning / Action", "No", "Must resolve below ~/serversense_lab_tasks"),
        ("Action CPU", "Attempt 1: pause 5 seconds", "Mutating", "PID=<validated_pid>; kill -STOP \"$PID\" && sleep 5; kill -CONT \"$PID\"", "Action", "Yes", "Only a >=20% CPU process below the lab task root"),
        ("Action CPU", "Attempt 2: pause 10 seconds", "Mutating", "PID=<validated_pid>; kill -STOP \"$PID\" && sleep 10; kill -CONT \"$PID\"", "Action", "Yes", "Only a >=15% CPU process below the lab task root"),
        ("Action CPU", "Attempt 3: pause 15 seconds", "Mutating", "PID=<validated_pid>; kill -STOP \"$PID\" && sleep 15; kill -CONT \"$PID\"", "Action", "Yes", "Only a >=10% CPU process below the lab task root"),
        ("Action Memory", "Attempt 1: terminate eligible task", "Mutating", "kill -TERM <validated_pid>", "Action", "Yes", "Only a >=20% memory process below the lab task root"),
        ("Action Memory", "Attempt 2: terminate eligible task", "Mutating", "kill -TERM <validated_pid>", "Action", "Yes", "Only a >=15% memory process below the lab task root"),
        ("Action Memory", "Attempt 3: terminate eligible task", "Mutating", "kill -TERM <validated_pid>", "Action", "Yes", "Only a >=10% memory process below the lab task root"),
        ("Action Disk", "Attempt 1: delete >90-day cache files", "Destructive", "find \"$HOME/serversense_lab_tmp\" \"$HOME/.cache/pip\" \"$HOME/.cache/thumbnails\" \"$HOME/.npm/_cacache\" -xdev -type f -mtime +90 -print -delete 2>/dev/null", "Action", "Yes", "Allowlisted user cache roots only; agent additionally validates resolved paths and symlinks"),
        ("Action Disk", "Attempt 2: delete >60-day cache files", "Destructive", "find \"$HOME/serversense_lab_tmp\" \"$HOME/.cache/pip\" \"$HOME/.cache/thumbnails\" \"$HOME/.npm/_cacache\" -xdev -type f -mtime +60 -print -delete 2>/dev/null", "Action", "Yes", "Allowlisted user cache roots only; fresh approval required"),
        ("Action Disk", "Attempt 3: delete >30-day cache files", "Destructive", "find \"$HOME/serversense_lab_tmp\" \"$HOME/.cache/pip\" \"$HOME/.cache/thumbnails\" \"$HOME/.npm/_cacache\" -xdev -type f -mtime +30 -print -delete 2>/dev/null", "Action", "Yes", "Allowlisted user cache roots only; final automated attempt"),
        ("Action Network", "Attempt 1: pause connected task 5 seconds", "Mutating", "PID=<validated_connected_pid>; kill -STOP \"$PID\" && sleep 5; kill -CONT \"$PID\"", "Action", "Yes", "PID must own an established socket and be below the lab task root"),
        ("Action Network", "Attempt 2: pause connected task 10 seconds", "Mutating", "PID=<validated_connected_pid>; kill -STOP \"$PID\" && sleep 10; kill -CONT \"$PID\"", "Action", "Yes", "Fresh approval required"),
        ("Action Network", "Attempt 3: pause connected task 15 seconds", "Mutating", "PID=<validated_connected_pid>; kill -STOP \"$PID\" && sleep 15; kill -CONT \"$PID\"", "Action", "Yes", "Final automated attempt"),
        ("Validation", "Confirm process state", "Read-only", "ps -p <validated_pid> -o pid=,pcpu=,pmem=,stat=,comm=,args=", "Validation", "No", "Used after process action when the PID still exists"),
        ("Validation", "Repeat CPU/memory sampling", "Read-only", "vmstat 1 5; free -m", "Validation", "No", "Agent uses three fixed snapshots over 30 seconds"),
        ("Validation", "Repeat disk checks", "Read-only", "df -hT; df -ih", "Validation", "No", "Confirm capacity and inode health"),
        ("Validation", "Repeat network checks", "Read-only", "cat /proc/net/dev; ss -s", "Validation", "No", "Confirm traffic falls below governed threshold"),
        ("Validation", "Compare services", "Read-only", "systemctl list-units --type=service --state=running --no-legend --no-pager --plain; systemctl --user list-units --type=service --state=running --no-legend --no-pager --plain", "Validation", "No", "Any missing baseline service causes immediate escalation"),
    ]
    return [
        {
            "category": category,
            "task": task,
            "access": access,
            "remote_shell": "Linux POSIX shell (Bash-compatible)",
            "remote_bash_command": remote_command,
            "full_bash_ssh_command": (
                f"{BASH_SSH_PREFIX} '"
                f"{remote_command.replace(chr(39), chr(39) + chr(34) + chr(39) + chr(34) + chr(39))}'"
            ),
            "windows_powershell_ssh_command": (
                f"{POWERSHELL_SSH_PREFIX} "
                f"'{remote_command.replace(chr(39), chr(39) * 2)}'"
            ),
            "agent": agent,
            "approval_required": approval,
            "guard_or_note": note,
            "application_execution": "Reference equivalent; production uses Paramiko exec_command('python3 - ...') with fixed Python over stdin.",
        }
        for category, task, access, remote_command, agent, approval, note in commands
    ]


def _state_rows() -> List[Dict[str, str]]:
    return [
        {"from": "running", "condition": "Diagnosis confirms no sustained issue", "to": "no_issue", "next": "Stop; no approval/action"},
        {"from": "running", "condition": "Diagnosis fails", "to": "failed", "next": "Stop and report error"},
        {"from": "running", "condition": "Issue confirmed and plan completed", "to": "awaiting_approval", "next": "Operator decision"},
        {"from": "awaiting_approval", "condition": "Operator rejects", "to": "rejected", "next": "Stop; no action"},
        {"from": "awaiting_approval", "condition": "Operator approves and lock acquired", "to": "approved", "next": "Action then validation"},
        {"from": "approved", "condition": "Metric and services healthy", "to": "resolved", "next": "Persist successful outcome"},
        {"from": "approved", "condition": "Metric unhealthy, attempt < 3", "to": "awaiting_approval", "next": "Advance immutable policy; fresh approval"},
        {"from": "approved", "condition": "Attempt 3 validation fails", "to": "escalated", "next": "Human action required"},
        {"from": "approved", "condition": "Any baseline service missing", "to": "escalated", "next": "Immediate stop; human action required"},
        {"from": "approved", "condition": "Execution lock is busy", "to": "awaiting_approval", "next": "Execution deferred; approval can be retried"},
    ]


def _evidence_rows() -> List[Dict[str, str]]:
    return [
        {"source": "Live Paramiko diagnosis", "used_by": "Diagnosis, Validation", "data": "CPU, memory, disk, network snapshots; service inventory", "write_policy": "Read-only remote collection"},
        {"source": "TimescaleDB", "used_by": "Planning", "data": "Episodes, forecasts, correlations, network baseline, synchronized snapshots", "write_policy": "Lab synchronization writes measured snapshots"},
        {"source": "Qdrant", "used_by": "Planning", "data": "Governed SOPs, current snapshot, similar lab history", "write_policy": "Versioned SOP and snapshot upserts"},
        {"source": "Neo4j", "used_by": "Planning", "data": "Lab team, workload, metrics, runbooks, 12 policy nodes", "write_policy": "Fixed parameterized upserts; approved read templates"},
        {"source": "LLM", "used_by": "Planning", "data": "Evidence-bounded summary, likely cause, confidence, risks", "write_policy": "Cannot generate or select executable commands"},
        {"source": "TicketAgentRun", "used_by": "All agents", "data": "State, decisions, attempt history, action, validation, escalation", "write_policy": "Transactional durable state scoped to authenticated user"},
    ]


def _security_rows() -> List[Dict[str, str]]:
    return [
        {"control": "Single host", "implementation": f"Logical serversense_lab maps only to {LAB_TARGET}; alternate IP/SSH/prod-server targets rejected."},
        {"control": "Authentication", "implementation": "Dedicated Ed25519 key ~/.ssh/serversense_lab; no password stored or passed through chat."},
        {"control": "Host verification", "implementation": "Paramiko RejectPolicy with ~/.ssh/known_hosts; AutoAddPolicy prohibited."},
        {"control": "Command governance", "implementation": "Only fixed embedded Python tools; user and LLM text never becomes a shell command."},
        {"control": "Privilege boundary", "implementation": f"Remote user {LAB_USER}; no passwordless sudo required or used."},
        {"control": "Process scope", "implementation": "CPU/memory/network actions require process cwd under ~/serversense_lab_tasks."},
        {"control": "Filesystem scope", "implementation": "Disk cleanup restricted to allowlisted user caches; symlinks and paths escaping roots are skipped."},
        {"control": "Fresh approval", "implementation": "Every policy attempt returns to awaiting_approval; prior decision metadata is cleared."},
        {"control": "Concurrency", "implementation": "Single serversense_lab execution lock; busy lock restores awaiting_approval."},
        {"control": "Service preservation", "implementation": "All pre-action active system/user services must remain active; regression escalates immediately."},
        {"control": "Attempt limit", "implementation": "Maximum three immutable levels; no autonomous policy mutation."},
        {"control": "Audit", "implementation": "Per-attempt decisions, operator, timestamps, action, validation, and escalation persist in TicketAgentRun."},
    ]


def _test_rows() -> List[Dict[str, str]]:
    return [
        {"scenario": "Healthy CPU", "expected": "no_issue after three samples; approval_required=false; no action button"},
        {"scenario": "One high sample only", "expected": "no_issue because threshold is not sustained across all samples"},
        {"scenario": "Confirmed issue", "expected": "Gather all evidence and pause at attempt-1 approval"},
        {"scenario": "Rejected proposal", "expected": "rejected; no Paramiko action"},
        {"scenario": "Action has no eligible target", "expected": "Governed no-op, followed by validation"},
        {"scenario": "Healthy post-action validation", "expected": "resolved with metric_healthy=true and services_healthy=true"},
        {"scenario": "Attempt-1 metric still unhealthy", "expected": "Attempt 2 policy selected; fresh approval required"},
        {"scenario": "Attempt-3 metric still unhealthy", "expected": "escalated; no fourth attempt"},
        {"scenario": "Baseline service missing", "expected": "Immediate escalated status; no policy relaxation"},
        {"scenario": "Concurrent approval", "expected": "Second run deferred to awaiting_approval"},
        {"scenario": "Alternate SSH host", "expected": "Rejected before diagnosis/tool selection"},
        {"scenario": "Unknown metric/action", "expected": "Rejected without Paramiko connection"},
        {"scenario": "Invalid host key", "expected": "Paramiko connection fails closed"},
        {"scenario": "Qdrant or Neo4j unavailable", "expected": "Failure disclosed in context; no fabricated evidence"},
    ]


def _data_contract_rows() -> List[Dict[str, str]]:
    fields = {
        "run_id": "Unique durable workflow identifier",
        "ticket": "Original operator request",
        "hostname": "Always serversense_lab",
        "metric": "cpu, memory, disk, or network",
        "execution_target": f"Always {LAB_TARGET}",
        "attempt": "Current immutable policy level, 1-3",
        "diagnosis": "Three samples, threshold, baseline, snapshots, confirmed flag, reason",
        "service_inventory": "Pre-action active system/user services, lab processes, filesystems, caches",
        "plan": "Ordered evidence and remediation planning steps",
        "selected_tools": "Approved read-only evidence tools",
        "context": "TimescaleDB, Qdrant, Neo4j, SOP, conversation evidence",
        "evidence": "Normalized source citations",
        "reasoning": "Evidence-bounded summary, likely cause, confidence, risks",
        "policy": "Versioned immutable policy for current metric/attempt",
        "proposed_action": "Exact approved action, parameters, risk, verify, rollback",
        "execution": "Paramiko action/no-op result",
        "validation": "Three post-action samples and service comparison",
        "attempt_history": "Action + validation record for each attempt",
        "decisions": "Fresh operator decision record for each attempt",
        "escalation": "Reason, attempt count, missing services, human-action flag",
        "status": "running, no_issue, awaiting_approval, approved, rejected, failed, resolved, escalated",
        "errors": "Isolated tool/reasoning failures",
    }
    return [{"field": field, "meaning": meaning} for field, meaning in fields.items()]


def _api_rows() -> List[Dict[str, str]]:
    return [
        {"surface": "Chat invocation", "method": "Chat", "path_or_command": "@agent", "request": "Activate governed agent mode", "response": "Single-server notice and CPU/memory/disk/network choices"},
        {"surface": "Direct invocation", "method": "Chat", "path_or_command": "@agent Reduce <metric>", "request": "Metric must be CPU, memory, disk, or network", "response": "Three-sample diagnosis followed by no_issue or an approval proposal"},
        {"surface": "Streaming ask", "method": "POST", "path_or_command": "/api/chatbot/ask/stream/", "request": "question, session_id", "response": "Progress stages and final ticket_agent payload"},
        {"surface": "Non-streaming ask", "method": "POST", "path_or_command": "/api/chatbot/ask/", "request": "question, session_id", "response": "answer, agent_run_id, agent_status, attempt, approval_required, proposed_action"},
        {"surface": "Operator decision", "method": "POST", "path_or_command": "/api/chatbot/agent/decision/", "request": "run_id, decision=approve|reject, optional comment", "response": "outcome, validation, next proposal, escalation, execution result"},
        {"surface": "Agent exit", "method": "Chat", "path_or_command": "@agent exit", "request": "Close session agent mode", "response": "Normal ServerSense chat restored"},
        {"surface": "No-issue UI", "method": "Render", "path_or_command": "agent_status=no_issue", "request": "Healthy three-sample diagnosis", "response": "No approval buttons; explicit no-action statement"},
        {"surface": "Retry UI", "method": "Render", "path_or_command": "approval_required=true after validation", "request": "Failed metric validation below attempt 3", "response": "Approve attempt N / Reject controls with new immutable policy"},
        {"surface": "Terminal UI", "method": "Render", "path_or_command": "resolved|rejected|escalated|failed", "request": "Terminal workflow status", "response": "Controls disabled and final outcome displayed"},
    ]


def _audit_rows() -> List[Dict[str, str]]:
    return [
        {"record": "Django model", "location": "TicketAgentRun / serversense_ticket_agent_run", "contents": "Authenticated user, chat session, ticket, status, full state, proposed action, decision metadata, timestamps", "retention_or_rule": "Durable database record"},
        {"record": "Decision history", "location": "state.decisions", "contents": "Attempt, approve/reject, comment, username, decision timestamp", "retention_or_rule": "Append once per operator decision"},
        {"record": "Attempt history", "location": "state.attempt_history", "contents": "Attempt policy, action/no-op/error, validation result", "retention_or_rule": "Append once per attempted action"},
        {"record": "Diagnosis evidence", "location": "state.diagnosis", "contents": "Three values, threshold, baseline, snapshots, reason, service inventory", "retention_or_rule": "Captured before planning"},
        {"record": "Planning evidence", "location": "state.context and state.evidence", "contents": "TimescaleDB, Qdrant, Neo4j, SOP, and normalized citations", "retention_or_rule": "Evidence failures disclosed, never hidden"},
        {"record": "Execution result", "location": "state.execution", "contents": "Action ID, attempt, parameters, executed flag, PID/files/reclaimed bytes, error/reason", "retention_or_rule": "No secret or private-key material stored"},
        {"record": "Validation result", "location": "state.validation", "contents": "Three values, threshold, metric/service health, missing services, post inventory", "retention_or_rule": "Required after every approved action/no-op"},
        {"record": "Escalation", "location": "state.escalation", "contents": "Reason, attempt count, missing services, human_action_required", "retention_or_rule": "Terminal; no further automated action"},
        {"record": "Concurrency lock", "location": "Django cache key ticket_agent_execution_lock:serversense_lab", "contents": "Current run ID", "retention_or_rule": "180-second fail-safe TTL; deleted after execution graph"},
    ]


def _failure_rows() -> List[Dict[str, str]]:
    return [
        {"condition": "No sustained issue", "detected_by": "Diagnosis Agent", "status": "no_issue", "automatic_response": "Stop before planning", "operator_response": "None required"},
        {"condition": "Paramiko authentication/host-key failure", "detected_by": "Diagnosis or tool", "status": "failed", "automatic_response": "Fail closed; no action", "operator_response": "Repair key/known_hosts connectivity"},
        {"condition": "TimescaleDB/Qdrant/Neo4j evidence unavailable", "detected_by": "Planning Agent", "status": "awaiting_approval or failed as applicable", "automatic_response": "Disclose unavailable source; never invent evidence", "operator_response": "Review reduced evidence or restore dependency"},
        {"condition": "LLM reasoning unavailable", "detected_by": "Planning Agent", "status": "awaiting_approval", "automatic_response": "Use deterministic evidence-summary fallback", "operator_response": "Review measured evidence"},
        {"condition": "Operator rejects", "detected_by": "Decision API", "status": "rejected", "automatic_response": "No Paramiko action", "operator_response": "Close or start a new investigation"},
        {"condition": "Action has no eligible process/file", "detected_by": "Action Agent", "status": "approved then validation", "automatic_response": "Record governed no-op and validate", "operator_response": "Approve next policy only if offered"},
        {"condition": "Remote action error", "detected_by": "Action Agent", "status": "approved then validation", "automatic_response": "Record error and validate actual state", "operator_response": "Review error and next proposal"},
        {"condition": "Metric remains unhealthy, attempts 1-2", "detected_by": "Validation Agent", "status": "awaiting_approval", "automatic_response": "Select next immutable policy level", "operator_response": "Fresh approve/reject decision"},
        {"condition": "Metric remains unhealthy after attempt 3", "detected_by": "Validation Agent", "status": "escalated", "automatic_response": "Stop all automation", "operator_response": "Human investigation required"},
        {"condition": "Any baseline service missing", "detected_by": "Validation Agent", "status": "escalated", "automatic_response": "Immediate stop; do not relax policy", "operator_response": "Restore/inspect missing service"},
        {"condition": "Concurrent lab remediation", "detected_by": "Execution lock", "status": "awaiting_approval", "automatic_response": "Defer and restore approval state", "operator_response": "Retry after active run completes"},
    ]


def _operations_rows() -> List[Dict[str, str]]:
    return [
        {"order": "1", "operation": "Install dependencies", "command": "nmonenv/Scripts/python.exe -m pip install -r requirements.txt", "expected": "Paramiko 3.5-<4 and existing platform dependencies installed"},
        {"order": "2", "operation": "Apply migrations", "command": "nmonenv/Scripts/python.exe manage.py migrate nmon_monitor", "expected": "Migration 0004 applied; orchestration statuses available"},
        {"order": "3", "operation": "SSH prerequisites", "command": "Provision ~/.ssh/serversense_lab and pin 192.168.36.129 in known_hosts", "expected": "Public-key authentication succeeds with strict host validation"},
        {"order": "4", "operation": "Refresh live evidence", "command": "nmonenv/Scripts/python.exe manage.py sync_serversense_lab", "expected": "TimescaleDB, Qdrant, and Neo4j updated from live snapshot"},
        {"order": "5", "operation": "Seed governed SOPs", "command": "nmonenv/Scripts/python.exe manage.py seed_serversense_lab_sops", "expected": "4 SOPs and 12 policy levels upserted into Qdrant/Neo4j"},
        {"order": "6", "operation": "Verify evidence", "command": "nmonenv/Scripts/python.exe manage.py verify_serversense_lab", "expected": "Lab Timescale rows, Qdrant documents, Neo4j metrics/runbooks/policies reported"},
        {"order": "7", "operation": "Export this workbook", "command": "nmonenv/Scripts/python.exe manage.py export_agent_orchestration_workbook", "expected": "files/ServerSense_Agent_Orchestration.xlsx regenerated"},
        {"order": "8", "operation": "Focused workbook test", "command": "nmonenv/Scripts/python.exe manage.py test nmon_monitor.tests.test_agent_orchestration_workbook", "expected": "Workbook structure and coverage pass"},
        {"order": "9", "operation": "Orchestration tests", "command": "Run transport, policy, lab-service, and ticket-agent test modules", "expected": "Diagnosis/action/validation/retry/security contracts pass"},
        {"order": "10", "operation": "Live smoke test", "command": "Chat: @agent Reduce CPU", "expected": "Healthy lab returns no_issue and no approval controls"},
    ]


def _source_rows() -> List[Dict[str, str]]:
    return [
        {"area": "LangGraph orchestration", "source": "nmon_monitor/services/ticket_agent_service.py", "symbols": "TicketAgentWorkflow, start_ticket_agent, decide_ticket_agent, execute_approved_ticket_agent", "responsibility": "Diagnosis/planning/action/validation graphs, state, persistence adapters"},
        {"area": "Live tools", "source": "nmon_monitor/services/serversense_lab_service.py", "symbols": "diagnose_serversense_lab, execute_serversense_lab_remediation, validate_serversense_lab", "responsibility": "Fixed remote scripts, thresholds, inventory, actions, validation, store synchronization"},
        {"area": "Paramiko transport", "source": "nmon_monitor/services/paramiko_lab_tool.py", "symbols": "ParamikoLabTool", "responsibility": "Strict host verification, dedicated key, fixed Python-over-stdin execution"},
        {"area": "Policy and SOP", "source": "nmon_monitor/services/agent_policy_service.py", "symbols": "policy_for, sop_documents, seed_serversense_lab_sops", "responsibility": "Immutable ladders and governed knowledge documents"},
        {"area": "Graph context", "source": "nmon_monitor/services/knowledge_graph_service.py", "symbols": "upsert_serversense_lab_sops, serversense_lab_agent_context", "responsibility": "Neo4j runbooks/policies/topology"},
        {"area": "Durable model", "source": "nmon_monitor/managed_models.py", "symbols": "TicketAgentRun", "responsibility": "Statuses, state, action, decisions, audit timestamps"},
        {"area": "Database migration", "source": "nmon_monitor/migrations/0004_ticketagentrun_orchestration_statuses.py", "symbols": "Migration", "responsibility": "no_issue/resolved/escalated status choices"},
        {"area": "Chat APIs", "source": "nmon_monitor/views.py", "symbols": "_handle_ticket_agent_message, chatbot_agent_decision", "responsibility": "Invocation, approval, response contracts"},
        {"area": "Chat UI", "source": "templates/chatbot.html", "symbols": "agent mode and decision controls", "responsibility": "Metric selection, approval attempts, outcomes"},
        {"area": "Workbook", "source": "nmon_monitor/services/agent_orchestration_workbook_service.py", "symbols": "export_agent_orchestration_workbook", "responsibility": "This generated reference"},
        {"area": "Tests", "source": "nmon_monitor/tests/test_ticket_agent_service.py", "symbols": "workflow, persistence, API test classes", "responsibility": "No issue, retry, resolution, escalation, locking, target isolation"},
        {"area": "Tool tests", "source": "nmon_monitor/tests/test_paramiko_lab_tool.py; test_serversense_lab_service.py; test_agent_policy_service.py", "symbols": "Focused contracts", "responsibility": "Transport, diagnosis, actions, validation, immutable policy"},
    ]


def _overview_rows() -> List[Dict[str, str]]:
    return [
        {"item": "Workbook version", "value": WORKBOOK_VERSION},
        {"item": "Policy/SOP version", "value": POLICY_VERSION},
        {"item": "System", "value": "ServerSense governed agentic orchestration"},
        {"item": "Authorized server", "value": "serversense_lab"},
        {"item": "SSH target", "value": LAB_TARGET},
        {"item": "SSH user", "value": LAB_USER},
        {"item": "SSH host", "value": LAB_HOST},
        {"item": "Remote command shell", "value": "Linux POSIX shell (Bash-compatible)"},
        {"item": "Local launcher examples", "value": "Separate Bash and Windows PowerShell SSH command columns"},
        {"item": "Operational agents", "value": "Diagnosis, Planning, Action, Validation"},
        {"item": "Policy engine", "value": "Deterministic Python rules; not an autonomous agent"},
        {"item": "Metrics", "value": ", ".join(METRICS)},
        {"item": "Diagnosis", "value": f"{DIAGNOSIS_SAMPLE_COUNT} samples over {(DIAGNOSIS_SAMPLE_COUNT - 1) * DIAGNOSIS_SAMPLE_INTERVAL_SECONDS:.0f} seconds"},
        {"item": "Validation", "value": f"{DIAGNOSIS_SAMPLE_COUNT} samples over {(DIAGNOSIS_SAMPLE_COUNT - 1) * DIAGNOSIS_SAMPLE_INTERVAL_SECONDS:.0f} seconds plus complete service comparison"},
        {"item": "Maximum attempts", "value": str(MAX_ATTEMPTS)},
        {"item": "Approval", "value": "Fresh authenticated operator approval before every action attempt"},
        {"item": "Service restart allowlist", "value": _json(list(ALLOWED_USER_SERVICES)) + " (none currently enabled)"},
        {"item": "Cache allowlist", "value": "; ".join(ALLOWED_CACHE_PATHS)},
        {"item": "Executable command policy", "value": "Fixed Paramiko Python tools only; no LLM-generated shell"},
    ]


def _write_sheet(workbook: Workbook, title: str, rows: Iterable[Dict[str, Any]]):
    rows = list(rows)
    sheet = workbook.create_sheet(title[:31])
    if not rows:
        sheet.append(["Information"])
        sheet.append(["No entries configured"])
        return sheet
    columns = list(rows[0].keys())
    sheet.append([column.replace("_", " ").title() for column in columns])
    for row in rows:
        sheet.append([row.get(column, "") for column in columns])
    return sheet


def _style_workbook(workbook: Workbook):
    ink = "191816"
    yellow = "F5D84F"
    paper = "FFFDF2"
    line = Side(style="thin", color="D6CFB4")
    for sheet in workbook.worksheets:
        sheet.freeze_panes = "A2"
        sheet.auto_filter.ref = sheet.dimensions
        sheet.sheet_view.showGridLines = False
        sheet.row_dimensions[1].height = 30
        for cell in sheet[1]:
            cell.fill = PatternFill("solid", fgColor=yellow)
            cell.font = Font(bold=True, color=ink)
            cell.alignment = Alignment(vertical="center", wrap_text=True)
            cell.border = Border(bottom=Side(style="medium", color=ink))
        for row in sheet.iter_rows(min_row=2):
            for cell in row:
                cell.fill = PatternFill("solid", fgColor=paper)
                cell.font = Font(color=ink, size=10)
                cell.alignment = Alignment(vertical="top", wrap_text=True)
                cell.border = Border(bottom=line)
        for index, cells in enumerate(sheet.columns, 1):
            values = [str(cell.value or "") for cell in cells[:100]]
            width = min(65, max(12, max(len(value) for value in values) + 2))
            sheet.column_dimensions[get_column_letter(index)].width = width


def export_agent_orchestration_workbook(output_path: Path) -> Path:
    output_path = Path(output_path)
    output_path.parent.mkdir(parents=True, exist_ok=True)
    workbook = Workbook()
    workbook.remove(workbook.active)

    _write_sheet(workbook, "Overview", _overview_rows())
    _write_sheet(workbook, "Agent Catalog", AGENTS)
    for agent in AGENTS:
        _write_sheet(workbook, agent["agent"].replace(" Agent", " Agent"), _agent_detail_rows(agent))
    _write_sheet(workbook, "Workflow States", _state_rows())
    _write_sheet(workbook, "Evidence Sources", _evidence_rows())
    _write_sheet(workbook, "Policy Engine", _policy_rows())
    _write_sheet(workbook, "Command Catalog", _command_rows())
    _write_sheet(workbook, "SSH Command Reference", _ssh_command_rows())
    _write_sheet(workbook, "Security Controls", _security_rows())
    _write_sheet(workbook, "State Data Contract", _data_contract_rows())
    _write_sheet(workbook, "API and UI Contract", _api_rows())
    _write_sheet(workbook, "Audit and Persistence", _audit_rows())
    _write_sheet(workbook, "Failure Matrix", _failure_rows())
    _write_sheet(workbook, "Operations Checklist", _operations_rows())
    _write_sheet(workbook, "Source Reference", _source_rows())
    _write_sheet(workbook, "Test Scenarios", _test_rows())

    documents = sop_documents()
    _write_sheet(workbook, "SOP Catalog", [{
        "sop_id": document["id"],
        "title": document["title"],
        "metric": document["metric"],
        "version": document["version"],
        "diagnosis": document["diagnosis"],
        "content": document["content"],
    } for document in documents])
    for document in documents:
        _write_sheet(
            workbook,
            f"Runbook {document['metric'].upper()}",
            _runbook_rows(document),
        )

    _style_workbook(workbook)
    workbook.properties.title = "ServerSense Governed Agent Orchestration"
    workbook.properties.subject = "Four agents, SOPs, runbooks, policies, commands, and controls"
    workbook.properties.creator = "ServerSense"
    workbook.properties.description = (
        "Reference workbook generated from ServerSense governed policy and orchestration contracts."
    )
    workbook.save(output_path)
    return output_path