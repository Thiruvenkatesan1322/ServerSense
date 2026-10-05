import json
from datetime import timedelta
from types import SimpleNamespace

from django.contrib.auth.models import User
from django.test import SimpleTestCase, TestCase
from django.utils import timezone

from nmon_monitor.managed_models import TicketAgentRun
from nmon_monitor.services.incident_report_service import (
    build_incident_report,
    render_incident_report_pdf,
    _cpu_evidence_lines,
)


def resolved_run():
    now = timezone.now()
    policy = {
        "policy_id": "serversense_lab:cpu:attempt-1",
        "policy_version": "2026.08.2",
        "metric": "cpu",
        "attempt": 1,
        "action_id": "temporarily_pause_high_cpu_lab_task",
        "description": "Pause the governed process for five seconds.",
        "parameters": {"pause_seconds": 5, "process_cpu_threshold_pct": 20},
        "risk": "low",
    }
    validation = {
        "healthy": True,
        "metric_healthy": True,
        "services_healthy": True,
        "sample_count": 3,
        "sample_interval_seconds": 15,
        "threshold": 80,
        "values": [32.0, 30.0, 29.0],
        "missing_services": [],
    }
    state = {
        "run_id": "report-run",
        "hostname": "serversense_lab",
        "execution_target": "thiru@192.168.36.129",
        "metric": "cpu",
        "status": "resolved",
        "diagnosis": {
            "issue_confirmed": True,
            "reason": "CPU stayed above 80% for all three samples.",
            "measurement_basis": "maximum of aggregate, core and process",
            "sample_count": 3,
            "sample_interval_seconds": 15,
            "threshold": 80,
            "values": [100.0, 99.0, 101.0],
            "aggregate_values": [52.0, 50.0, 51.0],
            "max_core_values": [100.0, 99.0, 100.0],
            "max_lab_process_values": [99.0, 98.0, 101.0],
            "top_lab_processes": [{
                "command": "python3", "pid": 42, "owner": "thiru",
                "cwd": "/home/thiru/serversense_lab_tasks", "cpu_pct": 101.0,
            }],
        },
        "reasoning": {
            "likely_cause": "A governed Python workload was the observed CPU contributor.",
            "confidence": 0.82,
        },
        "policy": policy,
        "attempt_history": [{
            "attempt": 1,
            "policy": policy,
            "action": {"executed": True, "action": policy["action_id"], "pid": 42},
            "validation": validation,
        }],
        "validation": validation,
        "decisions": [{
            "attempt": 1, "decision": "approve", "comment": "Reviewed",
            "decided_by": "operator", "decided_at": now.isoformat(),
        }],
        "service_gate_history": [
            {
                "gate": "diagnosis_baseline", "sample_count": 3,
                "sample_interval_seconds": 5, "services_healthy": True,
                "protected_system_services": ["ssh.service", "cron.service"],
                "protected_user_services": [],
                "excluded_transient_system_services": ["demo.timer"],
            },
            {
                "gate": "pre_action", "sample_count": 3,
                "sample_interval_seconds": 5, "services_healthy": True,
                "missing_services": [],
            },
            {
                "gate": "post_action_validation", "sample_count": 3,
                "sample_interval_seconds": 5, "services_healthy": True,
                "missing_services": [],
            },
        ],
        "proposed_action": {
            "policy_learning": {
                "effective_policy_version": "2026.08.2",
                "source": "deterministic_baseline",
                "learned_policy_active": False,
                "applied_changes": [],
            },
            "risk_assessment": {"score": 0, "level": "low"},
            "recurring_cause_warning": {
                "recurring": True,
                "window_days": 7,
                "real_occurrences": 2,
                "identity_evidence_strength_pct": 95,
                "match_basis": "command_cwd_executable_cmdline",
                "process_identity": {"command": "python3"},
                "real_outcomes": {"resolved": 2},
                "real_timeline": [],
            },
        },
    }
    return SimpleNamespace(
        run_id="report-run",
        ticket_text="INC-001: sustained CPU",
        status="resolved",
        state=state,
        proposed_action=state["proposed_action"],
        created_at=now - timedelta(minutes=4),
        updated_at=now,
    )


