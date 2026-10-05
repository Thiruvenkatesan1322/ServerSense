import json
from copy import deepcopy
from unittest.mock import Mock, patch

from django.contrib.auth.models import User
from django.core.cache import cache
from django.test import Client, SimpleTestCase, TestCase, TransactionTestCase
from django.utils import timezone

from nmon_monitor.managed_models import ChatSession, TicketAgentRun
from nmon_monitor.services import agent_policy_service
from nmon_monitor.services.cpu_recommendation_service import build_cpu_handoff_recommendations
from nmon_monitor.services.ticket_agent_service import (
    AGENT_SERVER_NAME,
    AGENT_SSH_TARGET,
    TicketAgentWorkflow,
    decide_ticket_agent,
    execute_approved_ticket_agent,
    format_ticket_agent_answer,
    start_ticket_agent,
    ticket_agent_controls,
    record_ticket_agent_handoff,
    stream_execute_approved_ticket_agent,
    stream_start_ticket_agent,
    _investigation_node_event,
)


SERVICE_INVENTORY = {
    "system_services": ["ssh.service", "cron.service"],
    "user_services": [],
    "lab_processes": [],
    "filesystems": [],
}
CONFIRMED_DIAGNOSIS = {
    "hostname": AGENT_SERVER_NAME,
    "metric": "memory",
    "sample_count": 3,
    "values": [90.0, 91.0, 90.5],
    "threshold": 85.0,
    "issue_confirmed": True,
    "reason": "Memory stayed above threshold.",
    "snapshots": [],
    "service_inventory": SERVICE_INVENTORY,
    "top_lab_processes": [{
        "pid": 42, "command": "python3", "cwd": "/home/thiru/serversense_lab_tasks",
        "owner": "root", "owner_uid": 0, "uids": [0] * 4, "cpu_pct": 99.0,
    }],
}
NO_ISSUE_DIAGNOSIS = {
    **CONFIRMED_DIAGNOSIS,
    "values": [40.0, 42.0, 41.0],
    "issue_confirmed": False,
    "reason": "Memory did not stay above threshold.",
}


class FakeVectorDB:
    def search_knowledge(self, _query, n_results=4):
        return [{
            "document": "Previous memory pressure was contained by applying cache limits.",
            "metadata": {"hostname": AGENT_SERVER_NAME, "metric": "memory"},
            "relevance": 0.91,
        }][:n_results]

    def find_similar_timeseries(self, description, hostname=None, n_results=6):
        return [{
            "document": f"Similar rising-memory window for {hostname}: {description}",
            "metadata": {"hostname": hostname},
            "similarity": 0.87,
        }][:n_results]


class FakeGraphContext:
    def agent_context(self, hostname):
        return {
            "hostname": hostname,
            "runbooks": [{"id": "memory-sop"}],
            "policies": [{"id": "memory-attempt-1"}],
        }

    def business_context(self, hostname):
        return {
            "hostname": hostname,
            "team": "Middleware Team",
            "workload": "Payment API",
            "business_services": [{"name": "Payments"}],
            "evidence": {
                "source": "neo4j",
                "hostname": hostname,
                "summary": "Payment API supports Payments.",
            },
        }


class CPUHandoffRecommendationTests(SimpleTestCase):
    def _state(self, command="python3", executable="/usr/bin/python3.14"):
        return {
            "metric": "cpu", "hostname": AGENT_SERVER_NAME,
            "diagnosis": {
                "issue_confirmed": True, "threshold": 80,
                "aggregate_values": [51.0, 52.0, 50.0],
                "max_core_values": [100.0, 99.0, 100.0],
                "top_lab_processes": [{
                    "pid": 88542, "owner": "thiru", "owner_uid": 1000,
                    "uids": [1000] * 4, "command": command,
                    "executable": executable, "cpu_pct": value,
                    "cwd": "/home/thiru/serversense_lab_tasks",
                } for value in (99.0, 102.0, 101.0)],
            },
        }

    def test_python_guidance_uses_actual_process_evidence_and_kb_ids(self):
        state = self._state()
        original = deepcopy(state)

        result = build_cpu_handoff_recommendations(state)

        self.assertEqual(result["runtime"], "python")
        self.assertEqual(result["knowledge_base"]["id"], "KB-CPU-PYTHON")
        self.assertEqual(result["evidence"]["process"]["pid"], 88542)
        self.assertEqual(result["evidence"]["process_cpu_values"], [99.0, 102.0, 101.0])
        self.assertIn("102.0%", result["summary"])
        self.assertTrue(any("profile" in item["title"] for item in result["items"]))
        self.assertTrue(all(item["id"].startswith("PY-CPU-") for item in result["items"]))
        self.assertIn("not a proven root cause", result["caution"])
        self.assertEqual(state, original)

    def test_unrelated_process_does_not_receive_python_guidance(self):
        state = self._state(command="node", executable="/usr/bin/node")
        for process in state["diagnosis"]["top_lab_processes"]:
            process["cmdline"] = "node python3 workload.py"
            process["cwd"] = "/opt/python-service"

        result = build_cpu_handoff_recommendations(state)

        self.assertEqual(result["runtime"], "unclassified")
        self.assertEqual(result["knowledge_base"]["id"], "KB-CPU-APPLICATION")
        self.assertTrue(all(item["id"].startswith("APP-CPU-") for item in result["items"]))

    def test_missing_identity_and_cpu_values_do_not_invent_a_python_service(self):
        state = self._state()
        state["diagnosis"]["top_lab_processes"] = []

        result = build_cpu_handoff_recommendations(state)

        self.assertEqual(result["runtime"], "unclassified")
        self.assertEqual(result["evidence"]["process"], {})
        self.assertEqual(result["evidence"]["process_cpu_values"], [])
        self.assertNotIn("reached", result["summary"])

    def test_recommendations_do_not_enable_non_root_approval(self):
        run = TicketAgentRun(
            run_id="application-review", ticket_text="CPU pressure",
            status=TicketAgentRun.STATUS_ESCALATED, state=self._state(),
        )

        controls = ticket_agent_controls(run)

        self.assertFalse(controls["approval_required"])
        self.assertTrue(controls["manual_handoff_required"])
        self.assertEqual(controls["manual_handoff"]["recommendations"]["runtime"], "python")
        self.assertFalse(controls["manual_handoff"]["external_delivery"])

    def test_busiest_root_process_cannot_hide_non_root_recommendations(self):
        state = self._state()
        application_samples = state['diagnosis']['top_lab_processes']
        root_samples = [{
            **process, 'pid': 98486, 'owner': 'root', 'owner_uid': 0,
            'uids': [0] * 4, 'cpu_pct': 105.0,
        } for process in application_samples]
        state['diagnosis']['top_lab_processes'] = root_samples
        state['diagnosis']['process_samples'] = root_samples + application_samples
        run = TicketAgentRun(
            run_id='mixed-review', ticket_text='CPU pressure',
            status=TicketAgentRun.STATUS_AWAITING_APPROVAL, state=state,
            proposed_action={'approval_required': True, 'execution_allowed': True},
        )

        controls = ticket_agent_controls(run)

        self.assertFalse(controls['approval_required'])
        self.assertTrue(controls['manual_handoff_required'])
        self.assertEqual([item['pid'] for item in controls['process_groups']['root']], [98486])
        self.assertEqual([item['pid'] for item in controls['process_groups']['non_root']], [88542])
        recommendation = controls['manual_handoff']['recommendations']
        self.assertEqual(recommendation['runtime'], 'python')
        self.assertEqual(recommendation['evidence']['ownership_classification'], 'non_root')
        self.assertEqual(recommendation['evidence']['process']['pid'], 88542)
        self.assertEqual(recommendation['evidence']['process_cpu_values'], [99.0, 102.0, 101.0])

    @patch("nmon_monitor.services.cpu_recommendation_service._load_knowledge_base", side_effect=OSError)
    def test_knowledge_unavailable_keeps_manual_handoff_blocked(self, _knowledge):
        run = TicketAgentRun(
            run_id="application-review", ticket_text="CPU pressure",
            status=TicketAgentRun.STATUS_ESCALATED, state=self._state(),
        )

        controls = ticket_agent_controls(run)

        self.assertFalse(controls["approval_required"])
        self.assertEqual(controls["manual_handoff"]["recommendations"]["status"], "unavailable")

    def test_non_cpu_or_unconfirmed_incident_has_no_cpu_recommendations(self):
        state = self._state()
        state["metric"] = "memory"
        self.assertEqual(build_cpu_handoff_recommendations(state), {})
        state["metric"] = "cpu"
        state["diagnosis"]["issue_confirmed"] = False
        self.assertEqual(build_cpu_handoff_recommendations(state), {})


