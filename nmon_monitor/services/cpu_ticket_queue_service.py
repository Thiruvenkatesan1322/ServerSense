"""Local demo ticket intake and investigation-only CPU dispatch."""
from datetime import timedelta
import uuid

from django.db import close_old_connections, transaction
from django.utils import timezone

from nmon_monitor.managed_models import CpuTicketPoller, DemoCpuTicket, TicketAgentRun
from .ticket_agent_service import (
    AGENT_SERVER_NAME, TicketAgentWorkflow,
    _investigation_node_event, _next_investigation_event,
    format_ticket_agent_answer, format_ticket_agent_outcome, ticket_agent_controls,
)


POLL_INTERVAL_SECONDS = 5
LEASE_SECONDS = 30
REMEDIATION_RESERVATION_SECONDS = 180


def _note(phase, message, actor="CPU Agent", now=None):
    return {
        "at": (now or timezone.now()).isoformat(),
        "phase": phase,
        "message": message,
        "actor": actor,
    }


def create_cpu_ticket(user, summary, description="", priority=2, ticket_id=None):
    if not isinstance(summary, str) or not summary.strip() or len(summary.strip()) > 255:
        raise ValueError("A summary between 1 and 255 characters is required")
    if not isinstance(description, str) or len(description) > 4000:
        raise ValueError("Description must be at most 4000 characters")
    if type(priority) is not int or priority not in {1, 2, 3, 4}:
        raise ValueError("Priority must be 1, 2, 3 or 4")
    try:
        ticket_id = uuid.UUID(str(ticket_id)) if ticket_id else uuid.uuid4()
    except (TypeError, ValueError, AttributeError) as error:
        raise ValueError("Invalid ticket submission ID") from error
    TicketAgentWorkflow._validate_execution_target(summary + "\n" + description)
    ticket, created = DemoCpuTicket.objects.get_or_create(
        ticket_id=ticket_id,
        defaults={
            "user": user,
            "summary": summary.strip(),
            "description": description.strip(),
            "priority": priority,
            "work_notes": [_note(
                "queued", "CPU ticket queued for automatic investigation.",
                actor=user.get_username(),
            )],
        },
    )
    if ticket.user_id != user.pk:
        raise ValueError("Ticket submission ID is already in use")
    return ticket, created


def poller_heartbeat(worker_token, now=None):
    now = now or timezone.now()
    with transaction.atomic():
        CpuTicketPoller.objects.get_or_create(name="cpu")
        poller = CpuTicketPoller.objects.select_for_update().get(name="cpu")
        if (
            poller.owner_token and poller.owner_token != worker_token
            and poller.lease_expires_at and poller.lease_expires_at > now
        ):
            return False
        if poller.owner_token != worker_token:
            stranded = DemoCpuTicket.objects.select_for_update().filter(
                intake_status=DemoCpuTicket.INVESTIGATING,
            ).exclude(worker_token=worker_token)
            for ticket in stranded:
                reason = "Investigation interrupted. Manual review is required; this ticket will not be retriggered."
                ticket.intake_status = DemoCpuTicket.FAILED
                ticket.phase = "interrupted"
                ticket.failure_reason = reason
                ticket.completed_at = now
                ticket.work_notes = [*ticket.work_notes, _note("interrupted", reason, now=now)]
                ticket.save(update_fields=[
                    "intake_status", "phase", "failure_reason", "completed_at", "work_notes", "updated_at",
                ])
                if ticket.agent_run_id:
                    run = ticket.agent_run
                    state = dict(run.state or {})
                    state.update({"status": TicketAgentRun.STATUS_FAILED, "errors": [reason]})
                    proposed = {**(state.get("proposed_action") or {}), "approval_required": False, "execution_allowed": False}
                    state["proposed_action"] = proposed
                    TicketAgentRun.objects.filter(pk=run.pk).update(
                        status=TicketAgentRun.STATUS_FAILED, state=state,
                        proposed_action=proposed, updated_at=now,
                    )
            poller.active_ticket = None
        poller.owner_token = worker_token
        poller.heartbeat_at = now
        poller.lease_expires_at = now + timedelta(seconds=LEASE_SECONDS)
        poller.save()
    return True