class IncidentReportServiceTests(SimpleTestCase):
    def test_all_cpu_report_samples_keep_host_core_and_process_scales(self):
        run = resolved_run()
        run.state['diagnosis']['max_lab_process_values'] = [101.0, 201.0, 250.0]
        run.state['validation']['snapshots'] = [{'cpu': {
            'aggregate_pct': 25.0, 'max_core_pct': 35.0,
            'max_lab_process_pct': 150.0, 'logical_cpu_count': 4,
        }}] * 3
        original_state = json.dumps(run.state)

        report = build_incident_report(run)

        diagnosis = report['diagnosis']['cpu_samples']
        self.assertEqual(len(diagnosis), 3)
        self.assertEqual([item['aggregate_value'] for item in diagnosis], [52.0, 50.0, 51.0])
        self.assertEqual(diagnosis[2]['max_process_value'], 250.0)
        self.assertEqual(diagnosis[2]['process_core_equivalents'], 2.5)
        final_samples = report['resolution']['final_validation']['cpu_samples']
        self.assertEqual([item['max_process_value'] for item in final_samples], [150.0] * 3)
        self.assertEqual(report['resolution']['attempts'][0]['validation']['cpu_samples'], final_samples)
        self.assertIn('250.0% of one logical CPU (2.50 logical CPUs)', _cpu_evidence_lines(report['diagnosis'])[2])
        self.assertTrue(render_incident_report_pdf(report).startswith(b'%PDF'))
        self.assertEqual(json.dumps(run.state), original_state)

    def test_legacy_cpu_report_does_not_relabel_combined_value_as_server_usage(self):
        run = resolved_run()
        run.state['diagnosis'] = {'values': [102.0] * 3}

        report = build_incident_report(run)

        self.assertTrue(all(sample['aggregate_value'] is None for sample in report['diagnosis']['cpu_samples']))
        self.assertIn('Whole-server CPU Not recorded', _cpu_evidence_lines(report['diagnosis'])[0])

    def test_report_explains_resolution_without_claiming_proven_root_cause(self):
        run = resolved_run()
        run.state["reasoning"]["likely_cause"] = "The Python process caused the outage."
        report = build_incident_report(run)

        self.assertEqual(report["executive_summary"]["outcome"], "resolved")
        self.assertEqual(report["executive_summary"]["resolved_by"], "temporarily_pause_high_cpu_lab_task")
        self.assertIn("below the governed threshold", report["executive_summary"]["why_resolved"])
        self.assertEqual(report["cause_assessment"]["causality_status"], "suspected_not_proven")
        self.assertEqual(report["cause_assessment"]["reasoning_confidence_pct"], 82.0)
        self.assertIn("not proof of root cause", report["cause_assessment"]["disclaimer"])
        self.assertIn("correlation, not causation", report["cause_assessment"]["summary"])
        self.assertNotIn("caused the outage", json.dumps(report).lower())
        self.assertEqual(len(report["resolution"]["attempts"]), 1)
        self.assertEqual(len(report["service_protection"]["gates"]), 3)
        self.assertEqual(report["recurrence"]["completed_matches"], 2)
        self.assertNotIn("confirmed root cause", json.dumps(report).lower())

    def test_pdf_contains_a_valid_document(self):
        pdf = render_incident_report_pdf(build_incident_report(resolved_run()))

        self.assertTrue(pdf.startswith(b"%PDF"))
        self.assertGreater(len(pdf), 2000)

    def test_missing_reasoning_confidence_is_not_reported_as_zero(self):
        run = resolved_run()
        run.state["reasoning"] = {
            "summary": "Evidence was gathered, but model reasoning was unavailable.",
            "confidence": 0.0,
        }

        report = build_incident_report(run)

        self.assertFalse(report["cause_assessment"]["reasoning_available"])
        self.assertIsNone(report["cause_assessment"]["reasoning_confidence_pct"])