class TicketAgentWorkflowTests(SimpleTestCase):
    def test_execution_time_non_root_load_stops_without_validation_or_retry(self):
        root_process = CONFIRMED_DIAGNOSIS['top_lab_processes'][0]
        non_root_process = {
            **root_process, 'pid': 100312, 'owner': 'thiru', 'owner_uid': 1000,
            'uids': [1000] * 4, 'cpu_pct': 97.0,
        }
        execution = {
            'executed': False, 'blocked_by_process_owner': True,
            'reason': 'Non-root CPU load requires Application Team review.',
            'observed_processes': [root_process, non_root_process],
        }
        action = Mock(return_value=execution)
        validation = Mock()
        workflow = TicketAgentWorkflow(
            action_executor=action, validation_func=validation,
            service_check_func=self._healthy_service_check,
        )
        run = TicketAgentRun(
            run_id='execution-ownership-check', ticket_text='CPU pressure',
            status=TicketAgentRun.STATUS_APPROVED,
            state={
                'hostname': AGENT_SERVER_NAME, 'execution_target': AGENT_SSH_TARGET,
                'metric': 'cpu', 'attempt': 1, 'status': TicketAgentRun.STATUS_APPROVED,
                'diagnosis': {**CONFIRMED_DIAGNOSIS, 'metric': 'cpu'},
                'service_inventory': SERVICE_INVENTORY, 'attempt_history': [],
                'proposed_action': {'approval_required': True, 'execution_allowed': True},
            },
        )

        with patch.object(run, 'save'):
            events = list(stream_execute_approved_ticket_agent(run, workflow=workflow))

        action.assert_called_once()
        validation.assert_not_called()
        self.assertIn(('act', 'blocked'), [(event['phase'], event['status']) for event in events])
        self.assertFalse(any(event['phase'] == 'validate' for event in events))
        final = events[-1]
        self.assertEqual(final['status'], TicketAgentRun.STATUS_ESCALATED)
        self.assertFalse(final['approval_required'])
        self.assertTrue(final['manual_handoff_required'])
        self.assertFalse(final['report_available'])
        self.assertEqual(run.state['attempt'], 1)
        self.assertEqual(run.state['escalation']['reason'], execution['reason'])
        self.assertEqual(
            final['manual_handoff']['recommendations']['evidence']['process']['pid'],
            100312,
        )

    def test_mixed_cpu_contributors_stop_before_approval_and_before_action(self):
        root_process = {
            'pid': 98486, 'owner': 'root', 'owner_uid': 0,
            'uids': [0] * 4, 'command': 'python3', 'cpu_pct': 99.4,
        }
        non_root_process = {
            **root_process, 'pid': 100312, 'owner': 'thiru',
            'owner_uid': 1000, 'uids': [1000] * 4, 'cpu_pct': 97.0,
        }
        diagnosis = {
            **CONFIRMED_DIAGNOSIS, 'metric': 'cpu', 'threshold': 80.0,
            'top_lab_processes': [root_process] * 3,
            'process_samples': [root_process, non_root_process] * 3,
        }
        chat = Mock()
        action = Mock()
        workflow = TicketAgentWorkflow(
            chat=chat, action_executor=action,
            diagnosis_func=Mock(return_value=diagnosis),
        )

        state = workflow.invoke('Investigate CPU pressure')

        self.assertEqual(state['status'], TicketAgentRun.STATUS_ESCALATED)
        self.assertFalse(state['proposed_action']['approval_required'])
        self.assertIn('100312', state['proposed_action']['selected_action'])
        self.assertIn('Application process', state['proposed_action']['selected_action'])
        self.assertIn('Application Team', state['proposed_action']['selected_action'])
        self.assertNotIn('root-owned', format_ticket_agent_answer(state))
        self.assertNotIn('non-root', format_ticket_agent_answer(state))
        self.assertNotIn('UID', format_ticket_agent_answer(state))
        chat.assert_not_called()
        action.assert_not_called()

        resumed = workflow.resume_after_approval({
            **state, 'status': TicketAgentRun.STATUS_APPROVED,
            'proposed_action': {'approval_required': True, 'execution_allowed': True},
        })

        self.assertEqual(resumed['status'], TicketAgentRun.STATUS_FAILED)
        self.assertFalse(resumed['proposed_action']['execution_allowed'])
        action.assert_not_called()

    def test_idle_non_root_process_does_not_change_root_contributor_classification(self):
        root_process = CONFIRMED_DIAGNOSIS['top_lab_processes'][0]
        diagnosis = {
            **CONFIRMED_DIAGNOSIS, 'metric': 'cpu',
            'process_samples': [root_process, {
                'pid': 2058, 'owner': 'thiru', 'owner_uid': 1000,
                'uids': [1000] * 4, 'command': 'bash', 'cpu_pct': 0.0,
            }],
        }
        workflow = TicketAgentWorkflow(
            chat=self._chat, graph_context_factory=FakeGraphContext,
            diagnosis_func=Mock(return_value=diagnosis),
            recurring_cause_func=Mock(return_value={'recurring': False}),
        )

        state = workflow.invoke('Investigate CPU pressure')

        self.assertEqual(state['status'], TicketAgentRun.STATUS_AWAITING_APPROVAL)
        self.assertTrue(state['proposed_action']['approval_required'])

    def test_cpu_completion_event_preserves_separate_sample_scales(self):
        samples = [{
            "aggregate_value": 51.7, "max_core_value": 100.0,
            "max_process_value": 102.0, "process_core_equivalents": 1.02,
            "logical_cpu_count": 2,
        }] * 3
        event = _investigation_node_event("diagnose", {
            "diagnosis": {"metric": "cpu", "values": [102.0] * 3, "cpu_samples": samples},
        })

        self.assertEqual(event["diagnosis"]["cpu_samples"], samples)

    def test_non_root_cpu_incident_stops_before_proposal_or_execution(self):
        for process in (
            {"pid": 42, "owner": "thiru", "owner_uid": 1000, "uids": [1000] * 4},
            {"pid": 42, "owner": "root"},
            {"pid": 42, "owner": "root", "owner_uid": 0, "uids": [1000, 0, 0, 0]},
        ):
            with self.subTest(process=process):
                chat = Mock()
                action = Mock()
                workflow = TicketAgentWorkflow(
                    chat=chat,
                    diagnosis_func=Mock(return_value={
                        **CONFIRMED_DIAGNOSIS, "metric": "cpu",
                        "top_lab_processes": [process],
                    }),
                    action_executor=action,
                )

                state = workflow.invoke("Investigate CPU pressure")

                self.assertEqual(state["status"], TicketAgentRun.STATUS_ESCALATED)
                self.assertFalse(state["proposed_action"]["approval_required"])
                self.assertFalse(state["proposed_action"]["execution_allowed"])
                self.assertFalse(state["execution"]["executed"])
                self.assertEqual(state["attempt_history"], [])
                self.assertIn("Skipped", format_ticket_agent_answer(state))
                chat.assert_not_called()
                action.assert_not_called()

    def test_previously_approved_non_root_cpu_run_is_blocked_before_action(self):
        action = Mock()
        service_check = Mock()
        workflow = TicketAgentWorkflow(action_executor=action, service_check_func=service_check)

        state = workflow.resume_after_approval({
            "status": TicketAgentRun.STATUS_APPROVED,
            "metric": "cpu", "attempt": 1,
            "diagnosis": {"top_lab_processes": [{
                "pid": 42, "owner": "thiru", "owner_uid": 1000, "uids": [1000] * 4,
            }]},
        })

        self.assertEqual(state["status"], TicketAgentRun.STATUS_FAILED)
        self.assertTrue(state["proposed_action"]["blocked_by_process_owner"])
        self.assertFalse(state["proposed_action"]["execution_allowed"])
        action.assert_not_called()
        service_check.assert_not_called()

    def setUp(self):
        self.service_check_patcher = patch(
            "nmon_monitor.services.serversense_lab_service.check_serversense_lab_services",
            side_effect=self._healthy_service_check,
        )
        self.service_check_patcher.start()
        self.addCleanup(self.service_check_patcher.stop)

    @staticmethod
    def _healthy_service_check(baseline, gate):
        return {
            "gate": gate,
            "sample_count": 3,
            "sample_interval_seconds": 5,
            "confirmation_rule": "missing_from_all_samples",
            "services_healthy": True,
            "missing_services": [],
            "protected_system_services": list(baseline.get("system_services") or []),
            "protected_user_services": list(baseline.get("user_services") or []),
            "service_inventory": baseline,
        }

    def _chat(self, **_kwargs):
        return {"message": {"content": (
            '{"summary":"Memory pressure is rising.",'
            '"likely_cause":"Sustained application memory growth.",'
            '"confidence":0.82,"risks":["OOM"],'
            '"evidence_refs":["timescaledb","qdrant","neo4j"]}'
        )}}

    def test_workflow_collects_read_tools_and_stops_for_approval(self):
        workflow = TicketAgentWorkflow(
            chat=self._chat,
            vector_db_factory=FakeVectorDB,
            graph_context_factory=FakeGraphContext,
            diagnosis_func=Mock(return_value=CONFIRMED_DIAGNOSIS),
        )

        state = workflow.invoke("Investigate memory pressure")

        self.assertEqual(state["status"], "awaiting_approval")
        self.assertEqual(state["hostname"], AGENT_SERVER_NAME)
        self.assertEqual(state["metric"], "memory")
        self.assertEqual(state["execution_target"], "root@192.168.36.129")
        self.assertEqual(state["selected_tools"], [
            "skill_guidance", "neo4j_context", "governed_playbook",
        ])
        self.assertEqual(state["proposed_action"]["execution_mode"], "ssh_after_approval")
        self.assertTrue(state["proposed_action"]["approval_required"])
        self.assertEqual(
            state["proposed_action"]["execution_target"], AGENT_SSH_TARGET
        )
        self.assertTrue(state["proposed_action"]["execution_allowed"])
        self.assertEqual(
            state["proposed_action"]["execution_action"],
            "terminate_high_memory_lab_task",
        )
        self.assertIn(
            "/home/thiru/serversense_lab_tasks",
            state["proposed_action"]["selected_action"],
        )
        answer = format_ticket_agent_answer(state)
        self.assertIn("MEMORY Incident Confirmed", answer)
        self.assertIn("Selected Plan", answer)
        self.assertNotIn("Available MEMORY Resolution Options", answer)
        self.assertNotIn("Selected Read-Only Tools", answer)
        self.assertGreaterEqual(len(state["evidence"]), 3)
        self.assertEqual(state["reasoning"]["confidence"], 0.82)
        answer = format_ticket_agent_answer(state)
        self.assertIn("Approval Required", answer)
        self.assertIn("never executes LLM-generated shell text", answer)
        self.assertIn("Policy Learning (weekly offline RL)", answer)
        self.assertIn("Effective policy: `2026.08.2`", answer)
        self.assertIn("Protected Service Baseline", answer)
        self.assertIn("a service must appear in all three samples", answer)
        self.assertEqual(
            [item["gate"] for item in state["service_gate_history"]],
            ["diagnosis_baseline", "pre_approval"],
        )

    def test_cpu_answer_distinguishes_aggregate_and_busiest_core(self):
        state = {
            "status": TicketAgentRun.STATUS_AWAITING_APPROVAL,
            "hostname": AGENT_SERVER_NAME,
            "execution_target": AGENT_SSH_TARGET,
            "metric": "cpu",
            "diagnosis": {
                "values": [100.0, 100.0, 100.0],
                "aggregate_values": [50.5, 50.7, 49.7],
                "max_core_values": [100.0, 100.0, 100.0],
                "max_lab_process_values": [99.6, 99.7, 99.5],
                "reason": "CPU max-core utilization stayed at or above 80.0%.",
            },
            "plan": [],
            "selected_tools": [],
            "context": {},
            "reasoning": {"confidence": 1.0},
            "proposed_action": {
                "selected_action": "Pause eligible task.",
                "risk": "low",
                "verify": "CPU recovers.",
                "rollback": "Resume task.",
                "recurring_cause_warning": {
                    "recurring": True,
                    "prior_occurrences": 2,
                    "occurrences_including_current": 3,
                    "window_days": 7,
                    "first_seen": "2026-08-21T10:00:00+00:00",
                    "last_seen": "2026-08-25T11:00:00+00:00",
                    "process_identity": {
                        "command": "python3",
                        "cwd": "/home/thiru/serversense_lab_tasks/cpu",
                    },
                    "identity_confidence_pct": 70.0,
                    "match_basis": "command_cwd",
                    "outcomes": {"resolved": 1, "escalated": 1},
                    "timeline": [{
                        "observed_at": "2026-08-25T11:00:00+00:00",
                        "run_id": "old-run",
                        "pid": 42,
                        "status": "escalated",
                        "attempts": 3,
                    }],
                },
            },
        }

        answer = format_ticket_agent_answer(state)

        self.assertIn(
            "Evidence: aggregate peak 50.7%, busiest core 100.0%, governed process 99.7%",
            answer,
        )
        self.assertNotIn("Selected Read-Only Tools", answer)
        self.assertIn("Recurring Process Advisory", answer)
        self.assertIn("2 completed incident(s)", answer)
        self.assertIn("Match evidence strength: 70.0%", answer)
        self.assertIn("Recommendation:** investigate", answer)
        self.assertLess(
            answer.index("Recurring Process Advisory"),
            answer.index("Approval Required"),
        )
        structured_answer = format_ticket_agent_answer(
            state, include_recurring_warning=False
        )
        self.assertNotIn("Recurring Process Advisory", structured_answer)

    def test_running_applications_deduplicates_same_process_across_samples(self):
        diagnosis = {
            **CONFIRMED_DIAGNOSIS,
            "metric": "cpu",
            "top_lab_processes": [
                {
                    "command": "python3", "pid": 42,
                    "cwd": "/home/thiru/serversense_lab_tasks",
                    "owner": "root", "owner_uid": 0, "uids": [0] * 4, "cpu_pct": value,
                }
                for value in (98.0, 101.0, 99.0)
            ],
        }
        recurrence = {
            "recurring": True,
            "prior_occurrences": 3,
            "occurrences_including_current": 4,
            "window_days": 7,
            "process_identity": {
                "command": "python3",
                "cwd": "/home/thiru/serversense_lab_tasks",
                "owner": "root",
            },
            "identity_evidence_strength_pct": 60.0,
            "match_basis": "command_cwd",
            "first_seen": "2026-08-21T10:00:00+00:00",
            "last_seen": "2026-08-26T10:00:00+00:00",
            "outcomes": {"resolved": 3},
            "timeline": [],
            "root_cause_not_proven": True,
        }
        workflow = TicketAgentWorkflow(
            chat=self._chat,
            vector_db_factory=FakeVectorDB,
            graph_context_factory=FakeGraphContext,
            diagnosis_func=Mock(return_value=diagnosis),
            recurring_cause_func=Mock(return_value=recurrence),
        )

        state = workflow.invoke("Investigate CPU pressure")
        processes = state["proposed_action"]["running_applications"]["top_processes"]
        answer = format_ticket_agent_answer(state)

        self.assertEqual(len(processes), 1)
        self.assertEqual(processes[0]["cpu_pct"], 101.0)
        self.assertEqual(processes[0]["owner"], "root")
        self.assertEqual(state["proposed_action"]["recurring_cause_warning"], recurrence)
        self.assertIn("Match evidence strength: 60.0%", answer)
        self.assertIn("owner root", answer)

    def test_alternate_ssh_target_is_rejected_before_tool_selection(self):
        workflow = TicketAgentWorkflow(
            chat=self._chat,
            vector_db_factory=FakeVectorDB,
            graph_context_factory=FakeGraphContext,
            diagnosis_func=Mock(return_value=CONFIRMED_DIAGNOSIS),
        )

        with self.assertRaisesRegex(ValueError, "restricted to root@192.168.36.129"):
            workflow.invoke("Investigate memory and ssh root@10.0.0.8")

    def test_legacy_monitored_server_is_rejected(self):
        workflow = TicketAgentWorkflow(
            chat=self._chat,
            vector_db_factory=FakeVectorDB,
            graph_context_factory=FakeGraphContext,
            diagnosis_func=Mock(return_value=CONFIRMED_DIAGNOSIS),
        )

        with self.assertRaisesRegex(ValueError, "only operate on serversense_lab"):
            workflow.invoke("Reduce CPU on prod-server-04")

    def test_authorized_ssh_target_is_preserved(self):
        workflow = TicketAgentWorkflow(
            chat=self._chat,
            vector_db_factory=FakeVectorDB,
            graph_context_factory=FakeGraphContext,
            diagnosis_func=Mock(return_value=CONFIRMED_DIAGNOSIS),
        )

        state = workflow.invoke(
            "Investigate memory on ssh root@192.168.36.129"
        )

        self.assertEqual(state["execution_target"], AGENT_SSH_TARGET)
        self.assertEqual(state["hostname"], AGENT_SERVER_NAME)

    def test_tool_failure_is_isolated_and_proposal_still_pauses(self):
        def broken_graph_context():
            raise RuntimeError("Neo4j offline")

        workflow = TicketAgentWorkflow(
            chat=self._chat,
            vector_db_factory=FakeVectorDB,
            graph_context_factory=broken_graph_context,
            diagnosis_func=Mock(return_value=CONFIRMED_DIAGNOSIS),
        )

        state = workflow.invoke("Investigate CPU pressure")

        self.assertEqual(state["status"], "awaiting_approval")
        self.assertTrue(any("neo4j_context" in item for item in state["errors"]))
        self.assertTrue(state["context"]["neo4j_context"]["unavailable"])
        self.assertEqual(state["proposed_action"]["execution_mode"], "ssh_after_approval")

    def test_cpu_workflow_grounds_proposal_in_skill(self):
        workflow = TicketAgentWorkflow(
            chat=self._chat,
            vector_db_factory=FakeVectorDB,
            graph_context_factory=FakeGraphContext,
            diagnosis_func=Mock(return_value=CONFIRMED_DIAGNOSIS),
        )

        state = workflow.invoke("Investigate CPU pressure")

        self.assertEqual(
            state["context"]["skill_guidance"]["skill_id"], "cpu_troubleshooting"
        )
        self.assertEqual(state["proposed_action"]["skill_id"], "cpu_troubleshooting")
        self.assertIn(
            "Pause High CPU Process",
            state["proposed_action"]["governed_actions"]["executable"],
        )
        self.assertIn(
            "Terminate Runaway CPU Process",
            state["proposed_action"]["governed_actions"]["executable"],
        )
        self.assertTrue(
            any(item.get("source") == "skill" for item in state["evidence"])
        )
        self.assertIn(
            "Governed actions (cpu_troubleshooting)",
            format_ticket_agent_answer(state),
        )

    def test_graph_risk_context_forces_mandatory_approval_and_discloses_apps(self):
        class HighRiskGraphContext(FakeGraphContext):
            def agent_context(self, hostname):
                return {
                    "hostname": hostname,
                    "workload": "Oracle Billing",
                    "runbooks": [{"id": "cpu-sop"}],
                    "policies": [{"id": "cpu-attempt-1"}],
                }

            def agent_risk_context(self, hostname):
                return {
                    "is_production": True,
                    "tier": "tier1",
                    "criticalities": ["critical"],
                    "active_incidents": [{"id": "INC-1"}],
                    "recent_deployments": [{"id": "DEP-1"}],
                }

        workflow = TicketAgentWorkflow(
            chat=self._chat,
            vector_db_factory=FakeVectorDB,
            graph_context_factory=HighRiskGraphContext,
            diagnosis_func=Mock(return_value=CONFIRMED_DIAGNOSIS),
        )

        state = workflow.invoke("Investigate CPU pressure")

        assessment = state["proposed_action"]["risk_assessment"]
        self.assertEqual(assessment["level"], "critical")
        self.assertTrue(assessment["approval_mandatory"])
        self.assertTrue(state["proposed_action"]["approval_mandatory"])
        answer = format_ticket_agent_answer(state)
        self.assertIn("Risk Assessment (graph-informed)", answer)
        self.assertIn("MANDATORY", answer)
        self.assertIn("Running Applications", answer)
        self.assertIn("Oracle Billing", answer)

    def test_no_sustained_issue_stops_before_planning(self):
        vector_db_factory = Mock()
        graph_context_factory = Mock()
        workflow = TicketAgentWorkflow(
            chat=self._chat,
            vector_db_factory=vector_db_factory,
            graph_context_factory=graph_context_factory,
            diagnosis_func=Mock(return_value=NO_ISSUE_DIAGNOSIS),
        )

        state = workflow.invoke("Investigate memory pressure")

        self.assertEqual(state["status"], TicketAgentRun.STATUS_NO_ISSUE)
        self.assertFalse(state["proposed_action"]["approval_required"])
        vector_db_factory.assert_not_called()
        graph_context_factory.assert_not_called()

    def test_failed_validation_prepares_fresh_approval_for_attempt_two(self):
        action = Mock(return_value={
            "executed": True, "metric": "memory", "attempt": 1,
            "hostname": AGENT_SERVER_NAME,
        })
        validation = Mock(return_value={
            "healthy": False, "metric_healthy": False,
            "services_healthy": True, "missing_services": [],
        })
        workflow = TicketAgentWorkflow(
            chat=self._chat,
            vector_db_factory=FakeVectorDB,
            graph_context_factory=FakeGraphContext,
            diagnosis_func=Mock(return_value=CONFIRMED_DIAGNOSIS),
            action_executor=action,
            validation_func=validation,
        )
        state = workflow.invoke("Investigate memory pressure")
        execution_policy = state["policy"]
        state["status"] = TicketAgentRun.STATUS_APPROVED

        resumed = workflow.resume_after_approval(state)

        self.assertEqual(resumed["status"], TicketAgentRun.STATUS_AWAITING_APPROVAL)
        self.assertEqual(resumed["attempt"], 2)
        self.assertEqual(resumed["policy"]["attempt"], 2)
        self.assertEqual(len(resumed["attempt_history"]), 1)
        action.assert_called_once_with(
            "memory", attempt=1, policy=execution_policy
        )

    def test_healthy_validation_resolves(self):
        workflow = TicketAgentWorkflow(
            chat=self._chat,
            vector_db_factory=FakeVectorDB,
            graph_context_factory=FakeGraphContext,
            diagnosis_func=Mock(return_value=CONFIRMED_DIAGNOSIS),
            action_executor=Mock(return_value={
                "executed": True, "metric": "memory", "attempt": 1,
                "hostname": AGENT_SERVER_NAME,
            }),
            validation_func=Mock(return_value={
                "healthy": True, "metric_healthy": True,
                "services_healthy": True, "missing_services": [],
            }),
        )
        state = workflow.invoke("Investigate memory pressure")
        state["status"] = TicketAgentRun.STATUS_APPROVED

        resumed = workflow.resume_after_approval(state)

        self.assertEqual(resumed["status"], TicketAgentRun.STATUS_RESOLVED)

    def test_third_failed_validation_escalates(self):
        workflow = TicketAgentWorkflow(
            chat=self._chat,
            vector_db_factory=FakeVectorDB,
            graph_context_factory=FakeGraphContext,
            diagnosis_func=Mock(return_value=CONFIRMED_DIAGNOSIS),
            action_executor=Mock(return_value={
                "executed": False, "metric": "memory", "attempt": 3,
                "hostname": AGENT_SERVER_NAME,
            }),
            validation_func=Mock(return_value={
                "healthy": False, "metric_healthy": False,
                "services_healthy": True, "missing_services": [],
            }),
        )
        state = workflow.invoke("Investigate memory pressure")
        state.update({
            "attempt": 3,
            "policy": agent_policy_service.policy_for("memory", 3),
            "status": TicketAgentRun.STATUS_APPROVED,
        })

        resumed = workflow.resume_after_approval(state)

        self.assertEqual(resumed["status"], TicketAgentRun.STATUS_ESCALATED)
        self.assertTrue(resumed["escalation"]["human_action_required"])

    def test_service_regression_escalates_without_relaxing_policy(self):
        workflow = TicketAgentWorkflow(
            chat=self._chat,
            vector_db_factory=FakeVectorDB,
            graph_context_factory=FakeGraphContext,
            diagnosis_func=Mock(return_value=CONFIRMED_DIAGNOSIS),
            action_executor=Mock(return_value={
                "executed": True, "metric": "memory", "attempt": 1,
                "hostname": AGENT_SERVER_NAME,
            }),
            validation_func=Mock(return_value={
                "healthy": False, "metric_healthy": True,
                "services_healthy": False, "missing_services": ["cron.service"],
            }),
        )
        state = workflow.invoke("Investigate memory pressure")
        state["status"] = TicketAgentRun.STATUS_APPROVED

        resumed = workflow.resume_after_approval(state)

        self.assertEqual(resumed["status"], TicketAgentRun.STATUS_ESCALATED)
        self.assertEqual(resumed["attempt"], 1)
        self.assertIn("service regression", resumed["escalation"]["reason"])

    def test_missing_service_before_approval_blocks_plan(self):
        service_check = Mock(return_value={
            "gate": "pre_approval",
            "sample_count": 3,
            "sample_interval_seconds": 5,
            "services_healthy": False,
            "missing_services": ["cron.service"],
        })
        workflow = TicketAgentWorkflow(
            chat=self._chat,
            vector_db_factory=FakeVectorDB,
            graph_context_factory=FakeGraphContext,
            diagnosis_func=Mock(return_value=CONFIRMED_DIAGNOSIS),
            service_check_func=service_check,
        )

        state = workflow.invoke("Investigate memory pressure")

        self.assertEqual(state["status"], TicketAgentRun.STATUS_FAILED)
        self.assertFalse(state["proposed_action"]["execution_allowed"])
        self.assertFalse(state["proposed_action"]["approval_required"])
        self.assertIn("cron.service", format_ticket_agent_answer(state))

    def test_missing_service_before_action_blocks_ssh_execution(self):
        healthy = self._healthy_service_check(SERVICE_INVENTORY, "pre_approval")
        blocked = {
            "gate": "pre_action",
            "sample_count": 3,
            "sample_interval_seconds": 5,
            "services_healthy": False,
            "missing_services": ["ssh.service"],
        }
        service_check = Mock(side_effect=[healthy, blocked])
        action = Mock()
        workflow = TicketAgentWorkflow(
            chat=self._chat,
            vector_db_factory=FakeVectorDB,
            graph_context_factory=FakeGraphContext,
            diagnosis_func=Mock(return_value=CONFIRMED_DIAGNOSIS),
            action_executor=action,
            validation_func=Mock(),
            service_check_func=service_check,
        )
        state = workflow.invoke("Investigate memory pressure")
        state["status"] = TicketAgentRun.STATUS_APPROVED

        resumed = workflow.resume_after_approval(state)

        self.assertEqual(resumed["status"], TicketAgentRun.STATUS_FAILED)
        self.assertFalse(resumed["proposed_action"]["execution_allowed"])
        action.assert_not_called()


