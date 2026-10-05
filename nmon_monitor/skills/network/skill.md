---
schema_version: 1
skill_id: network_troubleshooting
version: 2026.08.2
category: infrastructure
title: Network Troubleshooting
owner: platform-sre
routing:
  metrics: [network]
  alerts: [high_network, nic_saturation, traffic_spike, packet_loss]
  servicenow_categories: [Network, Connectivity, Performance]
  keywords: [high network, bandwidth, nic saturation, traffic spike, packet loss, retransmit]
  priority: 100
supported_os: [linux]
policy_id: serversense_lab:network
required_tools: [ssh, monitoring_api]
depends_on: []
actions:
  - id: network_detect_high_traffic
    kind: investigate
    title: Detect Sustained High Traffic
    risk: NONE
  - id: network_find_top_talker
    kind: investigate
    title: Find Top Network Process / Connection
    risk: NONE
  - id: network_check_retransmits
    kind: investigate
    title: Check Retransmits and Errors
    risk: NONE
  - id: network_pause_process
    kind: remediate
    title: Pause High-Network Process
    executor: temporarily_pause_network_lab_task
    policy_attempt: 1
    os: [linux]
    risk: LOW
    approval_required: true
    requires: [ssh]
  - id: network_throttle_process
    kind: remediate
    title: Rate-Limit Process Bandwidth
    executor: null
    os: [linux]
    risk: MEDIUM
    approval_required: true
    requires: [ssh]
  - id: network_block_source
    kind: remediate
    title: Block Abusive Source
    executor: null
    os: [linux]
    risk: HIGH
    approval_required: true
    requires: [ssh]
  - id: network_validate
    kind: investigate
    title: Validate Network Recovery
    risk: NONE
  - id: network_escalate
    kind: notify
    title: Escalate Unresolved Network Incident
    risk: NONE
validation:
  - id: network_below_threshold
  - id: baseline_services_active
---

# Network Troubleshooting Skill

## Purpose
Investigate and resolve sustained high network utilization on a governed Linux
host. Commands below are operator guidance; only actions whose `executor` is
registered and whose required tools are available may execute, after approval.

## Investigation Steps

### Linux
1. Confirm sustained traffic above baseline (three samples).
   - `sar -n DEV 1 5`
   - `cat /proc/net/dev`
2. Identify the top talker (process / connection).
   - `ss -tunp`
   - `nethogs -t`
   - `iftop -t -s 5`
3. Check retransmits and interface errors.
   - `ss -s`
   - `netstat -i`
   - `nstat -az | grep -i retrans`

## Decision Tree
Guidance only. Every remediation still passes deterministic policy, allowlist,
approval, and validation before execution.

```
IF sustained traffic >= 2x baseline (3 samples)
    -> identify the top talker and verify identity

IF an established-network process owner == thiru AND cwd under ~/serversense_lab_tasks
    -> pause the process briefly (bounded)             [executable, LOW]

IF a process is a sustained bandwidth hog
    -> rate-limit its bandwidth                        [recommendation only]

IF traffic is an abusive external source
    -> block the source                                [recommendation only]

IF unresolved after the governed ladder
    -> escalate with evidence; stop automation
```

## Remediation Actions
- **Executable now:** Pause High-Network Process (bounded pause/resume; approval required).
- **Recommendation only** (no executor bound yet): Rate-Limit Bandwidth, Block Source.

## Validation
Performed by the validation node using live telemetry and command output.
1. `network_below_threshold` — traffic returns below 2x baseline for three samples.
2. `baseline_services_active` — all baseline services remain active.

## Escalation
If the governed attempt ladder does not restore verified health, stop automation
and hand off to a human with the collected evidence.
