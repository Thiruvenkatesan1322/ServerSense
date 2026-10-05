from datetime import timedelta
from concurrent.futures import ThreadPoolExecutor
from io import StringIO
from unittest.mock import Mock, patch
import json
import uuid

from django.contrib.auth import get_user_model
from django.core.management import call_command
from django.core.management.base import CommandError
from django.db import connections
from django.test import Client, TestCase, TransactionTestCase
from django.utils import timezone

from nmon_monitor.managed_models import CpuTicketPoller, DemoCpuTicket, TicketAgentRun
from nmon_monitor.services import cpu_ticket_queue_service as service
from nmon_monitor.services.ticket_agent_service import TicketAgentWorkflow


class CpuTicketQueueTests(TransactionTestCase):
    def setUp(self):
        self.user = get_user_model().objects.create_user("queue-operator")
        self.user.profile.approved = True
        self.user.profile.save(update_fields=["approved"])
        self.token = uuid.uuid4().hex
        service.poller_heartbeat(self.token)

    def ticket(self, **kwargs):
        return service.create_cpu_ticket(self.user, "Sustained CPU pressure", **kwargs)[0]

    def workflow(self, status=TicketAgentRun.STATUS_AWAITING_APPROVAL):
        workflow = TicketAgentWorkflow(
            diagnosis_func=Mock(), action_executor=Mock(), validation_func=Mock(),
            service_check_func=Mock(), recurring_cause_func=Mock(),
        )
        workflow.graph = Mock()
        workflow.graph.stream.return_value = iter([
            {"diagnose": {"diagnosis": {"metric": "cpu", "issue_confirmed": True, "values": [90, 91, 92]}}},
            {"await_approval": {"status": status, "proposed_action": {"approval_required": status == "awaiting_approval"}}},
        ])
        return workflow

    def test_duplicate_submission_and_polls_create_only_one_run(self):
        submission = uuid.uuid4()
        ticket = self.ticket(ticket_id=submission)
        repeated = self.ticket(ticket_id=submission)
        self.assertEqual(ticket.pk, repeated.pk)
        claimed = service.claim_next_cpu_ticket(self.token, workflow=self.workflow())
        self.assertEqual(claimed.pk, ticket.pk)
        self.assertIsNone(service.claim_next_cpu_ticket(self.token, workflow=self.workflow()))
        self.assertEqual(TicketAgentRun.objects.count(), 1)

    def test_historical_approved_run_does_not_hold_ticket_capacity_forever(self):
        historical = TicketAgentRun.objects.create(
            run_id="historical-approved-run", user=self.user, ticket_text="Old CPU alert",
            status=TicketAgentRun.STATUS_APPROVED,
            state={"status": "approved", "hostname": service.AGENT_SERVER_NAME},
        )
        old_time = timezone.now() - timedelta(days=7)
        TicketAgentRun.objects.filter(pk=historical.pk).update(updated_at=old_time)
        ticket = self.ticket()

        claimed = service.claim_next_cpu_ticket(self.token, workflow=self.workflow())

        self.assertIsNotNone(claimed)
        self.assertEqual(claimed.pk, ticket.pk)
        historical.refresh_from_db()
        self.assertEqual(historical.status, TicketAgentRun.STATUS_APPROVED)
        self.assertEqual(historical.updated_at, old_time)

    def test_recent_approval_still_reserves_ticket_capacity(self):
        TicketAgentRun.objects.create(
            run_id="recent-approved-run", user=self.user, ticket_text="Current CPU alert",
            status=TicketAgentRun.STATUS_APPROVED,
            state={"status": "approved", "hostname": service.AGENT_SERVER_NAME},
        )
        ticket = self.ticket()

        claimed = service.claim_next_cpu_ticket(self.token, workflow=self.workflow())

        self.assertIsNone(claimed)
        ticket.refresh_from_db()
        self.assertEqual(ticket.intake_status, DemoCpuTicket.QUEUED)
        self.assertIsNone(ticket.agent_run_id)

    def test_worker_stops_at_approval_without_calling_action(self):
        self.ticket()
        workflow = self.workflow()
        claimed = service.claim_next_cpu_ticket(self.token, workflow=workflow)
        self.assertTrue(service.investigate_claimed_cpu_ticket(claimed.ticket_id, self.token, workflow=workflow))
        claimed.refresh_from_db()
        self.assertEqual(claimed.intake_status, DemoCpuTicket.COMPLETE)
        self.assertEqual(claimed.agent_run.status, TicketAgentRun.STATUS_AWAITING_APPROVAL)
        self.assertEqual(claimed.agent_run.state["run_id"], claimed.agent_run.run_id)
        workflow.action_executor.assert_not_called()
        workflow.validation_func.assert_not_called()
        self.assertIsNone(service.claim_next_cpu_ticket(self.token, workflow=self.workflow()))

    def test_application_review_remains_manual(self):
        self.ticket()
        workflow = self.workflow(TicketAgentRun.STATUS_ESCALATED)
        claimed = service.claim_next_cpu_ticket(self.token, workflow=workflow)
        service.investigate_claimed_cpu_ticket(claimed.ticket_id, self.token, workflow=workflow)
        claimed.refresh_from_db()
        self.assertEqual(claimed.agent_run.status, TicketAgentRun.STATUS_ESCALATED)
        workflow.action_executor.assert_not_called()

    def test_failed_investigation_is_not_retriggered(self):
        self.ticket()
        workflow = self.workflow()
        workflow.graph.stream.side_effect = RuntimeError("Collector unavailable")
        claimed = service.claim_next_cpu_ticket(self.token, workflow=workflow)
        self.assertFalse(service.investigate_claimed_cpu_ticket(claimed.ticket_id, self.token, workflow=workflow))
        claimed.refresh_from_db()
        self.assertEqual(claimed.intake_status, DemoCpuTicket.FAILED)
        self.assertEqual(claimed.agent_run.status, TicketAgentRun.STATUS_FAILED)
        self.assertIsNone(service.claim_next_cpu_ticket(self.token, workflow=self.workflow()))

    def test_second_worker_cannot_claim_with_live_lease(self):
        self.ticket()
        self.assertFalse(service.poller_heartbeat("other-worker"))
        with self.assertRaisesRegex(ValueError, "lease"):
            service.claim_next_cpu_ticket("other-worker", workflow=self.workflow())

    def test_simultaneous_polls_cannot_claim_twice(self):
        self.ticket()
        self.ticket()

        def claim():
            try:
                ticket = service.claim_next_cpu_ticket(self.token, workflow=self.workflow())
                return ticket.pk if ticket else None
            finally:
                connections.close_all()

        with ThreadPoolExecutor(max_workers=2) as executor:
            results = list(executor.map(lambda _index: claim(), range(2)))
        self.assertEqual(len([item for item in results if item is not None]), 1)
        self.assertEqual(TicketAgentRun.objects.count(), 1)

    def test_real_graph_investigates_application_load_without_remediation(self):
        self.ticket()
        process = {
            "pid": 42, "command": "python3", "owner": "application-user",
            "owner_uid": 1000, "uids": [1000] * 4, "cpu_pct": 95.0,
            "cwd": "/home/thiru/serversense_lab_tasks", "executable": "/usr/bin/python3",
        }

        def diagnosis(metric, progress_callback=None):
            for index in range(1, 4):
                progress_callback({"kind": "metric_sample", "stage": "diagnosis", "metric": metric,
                                   "sample_index": index, "sample_count": 3, "value": 95.0, "threshold": 80.0})
            return {
                "metric": metric, "issue_confirmed": True, "sample_count": 3,
                "values": [95.0] * 3, "threshold": 80.0, "top_lab_processes": [process] * 3,
                "process_samples": [process] * 3, "service_inventory": {},
            }

        action = Mock()
        workflow = TicketAgentWorkflow(diagnosis_func=diagnosis, action_executor=action)
        claimed = service.claim_next_cpu_ticket(self.token, workflow=workflow)
        self.assertTrue(service.investigate_claimed_cpu_ticket(claimed.ticket_id, self.token, workflow=workflow))
        claimed.refresh_from_db()
        payload = service.ticket_payload(claimed, detail=True)
        self.assertEqual(payload["status"], "manual_review")
        self.assertEqual(payload["assignment_group"], "Application Team")
        self.assertFalse(payload["run"]["approval_required"])
        self.assertEqual(payload["run"]["manual_handoff"]["recommendations"]["runtime"], "python")
        self.assertEqual(len([note for note in payload["work_notes"] if note.get("event", {}).get("kind") == "metric_sample"]), 3)
        action.assert_not_called()

    def test_expired_worker_marks_stranded_ticket_failed_without_duplicate_run(self):
        self.ticket()
        claimed = service.claim_next_cpu_ticket(self.token, workflow=self.workflow())
        CpuTicketPoller.objects.update(lease_expires_at=timezone.now() - timedelta(seconds=1))
        self.assertTrue(service.poller_heartbeat("replacement-worker"))
        claimed.refresh_from_db()
        self.assertEqual(claimed.intake_status, DemoCpuTicket.FAILED)
        self.assertEqual(claimed.agent_run.status, TicketAgentRun.STATUS_FAILED)
        self.assertIsNone(service.claim_next_cpu_ticket("replacement-worker", workflow=self.workflow()))
        self.assertEqual(TicketAgentRun.objects.count(), 1)

    def test_priority_order_and_fixed_target(self):
        self.ticket(priority=4)
        urgent = self.ticket(priority=1)
        claimed = service.claim_next_cpu_ticket(self.token, workflow=self.workflow())
        self.assertEqual(claimed.pk, urgent.pk)
        self.assertEqual(claimed.agent_run.state["metric"], "cpu")
        self.assertEqual(claimed.agent_run.state["hostname"], "serversense_lab")
        with self.assertRaises(ValueError):
            service.create_cpu_ticket(self.user, "CPU on 10.0.0.2")

    def test_command_is_five_second_server_side_polling_and_refuses_duplicate_worker(self):
        self.assertEqual(service.POLL_INTERVAL_SECONDS, 5)
        with self.assertRaisesRegex(CommandError, "already running"):
            call_command("poll_cpu_tickets", once=True, stdout=StringIO())
        service.release_poller(self.token)
        with patch(
            "nmon_monitor.management.commands.poll_cpu_tickets.claim_next_cpu_ticket",
            return_value=None,
        ) as claim:
            call_command("poll_cpu_tickets", once=True, stdout=StringIO())
        claim.assert_called_once()
        self.assertFalse(service.poller_status()["online"])