class TicketAgentInvestigationStreamTests(TransactionTestCase):
    def setUp(self):
        self.user = User.objects.create_user("stream-operator", password="secret")

    def test_stream_emits_measured_progress_and_persists_final_state(self):
        def diagnosis(metric, progress_callback=None):
            for sample_index, value in enumerate((90.0, 91.0, 90.5), start=1):
                progress_callback({
                    "kind": "metric_sample", "stage": "diagnosis",
                    "metric": metric, "sample_index": sample_index,
                    "sample_count": 3, "value": value, "threshold": 85.0,
                })
            for sample_index in range(1, 4):
                progress_callback({
                    "kind": "service_sample", "stage": "service_baseline",
                    "sample_index": sample_index, "sample_count": 3,
                    "system_service_count": 2, "user_service_count": 0,
                })
            return CONFIRMED_DIAGNOSIS

        def service_check(baseline, gate, progress_callback=None):
            for sample_index in range(1, 4):
                progress_callback({
                    "kind": "service_sample", "stage": gate,
                    "sample_index": sample_index, "sample_count": 3,
                    "system_service_count": len(baseline.get("system_services") or []),
                    "user_service_count": len(baseline.get("user_services") or []),
                })
            return {
                "gate": gate, "sample_count": 3, "sample_interval_seconds": 5,
                "services_healthy": True, "missing_services": [],
                "protected_system_services": baseline.get("system_services") or [],
                "protected_user_services": baseline.get("user_services") or [],
                "service_inventory": baseline,
            }

        workflow = TicketAgentWorkflow(
            chat=lambda **_kwargs: {"message": {"content": (
                '{"summary":"Measured memory pressure.",'
                '"likely_cause":"Observed workload correlation.",'
                '"confidence":0.8,"risks":[],"evidence_refs":[]}'
            )}},
            vector_db_factory=FakeVectorDB,
            graph_context_factory=FakeGraphContext,
            diagnosis_func=diagnosis,
            service_check_func=service_check,
            recurring_cause_func=Mock(return_value={"recurring": False}),
        )

        events = list(stream_start_ticket_agent(
            "Investigate memory pressure", self.user, workflow=workflow
        ))

        metric_samples = [
            event for event in events
            if event.get("kind") == "metric_sample"
        ]
        self.assertEqual([event["value"] for event in metric_samples], [90.0, 91.0, 90.5])
        self.assertIn(("baseline", "sample"), [
            (event["phase"], event["status"]) for event in events
        ])
        self.assertIn(("evidence", "done"), [
            (event["phase"], event["status"]) for event in events
        ])
        self.assertIn(("policy", "done"), [
            (event["phase"], event["status"]) for event in events
        ])
        self.assertEqual(events[-1]["phase"], "final")
        self.assertEqual(events[-1]["agent_status"], TicketAgentRun.STATUS_AWAITING_APPROVAL)
        run = TicketAgentRun.objects.get(run_id=events[-1]["agent_run_id"])
        self.assertEqual(run.user, self.user)
        self.assertEqual(run.state["status"], TicketAgentRun.STATUS_AWAITING_APPROVAL)


