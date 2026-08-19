from unittest.mock import Mock, patch

from django.test import SimpleTestCase
from django.utils import timezone

from nmon_monitor.services import serversense_lab_service as service


SNAPSHOT = {
    "remote_hostname": "lab-linux",
    "cpu": {"user_pct": 10.0, "sys_pct": 5.0, "wait_pct": 1.0, "idle_pct": 84.0},
    "memory": {
        "memtotal": 8192.0, "memfree": 2048.0, "cached": 1024.0,
        "swaptotal": 2048.0, "swapfree": 2048.0, "available": 4096.0,
    },
    "disk": {"name": "sda", "busy_pct": 12.0, "read_kbs": 32.0, "write_kbs": 16.0},
    "network": {
        "interface": "eth0", "read_kbs": 8.0, "write_kbs": 4.0,
        "read_packets": 10, "write_packets": 6,
    },
}


class ServerSenseLabServiceTests(SimpleTestCase):
    def test_timescale_cpu_fields_exclude_diagnostic_metadata(self):
        expanded_cpu = {
            **SNAPSHOT["cpu"],
            "aggregate_pct": 50.0,
            "per_cpu_pct": [0.0, 100.0],
            "max_core_pct": 100.0,
            "max_lab_process_pct": 101.0,
            "top_lab_process": {"pid": 2775, "command": "python3"},
        }

        fields = service._timescale_cpu_fields(expanded_cpu)

        self.assertEqual(fields, SNAPSHOT["cpu"])
        self.assertNotIn("aggregate_pct", fields)
        self.assertNotIn("top_lab_process", fields)

    def test_collector_uses_paramiko_python_tool(self):
        tool = Mock()
        tool.execute_json_python.return_value = SNAPSHOT

        result = service.collect_serversense_lab_snapshot(
            tool_factory=Mock(return_value=tool)
        )

        tool.execute_json_python.assert_called_once_with(
            service._REMOTE_SNAPSHOT_SCRIPT,
            timeout=25,
        )
        self.assertEqual(result["remote_hostname"], "lab-linux")

    def test_collector_rejects_ssh_failure(self):
        tool = Mock()
        tool.execute_json_python.side_effect = RuntimeError("Permission denied")

        with self.assertRaisesRegex(service.LabSshUnavailable, "Permission denied"):
            service.collect_serversense_lab_snapshot(tool_factory=Mock(return_value=tool))

    def test_diagnosis_stops_when_issue_is_not_sustained(self):
        healthy = dict(SNAPSHOT)
        high = {**SNAPSHOT, "cpu": {
            "user_pct": 85.0, "sys_pct": 5.0, "wait_pct": 0.0, "idle_pct": 10.0,
        }}
        collector = Mock(side_effect=[high, healthy, high])
        inventory = {"system_services": ["ssh.service"], "user_services": [],
                     "lab_processes": [], "filesystems": []}
        sleeper = Mock()

        diagnosis = service.diagnose_serversense_lab(
            "cpu",
            snapshot_collector=collector,
            inventory_collector=Mock(return_value=inventory),
            sleeper=sleeper,
        )

        self.assertFalse(diagnosis["issue_confirmed"])
        self.assertEqual(diagnosis["values"], [90.0, 16.0, 90.0])
        self.assertEqual(diagnosis["service_inventory"], inventory)
        self.assertEqual(sleeper.call_count, 2)

    def test_diagnosis_confirms_three_sustained_samples(self):
        high_memory = {**SNAPSHOT, "memory": {
            **SNAPSHOT["memory"], "available": 1024.0,
        }}

        diagnosis = service.diagnose_serversense_lab(
            "memory",
            snapshot_collector=Mock(return_value=high_memory),
            inventory_collector=Mock(return_value={
                "system_services": [], "user_services": [],
                "lab_processes": [], "filesystems": [],
            }),
            sleeper=Mock(),
        )

        self.assertTrue(diagnosis["issue_confirmed"])
        self.assertEqual(diagnosis["values"], [87.5, 87.5, 87.5])

    def test_diagnosis_detects_single_core_saturation(self):
        single_core_hot = {**SNAPSHOT, "cpu": {
            **SNAPSHOT["cpu"],
            "aggregate_pct": 50.0,
            "per_cpu_pct": [0.0, 100.0],
            "max_core_pct": 100.0,
            "idle_pct": 50.0,
        }}

        diagnosis = service.diagnose_serversense_lab(
            "cpu",
            snapshot_collector=Mock(return_value=single_core_hot),
            inventory_collector=Mock(return_value={
                "system_services": [], "user_services": [],
                "lab_processes": [], "filesystems": [],
            }),
            sleeper=Mock(),
        )

        self.assertTrue(diagnosis["issue_confirmed"])
        self.assertEqual(diagnosis["values"], [100.0, 100.0, 100.0])
        self.assertEqual(diagnosis["aggregate_values"], [50.0, 50.0, 50.0])
        self.assertEqual(diagnosis["max_core_values"], [100.0, 100.0, 100.0])
        self.assertIn("busiest-core", diagnosis["reason"])

    def test_diagnosis_detects_saturated_process_that_migrates_between_cores(self):
        migrating_process = {**SNAPSHOT, "cpu": {
            **SNAPSHOT["cpu"],
            "aggregate_pct": 50.0,
            "per_cpu_pct": [39.0, 61.0],
            "max_core_pct": 61.0,
            "max_lab_process_pct": 99.5,
            "top_lab_process": {
                "pid": 2775,
                "command": "python3",
                "cwd": "/home/thiru/serversense_lab_tasks",
                "cpu_pct": 99.5,
            },
            "idle_pct": 50.0,
        }}

        diagnosis = service.diagnose_serversense_lab(
            "cpu",
            snapshot_collector=Mock(return_value=migrating_process),
            inventory_collector=Mock(return_value={
                "system_services": [], "user_services": [],
                "lab_processes": [], "filesystems": [],
            }),
            sleeper=Mock(),
        )

        self.assertTrue(diagnosis["issue_confirmed"])
        self.assertEqual(diagnosis["values"], [99.5, 99.5, 99.5])
        self.assertEqual(diagnosis["aggregate_values"], [50.0, 50.0, 50.0])
        self.assertEqual(diagnosis["max_core_values"], [61.0, 61.0, 61.0])
        self.assertEqual(diagnosis["max_lab_process_values"], [99.5, 99.5, 99.5])

    def test_executor_uses_closed_metric_attempt_and_paramiko(self):
        tool = Mock()
        tool.execute_json_python.return_value = {
            "executed": False, "metric": "cpu", "attempt": 2,
            "hostname": "serversense_lab", "reason": "No eligible process.",
        }

        result = service.execute_serversense_lab_remediation(
            "cpu", attempt=2, tool_factory=Mock(return_value=tool)
        )

        tool.execute_json_python.assert_called_once_with(
            service._REMOTE_POLICY_ACTION_SCRIPT,
            arguments=("cpu", "2"),
            timeout=45,
        )
        self.assertFalse(result["executed"])
        self.assertEqual(result["execution_target"], "thiru@192.168.36.129")

    def test_executor_rejects_unknown_metric_without_ssh(self):
        tool_factory = Mock()

        with self.assertRaisesRegex(ValueError, "Unsupported"):
            service.execute_serversense_lab_remediation(
                "process", tool_factory=tool_factory
            )

        tool_factory.assert_not_called()

    def test_cpu_policy_script_escalates_pause_term_then_kill(self):
        self.assertIn("1: 'temporarily_pause_high_cpu_lab_task'", service._REMOTE_POLICY_ACTION_SCRIPT)
        self.assertIn("2: 'terminate_high_cpu_lab_task'", service._REMOTE_POLICY_ACTION_SCRIPT)
        self.assertIn("3: 'force_terminate_high_cpu_lab_task'", service._REMOTE_POLICY_ACTION_SCRIPT)
        self.assertIn("signal.SIGTERM if attempt == 2 else signal.SIGKILL", service._REMOTE_POLICY_ACTION_SCRIPT)

    def test_validation_requires_metric_and_services_to_be_healthy(self):
        inventory = {
            "system_services": ["ssh.service", "cron.service"],
            "user_services": [], "lab_processes": [], "filesystems": [],
        }
        current_inventory = {
            **inventory,
            "system_services": ["ssh.service"],
        }
        low_cpu = {**SNAPSHOT, "cpu": {
            "user_pct": 20.0, "sys_pct": 5.0, "wait_pct": 0.0, "idle_pct": 75.0,
        }}

        result = service.validate_serversense_lab(
            "cpu",
            diagnosis={"threshold": 80.0},
            baseline_inventory=inventory,
            snapshot_collector=Mock(return_value=low_cpu),
            inventory_collector=Mock(return_value=current_inventory),
            sleeper=Mock(),
        )

        self.assertTrue(result["metric_healthy"])
        self.assertFalse(result["services_healthy"])
        self.assertFalse(result["healthy"])
        self.assertEqual(result["missing_services"], ["cron.service"])

    def test_validation_passes_three_healthy_samples_and_service_match(self):
        inventory = {
            "system_services": ["ssh.service"], "user_services": [],
            "lab_processes": [], "filesystems": [],
        }

        result = service.validate_serversense_lab(
            "memory",
            diagnosis={"threshold": 85.0},
            baseline_inventory=inventory,
            snapshot_collector=Mock(return_value=SNAPSHOT),
            inventory_collector=Mock(return_value=inventory),
            sleeper=Mock(),
        )

        self.assertTrue(result["healthy"])
        self.assertEqual(result["values"], [50.0, 50.0, 50.0])

    def test_sync_updates_all_three_stores(self):
        observed_at = timezone.now()
        timescale = Mock(return_value=observed_at)
        qdrant = Mock(return_value={"cpu": 16.0})
        neo4j = Mock()

        result = service.sync_serversense_lab(
            collector=Mock(return_value=SNAPSHOT),
            timescale_writer=timescale,
            qdrant_writer=qdrant,
            neo4j_writer=neo4j,
        )

        timescale.assert_called_once_with(SNAPSHOT)
        qdrant.assert_called_once_with(SNAPSHOT, observed_at)
        neo4j.assert_called_once_with(SNAPSHOT, observed_at)
        self.assertEqual(result["hostname"], "serversense_lab")
        self.assertEqual(result["stores"], {
            "timescaledb": "updated", "qdrant": "updated", "neo4j": "updated",
        })