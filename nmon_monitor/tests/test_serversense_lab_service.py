from contextlib import redirect_stdout
from io import StringIO
import ast
import json
import os
from pathlib import PurePosixPath
from types import SimpleNamespace
from unittest.mock import Mock, patch

from django.test import SimpleTestCase
from django.utils import timezone

from nmon_monitor.services import serversense_lab_service as service
from nmon_monitor.services.cpu_process_service import process_ownership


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
    def test_cpu_diagnosis_keeps_root_and_non_root_contributors_separate(self):
        root_process = {
            'pid': 98486, 'command': 'python3', 'owner': 'root',
            'owner_uid': 0, 'uids': [0] * 4, 'cpu_pct': 99.4,
            'cwd': '/home/thiru/serversense_lab_tasks',
        }
        non_root_process = {
            **root_process, 'pid': 100312, 'owner': 'thiru',
            'owner_uid': 1000, 'uids': [1000] * 4, 'cpu_pct': 97.0,
        }
        snapshot = {**SNAPSHOT, 'cpu': {
            **SNAPSHOT['cpu'], 'aggregate_pct': 100.0, 'max_core_pct': 100.0,
            'max_lab_process_pct': 99.4, 'top_lab_process': root_process,
            'lab_processes': [root_process, non_root_process],
        }}

        diagnosis = service.diagnose_serversense_lab(
            'cpu', snapshot_collector=Mock(return_value=snapshot),
            inventory_collector=Mock(return_value={}), sleeper=Mock(),
        )

        self.assertTrue(diagnosis['issue_confirmed'])
        self.assertEqual(len(diagnosis['process_samples']), 6)
        self.assertEqual([item['pid'] for item in diagnosis['process_groups']['root']], [98486])
        self.assertEqual([item['pid'] for item in diagnosis['process_groups']['non_root']], [100312])
        self.assertEqual(diagnosis['process_groups']['unknown'], [])
        self.assertEqual(diagnosis['top_lab_processes'], [root_process] * 3)

    def test_process_ownership_uses_uids_not_python_or_owner_label(self):
        cases = [
            ({'command': 'python3', 'owner': 'thiru', 'owner_uid': 0, 'uids': [0] * 4}, 'root'),
            ({'command': 'python3', 'owner': 'root', 'owner_uid': 1000, 'uids': [1000] * 4}, 'non_root'),
            ({'command': 'sudo', 'owner': 'root', 'owner_uid': 0, 'uids': [1000, 0, 0, 0]}, 'non_root'),
            ({'owner': 'root', 'owner_uid': 0}, 'unknown'),
            ({'owner_uid': 0, 'uids': [1000] * 4}, 'unknown'),
            ({'owner_uid': False, 'uids': [False] * 4}, 'unknown'),
        ]
        for process, expected in cases:
            with self.subTest(process=process):
                self.assertEqual(process_ownership(process), expected)

    def _process_cpu_sample(self, ticks, elapsed, *, reused_pid=False):
        tree = ast.parse(service._REMOTE_SNAPSHOT_SCRIPT)
        function = next(
            node for node in tree.body
            if isinstance(node, ast.FunctionDef) and node.name == 'process_cpu_sample'
        )
        namespace = {}
        exec(compile(ast.Module(body=[function], type_ignores=[]), '<cpu-sample>', 'exec'), namespace)
        before = {
            'ticks': 100, 'sampled_at': 10.0, 'start_time': 1,
            'uids': [0] * 4,
        }
        after = {
            **before, 'ticks': 100 + ticks, 'sampled_at': 10.0 + elapsed,
            'start_time': 2 if reused_pid else 1,
            'command': 'python3', 'cwd': '/home/thiru/serversense_lab_tasks',
            'executable': '/usr/bin/python3', 'cmdline': 'python3 cpu_load.py',
            'owner': 'root', 'owner_uid': 0,
        }
        return namespace['process_cpu_sample']('42', before, after, 100.0)

    def test_process_cpu_uses_counter_interval_not_sleep_duration(self):
        sample = self._process_cpu_sample(102, 1.02)

        self.assertAlmostEqual(sample['cpu_pct'], 100.0)
        self.assertAlmostEqual(sample['cpu_cores'], 1.0)
        self.assertAlmostEqual(sample['measurement_interval_seconds'], 1.02)
        self.assertEqual(sample['owner_uid'], 0)

    def test_process_cpu_preserves_valid_multicore_usage(self):
        sample = self._process_cpu_sample(204, 1.02)

        self.assertAlmostEqual(sample['cpu_pct'], 200.0)
        self.assertAlmostEqual(sample['cpu_cores'], 2.0)

    def test_process_cpu_ignores_reused_pid_and_invalid_interval(self):
        self.assertIsNone(self._process_cpu_sample(102, 1.02, reused_pid=True))
        self.assertIsNone(self._process_cpu_sample(102, 0.0))

    def test_diagnosis_and_validation_keep_cpu_scales_separate(self):
        snapshot = {**SNAPSHOT, 'cpu': {
            **SNAPSHOT['cpu'], 'aggregate_pct': 55.0, 'max_core_pct': 80.0,
            'per_cpu_pct': [80.0, 80.0, 30.0, 30.0],
            'max_lab_process_pct': 200.0, 'logical_cpu_count': 4,
        }}
        inventory = {'system_services': [], 'user_services': [], 'lab_processes': [], 'filesystems': []}
        progress = []
        kwargs = {
            'snapshot_collector': Mock(return_value=snapshot),
            'inventory_collector': Mock(return_value=inventory),
            'sleeper': Mock(), 'progress_callback': progress.append,
        }

        diagnosis = service.diagnose_serversense_lab('cpu', **kwargs)
        validation = service.validate_serversense_lab('cpu', diagnosis, inventory, **kwargs)

        expected = {
            'aggregate_value': 55.0, 'max_core_value': 80.0,
            'max_process_value': 200.0, 'process_core_equivalents': 2.0,
            'logical_cpu_count': 4,
        }
        self.assertEqual(diagnosis['cpu_samples'], [expected] * 3)
        self.assertEqual(validation['cpu_samples'], [expected] * 3)
        self.assertTrue(diagnosis['issue_confirmed'])
        self.assertFalse(validation['metric_healthy'])
        self.assertEqual(diagnosis['values'], [200.0] * 3)
        samples = [event for event in progress if event['kind'] == 'metric_sample']
        self.assertEqual(len(samples), 6)
        for sample in samples:
            self.assertEqual({key: sample[key] for key in expected}, expected)

    def _run_cpu_script(
        self, action, uids, *, changed_uids=None, signal_error=None,
        owner_sequence=None, cwd=None, pid=42, start_times=(12345, 12345, 12345),
        other_process=None,
    ):
        task_root = '/home/thiru/serversense_lab_tasks'
        owner_reads = iter(owner_sequence if owner_sequence is not None else [
            uids, changed_uids if changed_uids is not None else uids, uids,
        ])
        identity_reads = iter(start_times)

        class RemotePath(PurePosixPath):
            @classmethod
            def home(cls):
                return cls('/root')

            def resolve(self, **_kwargs):
                return type(self)(cwd or task_root) if str(self).endswith('/cwd') else self

            def mkdir(self, **_kwargs):
                return None

            def read_text(self):
                if other_process and self.parts[2] == str(other_process['pid']):
                    if str(self).endswith('/status'):
                        return 'Uid:\t' + '\t'.join(str(value) for value in other_process['uids'])
                    return str(other_process['pid']) + ' (other task) ' + ' '.join(['0'] * 19 + ['67890'])
                if str(self).endswith('/status'):
                    owner = next(owner_reads)
                    if owner is None:
                        raise PermissionError('Process ownership unavailable')
                    return 'Uid:\t' + '\t'.join(str(value) for value in owner)
                return f'{pid} (lab task) ' + ' '.join(['0'] * 19 + [str(next(identity_reads))])

        remote_os = SimpleNamespace(
            getuid=lambda: 1000, getpid=lambda: 9000, getppid=lambda: 9001,
            kill=Mock(), pidfd_open=Mock(return_value=99), close=Mock(),
        )
        remote_signal = SimpleNamespace(
            SIGSTOP=19, SIGCONT=18, SIGTERM=15, SIGKILL=9,
            pidfd_send_signal=Mock(side_effect=signal_error),
        )
        processes = f'{pid} 99.0 1.0 python3'
        if other_process:
            processes += f"\n{other_process['pid']} {other_process['cpu_pct']} 1.0 python3"
        process_output = Mock(return_value=processes)
        policy = {
            'action_id': action,
            'parameters': {'process_cpu_threshold_pct': 20.0, 'pause_seconds': 5},
        }
        output = StringIO()
        with patch.dict('sys.modules', {
            'os': remote_os,
            'pwd': SimpleNamespace(getpwuid=lambda uid: SimpleNamespace(pw_name='root' if uid == 0 else 'thiru')),
            'signal': remote_signal,
            'subprocess': SimpleNamespace(check_output=process_output),
            'sys': SimpleNamespace(argv=['-', 'cpu', '1', json.dumps(policy)]),
            'time': SimpleNamespace(sleep=Mock()),
            'pathlib': SimpleNamespace(Path=RemotePath),
        }), redirect_stdout(output):
            exec(compile(service._REMOTE_POLICY_ACTION_SCRIPT, '<cpu-action>', 'exec'), {})
        return json.loads(output.getvalue()), remote_os, remote_signal, process_output

    def test_cpu_actions_never_signal_non_root_or_unverified_processes(self):
        for action in (
            'temporarily_pause_high_cpu_lab_task',
            'terminate_high_cpu_lab_task',
            'force_terminate_high_cpu_lab_task',
        ):
            for uids in ([1000] * 4, [1000, 0, 0, 0], [0, 1000, 0, 0], None):
                with self.subTest(action=action, uids=uids):
                    result, remote_os, remote_signal, _ = self._run_cpu_script(action, uids)
                    self.assertFalse(result['executed'])
                    self.assertEqual(result['required_process_owner'], 'root')
                    remote_os.kill.assert_not_called()
                    remote_signal.pidfd_send_signal.assert_not_called()

    def test_cpu_actions_allow_verified_root_processes(self):
        for action, expected_signals in (
            ('temporarily_pause_high_cpu_lab_task', [19, 18]),
            ('terminate_high_cpu_lab_task', [15]),
            ('force_terminate_high_cpu_lab_task', [9]),
        ):
            with self.subTest(action=action):
                result, remote_os, remote_signal, process_output = self._run_cpu_script(
                    action, [0] * 4
                )
                self.assertTrue(result['executed'])
                self.assertEqual(result['owner_uid'], 0)
                self.assertEqual(
                    [item.args[1] for item in remote_signal.pidfd_send_signal.call_args_list],
                    expected_signals,
                )
                process_output.assert_called_once_with(
                    ['ps', '-e', '-o', 'pid=,pcpu=,pmem=,comm='], text=True
                )
                remote_os.kill.assert_not_called()

    def test_cpu_execution_does_not_substitute_root_for_live_non_root_load(self):
        for action in (
            'temporarily_pause_high_cpu_lab_task',
            'terminate_high_cpu_lab_task',
            'force_terminate_high_cpu_lab_task',
        ):
            with self.subTest(action=action):
                result, remote_os, remote_signal, _ = self._run_cpu_script(
                    action, [0] * 4, other_process={
                        'pid': 100312, 'uids': [1000] * 4, 'cpu_pct': 97.0,
                    },
                )
                self.assertFalse(result['executed'])
                self.assertTrue(result['blocked_by_process_owner'])
                self.assertIn('Application', result['reason'])
                self.assertNotIn('non-root', result['reason'])
                self.assertNotIn('UID', result['reason'])
                self.assertEqual(
                    {item['ownership_classification'] for item in result['observed_processes']},
                    {'root', 'non_root'},
                )
                remote_os.kill.assert_not_called()
                remote_signal.pidfd_send_signal.assert_not_called()

    def test_cpu_action_rechecks_root_ownership_before_signalling(self):
        result, remote_os, remote_signal, _ = self._run_cpu_script(
            'terminate_high_cpu_lab_task', [0] * 4, changed_uids=[1000] * 4
        )

        self.assertFalse(result['executed'])
        self.assertIn('classification', result['error'])
        remote_signal.pidfd_send_signal.assert_not_called()
        remote_os.close.assert_called_once_with(99)

    def test_cpu_action_skips_when_signalling_root_is_not_permitted(self):
        result, remote_os, _, _ = self._run_cpu_script(
            'terminate_high_cpu_lab_task', [0] * 4,
            signal_error=PermissionError('Operation not permitted'),
        )

        self.assertFalse(result['executed'])
        self.assertIn('Operation not permitted', result['error'])
        remote_os.kill.assert_not_called()

    def test_cpu_root_ownership_does_not_bypass_scope_or_identity_checks(self):
        for boundary in (
            {'cwd': '/usr/bin'},
            {'pid': 1},
            {'start_times': (12345, 67890)},
        ):
            with self.subTest(boundary=boundary):
                result, remote_os, remote_signal, _ = self._run_cpu_script(
                    'terminate_high_cpu_lab_task', [0] * 4, **boundary
                )
                self.assertFalse(result['executed'])
                remote_os.kill.assert_not_called()
                remote_signal.pidfd_send_signal.assert_not_called()

    def test_cpu_pause_rechecks_root_ownership_before_resume(self):
        result, remote_os, remote_signal, _ = self._run_cpu_script(
            'temporarily_pause_high_cpu_lab_task', [0] * 4,
            owner_sequence=[[0] * 4, [0] * 4, [1000] * 4],
        )

        self.assertTrue(result['executed'])
        self.assertIn('classification', result['error'])
        remote_signal.pidfd_send_signal.assert_called_once_with(99, 19)
        remote_os.kill.assert_not_called()

    @patch.dict(os.environ, {"SERVERSENSE_NETWORK_BASELINE_KBPS": "250"})
    def test_network_baseline_uses_policy_configuration_not_history(self):
        self.assertEqual(service._network_baseline(), 250.0)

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
        self.assertEqual(
            diagnosis["service_inventory"]["system_services"], ["ssh.service"]
        )
        self.assertEqual(
            diagnosis["service_inventory"]["service_baseline"]["sample_count"], 3
        )
        self.assertEqual(sleeper.call_count, 4)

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

    def test_diagnosis_emits_real_metric_and_service_sample_progress(self):
        high_memory = {**SNAPSHOT, "memory": {
            **SNAPSHOT["memory"], "available": 1024.0,
        }}
        inventory = {
            "system_services": ["ssh.service"], "user_services": ["agent.service"],
            "lab_processes": [], "filesystems": [],
        }
        progress = []

        diagnosis = service.diagnose_serversense_lab(
            "memory",
            snapshot_collector=Mock(return_value=high_memory),
            inventory_collector=Mock(return_value=inventory),
            sleeper=Mock(),
            progress_callback=progress.append,
        )

        metric_samples = [item for item in progress if item["kind"] == "metric_sample"]
        service_samples = [item for item in progress if item["kind"] == "service_sample"]
        self.assertEqual([item["sample_index"] for item in metric_samples], [1, 2, 3])
        self.assertEqual([item["value"] for item in metric_samples], diagnosis["values"])
        self.assertEqual([item["threshold"] for item in metric_samples], [85.0] * 3)
        self.assertEqual([item["sample_index"] for item in service_samples], [1, 2, 3])
        self.assertEqual(service_samples[-1]["system_service_count"], 1)
        self.assertEqual(service_samples[-1]["user_service_count"], 1)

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
            "hostname": "serversense_lab",
            "action": "terminate_high_cpu_lab_task",
            "reason": "No eligible process.",
        }
        policy = {
            "metric": "cpu",
            "attempt": 2,
            "action_id": "terminate_high_cpu_lab_task",
            "parameters": {
                "process_cpu_threshold_pct": 15.0,
                "signal": "SIGTERM",
            },
        }

        result = service.execute_serversense_lab_remediation(
            "cpu", attempt=2, policy=policy, tool_factory=Mock(return_value=tool)
        )

        tool.execute_json_python.assert_called_once_with(
            service._REMOTE_POLICY_ACTION_SCRIPT,
            arguments=(
                "cpu",
                "2",
                '{"action_id":"terminate_high_cpu_lab_task","parameters":{"process_cpu_threshold_pct":15.0,"signal":"SIGTERM"}}',
            ),
            timeout=45,
        )
        self.assertFalse(result["executed"])
        self.assertEqual(result["execution_target"], "root@192.168.36.129")

    def test_executor_rejects_unknown_metric_without_ssh(self):
        tool_factory = Mock()

        with self.assertRaisesRegex(ValueError, "Unsupported"):
            service.execute_serversense_lab_remediation(
                "process", tool_factory=tool_factory
            )

        tool_factory.assert_not_called()

    def test_cpu_policy_script_escalates_pause_term_then_kill(self):
        self.assertIn("'temporarily_pause_high_cpu_lab_task'", service._REMOTE_POLICY_ACTION_SCRIPT)
        self.assertIn("'terminate_high_cpu_lab_task'", service._REMOTE_POLICY_ACTION_SCRIPT)
        self.assertIn("'force_terminate_high_cpu_lab_task'", service._REMOTE_POLICY_ACTION_SCRIPT)
        self.assertIn("if action == 'terminate_high_cpu_lab_task'", service._REMOTE_POLICY_ACTION_SCRIPT)
        self.assertIn("Policy action is not allowlisted", service._REMOTE_POLICY_ACTION_SCRIPT)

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

    def test_stable_service_baseline_excludes_transient_service(self):
        inventories = [
            {"system_services": ["ssh.service", "oneshot.service"], "user_services": [], "lab_processes": [], "filesystems": []},
            {"system_services": ["ssh.service"], "user_services": [], "lab_processes": [], "filesystems": []},
            {"system_services": ["ssh.service"], "user_services": [], "lab_processes": [], "filesystems": []},
        ]

        result = service.collect_stable_service_inventory(
            inventory_collector=Mock(side_effect=inventories), sleeper=Mock()
        )

        self.assertEqual(result["system_services"], ["ssh.service"])
        self.assertEqual(
            result["service_baseline"]["excluded_transient_system_services"],
            ["oneshot.service"],
        )

    def test_service_health_requires_absence_from_all_three_samples(self):
        baseline = {"system_services": ["ssh.service", "cron.service"], "user_services": []}
        inventories = [
            {"system_services": ["ssh.service"], "user_services": [], "lab_processes": [], "filesystems": []},
            {"system_services": ["ssh.service", "cron.service"], "user_services": [], "lab_processes": [], "filesystems": []},
            {"system_services": ["ssh.service"], "user_services": [], "lab_processes": [], "filesystems": []},
        ]

        progress = []
        result = service.check_serversense_lab_services(
            baseline,
            gate="pre_action",
            inventory_collector=Mock(side_effect=inventories),
            sleeper=Mock(),
            progress_callback=progress.append,
        )

        self.assertTrue(result["services_healthy"])
        self.assertEqual(result["missing_services"], [])
        self.assertEqual([item["sample_index"] for item in progress], [1, 2, 3])
        self.assertTrue(all(item["stage"] == "pre_action" for item in progress))

    def test_validation_passes_three_healthy_samples_and_service_match(self):
        inventory = {
            "system_services": ["ssh.service"], "user_services": [],
            "lab_processes": [], "filesystems": [],
        }

        progress = []
        result = service.validate_serversense_lab(
            "memory",
            diagnosis={"threshold": 85.0},
            baseline_inventory=inventory,
            snapshot_collector=Mock(return_value=SNAPSHOT),
            inventory_collector=Mock(return_value=inventory),
            sleeper=Mock(),
            progress_callback=progress.append,
        )

        self.assertTrue(result["healthy"])
        self.assertEqual(result["values"], [50.0, 50.0, 50.0])
        self.assertEqual(
            [item["stage"] for item in progress],
            ["validation"] * 3 + ["post_action_validation"] * 3,
        )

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