def release_poller(worker_token):
    CpuTicketPoller.objects.filter(name="cpu", owner_token=worker_token).update(
        owner_token="", lease_expires_at=timezone.now(), active_ticket=None,
    )


def _locked_poller(worker_token):
    poller = CpuTicketPoller.objects.select_for_update().get(name="cpu")
    if poller.owner_token != worker_token or not poller.lease_expires_at or poller.lease_expires_at <= timezone.now():
        raise ValueError("CPU ticket worker lease is not active")
    return poller


def claim_next_cpu_ticket(worker_token, workflow=None):
    with transaction.atomic():
        poller = _locked_poller(worker_token)
        if DemoCpuTicket.objects.filter(intake_status=DemoCpuTicket.INVESTIGATING).exists():
            return None
        if TicketAgentRun.objects.filter(
            status=TicketAgentRun.STATUS_APPROVED, state__hostname=AGENT_SERVER_NAME,
            updated_at__gte=timezone.now() - timedelta(seconds=REMEDIATION_RESERVATION_SECONDS),
        ).exists():
            return None
        ticket = DemoCpuTicket.objects.select_for_update(skip_locked=True).filter(
            intake_status=DemoCpuTicket.QUEUED, agent_run__isnull=True,
        ).order_by("priority", "created_at", "pk").first()
        if ticket is None:
            return None
        user = ticket.user
        if not user.is_active or not (user.is_superuser or getattr(getattr(user, "profile", None), "approved", False)):
            ticket.intake_status = DemoCpuTicket.FAILED
            ticket.phase = "failed"
            ticket.failure_reason = "The submitting account is no longer authorized. Manual review is required."
            ticket.completed_at = timezone.now()
            ticket.work_notes = [*ticket.work_notes, _note("failed", ticket.failure_reason)]
            ticket.save()
            return None
        workflow = workflow or TicketAgentWorkflow()
        text = f"{ticket.number}: CPU alert on {AGENT_SERVER_NAME}. {ticket.summary}\n{ticket.description}"
        TicketAgentWorkflow._validate_execution_target(text)
        initial = workflow._initial_state(
            f"{ticket.number}: CPU alert on {AGENT_SERVER_NAME}",
            conversation_context=f"Local demo ticket {ticket.number}. Automatic investigation only; remediation requires approval.",
        )
        initial["ticket"] = text
        ticket.agent_run = TicketAgentRun.objects.create(
            run_id=initial["run_id"], user=user, ticket_text=text,
            status=TicketAgentRun.STATUS_RUNNING, state=initial,
        )
        ticket.worker_token = worker_token
        ticket.claimed_at = timezone.now()
        ticket.intake_status = DemoCpuTicket.INVESTIGATING
        ticket.phase = "diagnose"
        ticket.work_notes = [*ticket.work_notes, _note("diagnose", "Ticket claimed; live CPU investigation started.")]
        ticket.save()
        poller.active_ticket = ticket
        poller.save(update_fields=["active_ticket"])
        return ticket


def _save_progress(ticket_id, worker_token, phase, message, state=None, finished=False, event=None):
    with transaction.atomic():
        poller = _locked_poller(worker_token)
        ticket = DemoCpuTicket.objects.select_for_update().get(ticket_id=ticket_id)
        if ticket.worker_token != worker_token or ticket.intake_status != DemoCpuTicket.INVESTIGATING:
            raise ValueError("Ticket is no longer claimed by this worker")
        ticket.phase = phase
        note = _note(phase, message)
        if event is not None:
            note["event"] = event
        ticket.work_notes = [*ticket.work_notes, note][-100:]
        if state is not None:
            run = ticket.agent_run
            run.state = state
            run.proposed_action = state.get("proposed_action") or {}
            run.status = state["status"] if finished else TicketAgentRun.STATUS_RUNNING
            run.save(update_fields=["state", "proposed_action", "status", "updated_at"])
        if finished:
            ticket.intake_status = DemoCpuTicket.COMPLETE
            ticket.completed_at = timezone.now()
            poller.active_ticket = None
            poller.save(update_fields=["active_ticket"])
        ticket.save(update_fields=["phase", "work_notes", "intake_status", "completed_at", "updated_at"])


