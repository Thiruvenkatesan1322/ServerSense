---
schema_version: 1
skill_id: memory_troubleshooting
version: 2026.08.1
category: infrastructure
title: Memory Troubleshooting
owner: platform-sre
routing:
  metrics: [memory]
  alerts: [high_memory, memory_pressure, swap_thrashing, oom]
  servicenow_categories: [Memory, Performance]
  keywords: [high memory, memory leak, swap, oom, out of memory, memory pressure]
  priority: 100
supported_os: [linux]
policy_id: serversense_lab:memory
required_tools: [ssh, monitoring_api]
depends_on: [disk_troubleshooting]
actions:
  - id: memory_detect_high_usage
    kind: investigate
    title: Detect Sustained High Memory
    risk: NONE
  - id: memory_find_top_process
    kind: investigate
    title: Find Top Memory Process
    risk: NONE
  - id: memory_check_swap
    kind: investigate
    title: Check Swap and Paging Pressure
    risk: NONE
  - id: memory_terminate_process
    kind: remediate
    title: Terminate High Memory Process
    executor: terminate_high_memory_lab_task
    policy_attempt: 1
    os: [linux]
    risk: HIGH
    approval_required: true
    requires: [ssh]
  - id: memory_restart_service
    kind: remediate
    title: Restart Allowlisted Service
    executor: null
    os: [linux, windows]
    risk: MEDIUM
    approval_required: true
    requires: [ssh]
  - id: memory_drop_caches
    kind: remediate
    title: Reclaim Reclaimable Cache
    executor: null
    os: [linux]
    risk: MEDIUM
    approval_required: true
    requires: [ssh]
  - id: memory_validate
    kind: investigate
    title: Validate Memory Recovery
    risk: NONE
  - id: memory_rollback
    kind: remediate
    title: Rollback Memory Remediation
    executor: null
    os: [linux]
    risk: LOW
    approval_required: true
    requires: [ssh]
  - id: memory_escalate
    kind: notify
    title: Escalate Unresolved Memory Incident
    risk: NONE
validation:
  - id: memory_below_threshold
  - id: baseline_services_active
---

# Memory Troubleshooting Skill

## Purpose
Investigate and resolve sustained high memory utilization on a governed Linux
host. Commands below are operator guidance; only actions whose `executor` is
registered and whose required tools are available may execute, after approval.

## Investigation Steps

### Linux
1. Confirm sustained memory pressure (three samples).
   - `free -m`
   - `vmstat 1 5`
   - `cat /proc/meminfo`
2. Identify the top memory process and verify identity.
   - `ps -eo pid,ppid,user,%mem,rss,cmd --sort=-%mem`
   - `smem -t -k`
   - `pmap -x PID`
3. Check swap and paging pressure.
   - `swapon --show`
   - `vmstat 1 5` (watch `si`/`so`)

## Decision Tree
Guidance only. Every remediation still passes deterministic policy, allowlist,
approval, and validation before execution.

```
IF sustained memory >= 85% (3 samples)
    -> find and verify the top process

IF process owner == thiru AND cwd under ~/serversense_lab_tasks AND not protected
    -> Graceful terminate (SIGTERM)                    [executable, HIGH]

IF high memory is reclaimable cache (buff/cache) only
    -> reclaim caches                                  [recommendation only]

IF an allowlisted service leaks memory
    -> restart service                                 [recommendation only]

IF swap is thrashing with high disk iowait
    -> also route the disk skill (depends_on)

IF unresolved after the governed ladder
    -> escalate with evidence; stop automation
```

## Remediation Actions
- **Executable now:** Terminate High Memory Process (SIGTERM, approval required).
- **Recommendation only** (no executor bound yet): Restart Service, Reclaim
  Cache, Rollback.

## Validation
Performed by the validation node using live telemetry and command output.
1. `memory_below_threshold` — memory remains below the policy threshold for three samples.
2. `baseline_services_active` — all baseline services remain active.

## Escalation
If the governed attempt ladder does not restore verified health, stop automation
and hand off to a human with the collected evidence.
