---
schema_version: 1
skill_id: cpu_troubleshooting
version: 2026.08.2
category: infrastructure
title: CPU Troubleshooting
owner: platform-sre
routing:
  metrics: [cpu]
  alerts: [high_cpu, cpu_saturation, load_average_high]
  servicenow_categories: [CPU, Performance]
  keywords: [high cpu, cpu spike, load average, runaway process, cpu saturation]
  priority: 100
supported_os: [linux]
policy_id: serversense_lab:cpu
required_tools: [ssh, monitoring_api]
depends_on: [disk_troubleshooting, memory_troubleshooting]
actions:
  - id: cpu_detect_high_cpu
    kind: investigate
    title: Detect Sustained High CPU
    risk: NONE
  - id: cpu_find_top_process
    kind: investigate
    title: Find Top CPU Process
    risk: NONE
  - id: cpu_pause_process
    kind: remediate
    title: Pause High CPU Process
    executor: temporarily_pause_high_cpu_lab_task
    policy_attempt: 1
    os: [linux]
    risk: LOW
    approval_required: true
    requires: [ssh]
  - id: cpu_renice_process
    kind: remediate
    title: Reduce Process CPU Priority
    executor: null
    os: [linux]
    risk: LOW
    approval_required: true
    requires: [ssh]
  - id: cpu_restart_service
    kind: remediate
    title: Restart Allowlisted Service
    executor: null
    os: [linux, windows]
    risk: MEDIUM
    approval_required: true
    requires: [ssh]
  - id: cpu_restart_container
    kind: remediate
    title: Restart Allowlisted Container
    executor: null
    os: [linux]
    risk: MEDIUM
    approval_required: true
    requires: [ssh]
  - id: cpu_scale_deployment
    kind: remediate
    title: Scale Kubernetes Deployment
    executor: null
    os: [linux]
    risk: MEDIUM
    approval_required: true
    requires: [kubernetes_api]
  - id: cpu_kill_process
    kind: remediate
    title: Terminate Runaway CPU Process
    executor: terminate_high_cpu_lab_task
    escalation_executor: force_terminate_high_cpu_lab_task
    policy_attempt: 2
    os: [linux]
    risk: HIGH
    approval_required: true
    requires: [ssh]
  - id: cpu_validate
    kind: investigate
    title: Validate CPU Recovery
    risk: NONE
  - id: cpu_rollback
    kind: remediate
    title: Rollback CPU Remediation
    executor: null
    os: [linux]
    risk: LOW
    approval_required: true
    requires: [ssh]
  - id: cpu_escalate
    kind: notify
    title: Escalate Unresolved CPU Incident
    risk: NONE
validation:
  - id: cpu_below_threshold
  - id: baseline_services_active
---

# CPU Troubleshooting Skill

## Purpose
Investigate and resolve sustained high CPU utilization on a governed Linux host.
The skill supplies the operational workflow; the executor supplies validated
parameters (PID, owner, cwd) from measured evidence. Commands shown below are
operator guidance — the agent never runs shell text scraped from this file. Only
actions whose `executor` is registered and whose required tools are available may
execute, and only after approval.

CPU process actions require verified root ownership (all process UIDs are 0).
Non-root or unverifiable processes are read-only evidence, never signal targets.
Ownership, process identity and the governed task directory are rechecked before
every signal. Root ownership does not waive approval or service-protection gates.
SSH uses `root@192.168.36.129` with the existing dedicated
`~/.ssh/serversense_lab` key and strict known-host verification. That key must be
authorized for root on the lab host; authentication failure never falls back to
another SSH user. Root login does not expand the permitted process directory:
only `/home/thiru/serversense_lab_tasks` remains in scope.

Every CPU sample separates whole-server usage (0-100%), busiest logical CPU
(0-100%), and process usage (100% per logical CPU, which can exceed 100%).
Process usage is also shown as logical-CPU equivalents and is measured using the
elapsed time between that process's counter reads. The decision threshold still
checks all three signals; host normalization must not hide a saturated core.

## Investigation Steps

### Linux
1. Confirm sustained CPU pressure (aggregate, busiest core, governed process).
   - `top -bn1`
   - `mpstat 1 5`
   - `sar -u 1 5`
   - `vmstat 1 5`
   - `cat /proc/loadavg`
2. Identify the top CPU process and verify identity.
   - `ps -eo pid,ppid,user,%cpu,%mem,cmd --sort=-%cpu`
   - `ps -fp PID`
   - `pstree -p PID`
   - `readlink -f /proc/PID/exe`
   - `readlink -f /proc/PID/cwd`

## Decision Tree
Guidance only. Every remediation still passes deterministic policy, allowlist,
approval, and validation before execution.

```
IF sustained decision_cpu >= 80% (3 samples)
    -> find and verify the top process

IF process owner == root (UID 0) AND cwd under /home/thiru/serversense_lab_tasks AND not protected
    -> attempt 1: Pause (SIGSTOP 5s -> SIGCONT)          [executable, LOW]
    IF still saturated after validation
        -> attempt 2: Graceful terminate (SIGTERM)       [executable, HIGH]
        IF SIGTERM failed AND fresh approval granted
            -> attempt 3: Force terminate (SIGKILL)       [executable, HIGH]

IF process owner is non-root OR ownership cannot be verified
    -> stop before proposing an action; retain evidence and request operator review

IF process is an allowlisted service / container / deployment
    -> restart service | restart container | scale        [recommendation only]

IF unresolved after the governed ladder
    -> escalate with evidence; stop automation
```

## Remediation Actions
- **Executable now:** Pause High CPU Process, Terminate Runaway CPU Process
  (bound to governed executors, approval required).
- **Recommendation only** (no executor bound yet): Reduce Priority, Restart
  Service, Restart Container, Scale Deployment, Rollback. These display as
  guidance until an approved executor/adapter is registered.

## Validation
Performed by the validation node using live telemetry and command output — the
LLM may summarize but cannot declare success without measured evidence.
1. `cpu_below_threshold` — aggregate, busiest-core, and governed-process CPU
   remain below the policy threshold for three samples.
2. `baseline_services_active` — all baseline services remain active.
3. Confirm the target PID state before and after the action.

## Escalation
If the governed attempt ladder does not restore verified health, stop automation
and hand off to a human with the collected evidence.
