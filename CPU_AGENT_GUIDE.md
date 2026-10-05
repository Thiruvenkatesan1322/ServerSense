# CPU Agent: End-to-End Guide


`S01-S24` are workflow/safety steps; `R01-R18` are different remediation options.
Only `R01-R03` have current agent executors. The other options are documented
operator-led changes that require separate authorization.

## Contents

- [1. Purpose](#1-what-the-cpu-agent-does)
- [2. Scope and limitations](#2-important-scope-and-limitations)
- [3. Source files](#3-where-the-behavior-lives)
- [4. Starting and stopping](#4-starting-and-stopping-the-system)
- [5. Runtime flow](#5-the-actual-runtime-flow)
- [6. Automatic ticket pickup](#6-how-a-ticket-is-picked-up-automatically)
- [7. SSH transport](#7-how-the-agent-connects-to-the-target)
- [8. CPU diagnosis and measurement scales](#8-exactly-how-cpu-diagnosis-works)
- [9. Service protection](#9-service-baseline-and-safety-gates)
- [10. Process classification](#10-os-versus-application-the-decision-behind-the-labels)
- [11. Exact instructions and LLM prompts](#11-instructions-supplied-to-the-agent-and-llm)
- [12. Executed actions and command reference](#12-what-can-execute-the-cpu-action-ladder)
- [13. Approval and execution audit](#13-human-approval-and-execution-bookkeeping)
- [14. Validation and retries](#14-post-action-validation-retry-and-escalation)
- [15. Application recommendations and handoff](#15-application-team-recommendations-and-handoff)
- [16. Risk and recurrence](#16-risk-and-recurring-process-advisory)
- [17. Resolution report](#17-resolution-report-and-pdf)
- [18. Weekly policy learning](#18-weekly-policy-learning-and-its-approval-boundary)
- [19. Data and statuses](#19-what-is-stored-and-what-each-status-means)
- [20. Pages and APIs](#20-api-and-page-reference)
- [21. End-to-end examples](#21-three-end-to-end-examples)
- [22. Testing and troubleshooting](#22-manual-testing-and-troubleshooting)
- [23. Editing instructions safely](#23-how-to-change-the-agent-instructions-correctly)
- [24. Operational checklist](#24-final-operational-checklist)
- [25. Expanded playbook and best-plan selection](#25-expanded-resolution-playbook)
- [18 remediation options: R01-R18](#258-cpu-resolution-options-18-different-fixes)
- [Choosing among the 18 fixes](#259-selecting-a-resolution-option-for-the-current-situation)

## 1. What the CPU Agent Does

The CPU Agent investigates CPU incidents on the fixed Linux lab host
`serversense_lab`. It collects live evidence, identifies contributing processes,
protects a stable service baseline, and chooses one of these outcomes:

- No sustained issue: stop without remediation.
- Application or unclassified CPU contributors: stop automation and show
  Application Team recommendations and handoff comments.
- Eligible OS contributors: prepare a bounded action and request human approval.
- Collection, safety, or recovery failure: stop or escalate with recorded evidence.

The application calls process groups **OS processes**, **Application processes**,
and **Unclassified processes**. These are presentation labels for the existing
ownership-based policy, not proof that a workload is an operating-system service.
A Python application can run under a privileged account; its executable name
alone does not establish ownership, service membership, or causation.

The agent is a controlled workflow, not a model with unrestricted shell access.
Python code collects evidence and enforces permissions. The LLM supplies an
evidence-based assessment; it does not authorize commands or declare recovery.

## 2. Important Scope and Limitations

- The only execution target is `root@192.168.36.129`.
- CPU process actions remain scoped to `/home/thiru/serversense_lab_tasks`.
- Root SSH does not make every process eligible for a signal.
- Every remediation attempt requires a separate human decision.
- The demo ticket queue is local Django storage, not a live ServiceNow connector.
- Automatic ticket pickup means automatic **investigation**, not automatic approval.
- Application Team recommendations are selected from a local knowledge base.
- The mail/manual-queue completion animation is a preview. It does not send an
  external email or reassign a ticket in an external ticketing system.
- Policy learning is offline and approval-controlled, not online autonomous
  self-modification.
- This guide contains no passwords, API keys, or private-key material.

## 3. Where the Behavior Lives

- [nmon_monitor/skills/cpu/skill.md](nmon_monitor/skills/cpu/skill.md): metadata, action catalog,
  workflow guidance, investigation steps, and validation requirements.
- [nmon_monitor/skills/cpu/prompts/investigation.txt](nmon_monitor/skills/cpu/prompts/investigation.txt):
  instructions for interpreting live CPU evidence.
- [nmon_monitor/skills/cpu/prompts/planning.txt](nmon_monitor/skills/cpu/prompts/planning.txt): instructions
  for explaining a bounded plan and its risks.
- [nmon_monitor/skills/cpu/workflow.yaml](nmon_monitor/skills/cpu/workflow.yaml): declarative phase
  descriptions; not the execution engine.
- [nmon_monitor/skills/cpu/tools.yaml](nmon_monitor/skills/cpu/tools.yaml): tool/executor names;
  not permission to execute an action.
- [nmon_monitor/services/skill_registry_service.py](nmon_monitor/services/skill_registry_service.py): loads,
  routes, and validates the skill package.
- [nmon_monitor/services/ticket_agent_service.py](nmon_monitor/services/ticket_agent_service.py): the
  actual LangGraph graphs, ownership gates, assessment, approvals, and outcomes.
- [nmon_monitor/services/cpu_ticket_queue_service.py](nmon_monitor/services/cpu_ticket_queue_service.py):
  durable ticket claiming and investigation-only dispatch.
- [nmon_monitor/management/commands/poll_cpu_tickets.py](nmon_monitor/management/commands/poll_cpu_tickets.py): the
  separate server-side worker.
- [nmon_monitor/services/paramiko_lab_tool.py](nmon_monitor/services/paramiko_lab_tool.py): fixed-host,
  key-based Paramiko execution with strict host verification.
- [nmon_monitor/services/serversense_lab_service.py](nmon_monitor/services/serversense_lab_service.py):
  fixed remote Python collectors, process signals, and recovery checks.

## 4. Starting and Stopping the System

Prerequisites are the installed project requirements, an available configured
application database with migrations, an authenticated authorized operator,
network access to the fixed target, the dedicated SSH key/known-hosts files, and
remote Python/Linux tools. A root key is a privileged credential; the task-directory
allowlist is enforced by the agent code, not by ordinary root-account permissions.

Neo4j and the configured LLM provide additional context/assessment when reachable.
Their unavailability is not permission to invent missing facts. Qdrant is part of
the broader project but is not a required historical lookup for this default
live incident tool selection.

Run these commands from the project root, with the project Python environment
activated. They do not themselves approve a remediation action.

Terminal 1, website:

```bash
python manage.py migrate
python manage.py runserver 8080
```

Terminal 2, ticket polling engine:

```bash
python manage.py poll_cpu_tickets
```

On Windows, the virtual environment can also be invoked explicitly without
activation, for example:

```powershell
& .\nmonenv\Scripts\python.exe manage.py poll_cpu_tickets
```

Keep both terminals running. The worker checks the queue every **5 seconds**.
Opening the website alone does not start the polling engine.

To stop the polling worker, press **Ctrl+C** in its terminal. It stops new intake,
finishes the current investigation, releases its lease, and exits. To restart it,
run the polling command again. The website is a separate process.

For one polling pass instead of a persistent worker:

```bash
python manage.py poll_cpu_tickets --once
```

The one-pass command still investigates a ticket if one is eligible. It is not
a dry-run command.

Open `http://127.0.0.1:8080/tickets/` to create and follow a local CPU ticket.
Open `http://127.0.0.1:8080/incidents/` for direct incident intake. A ticket's
workspace link opens its existing run; it must not create another investigation.

## 5. The Actual Runtime Flow

The investigation graph runs first. The execution graph runs only after a
persisted approval.

```mermaid
flowchart TD
    T[CPU ticket or direct incident] --> D[Collect three CPU samples and service baseline]
    D --> C{Sustained issue and eligible contributors?}
    D -->|Collection failed| B[Stop automation]
    C -->|No sustained issue| N[No action required]
    C -->|Application or unclassified contributor| H[Inline recommendations and manual handoff]
    C -->|Eligible OS contributors| E[Select tools and gather evidence]
    E --> P[Plan and LLM assessment]
    P --> Q[Select policy, risk, and recurrence advisory]
    Q --> S[Pre-approval service safety gate]
    S -->|Pass| A{Human decision}
    S -->|Fail| B[Stop automation]
    A -->|Reject| R[No remediation]
    A -->|Approve| G[Recheck process eligibility and pre-action services]
    G -->|Pass| X[Run allowlisted action]
    G -->|Fail| B
    X -->|Application load detected| H
    X -->|Continue| V[Validate three CPU samples and protected services]
    V -->|Both healthy| F[Resolved and closure report]
    V -->|CPU still high, services healthy, attempts remain| Q
    V -->|Service regression or attempts exhausted| M[Human escalation]
```

Investigation node order:

```text
diagnose
  -> select_tools -> gather_context -> plan -> reason -> policy
  -> service_check_before_approval -> await_approval -> END
```

Diagnosis can end early through `no_issue`, a failed collection, or an ownership
block. A failed service gate goes to `service_blocked` and then ends.

Approved execution node order:

```text
service_check_before_action -> action -> validate -> resolved -> END
```

An execution-time ownership block goes directly to `escalated`. A failed validation
can go to `advance_attempt -> policy -> service_check_before_approval -> await_approval`
or to `escalated`. A retry never bypasses the next human decision.

## 6. How a Ticket Is Picked Up Automatically

The ticket API creates a `DemoCpuTicket`; it does not execute the agent inside
the ticket-creation request. The separate `poll_cpu_tickets` management command
does the following:

1. Acquires the durable `CpuTicketPoller` lease and updates its heartbeat.
2. Looks for an unclaimed queued ticket every 5 seconds.
3. Orders eligible tickets by priority, creation time, and database ID.
4. Claims the ticket transactionally, using row locks and `skip_locked=True`.
5. Creates exactly one linked `TicketAgentRun` before starting diagnosis.
6. Runs the investigation graph in a background thread, with one investigation
   worker, while the dispatcher continues maintaining its heartbeat.
7. Stores phase/sample events as ticket work notes and saves the resulting state.
8. Stops that investigation at approval, manual review, no issue, or failure.

The queue worker has a **30-second lease**. A second worker cannot take over while
the lease is valid. A replacement worker marks a stranded investigation failed
for review; it does not automatically re-run it. Duplicate ticket submission IDs
and repeated polls must not create a second run.

Intake is temporarily blocked by an existing ticket investigation or a CPU run
marked `approved` whose `updated_at` is within the **180-second remediation
reservation**. Older approvals remain in the audit history but no longer reserve
queue capacity indefinitely. This reservation is separate from the execution lock.

Priority values are 1 through 4, with smaller numbers claimed first. The submitting
account must remain active and authorized. A ticket already linked to a run is not
automatically re-queued when its investigation fails.

The 5-second setting is a **pickup interval**, not a promise to finish diagnosis
in 5 seconds. A busy worker leaves additional tickets queued. The UI can refresh
the queue without starting another investigation.

## 7. How the Agent Connects to the Target

`ParamikoLabTool` connects directly to `192.168.36.129` as `root`, using the dedicated
Ed25519 key `~/.ssh/serversense_lab` on the machine running Django/the worker.
It loads `~/.ssh/known_hosts` and uses Paramiko `RejectPolicy`.

Connection behavior:

- Unknown or mismatched host keys are rejected.
- SSH-agent authentication and automatic discovery of other keys are disabled.
- Connection, banner, and authentication timeouts are each 10 seconds.
- Authentication failure never switches to `thiru`, another host, or password login.
- No automatic `sudo` is used.
- Each tool opens its SSH connection, reads its result, and closes the connection.

The transport constructs this fixed command shape:

```text
python3 - <quoted arguments>
```

The registered Python script is written to SSH standard input. A pseudo-terminal
is not requested. The tool reads standard output, standard error, and exit status;
its JSON wrapper rejects a result that is not a JSON object.

CPU telemetry and inventory scripts normally use a 25-second command timeout.
The remediation script uses a 45-second command timeout. These are transport
timeouts, not evidence that an operation succeeded.

Read-only manual authentication check, from your local terminal:

```bash
ssh -i ~/.ssh/serversense_lab -o StrictHostKeyChecking=yes root@192.168.36.129 id
```

Keep credentials and private keys outside this document and out of chat/log output.
Changing the account to root does not change the allowed task directory.

## 8. Exactly How CPU Diagnosis Works

`diagnose_serversense_lab("cpu")` collects exactly **three** snapshots, sleeping
**15 seconds between snapshots**. Each remote snapshot takes before/after Linux
counter readings around a one-second sleep. SSH and inventory work add overhead.

The snapshot script reads these sources directly; it does not ask the LLM to
estimate them:

- `/proc/stat`: aggregate and individual logical-CPU counters.
- `/proc/<pid>/stat`: process user/system CPU ticks and process start time.
- `/proc/<pid>/status`: real, effective, saved, and filesystem UIDs.
- `/proc/<pid>/comm`, `/proc/<pid>/cmdline`, `/proc/<pid>/exe`: runtime identity.
- `/proc/<pid>/cwd`: working directory, restricted to the allowed task tree.
- `os.sysconf("SC_CLK_TCK")`: CPU ticks per second.
- `time.monotonic()`: elapsed time between each process's counter reads.

The shared snapshot also collects memory, disk, and network readings from
`/proc/meminfo`, `/proc/diskstats`, `/proc/net/route`, and `/proc/net/dev`.
Those additional readings do not change which CPU threshold is being evaluated.

### 8.1 Three Different CPU Scales

**Whole-server CPU** is normalized over all logical CPUs and is displayed on a
0-100% scale. The implementation calculates non-idle counter time; that definition
includes the wait counter in the non-idle total.

**Busiest logical CPU** is the maximum of the individual logical-CPU readings,
also on a 0-100% scale.

**Process CPU** uses one logical CPU as its denominator:

```text
process_cpu_pct = 100 * (cpu_tick_delta / clock_ticks_per_second) / process_elapsed_seconds
process_core_equivalents = process_cpu_pct / 100
```

The process elapsed time is taken between its actual counter readings, rather
than the unrelated overall sleep window. A changed process start time or changed
UIDs between those readings causes that process measurement to be discarded.

Illustrative example, not a recorded incident: `102%` process CPU means
`1.02 logical CPUs`, while the whole server may be around 51% busy on a two-CPU
system. The process figure must not be presented as whole-server utilization or
silently clamped to 100%.

### 8.2 Sustained-Issue Decision

The deterministic decision value for each sample is:

```text
decision_cpu = max(whole_server_cpu, busiest_logical_cpu, highest_scoped_process_cpu)
issue_confirmed = all(three decision_cpu values >= 80.0)
```

The default CPU diagnosis threshold is **80%**. This preserves detection of a
saturated logical CPU even when aggregate host usage is around 50%. It is not the
same threshold as the 20/15/10% process-selection thresholds in the action ladder.

If the threshold is not sustained for all three samples, the graph returns
`no_issue`, with no proposal or remediation. If evidence collection raises an
error, it returns `failed` rather than inventing telemetry.

The diagnosis retains separate arrays for server, busiest CPU, and process values,
plus `cpu_samples`, snapshots, all captured `process_samples`, the per-sample top
processes, and `process_groups`. It does not retain only the single busiest PID.

## 9. Service Baseline and Safety Gates

After the CPU samples, diagnosis gathers exactly three service inventories,
sleeping **5 seconds between inventories**.

Read-only inventory commands actually used by the fixed remote script include:

```bash
systemctl list-units --type=service --state=running --no-legend --no-pager --plain
systemctl --user list-units --type=service --state=running --no-legend --no-pager --plain
ps -u <remote-uid> -o pid=,pcpu=,pmem=,comm=
df -P -x tmpfs -x devtmpfs
```

`<remote-uid>` means `os.getuid()` in the inventory script, currently root. The
CPU snapshot's `/proc` process scan, not this supplementary inventory's process
list, supplies the full OS/Application classification evidence.

The baseline protects only service names observed in **all three** baseline
inventories. A service seen only transiently is recorded as excluded.

Later gates collect three new inventories. A protected service is confirmed missing
only when absent from **every** sample in that gate. One transient absence does
not, by itself, block execution.

The gate sequence is:

1. `diagnosis_baseline`: establish the protected service set.
2. `pre_approval`: verify services before presenting an action for review.
3. `pre_action`: verify services again after approval and before action.
4. `post_action_validation`: verify services after the action.
5. A retry repeats `pre_approval`, then requires fresh approval and the next
   `pre_action` check.

A failing pre-action gate does not proceed to the action node. A protected-service
regression during validation stops retries and escalates immediately.

These checks protect the collected running-service baseline. They are not a
complete application-health test. `systemctl --user` runs in the SSH user's context;
it is not a sweep of every application's user service manager.

## 10. OS Versus Application: The Decision Behind the Labels

The UI uses business-friendly names; the implementation verifies numeric ownership
in [nmon_monitor/services/cpu_process_service.py](nmon_monitor/services/cpu_process_service.py).

- **OS processes**: internally `root`; all four captured UIDs are zero and the
  captured effective owner UID agrees with that evidence.
- **Application processes**: internally `non_root`; ownership is valid but not
  all four UIDs are zero.
- **Unclassified processes**: internally `unknown`; missing, invalid, or
  inconsistent UID evidence.

The agent does not derive ownership from the SSH account. It inspects each PID.
The UI labels are a policy classification; privileged ownership is not proof that
a process is a genuine OS service or that it caused the incident.

The ownership gate considers per-sample top processes and additional observed
processes meeting the diagnosis CPU threshold. If any contributing process is
Application or Unclassified, automation stops before tool gathering, model
assessment, policy proposal, and approval.

For mixed load, a busy OS process must not hide a second busy Application process.
The Application Team receives recommendations instead of the agent substituting
an OS process for the application workload. A captured idle application process
does not automatically become a high-CPU contributor merely because it exists.

This block applies at multiple boundaries:

- During diagnosis, before the graph prepares an action.
- When controls are calculated for a saved run, including older approvals.
- Before entering the approved action path.
- Inside the remote CPU executor, using a fresh scoped process list.
- Before each CPU signal, checking ownership, start-time identity, and task scope.

The internal safety checks cannot be weakened by changing visible labels or a
prompt. Application guidance is covered in section 15.

## 11. Instructions Supplied to the Agent and LLM

The phase names in the skill package are not separate autonomous models with shell
access. The actual CPU diagnosis, policy choice, and action are deterministic
Python operations. The current graph's LLM call occurs in `TicketAgentWorkflow._reason`.

### 11.1 Skill Guide, Workflow, and Tool Manifest

[nmon_monitor/skills/cpu/skill.md](nmon_monitor/skills/cpu/skill.md) defines
`cpu_troubleshooting`, its routing metadata, action catalog, and human-readable
instructions. Its frontmatter declares the Linux CPU policy and required tools.

[nmon_monitor/skills/cpu/workflow.yaml](nmon_monitor/skills/cpu/workflow.yaml)
describes `diagnose -> plan -> approve -> act -> validate` and points the attempt
ladder to `agent_policy_service`.

[nmon_monitor/skills/cpu/tools.yaml](nmon_monitor/skills/cpu/tools.yaml)
names the CPU pause/terminate executors. It is declarative documentation, not a
command queue or authorization to execute them.

The registry derives `execution_enabled` from the action kind, a registered
executor, and available tools. Currently registered tool adapters are `ssh` and
`monitoring_api`. A listed service restart, container restart, scaling, renice, or
rollback operation without a bound executor stays recommendation-only.

The entire Markdown body and the entire tool manifest are **not** automatically
sent to the model. The evidence context contains selected prompt text, workflow,
examples, action titles, validation IDs, and live/graph context.

The workflow manifest's operative data is:

```yaml
skill_id: cpu_troubleshooting
policy_id: serversense_lab:cpu
attempt_ladder_source: agent_policy_service
phases:
  - id: diagnose
    agent: diagnosis
    prompt: investigation
    section: Investigation Steps
  - id: plan
    agent: planning
    prompt: planning
    section: Decision Tree
    uses: [governed_actions, risk_assessment]
  - id: approve
    gate: human
  - id: act
    agent: remediation
    executes: policy_action
  - id: validate
    agent: validation
    section: Validation
    on_fail: retry_ladder
```

The tool manifest's operative data is:

```yaml
skill_id: cpu_troubleshooting
required_tools: [ssh, monitoring_api]
executors:
  - action_id: cpu_pause_process
    executor: temporarily_pause_high_cpu_lab_task
    bound_in: agent_policy_service
  - action_id: cpu_kill_process
    executor: terminate_high_cpu_lab_task
    bound_in: agent_policy_service
```

These examples reproduce manifest data with explanatory source comments omitted.
The actual graph has additional safety/ownership nodes, and the registered CPU
ladder also contains the third-attempt force-terminate executor. This is why the
manifest alone is not the complete runtime or permission model.

### 11.2 Exact Investigation Prompt

Source: [nmon_monitor/skills/cpu/prompts/investigation.txt](nmon_monitor/skills/cpu/prompts/investigation.txt).
The text below is reproduced with line wrapping/indentation normalized.

```text
You are the Diagnosis Agent for CPU incidents on the fixed lab host serversense_lab.

Use ONLY the supplied live three-sample telemetry and live service inventory.
Determine whether aggregate CPU, the busiest logical core, or a governed lab process
stayed at or above the policy threshold for all three samples.

Evidence requirements:
- Cite the threshold and all three decision values.
- Label whole-server and busiest-logical-CPU readings as 0-100%; label process
  CPU as percent of one logical CPU and include logical-CPU equivalents.
- Never clamp process CPU to 100% or present a combined decision value as host CPU.
- State which signal confirmed the incident: aggregate, busiest core, or process.
- Separate the observed symptom from the likely mechanism; mark the cause unknown
  when the evidence does not prove it.
- Treat a process as remediation-eligible only when PID, owner, command, executable,
  and working directory are verified and the directory is governed.
- CPU actions require verified root ownership (UID 0); non-root or unverified
  owners are observation-only. Root ownership alone does not authorize execution.
- Record the baseline service inventory and explicitly list missing evidence.

Report measured facts only. Never propose, generate, or run shell commands.
```

This prompt is procedural context for the assessment; it does not replace the
real three-sample collector or execute the investigation commands.

### 11.3 Exact Planning Prompt

Source: [nmon_monitor/skills/cpu/prompts/planning.txt](nmon_monitor/skills/cpu/prompts/planning.txt).

```text
You are the Planning Agent for CPU incidents on serversense_lab.

From the confirmed live diagnosis, live service inventory, Neo4j business context,
governed action catalog, and graph-informed risk score, explain the lowest-risk plan
for the current policy attempt. Use the policy-selected action; never substitute a
different action or target. If no verified governed process is eligible, recommend
no execution and escalation.

Only root-owned processes (UID 0) within /home/thiru/serversense_lab_tasks are eligible
for CPU signals. Never pause, resume or terminate non-root or unverified owners.
Ownership and process identity must be checked again at execution time; missing
permissions never authorize switching away from root@192.168.36.129 or automatic sudo.
Non-root or unverifiable ownership stops the workflow before proposing remediation.

Keep whole-server CPU, busiest logical CPU and process CPU readings separate.
Process CPU is a one-logical-CPU scale and can exceed 100%; include its core equivalent.

The deterministic policy engine and the human approver decide what actually runs.
Summarize: likely cause with confidence, selected plan, verified preconditions,
affected workload, blast radius, rollback, validation criteria, risk factors, and
remaining evidence gaps. Do not emit executable shell text.
```

Ordering matters: the current graph calls `reason` **before** `policy`. The prompt
mentions the selected policy and graph risk, but the model does not control their
final values. The deterministic policy node computes and appends them afterward.

### 11.4 Exact System Prompt for the Assessment Call

Source: `_reason` in [nmon_monitor/services/ticket_agent_service.py](nmon_monitor/services/ticket_agent_service.py).

```text
You are a governed server-ticket analyst. Reason only from supplied evidence. Apply the supplied skill prompts and workflow as procedural guidance. Skill examples are patterns, not evidence; never copy facts from them into the incident. Return JSON only with keys summary, likely_cause, confidence, risks, evidence_refs. Never claim an exact process or confirmed customer impact unless the evidence explicitly proves it. confidence must be 0 to 1.
```

The user-message shape is:

```text
Ticket: <incident text>
Server: <logical hostname>
Evidence: <serialized diagnosis and context>
```

The context includes the CPU skill workflow, up to three skill examples, and
investigation/planning prompt excerpts of at most **2,400 characters each**.
Supporting-skill investigation prompts are limited to **1,200 characters**.
Conversation context is limited to its last **2,000 characters**.
The combined JSON diagnosis/context string is sliced to **12,000 characters**.
That is a character bound, not a token bound, and large evidence can truncate
later context. It should not be assumed that every skill field reaches the model.

The call uses `llm_client.chat`, `temperature=0.0`, and `num_predict=300`.
The provider/model is selected by configuration such as `LLM_PROVIDER` and
`GROQ_MODEL`, `GITHUB_MODEL`, or `OLLAMA_MODEL`; the graph does not hardcode a
particular model into the CPU skill.

Expected response fields are `summary`, `likely_cause`, `confidence`, `risks`,
and `evidence_refs`. The application parses a JSON object and clamps confidence
to 0-1. It does not interpret a response as executable shell text.

If the model errors or yields no usable JSON object, deterministic fallback copy
says the evidence was gathered but model reasoning was unavailable. A stored
fallback confidence of zero is not a measured probability of root cause.

### 11.5 Context Tools Actually Selected

The default CPU incident path selects:

1. `skill_guidance`: the local CPU package and supporting guidance.
2. `neo4j_context`: mapped ownership, dependencies, runbooks/policies, and graph
   risk context when available.
3. `governed_playbook`: approved procedural guidance selected in code.

The service contains historical TimescaleDB/Qdrant branches, but the current
`_select_tools` does **not** select `timescale_analysis` or `qdrant_history` for
this default live incident path. Do not claim historical vectors diagnose the
live CPU incident. Recurrence and weekly learning separately inspect persisted runs.

Unavailable context sources are recorded as errors/unavailable context. They are
not license to fabricate missing telemetry, application ownership, or impact.

## 12. What Can Execute: The CPU Action Ladder

The baseline policy version is `2026.08.2`, with a maximum of **three attempts**.
The policy, not the LLM, selects the action ID and bounded parameters.

These are the **three currently executable agent actions**, not the full list
of possible CPU fixes. The expanded documentation lists **18 different resolution
options** in [section 25.8](#258-cpu-resolution-options-18-different-fixes).
Additional options require the responsible operator and a separate approved
change. Automated execution requires a registered, tested executor.

Baseline attempt 1:

- Executor: `temporarily_pause_high_cpu_lab_task`.
- Candidate process CPU: at least 20% of one logical CPU.
- Action: `SIGSTOP`, wait 5 seconds, then attempt `SIGCONT`.
- Risk: low; rollback is the bounded resume attempt.

Baseline attempt 2:

- Executor: `terminate_high_cpu_lab_task`.
- Candidate process CPU: at least 15%.
- Action: `SIGTERM`.
- Risk: medium; restarting the task requires its approved workload definition.

Baseline attempt 3:

- Executor: `force_terminate_high_cpu_lab_task`.
- Candidate process CPU: at least 10%.
- Action: `SIGKILL`.
- Risk: high; terminated process memory/state cannot be restored.

The allowed CPU process threshold range is **5-50%**. The allowed pause range is
**3-30 seconds**. Approved learning may change values within bounds or promote
SIGTERM to attempt 1; SIGKILL must remain attempt 3. Pending proposals change nothing.

### 12.1 What the Remote Executor Actually Runs

`execute_serversense_lab_remediation` validates metric, attempt, action ID, and
parameter mapping before sending `_REMOTE_POLICY_ACTION_SCRIPT` through Paramiko.

Illustrative transport shape, not a manual remediation instruction:

```text
python3 - cpu 1 '{"action_id":"temporarily_pause_high_cpu_lab_task","parameters":{"pause_seconds":5,"process_cpu_threshold_pct":20.0}}'
```

The fixed remote Python script arrives separately on standard input. Arguments
are shell-quoted by the transport. The script rejects unknown metrics, attempts,
action IDs, nonnumeric parameters, and parameters outside the governed bounds.

For CPU execution, it obtains a fresh scoped process list with:

```bash
ps -e -o pid=,pcpu=,pmem=,comm=
```

It inspects each candidate's `/proc/<pid>/status`, `/proc/<pid>/stat`, and
`/proc/<pid>/cwd`, excluding PID 1, the script itself, and its parent.

An Application or Unclassified scoped process at or above **80%** in that fresh
list blocks **all** CPU action in that invocation. Otherwise, the executor selects
the highest-CPU eligible OS-classified process meeting the action threshold.

The executor's `ps` CPU figure is a different measurement from the short-interval
diagnosis counter reading. The executor selects from fresh live candidates; the
PID shown during diagnosis is not automatically a permanently bound target for
every later attempt.

### 12.2 Signals Are Sent by Python, Not Generated Shell

Actual CPU signalling uses:

```text
os.pidfd_open(pid)
root_cpu_identity(pid)        # validate UID evidence, cwd and start-time identity
signal.pidfd_send_signal(descriptor, selected_signal)
os.close(descriptor)
```

The remote host must support `pidfd_open` and `pidfd_send_signal`. No unsafe
numeric-PID signal fallback is used for CPU actions. The live identity is checked
before every CPU signal, including automatic resume.

The pause sequence is a `try/finally` resume attempt. It is not a guarantee that
a process resumes if it disappears, changes identity/classification, or loses
required signalling permissions. A partial action/error is retained in the result.

The wrapper rejects a returned logical hostname, metric, attempt, or action that
does not match the requested governed action. The result records `executed`,
selected PID/action, parameters, and any reason/error; it does not by itself
establish recovery.

### 12.3 Commands in the Skill Guide Are Not Automatically Executed

The Markdown lists operator investigation examples such as:

```bash
top -bn1
mpstat 1 5
sar -u 1 5
vmstat 1 5
cat /proc/loadavg
ps -eo pid,ppid,user,%cpu,%mem,cmd --sort=-%cpu
ps -fp <PID>
pstree -p <PID>
readlink -f /proc/<PID>/exe
readlink -f /proc/<PID>/cwd
```

Those are guidance examples, not commands scraped from Markdown and executed by
the agent. The actual automated collectors and executor are the fixed Python
scripts described above. The CPU path does not automatically renice a process,
restart a service/container, scale Kubernetes, restart a VM, or run an application
profiler.

## 13. Human Approval and Execution Bookkeeping

An eligible investigation ends with `awaiting_approval`. It has already stored
the diagnosis, proposed action, risk, rollback instructions, and service checks.
The browser may show **Approve & execute** and **Reject** only when the current
server-side controls permit approval.

The approval function:

1. Looks up the run by `run_id` and the authenticated owning user.
2. Locks that database row in a transaction.
3. Recalculates whether manual review is required; a stale approval button cannot
   override an ownership block.
4. Requires the run still to be `awaiting_approval`.
5. Stores `approve` or `reject`, the operator, time, attempt, and comment.
6. Records `approved` or `rejected` status and appends the decision audit.

Approval comments are limited to 500 characters. Rejecting does not invoke the
execution graph. Approving causes the decision API to invoke the separate execution
graph, not to send model-generated text to the host.

Before execution, the wrapper requires the expected logical hostname and SSH
target. It acquires the Django-cache lock
`ticket_agent_execution_lock:serversense_lab` with a 180-second timeout.
The execution graph checks saved contributor eligibility and protected services
before reaching the remote action script.

The action result is appended to `attempt_history`, together with the policy used
for that attempt. Validation is then attached to the same history entry.
Execution-time Application load sets `blocked_by_process_owner`, merges the new
observations into the diagnosis, disables approval/execution, and routes straight
to manual escalation instead of validation or another approval.

Other action errors or an `executed: false` no-op are recorded and can still be
followed by recovery validation. A result is not called resolved merely because
the SSH command exited successfully or because a signal was sent.

The queue's worker lease lives in the database; the remediation lock lives in the
configured Django cache. They are different safeguards. Do not assume a process-local
cache provides a distributed lock across multiple application processes. Shared
deployment locking and timeout behavior need review before production scaling.

## 14. Post-Action Validation, Retry, and Escalation

`validate_serversense_lab` obtains three new CPU snapshots, again with 15-second
waits between samples. It uses the diagnosis threshold rather than a value invented
by the model. It then runs the three-sample post-action service gate.

The successful recovery test is:

```text
metric_healthy = all(three new decision_cpu values < diagnosis_threshold)
services_healthy = no protected service confirmed missing across the gate
healthy = metric_healthy AND services_healthy
```

The CPU threshold comparison is strictly **below 80%** for the baseline diagnosis.
Separate server/core/process values remain available in validation and the report.

Routing after validation:

- Both checks pass: `resolved`.
- Protected services fail, including an unavailable validation result:
  `escalated`; no further automated retry.
- CPU is still high, services pass, and attempt is less than 3: increment attempt,
  select the next policy, repeat the pre-approval service gate, and return to
  `awaiting_approval`.
- CPU is still high at attempt 3: `escalated`.

Prior approval fields are cleared when fresh approval is needed. One approval
does not authorize the entire ladder. A service-gate block before action produces
`failed` with its recorded safety reason, rather than executing anyway.

The declared rollback for pause is the bounded resume attempt. Termination rollback
means a human may restart the approved workload if required; there is no general
automatic recreation of terminated process state.

## 15. Application Team Recommendations and Handoff

An Application/unclassified contributor prevents remediation, but it does not
leave the user with only a notification. The handoff response calls
`build_cpu_handoff_recommendations` from
[nmon_monitor/services/cpu_recommendation_service.py](nmon_monitor/services/cpu_recommendation_service.py).

The builder:

1. Requires a confirmed CPU incident.
2. Uses captured process observations and contributing processes, preferring the
   Application/unclassified contributor rather than a busier OS process.
3. Matches a runtime using its observed executable, command, or command-line
   executable. A ticket merely saying "Python" is not sufficient evidence.
4. Loads the local knowledge base and chooses Python-specific or generic guidance.
5. Returns incident evidence, matched article IDs, recommended investigation steps,
   the reason each step applies, evidence to collect, and verification criteria.

The knowledge base is
[nmon_monitor/skills/cpu/recommendations.json](nmon_monitor/skills/cpu/recommendations.json),
version `2026.09.22`. Python recognition includes supported Python/PyPy runtime
names and `gunicorn`, `uvicorn`, or `celery` names matched by its profile pattern.

### 15.1 Python Knowledge-Base Articles

`KB-CPU-PYTHON` supplies four recommendations:

- **PY-CPU-01 - Identify the Python workload and its owner.** Map the recorded PID,
  executable, and working directory to the application, script, worker, or service.
  Confirm its parent and whether requests, a scheduler, or a deployment start it.
  Collect the entry point, team, parent, and confirmed job/service mapping.
- **PY-CPU-02 - Capture a short Python CPU profile.** Only with application-owner
  authorization, use an approved sampling profiler such as `py-spy`. Recheck PID
  identity, assess overhead, and avoid local variables or secrets. Collect
  timestamped hot functions/stacks and the concurrent workload.
- **PY-CPU-03 - Compare CPU pressure with workload and recent changes.** Align the
  incident with requests, queue depth, scheduled work, deployments, and logs.
  Distinguish expected computation from a supported regression or retry pattern.
- **PY-CPU-04 - Choose a profile-backed application change.** The Application Team
  evaluates hot code, unnecessary work, retry limits, and batch concurrency.
  More threads/workers are not automatically a fix; consider the GIL, native
  extensions, capacity, and actual evidence. Restarting, scaling, terminating, or
  changing configuration needs owner approval and a rollback plan.

These are recommendations to the Application Team, not commands the CPU Agent
has already executed. It does not install a profiler or profile the process.

### 15.2 Generic or Unavailable Guidance

If the runtime cannot be identified as Python, `KB-CPU-APPLICATION` returns
`APP-CPU-01` for identity confirmation and `APP-CPU-02` for workload correlation
and an authorized runtime-appropriate profile.

Missing CPU values remain missing; they are not invented. If the knowledge-base
file is unreadable or invalid, the response marks recommendations unavailable
and keeps the manual-review block in place.

The default verification guidance is to collect three fresh server/core/process
samples after an owner-approved change, check protected services and application
health, compare against the incident threshold, and use the owner's rollback plan
if health regresses. The observed process remains a suspected contributor, not
a proven initiating cause.

### 15.3 Inline Controls and Recorded Comments

[templates/incidents.html](templates/incidents.html) displays recommendations
inline, below the workflow; there is no Application handoff modal. It shows
process classification, identity/evidence, knowledge-base references, investigation
steps, expandable "Why this applies" details, and a comments form.

For this branch:

- Approval and reject/execution controls are unavailable.
- The operator can save nonempty handoff comments, up to 2,000 characters.
- The owner-only handoff endpoint records the author, timestamp, comments, and
  decision audit; recommendations are retained.
- The run is recorded as `escalated` with execution disabled and
  `external_delivery: false`.
- A linked local ticket displays manual review/Application Team assignment from
  its run state. This is not an update to an external ServiceNow ticket.

### 15.4 Mail and Manual-Queue Animation

Below the comments, an ownership-blocked run can display the **Preview** sequence:

```text
Sending incident email...
Mail sent successfully with all incident details.
Moving ticket to the manual queue...
Ticket moved to the manual queue.
```

The first completion step occurs after about 1.2 seconds, and the sequence completes
at about 2.4 seconds. Reduced-motion mode displays the completed state immediately.
The browser tracks playback per run during the current page session so refresh
polling does not repeatedly restart it; reloading the page creates new browser state.

**This sequence is simulated.** It makes no mail-delivery or external reassignment
call. The displayed simulation notice and `external_delivery: false` must not be
interpreted as evidence of a real email or queue-transfer operation.

## 16. Risk and Recurring-Process Advisory

These are attached by the deterministic `policy` node when the investigation reaches
it. An early Application ownership block stops before that node; the inline local
recommendation path does not depend on running model planning or this policy node.

### 16.1 Graph-Informed Risk

[nmon_monitor/services/agent_risk_service.py](nmon_monitor/services/agent_risk_service.py)
uses mapped context and the clock, not LLM-selected risk scores.

Baseline weights:

- Production host: 40.
- Tier-1/business-critical workload: 40.
- Active incident: 25.
- Recent deployment: 20.
- Business hours: 15; Monday-Friday, 09:00 to before 18:00 in the local clock.

Triggered weights are added and capped at 100. Levels are low below 20, medium
from 20, high from 45, and critical from 70. Production/Tier-1 factors require
mandatory approval; approved learned configuration can make additional factors
mandatory within its validation limits. All CPU actions still require human
approval even at low risk.

The graph risk score and the action's low/medium/high signal risk are distinct.
Mapped business impact is context, not automatically confirmed customer harm.

### 16.2 Seven-Day Recurrence

[nmon_monitor/services/recurring_cause_service.py](nmon_monitor/services/recurring_cause_service.py)
examines prior CPU runs in a seven-day creation-time window. It includes statuses
`resolved`, `escalated`, and `rejected`, excluding the current run. An unfinished
investigation or `no_issue` is not counted as a completed incident match.

Matching uses:

- Command plus working directory: weak match; evidence strength 60%.
- Command, directory, and executable: stronger match; evidence strength 80%.
- Command, directory, executable, and normalized command-line signature:
  strongest match; evidence strength 95%.

PID and displayed owner are informational, not equality requirements in the
recurrence matcher. A reused PID is not evidence of recurring cause. Ownership
classification is enforced separately.

At least **two strong prior matches** or **three total prior matches** trigger the
advisory. Smaller nonzero counts can show a **Recurrence watch** with an expandable
timeline. Synthetic and non-demo match counts/outcomes/timelines are returned
separately; the advisory is context and does not authorize action.

Recommendations are to investigate startup, scheduler, application code, workload
configuration, and recent changes before repeating containment. Recurrence is
evidence of repetition, not proof of root cause.

Do not confuse CPU utilization, model reasoning confidence, recurrence identity
evidence strength, and learning-proposal confidence. They measure different things.

## 17. Resolution Report and PDF

The final resolved event advertises a report URL and PDF URL. The incident UI loads
the detailed report after verified recovery and offers PDF download and printing.

[nmon_monitor/services/incident_report_service.py](nmon_monitor/services/incident_report_service.py)
builds the report deterministically from persisted run evidence, without another
LLM call. It includes:

- Incident/run identity, target, metric, timestamps, and run duration.
- Outcome and why recovery was considered verified.
- A qualified cause assessment and observed contributor, never causal certainty
  manufactured from a model hypothesis.
- Before/after server, busiest-CPU, and one-CPU-basis process readings.
- Each attempt's policy, parameters, action result, approval, and validation.
- Protected service baseline, transient exclusions, and service-gate sequence.
- Operator approval audit and policy-learning provenance.
- Recurrence context and evidence disclaimers.

For older runs, available stored CPU arrays/snapshots supply missing breakdowns;
absent component evidence is labeled not recorded, rather than recalculated from
fictional telemetry. An unavailable-reasoning fallback is not displayed as a
meaningful measured 0% confidence in the report.

JSON/PDF endpoints require authentication and run ownership. They return a conflict
when the run is not `resolved`; a manual handoff is not falsely treated as resolved.
Responses are private/no-store. The PDF is generated in memory using ReportLab.

Stopping CPU pressure is containment/recovery evidence. Establishing the initiating
root cause may still require application profiling, logs, deployment history, or
owner investigation.

## 18. Weekly Policy Learning and Its Approval Boundary

The UI calls this offline RL. The implementation is a bounded, reward-based
historical-cohort optimizer, not neural-policy training, online exploration, or
fine-tuning the LLM. It proposes configuration changes; it does not rewrite code.

Source:
[nmon_monitor/services/agent_learning_service.py](nmon_monitor/services/agent_learning_service.py).

### 18.1 Evidence and Reward

The default window is seven days and the minimum is **20 comparable attempt records
per cohort**, grouped by metric, action ID, and attempt. The generator selects run
records by `updated_at` within the window; it is not the same query as recurrence.
One ticket can contribute more than one attempt record.

Normal analysis excludes tagged synthetic runs/feedback. Demo analysis uses its
specific synthetic dataset, with snapshot metadata identifying that dataset.
Records with no usable metric/action information do not become a comparable cohort.

Reward components include:

- Validated resolution: +1.0 when validation is healthy.
- Service safety: -2.0 for a confirmed regression; otherwise +0.4.
- Attempt efficiency: starts at +0.3, decreases by 0.2 per later attempt, floor -0.4.
- Final escalation: -1.0.
- An explicitly unexecuted action: -0.2.
- Final operator feedback: +0.4 per positive rating and -0.6 per negative rating.
- Runtime penalty: `min(duration_seconds / 3600, 0.25)` on the final attempt.
- Cost penalty: capped at 0.25 on the final attempt when estimated cost is available.

Run duration is based on stored creation/update timestamps and can include review
waiting; it is not automatically a benchmark of pure command execution time.

### 18.2 Which Changes Are Proposed

Eligible cohorts can propose conservative bounded parameter changes when service
regression exceeds 5%, or effectiveness changes when resolution is below 60% and
there is no service regression. Numeric changes use a 10% adjustment and the
governed parameter bounds.

Promoting CPU SIGTERM to attempt 1 requires comparable pause and SIGTERM cohorts,
enough evidence in both, pause resolution below 50%, promoted-action service
regression at most 2%, and average reward at least 0.25 higher. SIGKILL remains
the third attempt.

Risk-factor weights and approval strictness can also change under supported
negative-outcome rates. Production/Tier-1 weights and approval floors cannot be
relaxed below the safety baseline.

Shadow evaluation verifies allowlisted actions, bounded parameters, monotonic
action risk, required evidence support, and human/production approval floors.
It reports `historical_cohort_replay` and explicitly does **not** claim a measured
counterfactual reward or predicted success probability for the untried policy.

Proposal confidence scores sample support, cohort coverage, and feedback coverage,
with a 95% cap. It means evidence quality, not "this change will succeed with this
probability."

### 18.3 Pending, Approval, Activation, and Rollback

A generated proposal remains `pending`. A current pending proposal is reused
instead of accumulating duplicate proposals. Overlapping evidence cannot repeatedly
apply already-consumed changes from the active proposal's window.

An authorized SRE/admin reviews the diff and shadow result, then approves or rejects.
Approval validates configuration again, deactivates the old version, creates the
new active version, records reviewer/comment/time, and clears policy cache on commit.
Future policy selection uses the active configuration; an existing proposal is
not retroactively rewritten.

Rollback reactivates a stored validated configuration, deactivates the current
version, and records its lifecycle/audit. Policy versions and audited proposals
must not be destroyed during demo cleanup.

The ticket poller does not schedule weekly policy learning automatically. Run the
learning command or use the admin page; a periodic scheduler would be a separate
deployment configuration.

```bash
python manage.py learn_agent_policy --days 7 --min-runs 20
```

Optional creator attribution:

```bash
python manage.py learn_agent_policy --days 7 --min-runs 20 --created-by <admin-username>
```

Review at `http://127.0.0.1:8080/agent-learning/`. Generating a proposal is not approval.

### 18.4 Synthetic Learning Rehearsal

The admin page's preparation action and this command create synthetic learning
evidence and a pending proposal; they do not approve it:

```bash
python manage.py seed_agent_learning_demo --runs-per-scenario 20 --run-learning
```

With this count, the dataset has 80 synthetic incidents and 100 attempt records
because each CPU scenario has two attempts. Confidence/change count comes from
the actual generated proposal; it is not a hardcoded production achievement.

**Approving a demo proposal activates a real configuration for subsequent agent
runs.** Only do this in an isolated rehearsal, then roll back before cleanup.

```bash
python manage.py seed_agent_learning_demo --cleanup
```

Cleanup removes disposable synthetic incidents, feedback, tagged snapshots, and
unversioned proposals while retaining audited policy versions. It refuses cleanup
while a demo-derived policy is active.

## 19. What Is Stored and What Each Status Means

Persistence is defined in
[nmon_monitor/managed_models.py](nmon_monitor/managed_models.py).

`DemoCpuTicket` holds the submission, priority, fixed host, claim/completion times,
intake status, work notes, worker token, and one-to-one link to `TicketAgentRun`.
Its `INC-DEMO-000001`-style number is computed from the database ID; `number` is
not a column to request in an ORM `.values()` projection.

`CpuTicketPoller` holds the worker owner token, heartbeat, lease expiry, and active
ticket. `TicketAgentRun` holds the incident text, owner/session, status, full JSON
state, proposed action, and decision audit fields.

Important run-state fields include `diagnosis`, `service_inventory`, `context`,
`evidence`, `plan`, `reasoning`, `policy`, `proposed_action`, `execution`,
`validation`, `attempt_history`, `service_gate_history`, `decisions`, `errors`,
`escalation`, and saved `manual_handoff`.

Run statuses:

- `running`: investigation has not yet reached a terminal review state.
- `awaiting_approval`: eligible proposed action needs a human decision.
- `approved`: the decision is recorded and the execution path is reserved/running;
  this status alone is not proof that an action executed.
- `rejected`: operator declined the proposal; no execution from that decision.
- `no_issue`: three samples did not confirm a sustained issue.
- `failed`: diagnosis or a safety/execution workflow check stopped the run.
- `escalated`: human/Application Team review is needed.
- `resolved`: CPU and protected-service recovery were verified.

Ticket intake separately uses `queued`, `investigating`, `complete`, and `failed`.
**Investigation complete is not the same as incident resolved.** A complete intake
can be awaiting approval or require manual review. The ticket payload derives its
visible status and assignment group from the linked run; `manual_review` is a
presentation state, not a new `TicketAgentRun.STATUS_CHOICES` value.

Learning stores use `AgentPerformanceSnapshot`, `AgentPolicyProposal`, and
`AgentPolicyVersion`. Operator outcome feedback is kept in `OperatorFeedback`.

## 20. API and Page Reference

Routes are defined in [nmon_monitor/urls.py](nmon_monitor/urls.py), implemented in
[nmon_monitor/views.py](nmon_monitor/views.py).

- `GET /tickets/`: local ticket workbench.
- `GET /incidents/`: live incident workspace; a linked ticket uses
  `/incidents/?ticket=<ticket-id>` to open its existing run.
- `GET /agent-learning/`: authorized policy-governance workspace.
- `GET /api/cpu-tickets/`: current user's tickets and poller state.
- `POST /api/cpu-tickets/`: queue a CPU ticket with summary, description, priority,
  and optional idempotent submission UUID; does not invoke remediation.
- `GET /api/cpu-tickets/<ticket-id>/`: owner-only ticket/run progress and work notes.
- `POST /api/incidents/start/`: direct synchronous investigation.
- `POST /api/incidents/start/stream/`: direct investigation with SSE progress.
- `POST /api/chatbot/agent/decision/`: record decision and execute an approved action.
- `POST /api/chatbot/agent/decision/stream/`: the same approved execution with SSE.
- `GET /api/incidents/<run-id>/handoff/`: current controls and manual-review evidence.
- `POST /api/incidents/<run-id>/handoff/`: record comments without approving action.
- `GET /api/incidents/<run-id>/report/`: resolved-only owner JSON report.
- `GET /api/incidents/<run-id>/report/pdf/`: resolved-only owner PDF report.
- `GET /api/agent-learning/weekly/`: authorized review of policy evidence and versions.
- `POST /api/agent-learning/weekly/`: generate/reuse a pending learning proposal.
- `POST /api/agent-learning/demo/`: explicit synthetic prepare/reset operation.
- `POST /api/agent-learning/proposals/<proposal-id>/decision/`: approve/reject a policy.
- `POST /api/agent-learning/policies/<version>/rollback/`: reactivate a prior version.

Use the UI with an authenticated authorized account. Session-authenticated ticket
creation includes CSRF protection. Run actions, comments, and reports are scoped
to the authenticated owning user; knowing a run ID does not grant access.

Direct SSE phases include classification, diagnosis, baseline samples, evidence
receipts, plan, assessment, policy, safety, approval readiness, and final state.
Approved execution emits service-check, action, validation, and final events,
including actual sample callbacks. The ticket worker stores corresponding events
as work notes instead of asking the browser to trigger investigation.

The Live Evidence Console displays measured samples, observed process identity,
evidence receipts, phase status, and an approval/manual-review boundary. These
events describe what completed; they are not hidden chain-of-thought or a promise
that the agent has found a proven cause.

## 21. Three End-to-End Examples

### 21.1 Application Python CPU Incident

1. Submit "Sustained high CPU on serversense_lab" to the ticket queue.
2. The worker claims it once and collects the three samples and service baseline.
3. Evidence identifies a contributing Application Python process.
4. The graph stops before model planning and action approval.
5. The page shows separate OS/Application groups and Python knowledge-base advice.
6. The operator records handoff comments; no process signal is sent.
7. A Preview may show simulated email/queue completion, but external delivery remains false.

If a busy OS process also exists, the busy Application contributor still prevents
the executor substituting the OS process for that application incident.

### 21.2 Eligible OS CPU Incident

1. Three live samples confirm the CPU threshold and eligible OS contributors.
2. The agent gathers evidence, prepares a plan/assessment, selects the policy,
   adds graph risk and recurrence context, and passes the pre-approval gate.
3. The operator reviews and approves the particular attempt.
4. Process eligibility and services are checked again; the fixed remote action runs.
5. Three validation samples and service checks pass: the run becomes resolved
   and the closure report is available.
6. If CPU does not recover but services remain safe, the next attempt waits for
   a fresh decision. Service regression or three failed attempts ends automation.

### 21.3 Alert Text Without a Live Breach

1. A dummy alert can be submitted without creating actual CPU load.
2. The collector still measures the real host.
3. If the three-sample threshold is not sustained, the result is `no_issue`.
4. The model or ticket wording cannot override that result into a real incident.

## 22. Manual Testing and Troubleshooting

### 22.1 Test Safely

- Use a disposable lab workload, not an unapproved production service.
- For Application recommendations, start the test workload as its ordinary
  application account inside the governed task directory, not accidentally from
  a root shell.
- For OS remediation, remember that approving can pause or terminate a real
  eligible lab process. Do not approve just to preview an animation.
- Test a fresh ticket/run after changing code; the persisted history of an old run
  is not automatically regenerated.
- Keep the web server and polling worker running in separate terminals.
- Confirm **Worker online** on the ticket page before expecting automatic pickup.

Run the affected test modules in the local environment:

```bash
python manage.py check
python manage.py test nmon_monitor.tests.test_cpu_ticket_queue nmon_monitor.tests.test_serversense_lab_service nmon_monitor.tests.test_ticket_agent_service nmon_monitor.tests.test_agent_policy_service nmon_monitor.tests.test_incident_report_service nmon_monitor.tests.test_recurring_cause_service nmon_monitor.tests.test_agent_learning_service nmon_monitor.tests.test_seed_agent_learning_demo --keepdb --noinput
```

These tests use their test database and mocked collectors/actions for the safety
scenarios. They are not permission to invoke an approved live remediation run.

### 22.2 Ticket Remains Queued

Check whether `poll_cpu_tickets` is running, its heartbeat/lease is valid, another
ticket is investigating, or a recent approved run occupies the 180-second intake
reservation. A web-server restart does not restart an independent polling worker.
Old approvals outside the reservation no longer hold intake indefinitely.

A worker restarted after an interrupted investigation marks the stranded ticket
failed for manual review. Do not repeatedly create duplicate investigations to
hide an unknown prior execution state.

### 22.3 Diagnosis Takes Longer Than Five Seconds

This is expected: 5 seconds is the ticket polling interval. CPU diagnosis has
two 15-second waits, three collector calls, then baseline service collection with
two 5-second waits. Graph lookups, model assessment, and pre-approval safety checks
can add more time.

### 22.4 Root Authentication Fails

Verify the dedicated key is authorized for the target's root account, the private
key and known-hosts file exist locally, and the trusted host fingerprint matches.
Use the read-only SSH identity command in section 7. Never disable host-key checks,
paste private keys/passwords into this guide, or add a fallback application login
to make the test pass.

### 22.5 Application Shows an Approval Button

Start a fresh run on a restarted web/worker process. Inspect the complete captured
process groups and current server-side handoff controls, not only the single
busiest process. Saved-state and execution-time blocks both matter. Do not click
an apparently stale approval control to test whether the process is protected.

### 22.6 Model Reasoning Is Unavailable

The provider may be unreachable, rate-limited, misconfigured, or return unusable
JSON. The assessment uses an explicit unavailable fallback; this does not mean
live telemetry or deterministic policy suddenly came from the model.
An Application handoff normally ends before this LLM call anyway.

### 22.7 CPU Is Above 100%

Look at which scale is displayed. A process can consume more than one logical
CPU; server and busiest-CPU percentages are separate. Process-counter timing uses
its own elapsed interval. Do not cap a valid process value to make the UI look normal.

### 22.8 Python Recommendations Are Missing

Check confirmed incident state, captured executable/command identity, and the
knowledge-base file. Unknown runtime receives generic recommendations, while an
unreadable/invalid knowledge base returns unavailable guidance without enabling
automation. Profile suggestions are not evidence that profiling already occurred.

### 22.9 Mail or External Queue Update Did Not Arrive

The current completion animation is a browser preview. No live mail or ServiceNow
delivery adapter is connected. A saved local comment or preview checkmark is not
an external delivery receipt.

### 22.10 No vCenter Operation Occurs

This CPU path uses guest Linux SSH and local Django tickets. It does not call
vCenter, VMware Workstation `vmrun`, or `vmrest`. VM-level operations would need
separate governed adapters and permissions; installing Workstation is not vCenter.

## 23. How to Change the Agent Instructions Correctly

- To change investigation/assessment guidance, edit the investigation and planning
  prompt files reproduced in section 11.
- To change the readable skill catalog or procedure, edit the CPU skill Markdown.
  The code still decides which listed actions are executable.
- To change Application Team advice, edit the local recommendations JSON, including
  profile match rules, article IDs, actions, evidence requirements, and cautions.
- To change actual numeric policy behavior, modify and test the deterministic policy
  implementation or submit a supported learning proposal; editing prompt prose is
  not an authorization bypass.
- To add a real command, register a suitable tool/executor and implement its
  scope/parameter validation, approval, service gates, results, and tests. Adding
  a name to the tool manifest is insufficient.
- To add real email or ticket reassignment, connect a delivery adapter with recipient
  configuration, failure handling, audit, and delivery evidence. Do not simply
  remove the preview disclosure.

The skill registry and recommendation knowledge base are cached in-process.
Restart the web server and the separate polling worker after editing these assets
so both use the new content. A browser refresh alone does not clear worker caches.
If using the development server with `--noreload`, Python edits also require a restart.

Keep the guide synchronized with the source when thresholds, prompts, host scope,
API routes, or executed actions change. The guide is a reference, not a runtime
system prompt.

## 24. Final Operational Checklist

1. Authorized ticket exists and is claimed only once.
2. Live three-sample CPU evidence and stable-service baseline are collected.
3. All contributing process groups, not just the busiest PID, are considered.
4. Application/unclassified contributors get recommendations and manual comments.
5. Eligible OS work gets a deterministic policy, reviewable evidence, and a human gate.
6. Only the allowlisted fixed-script action can execute, with live identity/scope checks.
7. Recovery requires new CPU evidence and protected-service health.
8. Retries require fresh approval; unsafe/exhausted runs stop.
9. Persisted history supports reports, recurrence, and bounded offline policy proposals.
10. Simulated delivery is never represented as real external delivery.

## 25. Expanded Resolution Playbook

### 25.1 Planning Objectives

Maintain **24 workflow/safety steps** and **18 distinct resolution options**.
For each CPU incident, examine the current situation, select the best supported
resolution option and its required workflow steps, explain the choice, obtain
the required approval, and validate the outcome after acting.

**Do not run all 24 steps blindly.** A plan is an ordered subset of relevant
steps. Evidence collection and safety checks come first; situation-specific
review comes next; an approved action comes before validation. Recommendations
and manual handoff are valid plans when automation is not permitted.

The playbook defines planning criteria. Execution permissions are governed by
sections 2 and 12. Service restarts, application changes, infrastructure scaling,
profiling, and external notifications require their own authorization and
supported execution interfaces.

### 25.2 Catalog: 24 Workflow and Safety Steps

#### S01. Verify the Incident and Target

- Confirm the ticket, incident owner, metric, and logical host.
- The supported target remains `serversense_lab`; reject an unknown or different
  target rather than substituting a host.
- Output: verified incident scope, or a stop reason.

#### S02. Collect Three Live CPU Samples

- Collect three fresh observations using the diagnosis procedure in section 8.
- Keep timestamps and collection errors; do not replace live readings with an
  example, historical vector match, or LLM estimate.
- Output: the three observations and their provenance.

#### S03. Compare Server, Core, and Process CPU Separately

- Compare aggregate server CPU, busiest logical CPU, and scoped process CPU.
- Process CPU can exceed 100%; do not clamp it to the server's percentage scale.
- Output: whether the observed pressure is host-wide, concentrated on a logical
  CPU, concentrated in a process, or not yet attributable.

#### S04. Confirm Sustained Pressure

- Use the existing three-sample, 80% decision rule in section 8.
- Distinguish a confirmed incident from an isolated spike or failed collection.
- Output: confirmed issue, no sustained issue, or insufficient evidence.

#### S05. Verify Process Identity

- Inspect PID, start time, numeric ownership, executable, command line, and
  working directory where captured.
- Treat PID reuse, disappearing processes, and missing identity as evidence
  gaps, not proof that the original process remains safe to target.
- Output: verified identities and explicitly missing fields.

#### S06. Classify Every Contributing Process

- Consider all contributing OS, Application, and Unclassified processes, not
  only the single busiest PID.
- A busy OS-classified process must not hide another busy Application process.
- Output: complete contributor groups and their execution restrictions.

#### S07. Check the Governed Workload Scope

- Confirm the candidate is inside `/home/thiru/serversense_lab_tasks`.
- Root SSH, a familiar executable name, or a high CPU reading is not sufficient
  permission to signal an out-of-scope process.
- Output: eligible scoped candidates, or a manual-review reason.

#### S08. Establish the Stable-Service Baseline

- Collect the three service inventories described in section 9.
- Protect the stable intersection, rather than treating a transient service as
  a permanently protected service.
- Output: baseline services, collection evidence, and transient exclusions.

#### S09. Check Protected-Service Health

- Compare current inventories with the protected baseline before proposing or
  executing a CPU action and after an action.
- Missing protected services block further automated CPU remediation.
- Output: service gate result with the missing services, if any.

#### S10. Map the Workload, Owner, and Startup Source

- Identify the workload and responsible team from verified evidence and
  available ownership context.
- Ask the owner to confirm its approved startup source and business purpose
  when the collector cannot establish them.
- Output: owner-aware recommendations, not an invented application identity.

#### S11. Review Dependencies and Business Risk

- Consider mapped dependencies, criticality, production context, active
  incidents, and business hours where available.
- Missing context is unknown risk, not evidence of low risk.
- Output: impact considerations, constraints, and the required reviewer.

#### S12. Review Recent Deployment Evidence

- Compare available deployment timing with the incident's observations.
- Correlation alone does not prove that a deployment caused the CPU increase.
- Output: owner review or a rollback recommendation when supported; no
  automatic deployment rollback.

#### S13. Review Recurrence

- Inspect comparable completed incidents using the evidence rules in section 16.
- Keep real and synthetic records separate, and avoid matching on PID alone.
- Output: a recurrence advisory and a reason to investigate the workload's
  startup or scheduled behavior, not a proven root cause.

#### S14. Recommend Runtime-Specific Profiling

- For an Application or unclear workload, recommend a short, owner-authorized
  profile appropriate to the observed runtime.
- Use the existing knowledge-base guidance, including Python-specific advice
  only when the runtime evidence supports it.
- Output: profiling recommendations and evidence requirements. The current
  agent does not automatically run a profiler or collect secrets/local variables.

#### S15. Identify the Permitted Policy Action

- Read the active approved policy and the current attempt number.
- Preserve allowed actions, parameter bounds, process scope, and the maximum
  of three attempts.
- Output: the action the policy permits, or no executable action. The model
  cannot invent an alternative command or bypass the attempt ladder.

#### S16. Compare Candidate Plans and Select the Best Match

- Apply the selection order in section 25.3 to the actual evidence.
- Choose an applicable subset of steps, explain the choice, and record why
  plausible alternatives are unsuitable or prohibited.
- Output: selected plan, selected step IDs, evidence, constraints, and reasons.

#### S17. Request Fresh Human Approval

- Present the action, target constraints, parameters, risk, rollback limitations,
  and validation criteria before an executable attempt.
- A previous approval does not authorize a different plan or another attempt.
- Output: recorded approval, rejection, or pending decision. No action runs while
  approval is pending.

#### S18. Recheck Immediately Before Action

- Recheck process ownership, identity, directory scope, and protected services.
- Stop if the evidence changed or Application/Unclassified contributors make
  automated remediation ineligible.
- Output: a current safety decision, not reliance on an old screenshot or sample.

#### S19. Pause and Resume an Eligible OS-Classified Lab Process

- Use the existing bounded pause executor only when permitted by the approved
  policy, eligibility checks, and human decision.
- The baseline pause is 5 seconds; approved policy values remain bounded.
- Output: actual action result, including the resume attempt and any partial
  failure. A pause is containment, not a durable root-cause fix.

#### S20. Gracefully Terminate an Eligible Lab Process

- Use the existing SIGTERM executor only at a permitted policy attempt, after
  fresh approval and safety checks.
- Record the action result; do not assume termination or recovery from an
  approval record alone.
- Output: actual SIGTERM result and subsequent validation evidence.

#### S21. Consider Final Governed Force Termination

- SIGKILL is a high-risk final-attempt option, not a default choice for a severe
  CPU number.
- As a planning criterion, require evidence that the permitted
  SIGTERM attempt actually executed and failed to restore health, with services
  still healthy and a currently eligible target.
- Output: a freshly approved final action or manual escalation. The current
  executor selects fresh eligible candidates; the diagnostic PID is not
  permanently bound across attempts.

#### S22. Validate CPU and Protected Services

- Collect three new CPU observations and the post-action service checks.
- Require both CPU recovery and protected-service health; a command exit status
  or lower process CPU by itself is not incident resolution.
- Output: healthy, still unhealthy, service regression, or validation failure.

#### S23. Replan a Retry or Hand Off Safely

- When replanning, use fresh validation evidence, the actual prior
  execution result, the remaining attempts, and the latest process contributors.
- Do not escalate the signal after an unexecuted action, unavailable validation,
  service regression, or a newly ineligible contributor.
- Output: a new plan requiring fresh approval, or manual escalation with owner
  recommendations and recorded reasons.

#### S24. Close With Evidence or Preserve the Escalation Record

- For verified recovery, record before/after measurements, the chosen plan,
  approvals, actions, validation, and applicable recurrence evidence.
- For an unresolved incident, retain the history and manual recommendations;
  do not label a handoff as resolution.
- Output: a closure report for a resolved incident, or an unresolved escalation
  record. A preview notification is not proof of external delivery.

### 25.3 How the Best Plan Should Be Selected

Use **safety first, then the most specific evidence match**. "Best" means the
most appropriate permitted plan for the currently observed situation, not a
guarantee of an optimal fix.

1. Reject plans requiring a different host, out-of-scope process, unsupported
   command, missing permission, or fabricated evidence.
2. Apply stop rules before comparing action plans: failed collection, unknown
   identity, Application contributors, protected-service failure, unsafe retry
   evidence, or exhausted attempts must not be outscored by a CPU severity value.
3. If the three samples do not confirm sustained pressure, select observation
   rather than mutation. If fresh validation already proves recovery, stop.
4. For eligible OS contributors, compare business risk, recurrence, deployment
   context, and the separate host/core/process CPU measurements.
5. Prefer the most specific supported situation over a generic containment
   description. If several situations apply, include their relevant review
   steps in one plan rather than executing several competing actions.
6. Keep the selected action compatible with the current approved policy attempt.
   A situation match cannot promote SIGKILL, reset the attempt count, or grant
   an unsupported action. Choose manual review if the permitted action is unsafe.
7. Record the chosen plan, evidence references, selected steps, alternatives,
   missing evidence, approval requirement, and success criteria.
8. After the decision and safety checks, execute only the approved allowlisted
   action, validate, and re-evaluate the situation before considering a retry.

The LLM may explain evidence and compare documented alternatives. The governed
policy and safety controls must remain authoritative for permission to execute.
Recommendations such as changing worker concurrency, optimizing a hot path,
staggering a batch job, adding capacity, or reviewing a deployment require owner
evidence and a separately approved operational change; they are not additional
commands enabled by this catalog.

### 25.4 Situation-to-Plan Rules

**Plan A: Observe a transient spike.** Select when three samples do not confirm
sustained pressure. Use S01-S09 and S16 as applicable; record no action required.
Do not execute S19-S21 or turn investigation completion into a remediation claim.

**Plan B: Collect missing evidence.** Select when live collection fails or process
identity is incomplete. Use the relevant evidence steps and S23; record what is
missing. Do not fill the gap with model guesses or advance the action ladder.

**Plan C: Application Team investigation.** Select when a contributing Application
process is present, including mixed OS/Application incidents. Use S05-S07,
S10-S14, S16, and S23. Recommend runtime-specific investigation or a profile-backed
application change. No automated process signal is permitted.

**Plan D: Verify an unknown or out-of-scope workload.** Select for unclassified
ownership or an out-of-scope contributor. Use S05-S07, S10, S16, and S23. Stop
execution until a permitted investigation establishes eligibility.

**Plan E: Protected-service safety review.** Select when protected services are
missing or a service check fails. Use S08-S11, S16, and S23. Hand off to the
responsible operator; do not automatically restart services or continue CPU action.

**Plan F: Business-critical containment review.** Select when the workload is
eligible but verified business context indicates high impact. Add S10-S11 and
explicit impact review. A reversible pause may be proposed only if the current
policy permits it; otherwise request manual review instead of overriding policy.

**Plan G: Deployment-correlated investigation.** Select when available deployment
timing is relevant. Add S12 and owner review before S17. Containment still follows
the permitted action; any deployment rollback remains an operator recommendation.

**Plan H: Recurring-workload investigation and containment.** Select when comparable
completed incidents support recurrence. Add S10, S13, and, where applicable, S14.
Review startup/scheduling behavior rather than repeatedly claiming a pause solved
the underlying cause. Keep any containment bounded and separately approved.

**Plan I: Multi-core workload containment.** Select when verified process CPU
shows consumption across multiple logical CPUs. Use S03 explicitly, then the
permitted containment plan. CPU above 100% is valid process evidence, not proof
of a specific coding defect or an application restart requirement.

**Plan J: Host-wide pressure containment.** Select when aggregate server readings
confirm host-wide CPU pressure. Add S11 to consider mapped dependencies. Act only
on an eligible scoped process, not every busy process on the host.

**Plan K: Busy-core containment.** Select when a logical CPU or scoped process
confirms pressure while aggregate server CPU is lower. Keep the separate scales
in S03 and the confirmation rule in S04; lower aggregate CPU does not by itself
invalidate a confirmed scoped incident.

**Plan L: Default bounded containment.** Select when sustained pressure and process
eligibility are proven, the policy permits a pause, and no more specific situation
has supporting evidence. Use the mandatory evidence/safety steps, S15-S19, S22,
and either S23 or S24.

**Plan M: Governed graceful termination.** Select when the active policy permits
SIGTERM, the target remains eligible, and available attempt evidence permits the
reviewed transition. Use S15-S18, S20, S22, and S23/S24. Request fresh approval.

**Plan N: Final termination or escalation.** Select S21 only for the final permitted
attempt with the failed-SIGTERM planning criterion and healthy services.
Use S15-S18, S21-S24. If any prerequisite fails, select manual escalation instead.

**Plan O: Verified recovery.** Select when fresh CPU and protected-service checks
prove recovery. Use S22 and S24, close the incident, and do not run another action.

All plans retain applicable evidence and safety prerequisites. The step lists
above highlight differences; they are not shortcuts around required checks.

### 25.5 Example Selected-Plan Record

The following is an illustrative planning record, not current API output or a
measurement from the lab:

```yaml
plan_id: recurring_workload_containment
catalog_step_count: 24
remediation_option_id: R01
selected_steps:
  - S01
  - S02
  - S03
  - S04
  - S05
  - S06
  - S07
  - S08
  - S09
  - S10
  - S11
  - S13
  - S15
  - S16
  - S17
  - S18
  - S19
  - S22
  - S23
  - S24
selection_reason:
  - Sustained pressure is confirmed by three live samples.
  - All contributing processes are verified and eligible.
  - Comparable completed incidents support a recurrence advisory.
  - The approved first-attempt policy permits reversible containment.
selected_action_id: temporarily_pause_high_cpu_lab_task
execution_eligible: true
approval_required: true
approval_status: pending
execution_started: false
excluded_alternatives:
  - SIGKILL is not permitted at this attempt.
  - Service restart has no approved CPU executor.
success_criteria:
  - Three new CPU samples satisfy the existing recovery rule.
  - All protected services remain healthy.
on_failed_validation: Re-evaluate fresh evidence before requesting another approval.
on_service_regression: Stop automated CPU action and escalate.
```

Pending approval means no action may start, even when the proposed plan is
otherwise eligible. "Selected plan" and "executed action" must be separate
records, and a recommendation must never be reported as an executed change.

### 25.6 Three Selection Examples

1. **Single busy core, eligible OS process, services healthy:** select Plan K,
   preserve the separate CPU scales, and propose only the action permitted by
   the current policy. After fresh approval, execute and validate. Do not restart
   the host just because one logical CPU is busy.
2. **OS process plus a busy Python Application process:** select Plan C even
   if the OS process is slightly busier. Show the Application Team's verified
   workload evidence and Python knowledge-base recommendations; do not signal
   either contributor through the automated CPU path.
3. **A real SIGTERM attempt executed, CPU still high, services healthy:** consider
  Plan N only if the final attempt and every listed safety prerequisite are
   satisfied. Missing execution/validation evidence means manual review, not
   an assumed failed SIGTERM or automatic SIGKILL.

### 25.7 Instructions for Using This Catalog

Use the following planning criteria:

```text
Treat the 24 steps as a catalog, not a mandatory sequence of 24 commands.
Distinguish workflow steps S01-S24 from resolution options R01-R18.
Use only supplied live evidence and explicitly available context.
Apply target, ownership, scope, service, policy, and retry safety gates first.
Choose the most specific evidence-supported permitted plan.
Explain why the plan fits the current situation and why alternatives do not.
Include mandatory prerequisites before an action and validation after it.
Do not invent process identity, root cause, business impact, or executed changes.
Do not generate arbitrary shell commands or expand the registered action scope.
Require a fresh human decision for every executable attempt.
Treat application changes, profiling, scaling, and service restarts as manual
recommendations unless separately implemented, allowlisted, tested, and approved.
Re-evaluate using fresh measurements and actual action results after each attempt.
Stop on service regression, ineligible contributors, or uncertain execution state.
Report resolution only when new CPU evidence and protected services prove recovery.
```

Runtime prompts are loaded from the skill-package files described in section 11.
Automatic situation-based selection requires an implemented, tested selector.
CPU execution remains limited to registered actions and the active policy.

### 25.8 CPU Resolution Options: 18 Different Fixes

This is the **remediation catalog**, separate from the 24 workflow steps above.
Choose a relevant fix; do not execute these options sequentially. Some provide
temporary containment, while others address an evidenced application or capacity
problem. No option guarantees resolution without validation.

**Current execution status:** `R01-R03` use existing governed agent executors,
subject to the active policy attempt, verified OS ownership, task-directory scope,
service gates, and fresh human approval. `R04-R18` are **operator-only documented
options**. They have no registered CPU executor or situation-based selector in
the current application. Application processes remain manual-review cases.

Quick index:

1. [R01: Bounded pause and resume](#r01-bounded-pause-and-resume)
2. [R02: Graceful termination](#r02-graceful-termination)
3. [R03: Final force termination](#r03-final-force-termination)
4. [R04: Reduce batch or worker concurrency](#r04-reduce-batch-or-worker-concurrency)
5. [R05: Apply admission control or backpressure](#r05-apply-admission-control-or-backpressure)
6. [R06: Stagger scheduled jobs](#r06-stagger-scheduled-jobs)
7. [R07: Prevent duplicate job executions](#r07-prevent-duplicate-job-executions)
8. [R08: Bound a retry or polling loop](#r08-bound-a-retry-or-polling-loop)
9. [R09: Roll back an evidenced deployment regression](#r09-roll-back-an-evidenced-deployment-regression)
10. [R10: Disable an evidenced nonessential feature](#r10-disable-an-evidenced-nonessential-feature)
11. [R11: Optimize a profiled CPU hot path](#r11-optimize-a-profiled-cpu-hot-path)
12. [R12: Cache or batch repeated expensive work](#r12-cache-or-batch-repeated-expensive-work)
13. [R13: Change a verified CPU-bound Python execution model](#r13-change-a-verified-cpu-bound-python-execution-model)
14. [R14: Rebalance a movable workload](#r14-rebalance-a-movable-workload)
15. [R15: Scale out a parallelizable workload](#r15-scale-out-a-parallelizable-workload)
16. [R16: Increase appropriate host CPU capacity](#r16-increase-appropriate-host-cpu-capacity)
17. [R17: Correct CPU quota or affinity configuration](#r17-correct-cpu-quota-or-affinity-configuration)
18. [R18: Perform a controlled owner-managed restart](#r18-perform-a-controlled-owner-managed-restart)

For every chosen option, retain the original evidence, obtain the appropriate
approval, execute only within its authorized scope, and collect fresh CPU and
protected-service evidence afterward. Operator-led changes also require the
owner's application-health, correctness, and performance checks. Lower CPU
caused by failed requests, stalled work, or lost jobs is not successful recovery.

#### R01. Bounded Pause and Resume

- **Choose when:** temporary containment of an eligible, interruptible lab
  process is appropriate and the current policy permits the pause action.
- **Action:** use the existing bounded SIGSTOP/resume executor; the baseline
  pause is 5 seconds. Do not pause an Application or protected out-of-scope task.
- **Rollback:** the executor attempts SIGCONT; a failed resume is an action
  failure requiring review, not a guaranteed rollback.
- **Validate:** check three fresh CPU samples, protected services, and that the
  paused workload resumed. Record containment rather than claiming a permanent fix.
- **Execution:** existing agent executor, only after approval and current gates.

#### R02. Graceful Termination

- **Choose when:** the permitted policy selects SIGTERM and an eligible workload
  can be interrupted with the reviewed state-loss and restart consequences.
- **Action:** use the existing SIGTERM executor and record its actual result.
  Approval alone is not evidence that the process stopped.
- **Rollback:** the owner may restart the approved workload definition if needed;
  the agent does not automatically recreate its previous process state.
- **Validate:** check fresh CPU/service evidence and that required work was not
  silently abandoned. Investigate recurrence if the workload restarts itself.
- **Execution:** existing agent executor, at a permitted attempt with fresh approval.

#### R03. Final Force Termination

- **Choose when:** the final policy attempt is permitted and the
  planning requirements establish an executed, unsuccessful SIGTERM attempt,
  healthy services, and a currently eligible target.
- **Action:** use the existing governed SIGKILL executor only after explicit
  final-attempt review. Severity alone must not justify this irreversible option.
- **Rollback:** terminated memory/state cannot be restored; workload restart
  requires an approved owner procedure and any necessary state recovery.
- **Validate:** check fresh CPU/service evidence and workload data integrity.
  The current executor selects fresh candidates without permanent cross-attempt
  PID binding.
- **Execution:** existing final-attempt executor. Failed-SIGTERM evidence is a
  planning criterion, not an enforced automatic selection check.

#### R04. Reduce Batch or Worker Concurrency

- **Choose when:** observed overlapping CPU-bound workers saturate capacity and
  workload/queue evidence supports reducing simultaneous work.
- **Action:** the owner reduces a bounded worker or batch-concurrency setting;
  do not assume that every busy workload needs fewer workers.
- **Rollback:** restore the recorded previous setting if throughput, queue delay,
  or service health becomes unacceptable.
- **Validate:** compare CPU, completed work, backlog, latency, and errors under
  comparable demand. Reduced throughput alone is not a successful optimization.
- **Execution:** operator-only configuration change.

#### R05. Apply Admission Control or Backpressure

- **Choose when:** request or queue arrival rates exceed measured processing
  capacity, with demand and CPU pressure correlated in the evidence.
- **Action:** the owner applies bounded rate limits, queue limits, or backpressure
  according to service priorities and the approved overload policy.
- **Rollback:** restore the prior limits if essential requests are rejected or
  delayed beyond the service objective.
- **Validate:** inspect CPU, admitted/completed requests, rejection rates, queue
  age, latency, and errors; distinguish protected service from dropped demand.
- **Execution:** operator-only application or gateway change.

#### R06. Stagger Scheduled Jobs

- **Choose when:** verified schedules overlap and the overlapping jobs coincide
  with CPU pressure. Similar timestamps alone do not prove this mechanism.
- **Action:** the owner moves noncritical jobs to nonoverlapping windows or
  introduces an approved concurrency limit for the scheduler.
- **Rollback:** restore prior schedules if deadlines or upstream/downstream
  dependencies are affected.
- **Validate:** observe the next applicable schedule window, CPU peaks, and
  successful completion of every required job.
- **Execution:** operator-only scheduler change.

#### R07. Prevent Duplicate Job Executions

- **Choose when:** job IDs, launch records, and workload evidence establish
  unintended duplicate work. Matching executable names are not sufficient proof.
- **Action:** the owner cancels confirmed redundant work through the application's
  approved interface and corrects its deduplication, lease, or singleton control.
- **Rollback:** restore legitimate canceled work from its approved checkpoint or
  idempotent replay procedure if necessary.
- **Validate:** confirm one intended execution, correct outputs, no lost work,
  and improved CPU under comparable load.
- **Execution:** operator-only job and scheduler repair; no agent signal bypass.

#### R08. Bound a Retry or Polling Loop

- **Choose when:** logs and profiling support rapid repeated retries, empty
  polling, or an error-handling loop as a material CPU consumer.
- **Action:** the owner adds bounded retries, delay/backoff, jitter where suitable,
  or event-driven waiting, and addresses the underlying failing dependency.
- **Rollback:** restore the previous release/configuration if the change breaks
  expected recovery behavior or misses required events.
- **Validate:** compare loop/retry rates, CPU, dependency recovery, latency,
  event delivery, and application errors.
- **Execution:** operator-only code or configuration change.

#### R09. Roll Back an Evidenced Deployment Regression

- **Choose when:** release timing, workload comparisons, logs, or profiling
  support a regression and a known-good compatible release is available.
- **Action:** the release owner performs the approved rollback after checking
  database/schema compatibility, state, and dependency requirements.
- **Rollback:** use the release runbook's recovery/roll-forward procedure;
  reversing a database migration is not assumed safe.
- **Validate:** compare CPU, latency, errors, correctness, and demand before and
  after the release transition. Timing correlation alone is not causal proof.
- **Execution:** operator-only deployment operation.

#### R10. Disable an Evidenced Nonessential Feature

- **Choose when:** profiling or controlled comparison ties CPU pressure to an
  optional feature and the owner confirms it can be disabled safely.
- **Action:** disable the specific feature through an approved feature flag or
  configuration, with its business impact stated explicitly.
- **Rollback:** restore the previous flag/configuration if behavior or dependencies
  regress; do not disable security or essential controls as a CPU shortcut.
- **Validate:** compare CPU and error rates and verify required functionality
  remains intact at comparable demand.
- **Execution:** operator-only feature/configuration change.

#### R11. Optimize a Profiled CPU Hot Path

- **Choose when:** an authorized profile identifies expensive functions, excessive
  parsing/serialization, poor algorithmic scaling, or a supported compute hotspot.
- **Action:** the Application Team implements and tests a targeted optimization;
  a Python executable name alone does not establish a coding defect.
- **Rollback:** revert the approved release if correctness or service health fails.
- **Validate:** compare CPU time per unit of work, throughput, latency, and output
  correctness using comparable inputs, then confirm runtime/service recovery.
- **Execution:** operator-only application code change and release.

#### R12. Cache or Batch Repeated Expensive Work

- **Choose when:** profiles and workload evidence show avoidable repetition and
  the owner establishes acceptable freshness, invalidation, and batching semantics.
- **Action:** cache approved reusable results or batch compatible work; bound
  cache size and batch latency rather than merely moving CPU pressure to memory.
- **Rollback:** disable the optimization or restore the old settings if stale
  results, memory pressure, or response-time regressions appear.
- **Validate:** check correctness, freshness, CPU per operation, memory usage,
  cache effectiveness where applicable, and request/job latency.
- **Execution:** operator-only application design/configuration change.

#### R13. Change a Verified CPU-Bound Python Execution Model

- **Choose when:** runtime-specific profiling supports a CPU-bound Python
  execution bottleneck, and parallelism, data transfer, and memory costs are known.
- **Action:** the owner evaluates bounded process-based work, an appropriate
  optimized/native implementation, or another tested execution design.
  More threads are not automatically a fix; interpreter and extension behavior matter.
- **Rollback:** restore the previous execution model if memory, correctness,
  synchronization, or service latency regresses.
- **Validate:** compare CPU time per task, throughput, memory, correctness, and
  service health; spreading work across cores may increase aggregate CPU usage.
- **Execution:** operator-only Python application architecture change.

#### R14. Rebalance a Movable Workload

- **Choose when:** a verified hotspot has movable work and another approved
  destination has measured spare capacity and compatible dependencies/state.
- **Action:** the infrastructure/application owner drains and moves an appropriate
  portion of work using the workload's approved routing or migration procedure.
- **Rollback:** restore prior placement/routing if state transfer or destination
  health fails, without creating unintended duplicate executions.
- **Validate:** check source and destination CPU, data integrity, completed work,
  dependencies, latency, and errors.
- **Execution:** operator-only placement change. This does not expand the current
  agent's fixed-host SSH scope or enable a migration adapter.

#### R15. Scale Out a Parallelizable Workload

- **Choose when:** sustained demand exceeds healthy capacity, extra independent
  workers/replicas can share work, and dependencies and budget support expansion.
- **Action:** the owner adds bounded capacity and configures safe work distribution;
  do not scale out a shared bottleneck or an uncorrected retry storm blindly.
- **Rollback:** drain and remove added capacity if downstream services regress or
  the added capacity is ineffective; preserve in-flight work.
- **Validate:** inspect per-instance CPU, useful throughput, latency, dependency
  load, error rates, correctness, and actual cost.
- **Execution:** operator-only infrastructure/application operation.

#### R16. Increase Appropriate Host CPU Capacity

- **Choose when:** capacity evidence supports a host compute limit rather than
  runaway work, a quota issue, or a code defect, and the workload can use the change.
- **Action:** the infrastructure owner performs an approved CPU capacity change,
  accounting for maintenance, hypervisor/host limits, and licensing/cost.
- **Rollback:** restore the prior allocation if health or performance regresses,
  following the platform's supported change procedure.
- **Validate:** check throughput, latency, CPU pressure, errors, and cost at
  comparable demand. Extra vCPUs may not improve a single-thread hot path.
- **Execution:** operator-only host/VM operation; no current vCenter executor.

#### R17. Correct CPU Quota or Affinity Configuration

- **Choose when:** separately collected cgroup throttling or allowed-CPU evidence
  establishes an incorrect quota/placement restriction and host capacity is available.
- **Action:** the owner corrects the approved workload's CPU entitlement or
  placement within infrastructure limits. These extra diagnostics are not assumed
  present in the current three-sample collector.
- **Rollback:** restore the previous recorded quota/affinity if other workloads
  lose capacity or the affected service regresses.
- **Validate:** inspect throttling/placement evidence, CPU, useful throughput,
  latency, and neighboring workload health.
- **Execution:** operator-only resource-configuration change.

#### R18. Perform a Controlled Owner-Managed Restart

- **Choose when:** evidence supports a recoverable bad runtime state and the
  owner has a restart runbook, required state protection, and a service-impact plan.
- **Action:** the owner drains work, preserves required state, and restarts the
  specific approved component using its supported management interface.
- **Rollback:** restore the known-good configuration/release and recover state
  through the owner runbook if startup or health checks fail.
- **Validate:** check CPU, readiness, dependencies, protected services, state
  integrity, lost/in-flight work, and whether the pressure recurs. A restart is
  not proof that the initiating cause was repaired.
- **Execution:** operator-only. The CPU Agent cannot restart protected services
  or bypass its existing service gates.

### 25.9 Selecting a Resolution Option for the Current Situation

A planning record should identify a resolution option such as `R08`,
not merely say "investigate CPU" or recite all 24 workflow steps.

1. **Confirm the situation.** Use the live CPU evidence, contributor classification,
   protected-service status, and explicitly available owner/context evidence.
2. **Reject unsafe or unsupported execution.** Apply existing ownership, target,
   scope, attempt, approval, and service rules before considering a host action.
3. **Match the mechanism to a fix.** For example, evidence of retries favors R08;
   overlapping jobs favor R06; duplicate job execution favors R07; a profiled
   hot function favors R11; verified demand/capacity pressure may favor R15/R16.
4. **State what is missing.** Without a profile, deployment comparison, scheduler
   mapping, or capacity evidence, request that evidence rather than confidently
   asserting a root cause or recommending a disruptive change.
5. **Compare suitable alternatives.** Consider expected benefit, service impact,
   reversibility, data/state risk, capacity, cost, and the strength of supporting
   evidence. Prefer an evidenced durable fix when available; label temporary
   containment separately. Do not invent a success probability.
6. **Determine who can act.** R01-R03 may be proposed only when the current active
   policy permits the action. R04-R18 are owner recommendations/manual handoffs,
  not executable selections in the present agent. Situation-based resolution
  selection is a planning procedure, not an implemented automatic selector.
7. **Build the ordered plan.** Record the chosen R-ID, its evidence and rejected
   alternatives, applicable S-steps, change owner, approval, rollback, and
   measurable validation. Choose sequential changes only when each is justified
   and separately approved; avoid applying several speculative fixes together.
8. **Act through the permitted path and validate.** The agent runs only an approved
   registered action. The owner performs an authorized manual change. Preserve
   actual execution evidence, then check CPU, services, and workload outcomes.
9. **Re-evaluate or stop.** Use fresh results for any follow-up. Stop on service
   regression, unknown execution state, or an ineligible target; do not translate
   a failed manual change into permission to advance the agent's signal ladder.

Illustrative selection: a busy Python Application process plus logs and an
authorized profile proving a rapid retry loop supports **R08**, with S10/S14
evidence and an Application Team handoff. It does **not** support selecting
SIGKILL merely because process CPU is above 100%. A different confirmed incident
with an eligible OS-classified lab task may support **R01** containment when the
active policy allows it. Neither scenario authorizes an unsupported command.

