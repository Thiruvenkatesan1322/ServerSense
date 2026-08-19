---
schema_version: 1
skill_id: disk_troubleshooting
version: 2026.08.1
category: infrastructure
title: Disk / Filesystem Troubleshooting
owner: platform-sre
routing:
  metrics: [disk]
  alerts: [disk_full, filesystem_full, high_iowait, low_disk_space]
  servicenow_categories: [Disk, Storage, Filesystem]
  keywords: [disk full, filesystem full, no space, low disk, iowait, storage]
  priority: 100
supported_os: [linux]
policy_id: serversense_lab:disk
required_tools: [ssh, monitoring_api]
depends_on: []
actions:
  - id: disk_detect_full
    kind: investigate
    title: Detect Filesystem Pressure
    risk: NONE
  - id: disk_find_large_files
    kind: investigate
    title: Find Large / Growing Files
    risk: NONE
  - id: disk_check_iowait
    kind: investigate
    title: Check I/O Wait and Busy Devices
    risk: NONE
  - id: disk_clean_cache
    kind: remediate
    title: Clean Old User Cache Files
    executor: clean_old_user_cache_files
    policy_attempt: 1
    os: [linux]
    risk: MEDIUM
    approval_required: true
    requires: [ssh]
  - id: disk_rotate_logs
    kind: remediate
    title: Rotate / Compress Oversized Logs
    executor: null
    os: [linux]
    risk: MEDIUM
    approval_required: true
    requires: [ssh]
  - id: disk_extend_volume
    kind: remediate
    title: Extend Logical Volume
    executor: null
    os: [linux]
    risk: HIGH
    approval_required: true
    requires: [ssh]
  - id: disk_validate
    kind: investigate
    title: Validate Disk Recovery
    risk: NONE
  - id: disk_escalate
    kind: notify
    title: Escalate Unresolved Disk Incident
    risk: NONE
validation:
  - id: disk_below_threshold
  - id: baseline_services_active
---

# Disk / Filesystem Troubleshooting Skill

## Purpose
Investigate and resolve filesystem pressure and high I/O wait on a governed
Linux host. Commands below are operator guidance; only actions whose `executor`
is registered and whose required tools are available may execute, after approval.

## Investigation Steps

### Linux
1. Confirm filesystem pressure and locate the full mount.
   - `df -hT`
   - `df -i` (inode exhaustion)
2. Find the largest / fastest-growing files.
   - `du -x -h --max-depth=2 /var | sort -rh | head`
   - `find /var/log -type f -size +500M -printf '%s %p\n' | sort -rn | head`
3. Check I/O wait and busy devices.
   - `iostat -x 1 5`
   - `sar -d 1 5`

## Decision Tree
Guidance only. Every remediation still passes deterministic policy, allowlist,
approval, and validation before execution.

```
IF sustained disk usage >= 85% (3 samples)
    -> locate the full mount and largest files

IF pressure is old user cache under allowlisted paths
    -> clean old user cache files                      [executable, MEDIUM]

IF pressure is oversized application logs
    -> rotate / compress logs                          [recommendation only]

IF the volume is genuinely undersized
    -> extend logical volume                           [recommendation only]

IF high iowait is degrading CPU
    -> this skill supports the CPU skill (composition)

IF unresolved after the governed ladder
    -> escalate with evidence; stop automation
```

## Remediation Actions
- **Executable now:** Clean Old User Cache Files (deletes only regular files
  older than the policy age from allowlisted cache paths; approval required).
- **Recommendation only** (no executor bound yet): Rotate Logs, Extend Volume.

## Validation
Performed by the validation node using live telemetry and command output.
1. `disk_below_threshold` — disk utilization remains below the policy threshold for three samples.
2. `baseline_services_active` — all baseline services remain active.

## Escalation
If the governed attempt ladder does not restore verified health, stop automation
and hand off to a human with the collected evidence.