class TicketAgentPersistenceTests(TestCase):
    def setUp(self):
        self.user = User.objects.create_user("ticket-operator", password="secret")
        self.session = ChatSession.objects.create(
            session_id="ticket-agent-session", user=self.user
        )

    def test_approval_records_decision_without_execution(self):
        workflow = Mock()
        workflow.invoke.return_value = {
            "run_id": "run-001",
            "ticket": "Investigate memory pressure",
            "hostname": "prod-server-04",
            "metric": "memory",
            "plan": ["Collect evidence"],
            "selected_tools": ["timescale_analysis"],
            "context": {},
            "evidence": [],
            "reasoning": {"confidence": 0.8},
            "proposed_action": {
                "selected_action": "Apply a cache limit after operator review.",
                "execution_mode": "proposal_only",
                "approval_required": True,
            },
            "status": TicketAgentRun.STATUS_AWAITING_APPROVAL,
            "errors": [],
        }
        run = start_ticket_agent(
            "Investigate memory pressure",
            self.user,
            session_id=self.session.session_id,
            workflow=workflow,
        )

        decided = decide_ticket_agent(
            run.run_id, self.user, "approve", "Reviewed by operator"
        )

        self.assertEqual(decided.status, TicketAgentRun.STATUS_APPROVED)
        self.assertEqual(decided.state["operator_decision"], "approve")
        self.assertEqual(decided.proposed_action["execution_mode"], "proposal_only")
        self.assertFalse(decided.state.get("executed", False))
        with self.assertRaisesRegex(ValueError, "no longer awaiting approval"):
            decide_ticket_agent(run.run_id, self.user, "reject")

    def test_user_cannot_decide_another_users_run(self):
        other = User.objects.create_user("other-operator", password="secret")
        TicketAgentRun.objects.create(
            run_id="run-private",
            user=self.user,
            ticket_text="Private ticket",
            status=TicketAgentRun.STATUS_AWAITING_APPROVAL,
        )

        with self.assertRaises(TicketAgentRun.DoesNotExist):
            decide_ticket_agent("run-private", other, "approve")

    def test_stale_non_root_approval_is_disabled_and_accepts_only_manual_comments(self):
        run = TicketAgentRun.objects.create(
            run_id="stale-non-root", user=self.user, ticket_text="CPU pressure",
            status=TicketAgentRun.STATUS_AWAITING_APPROVAL,
            state={
                "metric": "cpu", "hostname": AGENT_SERVER_NAME,
                "diagnosis": {
                    "issue_confirmed": True,
                    "top_lab_processes": [{
                        "pid": 88542, "owner": "thiru", "owner_uid": 1000,
                        "uids": [1000] * 4,
                    }],
                },
            },
            proposed_action={"approval_required": True, "execution_allowed": True},
        )

        controls = ticket_agent_controls(run)

        self.assertFalse(controls["approval_required"])
        self.assertTrue(controls["manual_handoff_required"])
        self.assertIn("88542", controls["manual_handoff"]["comments"])
        with self.assertRaisesRegex(ValueError, "Manual review"):
            decide_ticket_agent(run.run_id, self.user, "approve")

        updated = record_ticket_agent_handoff(
            run.run_id, self.user, "Please review the thiru-owned workload."
        )

        self.assertEqual(updated.status, TicketAgentRun.STATUS_ESCALATED)
        self.assertFalse(updated.proposed_action["approval_required"])
        self.assertFalse(updated.proposed_action["execution_allowed"])
        self.assertTrue(updated.state["escalation"]["human_action_required"])
        self.assertEqual(updated.state["manual_handoff"]["recorded_by"], self.user.username)
        self.assertFalse(updated.state["manual_handoff"]["external_delivery"])
        self.assertEqual(
            updated.state["manual_handoff"]["recommendations"]["knowledge_base"]["id"],
            "KB-CPU-APPLICATION",
        )
        self.assertEqual(updated.state["decisions"][-1]["decision"], "manual_handoff")
        self.assertNotIn("execution", updated.state)

    def test_handoff_rejects_missing_comments_and_cross_user_access(self):
        run = TicketAgentRun.objects.create(
            run_id="handoff-private", user=self.user, ticket_text="Manual review",
            status=TicketAgentRun.STATUS_ESCALATED,
        )
        other = User.objects.create_user("handoff-other")

        with self.assertRaisesRegex(ValueError, "required"):
            record_ticket_agent_handoff(run.run_id, self.user, "   ")
        with self.assertRaisesRegex(ValueError, "2000"):
            record_ticket_agent_handoff(run.run_id, self.user, "x" * 2001)
        with self.assertRaises(TicketAgentRun.DoesNotExist):
            record_ticket_agent_handoff(run.run_id, other, "Review requested")

    def test_approved_run_resumes_graph_and_persists_resolution(self):
        run = TicketAgentRun.objects.create(
            run_id="run-resolve", user=self.user, ticket_text="Reduce CPU",
            status=TicketAgentRun.STATUS_APPROVED,
            state={
                "hostname": AGENT_SERVER_NAME, "execution_target": AGENT_SSH_TARGET,
                "metric": "cpu", "attempt": 1,
            },
        )
        workflow = Mock()
        workflow.resume_after_approval.return_value = {
            **run.state,
            "status": TicketAgentRun.STATUS_RESOLVED,
            "execution": {"executed": True, "action": "temporary_pause"},
            "validation": {
                "healthy": True, "metric_healthy": True,
                "services_healthy": True, "missing_services": [],
            },
            "attempt_history": [{"attempt": 1}],
        }

        result = execute_approved_ticket_agent(run, workflow=workflow)

        self.assertEqual(result.status, TicketAgentRun.STATUS_RESOLVED)
        self.assertTrue(result.state["validation"]["healthy"])
        workflow.resume_after_approval.assert_called_once()

    def test_failed_attempt_persists_next_approval_and_clears_prior_decision(self):
        run = TicketAgentRun.objects.create(
            run_id="run-retry", user=self.user, ticket_text="Reduce disk",
            status=TicketAgentRun.STATUS_APPROVED,
            state={
                "hostname": AGENT_SERVER_NAME, "execution_target": AGENT_SSH_TARGET,
                "metric": "disk", "attempt": 1,
            },
            decision_comment="approved attempt one",
            decided_by=self.user,
            decided_at=timezone.now(),
        )
        workflow = Mock()
        workflow.resume_after_approval.return_value = {
            **run.state,
            "status": TicketAgentRun.STATUS_AWAITING_APPROVAL,
            "attempt": 2,
            "validation": {
                "healthy": False, "metric_healthy": False,
                "services_healthy": True, "missing_services": [],
            },
            "proposed_action": {
                "attempt": 2, "approval_required": True,
                "selected_action": "Delete cache files older than 60 days.",
            },
        }

        result = execute_approved_ticket_agent(run, workflow=workflow)

        self.assertEqual(result.status, TicketAgentRun.STATUS_AWAITING_APPROVAL)
        self.assertEqual(result.state["attempt"], 2)
        self.assertIsNone(result.decided_at)
        self.assertEqual(result.decision_comment, "")

    def test_stream_execute_emits_live_phase_events_and_resolves(self):
        run = TicketAgentRun.objects.create(
            run_id="run-stream", user=self.user, ticket_text="Reduce CPU",
            status=TicketAgentRun.STATUS_APPROVED,
            state={
                "hostname": AGENT_SERVER_NAME, "execution_target": AGENT_SSH_TARGET,
                "metric": "cpu", "attempt": 1, "attempt_history": [],
            },
        )
        base = dict(run.state)
        snapshots = [
            base,
            {
                **base,
                "execution": {"executed": True, "action": "pause"},
                "attempt_history": [{"attempt": 1, "action": {"executed": True}}],
            },
            {
                **base,
                "status": TicketAgentRun.STATUS_RESOLVED,
                "execution": {"executed": True, "action": "pause"},
                "validation": {
                    "healthy": True, "metric_healthy": True,
                    "services_healthy": True, "missing_services": [],
                },
                "attempt_history": [{
                    "attempt": 1, "action": {"executed": True},
                    "validation": {"healthy": True},
                }],
            },
        ]
        workflow = Mock()
        workflow.progress_callback = None

        def graph_stream(*_args, **_kwargs):
            workflow.progress_callback({
                "kind": "service_sample", "stage": "pre_action",
                "sample_index": 1, "sample_count": 3,
                "system_service_count": 2, "user_service_count": 0,
            })
            yield from snapshots[:2]
            workflow.progress_callback({
                "kind": "metric_sample", "stage": "validation",
                "metric": "cpu", "sample_index": 1, "sample_count": 3,
                "value": 24.0, "threshold": 80.0,
            })
            yield snapshots[2]

        workflow.execution_graph.stream.side_effect = graph_stream

        events = list(stream_execute_approved_ticket_agent(run, workflow=workflow))

        phases = [(event["phase"], event.get("status")) for event in events]
        self.assertIn(("service_check", "sample"), phases)
        self.assertIn(("act", "running"), phases)
        self.assertIn(("act", "done"), phases)
        self.assertIn(("validate", "running"), phases)
        self.assertIn(("validate", "sample"), phases)
        self.assertIn(("validate", "done"), phases)
        self.assertEqual(events[-1]["phase"], "final")
        self.assertEqual(events[-1]["status"], TicketAgentRun.STATUS_RESOLVED)
        self.assertFalse(events[-1]["approval_required"])
        self.assertTrue(events[-1]["report_available"])
        self.assertEqual(
            events[-1]["report_url"], f"/api/incidents/{run.run_id}/report/"
        )
        self.assertEqual(
            events[-1]["report_pdf_url"],
            f"/api/incidents/{run.run_id}/report/pdf/",
        )
        run.refresh_from_db()
        self.assertEqual(run.status, TicketAgentRun.STATUS_RESOLVED)

    def test_concurrent_lab_execution_is_rejected(self):
        run = TicketAgentRun.objects.create(
            run_id="run-locked", user=self.user, ticket_text="Reduce CPU",
            status=TicketAgentRun.STATUS_APPROVED,
            state={
                "hostname": AGENT_SERVER_NAME, "execution_target": AGENT_SSH_TARGET,
                "metric": "cpu", "attempt": 1,
            },
        )
        cache.set(f"ticket_agent_execution_lock:{AGENT_SERVER_NAME}", "other-run", 180)
        self.addCleanup(cache.delete, f"ticket_agent_execution_lock:{AGENT_SERVER_NAME}")

        with self.assertRaisesRegex(ValueError, "already running"):
            execute_approved_ticket_agent(run, workflow=Mock())

        run.refresh_from_db()
        self.assertEqual(run.status, TicketAgentRun.STATUS_AWAITING_APPROVAL)
        self.assertEqual(run.state["operator_decision"], "execution_deferred")
        self.assertIsNone(run.decided_at)


