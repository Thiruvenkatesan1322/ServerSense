import json

from django.contrib.auth import get_user_model
from django.test import TestCase

from nmon_monitor.management.commands.seed_agent_learning_demo import (
    DEMO_RUN_PREFIX,
    DEMO_USERNAME,
)
from nmon_monitor.managed_models import (
    AgentPolicyProposal,
    AgentPolicyVersion,
    TicketAgentRun,
    UserProfile,
)
from nmon_monitor.services import agent_policy_service


class AgentLearningUiTests(TestCase):
    def setUp(self):
        User = get_user_model()
        self.admin = User.objects.create_superuser(
            "policy-ui-admin", "admin@example.com", "Secret123"
        )
        self.viewer = User.objects.create_user(
            "policy-ui-viewer", password="Secret123"
        )
        profile = self.viewer.profile
        profile.role = UserProfile.ROLE_VIEWER
        profile.approved = True
        profile.save(update_fields=["role", "approved"])

    def test_admin_page_renders_governance_controls(self):
        self.client.force_login(self.admin)

        response = self.client.get("/agent-learning/")

        self.assertEqual(response.status_code, 200)
        self.assertContains(response, "Performance cohorts")
        self.assertContains(response, "Policy proposals")
        self.assertContains(response, "Policy versions")
        self.assertContains(response, "/api/agent-learning/weekly/")
        self.assertContains(response, 'id="prepare-demo-btn"')
        self.assertContains(response, "/api/agent-learning/demo/")
        self.assertContains(response, "Approve demo plan & activate")

    def test_viewer_cannot_open_policy_learning_page(self):
        self.client.force_login(self.viewer)

        response = self.client.get("/agent-learning/")

        self.assertRedirects(response, "/", fetch_redirect_response=False)

    def test_admin_incident_page_has_rl_policy_button(self):
        self.client.force_login(self.admin)

        response = self.client.get("/incidents/")

        self.assertEqual(response.status_code, 200)
        self.assertContains(response, 'class="rl" href="/agent-learning/"')
        self.assertContains(response, "RL Policy")

    def test_admin_status_api_exposes_ui_contract(self):
        self.client.force_login(self.admin)

        response = self.client.get("/api/agent-learning/weekly/")

        self.assertEqual(response.status_code, 200)
        payload = response.json()
        self.assertEqual(payload["window_days"], 7)
        self.assertEqual(payload["minimum_comparable_runs"], 20)
        self.assertIn("effective_policy_version", payload)
        self.assertIn("active_policy_is_learned", payload)
        self.assertIn("policy_versions", payload)
        self.assertIn("performance_snapshots", payload)
        self.assertIn("demo", payload)

    def test_demo_prepare_requires_explicit_synthetic_confirmation(self):
        self.client.force_login(self.admin)

        response = self.client.post(
            "/api/agent-learning/demo/",
            data=json.dumps({"action": "prepare"}),
            content_type="application/json",
        )

        self.assertEqual(response.status_code, 400)
        self.assertFalse(
            TicketAgentRun.objects.filter(
                run_id__startswith=DEMO_RUN_PREFIX
            ).exists()
        )

    def test_admin_can_prepare_review_and_activate_demo_plan(self):
        self.client.force_login(self.admin)
        baseline = agent_policy_service.baseline_policy_configuration()
        AgentPolicyVersion.objects.create(
            version=baseline["version"],
            configuration=baseline,
            is_active=True,
        )
        baseline_state = self.client.get("/api/agent-learning/weekly/").json()
        self.assertFalse(baseline_state["active_policy_is_learned"])

        prepared = self.client.post(
            "/api/agent-learning/demo/",
            data=json.dumps({
                "action": "prepare",
                "confirm_synthetic": True,
            }),
            content_type="application/json",
        )

        self.assertEqual(prepared.status_code, 201)
        payload = prepared.json()
        self.assertEqual(payload["status"], "prepared")
        self.assertTrue(payload["synthetic"])
        self.assertEqual(payload["demo"]["run_count"], 80)
        self.assertEqual(payload["demo"]["feedback_count"], 80)
        proposal = AgentPolicyProposal.objects.get(
            proposal_id=payload["proposal"]["proposal_id"]
        )
        self.assertEqual(proposal.status, AgentPolicyProposal.STATUS_PENDING)
        self.assertEqual(proposal.created_by.username, DEMO_USERNAME)
        self.assertFalse(
            AgentPolicyVersion.objects.filter(
                is_active=True,
                proposal__isnull=False,
            ).exists()
        )

        approved = self.client.post(
            f"/api/agent-learning/proposals/{proposal.proposal_id}/decision/",
            data=json.dumps({
                "decision": "approve",
                "comment": "Approved during RL governance demo",
            }),
            content_type="application/json",
        )

        self.assertEqual(approved.status_code, 200)
        self.assertEqual(approved.json()["status"], "approved")
        active = AgentPolicyVersion.objects.get(is_active=True)
        self.assertEqual(active.version, proposal.proposed_policy_version)
        self.assertEqual(active.activated_by, self.admin)
        active_state = self.client.get("/api/agent-learning/weekly/").json()
        self.assertTrue(active_state["active_policy_is_learned"])

    def test_viewer_cannot_prepare_demo_plan(self):
        self.client.force_login(self.viewer)

        response = self.client.post(
            "/api/agent-learning/demo/",
            data=json.dumps({
                "action": "prepare",
                "confirm_synthetic": True,
            }),
            content_type="application/json",
        )

        self.assertEqual(response.status_code, 403)