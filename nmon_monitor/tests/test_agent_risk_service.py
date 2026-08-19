from datetime import datetime

from django.test import SimpleTestCase

from nmon_monitor.services.agent_risk_service import assess_risk, is_business_hours


# 2026-01-05 is a Monday; 2026-01-03 is a Saturday.
_MON_10AM = datetime(2026, 1, 5, 10, 0)
_MON_8PM = datetime(2026, 1, 5, 20, 0)
_SAT_10AM = datetime(2026, 1, 3, 10, 0)


class BusinessHoursTests(SimpleTestCase):
    def test_weekday_within_window_is_business_hours(self):
        self.assertTrue(is_business_hours(_MON_10AM))

    def test_weekday_evening_is_not_business_hours(self):
        self.assertFalse(is_business_hours(_MON_8PM))

    def test_weekend_is_not_business_hours(self):
        self.assertFalse(is_business_hours(_SAT_10AM))


class AssessRiskTests(SimpleTestCase):
    def test_empty_context_off_hours_is_low_risk(self):
        result = assess_risk({}, now=_SAT_10AM)
        self.assertEqual(result["score"], 0)
        self.assertEqual(result["level"], "low")
        self.assertFalse(result["approval_mandatory"])
        self.assertFalse(result["block_auto_remediation"])

    def test_production_tier1_is_critical_and_mandatory(self):
        result = assess_risk(
            {"is_production": True, "tier": "tier1"}, now=_SAT_10AM
        )
        self.assertGreaterEqual(result["score"], 80)
        self.assertEqual(result["level"], "critical")
        self.assertTrue(result["approval_mandatory"])
        self.assertTrue(result["block_auto_remediation"])

    def test_criticality_token_marks_tier1(self):
        result = assess_risk({"criticalities": ["critical"]}, now=_SAT_10AM)
        self.assertTrue(any(
            factor["factor"] == "tier1" and factor["triggered"]
            for factor in result["factors"]
        ))

    def test_active_incident_blocks_auto_without_mandatory(self):
        result = assess_risk({"active_incidents": [{"id": "INC-1"}]}, now=_SAT_10AM)
        self.assertFalse(result["approval_mandatory"])
        self.assertTrue(result["block_auto_remediation"])
        self.assertEqual(result["level"], "medium")

    def test_recent_deployment_and_business_hours_stack(self):
        result = assess_risk(
            {"recent_deployments": [{"id": "DEP-1"}]}, now=_MON_10AM
        )
        # recent deployment (20) + business hours (15) = 35 -> medium
        self.assertEqual(result["score"], 35)
        self.assertTrue(result["block_auto_remediation"])

    def test_summary_lists_triggered_drivers(self):
        result = assess_risk({"is_production": True}, now=_MON_10AM)
        self.assertIn("production", result["triggered"])
        self.assertIn("Approval mandatory", result["summary"])