def investigate_claimed_cpu_ticket(ticket_id, worker_token, workflow=None):
    close_old_connections()
    ticket = DemoCpuTicket.objects.select_related("agent_run").get(ticket_id=ticket_id)
    if ticket.intake_status != DemoCpuTicket.INVESTIGATING or ticket.worker_token != worker_token:
        return False
    workflow = workflow or TicketAgentWorkflow()
    previous_callback = workflow.progress_callback
    running = dict(ticket.agent_run.state)

    def progress(payload):
        phase = payload.get("stage") or "investigating"
        if payload.get("kind") == "metric_sample":
            message = f"CPU sample {payload.get('sample_index')}/{payload.get('sample_count')} captured."
        elif payload.get("kind") == "service_sample":
            message = f"Service sample {payload.get('sample_index')}/{payload.get('sample_count')} captured."
        else:
            message = str(payload.get("summary") or "Evidence source checked.")[:1000]
        event_phase = {
            "diagnosis": "diagnose", "service_baseline": "baseline",
            "pre_approval": "safety",
        }.get(phase, phase)
        try:
            _save_progress(ticket_id, worker_token, phase, message, event={
                **payload, "phase": event_phase, "status": "sample",
            })
        finally:
            close_old_connections()

    workflow.progress_callback = progress
    try:
        for update in workflow.graph.stream(running, stream_mode="updates"):
            for node, changes in update.items():
                running.update(changes or {})
                _save_progress(
                    ticket_id, worker_token, node,
                    node.replace("_", " ").capitalize() + " completed.",
                    state=running, event=_investigation_node_event(node, running),
                )
                next_event = _next_investigation_event(node, running)
                if next_event:
                    _save_progress(ticket_id, worker_token, next_event["phase"],
                                   next_event["phase"].capitalize() + " started.", event=next_event)
        allowed = {
            TicketAgentRun.STATUS_AWAITING_APPROVAL, TicketAgentRun.STATUS_NO_ISSUE,
            TicketAgentRun.STATUS_ESCALATED, TicketAgentRun.STATUS_FAILED,
        }
        if running.get("status") not in allowed:
            raise ValueError("Investigation did not finish in a permitted review state")
        messages = {
            TicketAgentRun.STATUS_AWAITING_APPROVAL: "Investigation complete. Operator approval required; no remediation has run.",
            TicketAgentRun.STATUS_NO_ISSUE: "No sustained CPU issue confirmed. No remediation required.",
            TicketAgentRun.STATUS_ESCALATED: "Manual review required. Recommendations and evidence are available in the incident workspace.",
            TicketAgentRun.STATUS_FAILED: "Investigation stopped. Review the recorded evidence and errors.",
        }
        _save_progress(ticket_id, worker_token, running["status"], messages[running["status"]], state=running, finished=True)
        return True
    except Exception as error:
        with transaction.atomic():
            poller = CpuTicketPoller.objects.select_for_update().get(name="cpu")
            if poller.owner_token != worker_token:
                return False
            current = DemoCpuTicket.objects.select_for_update().get(ticket_id=ticket_id)
            if current.worker_token == worker_token and current.intake_status == DemoCpuTicket.INVESTIGATING:
                reason = "Investigation failed. Review the ticket before creating a new investigation."
                running.update({"status": TicketAgentRun.STATUS_FAILED, "errors": [*running.get("errors", []), str(error)[:1000]]})
                proposed = {**(running.get("proposed_action") or {}), "approval_required": False, "execution_allowed": False}
                running["proposed_action"] = proposed
                TicketAgentRun.objects.filter(pk=current.agent_run_id).update(
                    status=TicketAgentRun.STATUS_FAILED, state=running,
                    proposed_action=proposed, updated_at=timezone.now(),
                )
                current.intake_status = DemoCpuTicket.FAILED
                current.phase = "failed"
                current.failure_reason = reason
                current.completed_at = timezone.now()
                current.work_notes = [*current.work_notes, _note("failed", reason)]
                current.save()
                CpuTicketPoller.objects.filter(name="cpu", owner_token=worker_token).update(active_ticket=None)
        return False
    finally:
        workflow.progress_callback = previous_callback
        close_old_connections()