class CpuTicketApiTests(TestCase):
    def setUp(self):
        self.user = get_user_model().objects.create_user("ticket-api-owner")
        self.user.profile.approved = True
        self.user.profile.save(update_fields=["approved"])
        self.client.force_login(self.user)

    def test_ticket_page_has_queue_form_worker_status_and_csrf_cookie(self):
        response = self.client.get("/tickets/")
        self.assertEqual(response.status_code, 200)
        self.assertContains(response, 'id="ticket-rows"')
        self.assertContains(response, 'id="new-ticket-dialog"')
        self.assertContains(response, 'id="poll-state"')
        self.assertContains(response, "Remediation still requires your approval")
        self.assertContains(response, "/api/cpu-tickets/")
        self.assertIn("csrftoken", response.cookies)

    def test_linked_workspace_observes_existing_ticket_without_starting_another_run(self):
        ticket = service.create_cpu_ticket(self.user, "CPU alert")[0]
        with patch.object(TicketAgentWorkflow, "invoke") as invoke:
            response = self.client.get(f"/incidents/?ticket={ticket.ticket_id}")
        self.assertEqual(response.status_code, 200)
        self.assertContains(response, "async function loadQueuedTicket()")
        self.assertContains(response, "if(linkedTicketId)return;")
        self.assertContains(response, "if(linkedTicketId)loadQueuedTicket();")
        invoke.assert_not_called()
        self.assertEqual(TicketAgentRun.objects.count(), 0)

    def test_create_is_idempotent_and_does_not_start_agent_in_request(self):
        body = json.dumps({"ticket_id": str(uuid.uuid4()), "summary": "High CPU alert", "priority": 2})
        with patch.object(TicketAgentWorkflow, "invoke") as invoke:
            first = self.client.post("/api/cpu-tickets/", body, content_type="application/json")
            second = self.client.post("/api/cpu-tickets/", body, content_type="application/json")
        self.assertEqual(first.status_code, 201)
        self.assertEqual(second.status_code, 200)
        self.assertEqual(first.json()["ticket"]["ticket_id"], second.json()["ticket"]["ticket_id"])
        self.assertEqual(first.json()["ticket"]["status"], "queued")
        self.assertEqual(DemoCpuTicket.objects.count(), 1)
        self.assertEqual(TicketAgentRun.objects.count(), 0)
        invoke.assert_not_called()

    def test_list_and_detail_are_owner_only(self):
        ticket = service.create_cpu_ticket(self.user, "CPU alert")[0]
        detail = self.client.get(f"/api/cpu-tickets/{ticket.ticket_id}/")
        self.assertEqual(detail.status_code, 200)
        self.assertEqual(detail.json()["poller"]["interval_seconds"], 5)
        self.assertEqual(detail["Cache-Control"], "private, no-store")
        other = get_user_model().objects.create_user("ticket-other")
        other.profile.approved = True
        other.profile.save(update_fields=["approved"])
        self.client.force_login(other)
        self.assertEqual(self.client.get(f"/api/cpu-tickets/{ticket.ticket_id}/").status_code, 404)
        self.assertEqual(self.client.get("/api/cpu-tickets/").json()["tickets"], [])

    def test_authentication_and_fixed_target_are_required(self):
        self.assertEqual(self.client.post(
            "/api/cpu-tickets/", json.dumps({"summary": "CPU", "hostname": "other-host"}),
            content_type="application/json",
        ).status_code, 400)
        self.client.logout()
        self.assertEqual(self.client.get("/api/cpu-tickets/").status_code, 401)

    def test_ticket_creation_requires_csrf_with_session_authentication(self):
        client = Client(enforce_csrf_checks=True)
        client.force_login(self.user)
        self.assertEqual(client.post(
            "/api/cpu-tickets/", json.dumps({"summary": "CPU alert"}),
            content_type="application/json",
        ).status_code, 403)

    def test_detail_tracks_resolved_run_and_report_without_requeueing(self):
        ticket = service.create_cpu_ticket(self.user, "CPU alert")[0]
        run = TicketAgentRun.objects.create(
            run_id="queue-resolved", user=self.user, ticket_text="CPU alert",
            status=TicketAgentRun.STATUS_RESOLVED,
            state={"status": "resolved", "metric": "cpu", "validation": {"healthy": True}},
        )
        ticket.agent_run = run
        ticket.intake_status = DemoCpuTicket.COMPLETE
        ticket.save()
        response = self.client.get(f"/api/cpu-tickets/{ticket.ticket_id}/").json()["ticket"]
        self.assertEqual(response["status"], "resolved")
        self.assertTrue(response["run"]["report_available"])
        self.assertFalse(response["run"]["approval_required"])
        self.assertIn("queue-resolved/report/pdf/", response["report_pdf_url"])