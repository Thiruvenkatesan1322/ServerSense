from pathlib import Path
from tempfile import TemporaryDirectory

from django.test import SimpleTestCase
from openpyxl import load_workbook

from nmon_monitor.services.agent_orchestration_workbook_service import (
    export_agent_orchestration_workbook,
)


class AgentOrchestrationWorkbookTests(SimpleTestCase):
    def test_workbook_covers_agents_sops_policies_and_runbooks(self):
        with TemporaryDirectory() as directory:
            path = export_agent_orchestration_workbook(
                Path(directory) / "agent_orchestration.xlsx"
            )
            workbook = load_workbook(path, read_only=True, data_only=True)

            expected = {
                "Overview", "Agent Catalog", "Diagnosis Agent", "Planning Agent",
                "Action Agent", "Validation Agent", "Workflow States",
                "Evidence Sources", "Policy Engine", "Command Catalog",
                "SSH Command Reference",
                "Security Controls", "State Data Contract", "Test Scenarios",
                "API and UI Contract", "Audit and Persistence", "Failure Matrix",
                "Operations Checklist", "Source Reference",
                "SOP Catalog", "Runbook CPU", "Runbook MEMORY",
                "Runbook DISK", "Runbook NETWORK",
            }
            self.assertTrue(expected.issubset(set(workbook.sheetnames)))
            self.assertEqual(workbook["Agent Catalog"].max_row - 1, 4)
            self.assertEqual(workbook["SOP Catalog"].max_row - 1, 4)
            self.assertEqual(workbook["Policy Engine"].max_row - 1, 12)
            self.assertGreaterEqual(workbook["Command Catalog"].max_row - 1, 6)
            self.assertGreaterEqual(workbook["SSH Command Reference"].max_row - 1, 50)
            self.assertGreaterEqual(workbook["Security Controls"].max_row - 1, 10)
            self.assertGreaterEqual(workbook["Failure Matrix"].max_row - 1, 10)
            self.assertGreaterEqual(workbook["Source Reference"].max_row - 1, 10)

            policy_headers = [cell.value for cell in workbook["Policy Engine"][1]]
            self.assertIn("Parameters", policy_headers)
            self.assertIn("Rollback", policy_headers)
            self.assertIn("Verification", policy_headers)
            ssh_headers = [cell.value for cell in workbook["SSH Command Reference"][1]]
            self.assertIn("Remote Bash Command", ssh_headers)
            self.assertIn("Full Bash Ssh Command", ssh_headers)
            self.assertIn("Windows Powershell Ssh Command", ssh_headers)
            ssh_values = "\n".join(
                str(cell.value or "")
                for row in workbook["SSH Command Reference"].iter_rows()
                for cell in row
            )
            self.assertIn("df -hT", ssh_values)
            self.assertIn("ls -la", ssh_values)
            self.assertIn("kill -TERM", ssh_values)
            workbook.close()