def poller_status():
    poller = CpuTicketPoller.objects.filter(name="cpu").select_related("active_ticket").first()
    online = bool(poller and poller.owner_token and poller.lease_expires_at and poller.lease_expires_at > timezone.now())
    return {
        "online": online,
        "interval_seconds": POLL_INTERVAL_SECONDS,
        "last_poll_at": poller.heartbeat_at.isoformat() if poller and poller.heartbeat_at else None,
        "busy": bool(online and poller.active_ticket_id),
    }


def ticket_payload(ticket, detail=False):
    run = ticket.agent_run
    state = (run.state or {}) if run else {}
    controls = ticket_agent_controls(run) if run else {}
    status = run.status if run else ticket.intake_status
    if controls.get("manual_handoff_required"):
        status = "manual_review"
    if ticket.intake_status == DemoCpuTicket.FAILED:
        status = "failed"
    application_review = bool((state.get("proposed_action") or {}).get("blocked_by_process_owner"))
    payload = {
        "ticket_id": str(ticket.ticket_id),
        "number": ticket.number,
        "summary": ticket.summary,
        "priority": ticket.priority,
        "priority_label": ticket.get_priority_display(),
        "hostname": ticket.hostname,
        "metric": "cpu",
        "status": status,
        "phase": ticket.phase if ticket.intake_status == DemoCpuTicket.INVESTIGATING else status,
        "assignment_group": "Application Team" if application_review else ("SRE" if status in {"manual_review", "failed"} else "CPU Agent"),
        "created_at": ticket.created_at.isoformat(),
        "updated_at": max(ticket.updated_at, run.updated_at if run else ticket.updated_at).isoformat(),
        "claimed_at": ticket.claimed_at.isoformat() if ticket.claimed_at else None,
        "completed_at": ticket.completed_at.isoformat() if ticket.completed_at else None,
        "agent_run_id": run.run_id if run else None,
        "workspace_url": f"/incidents/?ticket={ticket.ticket_id}",
        "report_pdf_url": f"/api/incidents/{run.run_id}/report/pdf/" if run and run.status == TicketAgentRun.STATUS_RESOLVED else None,
    }
    if not detail:
        return payload
    payload.update({
        "description": ticket.description,
        "work_notes": ticket.work_notes,
        "failure_reason": ticket.failure_reason,
        "run": None,
    })
    if run:
        if run.status == TicketAgentRun.STATUS_RUNNING:
            answer = "**Investigation in progress**\n" + ticket.phase.replace("_", " ").capitalize()
        elif state.get("attempt_history") or run.status in {TicketAgentRun.STATUS_RESOLVED, TicketAgentRun.STATUS_REJECTED}:
            answer = format_ticket_agent_outcome(state)
        else:
            answer = format_ticket_agent_answer(state, include_recurring_warning=False)
        proposed = state.get("proposed_action") or run.proposed_action or {}
        resolved = run.status == TicketAgentRun.STATUS_RESOLVED
        payload["run"] = {
            "classified": True,
            "incident_number": ticket.number,
            "metric": "cpu",
            "skill": proposed.get("skill_id"),
            "agent_run_id": run.run_id,
            "agent_status": run.status,
            "attempt": int(state.get("attempt") or 1),
            "answer": answer,
            "proposed_action": proposed,
            "risk_assessment": proposed.get("risk_assessment") or {},
            "running_applications": proposed.get("running_applications") or {},
            "report_available": resolved,
            "report_url": f"/api/incidents/{run.run_id}/report/" if resolved else None,
            "report_pdf_url": payload["report_pdf_url"],
            "decisions": state.get("decisions") or [],
            **controls,
        }
    return payload