class IncidentReportApiTests(TestCase):
    def setUp(self):
        self.user = User.objects.create_user("report-owner", password="secret")
        self.other_user = User.objects.create_user("report-other", password="secret")
        source = resolved_run()
        self.run = TicketAgentRun.objects.create(
            run_id=source.run_id,
            user=self.user,
            ticket_text=source.ticket_text,
            status=TicketAgentRun.STATUS_RESOLVED,
            state=source.state,
            proposed_action=source.proposed_action,
        )
        self.report_url = f"/api/incidents/{self.run.run_id}/report/"
        self.pdf_url = f"/api/incidents/{self.run.run_id}/report/pdf/"
        self.client.force_login(self.user)

    def test_owner_can_view_and_download_resolved_report(self):
        report_response = self.client.get(self.report_url)
        pdf_response = self.client.get(self.pdf_url)

        self.assertEqual(report_response.status_code, 200)
        self.assertEqual(report_response.json()["metadata"]["run_id"], self.run.run_id)
        self.assertEqual(report_response["Cache-Control"], "private, no-store")
        self.assertEqual(pdf_response.status_code, 200)
        self.assertEqual(pdf_response["Content-Type"], "application/pdf")
        self.assertIn("attachment", pdf_response["Content-Disposition"])
        self.assertTrue(pdf_response.content.startswith(b"%PDF"))

    def test_other_user_cannot_access_report(self):
        self.client.force_login(self.other_user)

        self.assertEqual(self.client.get(self.report_url).status_code, 404)
        self.assertEqual(self.client.get(self.pdf_url).status_code, 404)

    def test_report_is_withheld_until_resolution_is_verified(self):
        self.run.status = TicketAgentRun.STATUS_ESCALATED
        self.run.save(update_fields=["status"])

        self.assertEqual(self.client.get(self.report_url).status_code, 409)
        self.assertEqual(self.client.get(self.pdf_url).status_code, 409)

    def test_incident_page_contains_post_resolution_report_surface(self):
        response = self.client.get("/incidents/")

        self.assertEqual(response.status_code, 200)
        self.assertContains(response, 'id="resolution-report"')
        self.assertContains(response, "showResolutionReport(evt.report_url")
        self.assertContains(response, "Root-cause assessment")
        self.assertContains(response, 'class="recurrence-watch-details"')
        self.assertContains(response, 'id="live-console"')
        self.assertContains(response, "/api/incidents/start/stream/")
        self.assertContains(response, "Whole server")
        self.assertContains(response, "Busiest CPU")
        self.assertContains(response, "Process (1 CPU)")
        self.assertContains(response, "Application-team review required")
        self.assertContains(response, "Application Team recommendations")
        self.assertContains(response, "CPU process classification")
        self.assertContains(response, "OS processes")
        self.assertContains(response, "Application processes")
        self.assertContains(response, "Recommendations only")
        self.assertContains(response, "Unclassified processes")
        self.assertNotContains(response, "Root (UID 0)")
        self.assertNotContains(response, "Real UID ")
        self.assertNotContains(response, "Effective UID")
        self.assertContains(response, "renderHandoffRecommendations(handoff.recommendations)")
        self.assertContains(response, "Evidence to collect:")
        self.assertContains(response, "Save handoff comments")
        self.assertNotContains(response, "application-handoff-dialog")
        self.assertNotContains(response, "showModal()")
        self.assertNotContains(response, "is preparing to update the ticket")

    def test_application_handoff_includes_clearly_labelled_demo_animation(self):
        response = self.client.get("/incidents/")

        self.assertEqual(response.status_code, 200)
        self.assertContains(response, '<span class="handoff-demo-badge">Preview</span>')
        self.assertNotContains(response, "Synthetic demo")
        self.assertContains(response, "Simulation only. No email is sent and no external ticket is reassigned.")
        self.assertContains(response, "Mail sent successfully with all incident details.")
        self.assertContains(response, "Ticket moved to the manual queue.")
        self.assertContains(response, "Demo complete. Both steps are simulated.")
        self.assertContains(response, "handoffDemoRuns.has(runId)")
        self.assertContains(response, "prefers-reduced-motion: reduce")
        self.assertContains(response, "if(data.proposed_action?.blocked_by_process_owner===true)renderApplicationHandoffDemo(runId,form)")