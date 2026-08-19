import json
from unittest.mock import Mock, patch

from django.contrib.auth.models import User
from django.core.cache import cache
from django.test import Client, SimpleTestCase, TestCase
from django.utils import timezone

from nmon_monitor.managed_models import ChatSession, TicketAgentRun
from nmon_monitor.services import agent_policy_service
from nmon_monitor.services.ticket_agent_service import (
    AGENT_SERVER_NAME,
    AGENT_SSH_TARGET,
    TicketAgentWorkflow,
    decide_ticket_agent,
    execute_approved_ticket_agent,
    format_ticket_agent_answer,
    start_ticket_agent,
    stream_execute_approved_ticket_agent,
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


class TicketAgentWorkflowTests(SimpleTestCase):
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
        self.assertEqual(state["execution_target"], "thiru@192.168.36.129")
        self.assertEqual(state["selected_tools"], [
            "skill_guidance", "timescale_analysis", "qdrant_history",
            "neo4j_context", "governed_playbook",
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
            "~/serversense_lab_tasks",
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
            },
        }

        answer = format_ticket_agent_answer(state)

        self.assertIn(
            "Evidence: aggregate peak 50.7%, busiest core 100.0%, governed process 99.7%",
            answer,
        )
        self.assertNotIn("Selected Read-Only Tools", answer)

    def test_alternate_ssh_target_is_rejected_before_tool_selection(self):
        workflow = TicketAgentWorkflow(
            chat=self._chat,
            vector_db_factory=FakeVectorDB,
            graph_context_factory=FakeGraphContext,
            diagnosis_func=Mock(return_value=CONFIRMED_DIAGNOSIS),
        )

        with self.assertRaisesRegex(ValueError, "restricted to thiru@192.168.36.129"):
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
            "Investigate memory on ssh thiru@192.168.36.129"
        )

        self.assertEqual(state["execution_target"], AGENT_SSH_TARGET)
        self.assertEqual(state["hostname"], AGENT_SERVER_NAME)

    def test_tool_failure_is_isolated_and_proposal_still_pauses(self):
        def broken_vector_db():
            raise RuntimeError("Qdrant offline")

        workflow = TicketAgentWorkflow(
            chat=self._chat,
            vector_db_factory=broken_vector_db,
            graph_context_factory=FakeGraphContext,
            diagnosis_func=Mock(return_value=CONFIRMED_DIAGNOSIS),
        )

        state = workflow.invoke("Investigate CPU pressure")

        self.assertEqual(state["status"], "awaiting_approval")
        self.assertTrue(any("qdrant_history" in item for item in state["errors"]))
        self.assertTrue(state["context"]["qdrant_history"]["unavailable"])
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
        state["status"] = TicketAgentRun.STATUS_APPROVED

        resumed = workflow.resume_after_approval(state)

        self.assertEqual(resumed["status"], TicketAgentRun.STATUS_AWAITING_APPROVAL)
        self.assertEqual(resumed["attempt"], 2)
        self.assertEqual(resumed["policy"]["attempt"], 2)
        self.assertEqual(len(resumed["attempt_history"]), 1)
        action.assert_called_once_with("memory", attempt=1)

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
        workflow.execution_graph.stream.return_value = iter(snapshots)

        events = list(stream_execute_approved_ticket_agent(run, workflow=workflow))

        phases = [(event["phase"], event.get("status")) for event in events]
        self.assertIn(("act", "running"), phases)
        self.assertIn(("act", "done"), phases)
        self.assertIn(("validate", "running"), phases)
        self.assertIn(("validate", "done"), phases)
        self.assertEqual(events[-1]["phase"], "final")
        self.assertEqual(events[-1]["status"], TicketAgentRun.STATUS_RESOLVED)
        self.assertFalse(events[-1]["approval_required"])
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