class TicketAgentChatbotApiTests(TestCase):
    def setUp(self):
        self.user = User.objects.create_user("agent-chat-user", password="secret")
        self.client.force_login(self.user)
        self.session_id = "agent-chat-session"

    def _post_chat(self, question):
        return self.client.post(
            "/api/chatbot/ask/",
            data=json.dumps({"question": question, "session_id": self.session_id}),
            content_type="application/json",
        )

    @patch("nmon_monitor.services.ticket_agent_service.execute_approved_ticket_agent")
    def test_owner_can_save_handoff_comments_without_executing(self, execute):
        run = TicketAgentRun.objects.create(
            run_id="manual-review-api", user=self.user, ticket_text="Review CPU process",
            status=TicketAgentRun.STATUS_ESCALATED,
            state={
                "metric": "cpu", "hostname": AGENT_SERVER_NAME,
                "escalation": {"reason": "PID 88542 is owned by thiru."},
                "proposed_action": {
                    "blocked_by_process_owner": True,
                    "approval_required": False, "execution_allowed": False,
                },
            },
        )
        endpoint = f"/api/incidents/{run.run_id}/handoff/"

        response = self.client.post(
            endpoint, data=json.dumps({"comments": "Application team: review PID 88542."}),
            content_type="application/json",
        )

        self.assertEqual(response.status_code, 200)
        self.assertFalse(response.json()["approval_required"])
        self.assertTrue(response.json()["manual_handoff_required"])
        self.assertEqual(
            response.json()["manual_handoff"]["comments"],
            "Application team: review PID 88542.",
        )
        self.assertFalse(response.json()["manual_handoff"]["external_delivery"])
        self.assertEqual(response["Cache-Control"], "private, no-store")
        self.assertEqual(self.client.get(endpoint).json()["manual_handoff"]["recorded_by"], self.user.username)
        run.refresh_from_db()
        self.assertEqual(run.status, TicketAgentRun.STATUS_ESCALATED)
        self.assertEqual(run.state["decisions"][-1]["decision"], "manual_handoff")
        execute.assert_not_called()
        self.client.force_login(User.objects.create_user("api-handoff-other"))
        self.assertEqual(self.client.get(endpoint).status_code, 404)
        self.assertEqual(self.client.post(
            endpoint, data=json.dumps({"comments": "Not my run"}),
            content_type="application/json",
        ).status_code, 404)

    def test_unblocked_approval_run_cannot_be_handed_off_through_skip_endpoint(self):
        run = TicketAgentRun.objects.create(
            run_id="handoff-not-required", user=self.user, ticket_text="Review memory",
            status=TicketAgentRun.STATUS_AWAITING_APPROVAL, state={"metric": "memory"},
        )

        response = self.client.post(
            f"/api/incidents/{run.run_id}/handoff/",
            data=json.dumps({"comments": "No skip occurred"}), content_type="application/json",
        )

        self.assertEqual(response.status_code, 409)
        run.refresh_from_db()
        self.assertEqual(run.status, TicketAgentRun.STATUS_AWAITING_APPROVAL)

    @patch("nmon_monitor.services.ticket_agent_service.stream_start_ticket_agent")
    def test_incident_start_stream_emits_classification_and_agent_events(self, stream):
        stream.return_value = iter([
            {
                "phase": "diagnose", "status": "sample", "kind": "metric_sample",
                "sample_index": 1, "sample_count": 3, "value": 92.0,
                "threshold": 80.0,
            },
            {
                "phase": "final", "status": TicketAgentRun.STATUS_AWAITING_APPROVAL,
                "agent_run_id": "stream-api-run",
                "agent_status": TicketAgentRun.STATUS_AWAITING_APPROVAL,
                "approval_required": True, "answer": "Approval required",
                "proposed_action": {}, "risk_assessment": {},
                "running_applications": {},
            },
        ])

        response = self.client.post(
            "/api/incidents/start/stream/",
            data=json.dumps({
                "incident_number": "INC-STREAM-1",
                "summary": "Sustained CPU pressure",
            }),
            content_type="application/json",
        )
        content = b"".join(response.streaming_content).decode("utf-8")
        events = [
            json.loads(block.removeprefix("data: "))
            for block in content.strip().split("\n\n")
        ]

        self.assertEqual(response.status_code, 200)
        self.assertEqual(events[0], {"phase": "classify", "status": "running"})
        self.assertEqual(events[1]["phase"], "classify")
        self.assertEqual(events[1]["metric"], "cpu")
        self.assertEqual(events[2]["kind"], "metric_sample")
        self.assertTrue(events[-1]["classified"])
        self.assertEqual(events[-1]["incident_number"], "INC-STREAM-1")
        self.assertEqual(events[-1]["agent_run_id"], "stream-api-run")
        stream.assert_called_once()

    def test_agent_activation_then_metric_request_starts_governed_run(self):
        activation = self._post_chat("@agent")

        self.assertEqual(activation.status_code, 200)
        self.assertTrue(activation.json()["agent_mode"])
        self.assertEqual(activation.json()["agent_server"], AGENT_SERVER_NAME)
        self.assertIn("CPU, memory, disk, or network", activation.json()["answer"])

        run = Mock(
            run_id="run-chat-001",
            status=TicketAgentRun.STATUS_AWAITING_APPROVAL,
            state={
                "execution_target": AGENT_SSH_TARGET,
                "plan": ["Collect measured context"],
                "selected_tools": [],
                "context": {},
                "reasoning": {"confidence": 0.75},
                "proposed_action": {
                    "selected_action": "Apply the governed CPU playbook.",
                    "risk": "medium",
                    "verify": "CPU returns to baseline.",
                    "rollback": "Undo the approved change.",
                },
            },
            proposed_action={"execution_mode": "proposal_only"},
        )
        with patch(
            "nmon_monitor.services.ticket_agent_service.start_ticket_agent",
            return_value=run,
        ) as start_agent, patch(
            "nmon_monitor.views.intent_rules_service.classify_semantic_intent"
        ) as classify:
            response = self._post_chat("Reduce CPU")

        self.assertEqual(response.status_code, 200)
        payload = response.json()
        self.assertEqual(payload["intent"], "ticket_agent")
        self.assertEqual(payload["metric"], "cpu")
        self.assertEqual(payload["agent_run_id"], "run-chat-001")
        self.assertTrue(payload["approval_required"])
        start_agent.assert_called_once()
        classify.assert_not_called()

    def test_agent_mode_prompts_again_when_metric_is_missing(self):
        self._post_chat("@agent")

        response = self._post_chat("Please investigate the server")

        self.assertEqual(response.status_code, 200)
        self.assertTrue(response.json()["agent_mode"])
        self.assertIn("Choose one remediation target", response.json()["answer"])

    @patch("nmon_monitor.services.ticket_agent_service.start_ticket_agent")
    def test_no_issue_diagnosis_returns_without_approval(self, start_agent):
        start_agent.return_value = Mock(
            run_id="run-no-issue",
            status=TicketAgentRun.STATUS_NO_ISSUE,
            proposed_action={"approval_required": False},
            state={
                "status": TicketAgentRun.STATUS_NO_ISSUE,
                "hostname": AGENT_SERVER_NAME,
                "execution_target": AGENT_SSH_TARGET,
                "metric": "cpu",
                "diagnosis": {
                    "values": [20.0, 22.0, 21.0],
                    "reason": "CPU did not stay at or above 80% for all three samples.",
                    "issue_confirmed": False,
                },
                "proposed_action": {"approval_required": False},
            },
        )

        response = self._post_chat("@agent Reduce CPU")

        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.json()["agent_status"], TicketAgentRun.STATUS_NO_ISSUE)
        self.assertFalse(response.json()["approval_required"])
        self.assertIn("No Sustained Issue", response.json()["answer"])

    @patch("nmon_monitor.services.ticket_agent_service.execute_approved_ticket_agent")
    def test_agent_decision_returns_fresh_approval_after_failed_validation(self, execute):
        run = TicketAgentRun.objects.create(
            run_id="run-chat-decision",
            user=self.user,
            ticket_text="Reduce memory",
            status=TicketAgentRun.STATUS_AWAITING_APPROVAL,
            state={
                "hostname": AGENT_SERVER_NAME, "execution_target": AGENT_SSH_TARGET,
                "metric": "memory", "attempt": 1,
            },
            proposed_action={"execution_mode": "ssh_after_approval"},
        )
        def resume(current):
            current.status = TicketAgentRun.STATUS_AWAITING_APPROVAL
            current.state = {
                **current.state,
                "status": TicketAgentRun.STATUS_AWAITING_APPROVAL,
                "attempt": 2,
                "execution": {"executed": False, "reason": "No eligible process."},
                "validation": {
                    "healthy": False, "metric_healthy": False,
                    "services_healthy": True, "missing_services": [],
                },
                "proposed_action": {
                    "selected_action": "Use the attempt-two memory threshold.",
                    "risk": "medium", "rollback": "Restart the lab task.",
                },
            }
            current.proposed_action = current.state["proposed_action"]
            return current
        execute.side_effect = resume

        response = self.client.post(
            "/api/chatbot/agent/decision/",
            data=json.dumps({"run_id": run.run_id, "decision": "approve"}),
            content_type="application/json",
        )

        self.assertEqual(response.status_code, 200)
        self.assertEqual(
            response.json()["agent_status"], TicketAgentRun.STATUS_AWAITING_APPROVAL
        )
        self.assertTrue(response.json()["approval_required"])
        self.assertEqual(response.json()["attempt"], 2)
        self.assertFalse(response.json()["execution_performed"])
        execute.assert_called_once()

    @patch("nmon_monitor.services.ticket_agent_service.execute_approved_ticket_agent")
    def test_agent_decision_accepts_csrf_enforced_browser_request(self, execute):
        run = TicketAgentRun.objects.create(
            run_id="run-browser-decision",
            user=self.user,
            ticket_text="Reduce CPU",
            status=TicketAgentRun.STATUS_AWAITING_APPROVAL,
            state={
                "hostname": AGENT_SERVER_NAME, "execution_target": AGENT_SSH_TARGET,
                "metric": "cpu", "attempt": 1,
            },
            proposed_action={"execution_mode": "ssh_after_approval"},
        )
        def resolve(current):
            current.status = TicketAgentRun.STATUS_RESOLVED
            current.state = {
                **current.state,
                "status": TicketAgentRun.STATUS_RESOLVED,
                "execution": {"executed": True, "action": "temporary_pause"},
                "validation": {
                    "healthy": True, "metric_healthy": True,
                    "services_healthy": True, "missing_services": [],
                },
            }
            return current
        execute.side_effect = resolve
        csrf_client = Client(enforce_csrf_checks=True)
        csrf_client.force_login(self.user)
        csrf_token = "a" * 32
        csrf_client.cookies["csrftoken"] = csrf_token

        response = csrf_client.post(
            "/api/chatbot/agent/decision/",
            data=json.dumps({"run_id": run.run_id, "decision": "approve"}),
            content_type="application/json",
            HTTP_X_CSRFTOKEN=csrf_token,
        )

        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.json()["agent_status"], TicketAgentRun.STATUS_RESOLVED)
        self.assertFalse(response.json()["approval_required"])
        self.assertTrue(response.json()["execution_performed"])
        execute.assert_called_once()