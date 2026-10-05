"""Synchronize the single authorized ServerSense lab host into evidence stores."""
from __future__ import annotations

import json
import math
import os
import time
from typing import Any, Callable, Dict, List, Optional

from django.db import transaction
from django.utils import timezone

from vector_db_service import NmonVectorDB

from nmon_monitor.models import (
    NmonCpu,
    NmonCpuAnalytics,
    NmonDisk,
    NmonDiskAnalytics,
    NmonMemory,
    NmonMemoryAnalytics,
    NmonNetwork,
    NmonNetworkAnalytics,
)

from .knowledge_graph_service import Neo4jKnowledgeGraphService
from .cpu_process_service import group_cpu_processes
from .paramiko_lab_tool import ParamikoLabTool
from .ticket_agent_service import AGENT_SERVER_NAME, AGENT_SSH_TARGET


DIAGNOSIS_SAMPLE_COUNT = 3
DIAGNOSIS_SAMPLE_INTERVAL_SECONDS = 15
SERVICE_SAMPLE_COUNT = 3
SERVICE_SAMPLE_INTERVAL_SECONDS = 5
ISSUE_THRESHOLDS = {"cpu": 80.0, "memory": 85.0, "disk": 85.0}
DEFAULT_NETWORK_BASELINE_KBPS = 100.0


def _emit_progress(
    callback: Optional[Callable[[Dict[str, Any]], None]],
    payload: Dict[str, Any],
) -> None:
    if callback is None:
        return
    try:
        callback(dict(payload))
    except Exception:
        return

_REMOTE_SNAPSHOT_SCRIPT = r"""
import json
import os
import pwd
import socket
import time
from pathlib import Path

def cpu_values():
    counters = {}
    for line in open('/proc/stat'):
        fields = line.split()
        if not fields or not fields[0].startswith('cpu'):
            break
        values = [int(value) for value in fields[1:9]]
        counters[fields[0]] = values + [0] * (8 - len(values))
    return counters

def cpu_delta(before, after):
    return [max(0, end - start) for start, end in zip(before, after)]

def cpu_utilization(delta):
    total = max(sum(delta), 1)
    return 100.0 * (total - delta[3]) / total

def lab_process_values():
    task_root = Path('/home/thiru/serversense_lab_tasks').resolve()
    processes = {}
    for entry in Path('/proc').iterdir():
        if not entry.name.isdigit():
            continue
        try:
            cwd = (entry / 'cwd').resolve()
            cwd.relative_to(task_root)
            raw_stat = (entry / 'stat').read_text()
            sampled_at = time.monotonic()
            stat_fields = raw_stat[raw_stat.rfind(')') + 2:].split()
            ticks = int(stat_fields[11]) + int(stat_fields[12])
            start_time = int(stat_fields[19])
            uid_fields = next(
                line.split()[1:] for line in (entry / 'status').read_text().splitlines()
                if line.startswith('Uid:')
            )
            uids = [int(value) for value in uid_fields]
            if len(uids) != 4:
                continue
            command = (entry / 'comm').read_text().strip()
            executable = str((entry / 'exe').resolve())
            cmdline = (entry / 'cmdline').read_bytes().replace(b'\x00', b' ').decode(
                'utf-8', errors='replace'
            ).strip()
            owner = pwd.getpwuid(uids[1]).pw_name
        except (OSError, ValueError, IndexError, KeyError, StopIteration):
            continue
        processes[entry.name] = {
            'ticks': ticks,
            'sampled_at': sampled_at,
            'start_time': start_time,
            'uids': uids,
            'owner_uid': uids[1],
            'command': command,
            'cwd': str(cwd),
            'executable': executable,
            'cmdline': cmdline,
            'owner': owner,
        }
    return processes

def process_cpu_sample(pid, before, after, clock_ticks):
    if not after or before['start_time'] != after['start_time'] or before['uids'] != after['uids']:
        return None
    elapsed = after['sampled_at'] - before['sampled_at']
    if elapsed <= 0 or clock_ticks <= 0:
        return None
    process_pct = 100.0 * max(0, after['ticks'] - before['ticks']) / clock_ticks / elapsed
    return {
        'pid': int(pid),
        'command': after['command'],
        'cwd': after['cwd'],
        'executable': after['executable'],
        'cmdline': after['cmdline'],
        'owner': after['owner'],
        'owner_uid': after['owner_uid'],
        'uids': after['uids'],
        'start_time': after['start_time'],
        'cpu_pct': process_pct,
        'cpu_cores': process_pct / 100.0,
        'measurement_interval_seconds': elapsed,
    }

def disk_values():
    totals = [0, 0, 0]
    devices = []
    for line in open('/proc/diskstats'):
        fields = line.split()
        name = fields[2]
        if not os.path.exists('/sys/block/' + name):
            continue
        if name.startswith(('loop', 'ram', 'fd', 'sr')):
            continue
        devices.append(name)
        totals[0] += int(fields[5])
        totals[1] += int(fields[9])
        totals[2] += int(fields[12])
    return devices, totals

def default_interface():
    for line in open('/proc/net/route').read().splitlines()[1:]:
        fields = line.split()
        if len(fields) > 1 and fields[1] == '00000000':
            return fields[0]
    for line in open('/proc/net/dev').read().splitlines()[2:]:
        name = line.split(':', 1)[0].strip()
        if name != 'lo':
            return name
    return 'lo'

def network_values(interface):
    for line in open('/proc/net/dev').read().splitlines()[2:]:
        name, values = line.split(':', 1)
        if name.strip() == interface:
            fields = values.split()
            return [int(fields[0]), int(fields[1]), int(fields[8]), int(fields[9])]
    return [0, 0, 0, 0]

cpu_before = cpu_values()
lab_process_before = lab_process_values()
devices, disk_before = disk_values()
interface = default_interface()
network_before = network_values(interface)
started = time.monotonic()
time.sleep(1)
elapsed = max(time.monotonic() - started, 0.001)
cpu_after = cpu_values()
lab_process_after = lab_process_values()
_, disk_after = disk_values()
network_after = network_values(interface)

aggregate_delta = cpu_delta(cpu_before['cpu'], cpu_after['cpu'])
cpu_total = max(sum(aggregate_delta), 1)
per_cpu_pct = [
    cpu_utilization(cpu_delta(cpu_before[name], cpu_after[name]))
    for name in sorted(
        (name for name in cpu_before if name != 'cpu' and name in cpu_after),
        key=lambda name: int(name[3:]),
    )
]
clock_ticks = float(os.sysconf('SC_CLK_TCK'))
lab_processes = []
for pid, before in lab_process_before.items():
    sample = process_cpu_sample(pid, before, lab_process_after.get(pid), clock_ticks)
    if sample is not None:
        lab_processes.append(sample)
lab_processes.sort(key=lambda item: item['cpu_pct'], reverse=True)
memory = {}
for line in open('/proc/meminfo'):
    key, value = line.split(':', 1)
    memory[key] = float(value.split()[0]) / 1024.0

result = {
    'remote_hostname': socket.gethostname(),
    'cpu': {
        'user_pct': 100.0 * (aggregate_delta[0] + aggregate_delta[1]) / cpu_total,
        'sys_pct': 100.0 * (aggregate_delta[2] + aggregate_delta[5] + aggregate_delta[6]) / cpu_total,
        'wait_pct': 100.0 * aggregate_delta[4] / cpu_total,
        'idle_pct': 100.0 * aggregate_delta[3] / cpu_total,
        'aggregate_pct': cpu_utilization(aggregate_delta),
        'per_cpu_pct': per_cpu_pct,
        'logical_cpu_count': len(per_cpu_pct),
        'max_core_pct': max(per_cpu_pct) if per_cpu_pct else cpu_utilization(aggregate_delta),
        'max_lab_process_pct': lab_processes[0]['cpu_pct'] if lab_processes else 0.0,
        'top_lab_process': lab_processes[0] if lab_processes else None,
        'lab_processes': lab_processes,
    },
    'memory': {
        'memtotal': memory.get('MemTotal', 0),
        'memfree': memory.get('MemFree', 0),
        'cached': memory.get('Cached', 0) + memory.get('SReclaimable', 0),
        'swaptotal': memory.get('SwapTotal', 0),
        'swapfree': memory.get('SwapFree', 0),
        'available': memory.get('MemAvailable', memory.get('MemFree', 0)),
    },
    'disk': {
        'name': ','.join(devices[:4]) or 'unknown',
        'busy_pct': min(100.0, 100.0 * max(0, disk_after[2] - disk_before[2]) / (elapsed * 1000.0)),
        'read_kbs': max(0, disk_after[0] - disk_before[0]) * 0.5 / elapsed,
        'write_kbs': max(0, disk_after[1] - disk_before[1]) * 0.5 / elapsed,
    },
    'network': {
        'interface': interface,
        'read_kbs': max(0, network_after[0] - network_before[0]) / 1024.0 / elapsed,
        'write_kbs': max(0, network_after[2] - network_before[2]) / 1024.0 / elapsed,
        'read_packets': max(0, network_after[1] - network_before[1]),
        'write_packets': max(0, network_after[3] - network_before[3]),
    },
}
print(json.dumps(result))
""".strip()

_REMOTE_INVENTORY_SCRIPT = r"""
import json
import os
import shutil
import subprocess
from pathlib import Path

home = Path('/home/thiru').resolve()
task_root = (home / 'serversense_lab_tasks').resolve()
cache_candidates = [
    home / 'serversense_lab_tmp',
    home / '.cache' / 'pip',
    home / '.cache' / 'thumbnails',
    home / '.npm' / '_cacache',
]

def command_lines(command):
    result = subprocess.run(command, text=True, capture_output=True, check=False)
    return [line.strip() for line in result.stdout.splitlines() if line.strip()]

def service_names(arguments):
    names = []
    for line in command_lines(arguments):
        name = line.split(None, 1)[0]
        if name.endswith('.service'):
            names.append(name)
    return sorted(set(names))

def directory_size(root):
    total = 0
    for path in root.rglob('*'):
        try:
            if path.is_file() and not path.is_symlink():
                total += path.stat().st_size
        except (FileNotFoundError, PermissionError, OSError):
            continue
    return total

processes = []
for line in command_lines(['ps', '-u', str(os.getuid()), '-o', 'pid=,pcpu=,pmem=,comm=']):
    fields = line.split(None, 3)
    if len(fields) != 4:
        continue
    pid = int(fields[0])
    try:
        cwd = Path(f'/proc/{pid}/cwd').resolve()
        cwd.relative_to(task_root)
    except (FileNotFoundError, PermissionError, ValueError):
        continue
    processes.append({
        'pid': pid,
        'cpu_pct': float(fields[1]),
        'memory_pct': float(fields[2]),
        'command': fields[3],
        'cwd': str(cwd),
    })

filesystems = []
for line in command_lines(['df', '-P', '-x', 'tmpfs', '-x', 'devtmpfs']):
    fields = line.split()
    if not fields or fields[0] == 'Filesystem' or len(fields) < 6:
        continue
    filesystems.append({
        'filesystem': fields[0],
        'size_kb': int(fields[1]),
        'used_kb': int(fields[2]),
        'available_kb': int(fields[3]),
        'used_pct': float(fields[4].rstrip('%')),
        'mount': fields[5],
    })

caches = []
for candidate in cache_candidates:
    try:
        resolved = candidate.resolve()
        resolved.relative_to(home)
    except (FileNotFoundError, ValueError):
        continue
    if resolved.is_dir() and not resolved.is_symlink():
        caches.append({'path': str(resolved), 'bytes': directory_size(resolved)})

root_usage = shutil.disk_usage('/')
print(json.dumps({
    'system_services': service_names([
        'systemctl', 'list-units', '--type=service', '--state=running',
        '--no-legend', '--no-pager', '--plain',
    ]),
    'user_services': service_names([
        'systemctl', '--user', 'list-units', '--type=service', '--state=running',
        '--no-legend', '--no-pager', '--plain',
    ]),
    'lab_processes': sorted(processes, key=lambda item: item['cpu_pct'], reverse=True)[:20],
    'filesystems': filesystems,
    'root_free_bytes': root_usage.free,
    'recognized_user_caches': caches,
    'allowed_user_services': [],
}))
""".strip()

_REMOTE_POLICY_ACTION_SCRIPT = r"""
import json
import os
import pwd
import re
import signal
import subprocess
import sys
import time
from pathlib import Path

metric = sys.argv[1]
attempt = int(sys.argv[2])
if metric not in {'cpu', 'memory', 'disk', 'network'} or attempt not in {1, 2, 3}:
    raise SystemExit('Unsupported governed policy')
try:
    policy = json.loads(sys.argv[3])
except (IndexError, TypeError, ValueError):
    raise SystemExit('Validated policy payload is required')
if not isinstance(policy, dict) or not isinstance(policy.get('parameters'), dict):
    raise SystemExit('Invalid governed policy payload')

action = policy.get('action_id')
allowed_actions = {
    'cpu': {
        'temporarily_pause_high_cpu_lab_task',
        'terminate_high_cpu_lab_task',
        'force_terminate_high_cpu_lab_task',
    },
    'memory': {'terminate_high_memory_lab_task'},
    'disk': {'clean_old_user_cache_files'},
    'network': {'temporarily_pause_network_lab_task'},
}
if action not in allowed_actions[metric]:
    raise SystemExit('Policy action is not allowlisted for this metric')

parameters = policy['parameters']

def bounded_number(name, lower, upper, integer=False):
    value = parameters.get(name)
    if isinstance(value, bool) or not isinstance(value, (int, float)):
        raise SystemExit(f'Policy parameter {name} must be numeric')
    value = int(value) if integer else float(value)
    if not lower <= value <= upper:
        raise SystemExit(f'Policy parameter {name} is outside governed bounds')
    return value

home = Path('/home/thiru').resolve()
task_root = (home / 'serversense_lab_tasks').resolve()
task_root.mkdir(exist_ok=True)
cache_roots = [
    home / 'serversense_lab_tmp',
    home / '.cache' / 'pip',
    home / '.cache' / 'thumbnails',
    home / '.npm' / '_cacache',
]
def cpu_process_identity(pid):
    if pid <= 1 or pid in {os.getpid(), os.getppid()}:
        return None
    try:
        status = Path(f'/proc/{pid}/status').read_text()
        uid_fields = next(
            line.split()[1:] for line in status.splitlines()
            if line.startswith('Uid:')
        )
        uids = [int(value) for value in uid_fields]
        if len(uids) != 4 or any(value < 0 for value in uids):
            return None
        cwd = Path(f'/proc/{pid}/cwd').resolve(strict=True)
        cwd.relative_to(task_root)
        stat_fields = Path(f'/proc/{pid}/stat').read_text().rsplit(')', 1)[1].split()
        return {
            'uids': uids,
            'owner_uid': uids[1],
            'start_time': int(stat_fields[19]),
            'cwd': str(cwd),
            'ownership_classification': 'root' if all(value == 0 for value in uids) else 'non_root',
        }
    except (OSError, ValueError, IndexError, StopIteration):
        return None

def root_cpu_identity(pid):
    identity = cpu_process_identity(pid)
    if identity is None or identity['ownership_classification'] != 'root':
        return None
    return identity['start_time']

def task_processes():
    selection = ['-e'] if metric == 'cpu' else ['-u', str(os.getuid())]
    output = subprocess.check_output(
        ['ps', *selection, '-o', 'pid=,pcpu=,pmem=,comm='], text=True
    )
    processes = []
    for line in output.splitlines():
        fields = line.split(None, 3)
        if len(fields) != 4:
            continue
        pid = int(fields[0])
        if pid <= 1 or pid in {os.getpid(), os.getppid()}:
            continue
        try:
            cwd = Path(f'/proc/{pid}/cwd').resolve()
            cwd.relative_to(task_root)
        except (FileNotFoundError, PermissionError, ValueError):
            continue
        identity = cpu_process_identity(pid) if metric == 'cpu' else None
        if metric == 'cpu':
            identity = identity or {
                'owner_uid': None, 'uids': [], 'start_time': None,
                'cwd': str(cwd), 'ownership_classification': 'unknown',
            }
            try:
                identity['owner'] = pwd.getpwuid(identity['owner_uid']).pw_name
            except (KeyError, TypeError):
                identity['owner'] = 'unknown'
        processes.append({
            'pid': pid,
            'cpu_pct': float(fields[1]),
            'memory_pct': float(fields[2]),
            'command': fields[3],
                **(identity if metric == 'cpu' else {}),
        })
    return processes

def send_task_signal(process, selected_signal):
    if metric != 'cpu':
        os.kill(process['pid'], selected_signal)
        return
    if not hasattr(os, 'pidfd_open') or not hasattr(signal, 'pidfd_send_signal'):
        raise ValueError('CPU action skipped: safe process signalling is unavailable.')
    descriptor = os.pidfd_open(process['pid'])
    try:
        identity = root_cpu_identity(process['pid'])
        if identity is None or identity != process['start_time']:
            raise ValueError(
                'CPU action skipped: process classification, identity or task scope changed.'
            )
        signal.pidfd_send_signal(descriptor, selected_signal)
        process.setdefault('sent_signals', []).append(int(selected_signal))
    finally:
        os.close(descriptor)

def temporary_pause(process, seconds, action):
    send_task_signal(process, signal.SIGSTOP)
    try:
        time.sleep(seconds)
    finally:
        send_task_signal(process, signal.SIGCONT)
    return {
        'executed': True,
        'action': action,
        'pid': process['pid'],
        'command': process['command'],
        'pause_seconds': seconds,
        'auto_rollback': 'SIGCONT sent after the bounded pause',
    }

if metric == 'cpu':
    threshold = bounded_number('process_cpu_threshold_pct', 5.0, 50.0)
    seconds = (
        bounded_number('pause_seconds', 3, 30, integer=True)
        if action == 'temporarily_pause_high_cpu_lab_task' else None
    )
    observed_processes = task_processes()
    blocked_processes = [
        item for item in observed_processes
        if item['ownership_classification'] != 'root' and item['cpu_pct'] >= 80.0
    ]
    candidates = [
        item for item in observed_processes
        if item['ownership_classification'] == 'root' and item['cpu_pct'] >= threshold
    ]
    if blocked_processes:
        result = {
            'executed': False,
            'action': action,
            'blocked_by_process_owner': True,
            'observed_processes': observed_processes,
            'reason': (
                'CPU remediation skipped: Application or unclassified processes are '
                'consuming high CPU and require Application Team review. No process was signalled.'
            ),
        }
    elif not candidates:
        result = {
            'executed': False,
            'action': action,
            'reason': (
                f'No verified OS process in the allowed task directory uses at least {threshold}% CPU. '
                'No process was signalled.'
            ),
        }
    else:
        process = max(candidates, key=lambda item: item['cpu_pct'])
        try:
            if action == 'temporarily_pause_high_cpu_lab_task':
                result = temporary_pause(process, seconds, action)
            else:
                selected_signal = (
                    signal.SIGTERM
                    if action == 'terminate_high_cpu_lab_task'
                    else signal.SIGKILL
                )
                send_task_signal(process, selected_signal)
                result = {
                    'executed': True,
                    'action': action,
                    'pid': process['pid'],
                    'command': process['command'],
                    'signal': (
                        'SIGTERM'
                        if action == 'terminate_high_cpu_lab_task'
                        else 'SIGKILL'
                    ),
                }
        except (OSError, ValueError) as error:
            result = {
                'executed': bool(process.get('sent_signals')),
                'action': action,
                'pid': process['pid'],
                'command': process['command'],
                'error': str(error),
                'reason': (
                    'The OS process action could not complete; process classification, '
                    'scope, identity or signalling permissions require review.'
                ),
            }
        result.update({'owner': 'root', 'owner_uid': 0})
    result['required_process_owner'] = 'root'
    parameters = {'process_cpu_threshold_pct': threshold}
    if action == 'temporarily_pause_high_cpu_lab_task':
        parameters['pause_seconds'] = seconds
    else:
        parameters['signal'] = (
            'SIGTERM' if action == 'terminate_high_cpu_lab_task' else 'SIGKILL'
        )
elif metric == 'memory':
    threshold = bounded_number('process_memory_threshold_pct', 5.0, 40.0)
    candidates = [item for item in task_processes() if item['memory_pct'] >= threshold]
    if candidates:
        process = max(candidates, key=lambda item: item['memory_pct'])
        os.kill(process['pid'], signal.SIGTERM)
        result = {
            'executed': True,
            'action': 'terminate_high_memory_lab_task',
            'pid': process['pid'],
            'command': process['command'],
            'signal': 'SIGTERM',
        }
    else:
        result = {
            'executed': False,
            'action': 'terminate_high_memory_lab_task',
            'reason': f'No lab-task process uses at least {threshold}% memory.',
        }
    parameters = {'process_memory_threshold_pct': threshold, 'signal': 'SIGTERM'}
elif metric == 'disk':
    days = bounded_number('minimum_age_days', 14, 180, integer=True)
    cutoff = time.time() - days * 86400
    removed = 0
    reclaimed = 0
    scanned_roots = []
    for candidate in cache_roots:
        try:
            root = candidate.resolve()
            root.relative_to(home)
        except (FileNotFoundError, ValueError):
            continue
        if not root.is_dir() or root.is_symlink():
            continue
        scanned_roots.append(str(root))
        for path in root.rglob('*'):
            try:
                if path.is_symlink() or not path.is_file() or path.stat().st_mtime >= cutoff:
                    continue
                path.resolve().relative_to(root)
                size = path.stat().st_size
                path.unlink()
                reclaimed += size
                removed += 1
            except (FileNotFoundError, PermissionError, OSError, ValueError):
                continue
    result = {
        'executed': removed > 0,
        'action': 'clean_old_user_cache_files',
        'removed_files': removed,
        'reclaimed_bytes': reclaimed,
        'scanned_roots': scanned_roots,
        'reason': '' if removed else f'No allowlisted cache files are older than {days} days.',
    }
    parameters = {'minimum_age_days': days}
else:
    seconds = bounded_number('pause_seconds', 3, 30, integer=True)
    output = subprocess.run(
        ['ss', '-Htpn', 'state', 'established'], text=True, capture_output=True, check=False
    ).stdout
    connected_pids = {int(value) for value in re.findall(r'pid=(\d+)', output)}
    candidates = [item for item in task_processes() if item['pid'] in connected_pids]
    result = temporary_pause(
        max(candidates, key=lambda item: item['cpu_pct']),
        seconds,
        'temporarily_pause_network_lab_task',
    ) if candidates else {
        'executed': False,
        'action': 'temporarily_pause_network_lab_task',
        'reason': 'No connected process under ~/serversense_lab_tasks is eligible.',
    }
    parameters = {'pause_seconds': seconds}

result.update({
    'metric': metric,
    'attempt': attempt,
    'hostname': 'serversense_lab',
    'policy_parameters': parameters,
    'allowed_user_services': [],
})
print(json.dumps(result))
""".strip()


class LabSshUnavailable(RuntimeError):
    pass


def _validated_snapshot(payload: Dict[str, Any]) -> Dict[str, Any]:
    required = {
        "cpu": ("user_pct", "sys_pct", "wait_pct", "idle_pct"),
        "memory": ("memtotal", "memfree", "cached", "swaptotal", "swapfree", "available"),
        "disk": ("busy_pct", "read_kbs", "write_kbs"),
        "network": ("read_kbs", "write_kbs", "read_packets", "write_packets"),
    }
    for section, fields in required.items():
        values = payload.get(section)
        if not isinstance(values, dict):
            raise ValueError(f"Lab snapshot is missing {section}")
        for field in fields:
            value = values.get(field)
            if not isinstance(value, (int, float)) or not math.isfinite(value) or value < 0:
                raise ValueError(f"Lab snapshot has invalid {section}.{field}")
    cpu = payload["cpu"]
    for field in ("aggregate_pct", "max_core_pct"):
        value = cpu.get(field)
        if value is not None and (
            not isinstance(value, (int, float)) or not math.isfinite(value)
            or not 0 <= value <= 100
        ):
            raise ValueError(f"Lab snapshot has invalid cpu.{field}")
    max_lab_process_pct = cpu.get("max_lab_process_pct")
    if max_lab_process_pct is not None and (
        not isinstance(max_lab_process_pct, (int, float))
        or not math.isfinite(max_lab_process_pct) or max_lab_process_pct < 0
    ):
        raise ValueError("Lab snapshot has invalid cpu.max_lab_process_pct")
    per_cpu_pct = cpu.get("per_cpu_pct")
    if per_cpu_pct is not None and (
        not isinstance(per_cpu_pct, list)
        or any(
            not isinstance(value, (int, float)) or not math.isfinite(value)
            or not 0 <= value <= 100
            for value in per_cpu_pct
        )
    ):
        raise ValueError("Lab snapshot has invalid cpu.per_cpu_pct")
    return payload


def collect_serversense_lab_snapshot(
    tool_factory: Callable[[], ParamikoLabTool] = ParamikoLabTool,
) -> Dict[str, Any]:
    try:
        payload = tool_factory().execute_json_python(
            _REMOTE_SNAPSHOT_SCRIPT,
            timeout=25,
        )
    except Exception as error:
        raise LabSshUnavailable(f"Unable to collect serversense_lab metrics: {error}") from error
    return _validated_snapshot(payload)


def collect_serversense_lab_inventory(
    tool_factory: Callable[[], ParamikoLabTool] = ParamikoLabTool,
) -> Dict[str, Any]:
    try:
        inventory = tool_factory().execute_json_python(
            _REMOTE_INVENTORY_SCRIPT,
            timeout=25,
        )
    except Exception as error:
        raise LabSshUnavailable(f"Unable to inventory serversense_lab: {error}") from error
    for field in ("system_services", "user_services", "lab_processes", "filesystems"):
        if not isinstance(inventory.get(field), list):
            raise ValueError(f"serversense_lab inventory is missing {field}")
    return inventory


def collect_stable_service_inventory(
    inventory_collector: Callable[[], Dict[str, Any]] = collect_serversense_lab_inventory,
    sleeper: Callable[[float], None] = time.sleep,
    sample_count: int = SERVICE_SAMPLE_COUNT,
    sample_interval: float = SERVICE_SAMPLE_INTERVAL_SECONDS,
    progress_callback: Optional[Callable[[Dict[str, Any]], None]] = None,
    progress_stage: str = "service_baseline",
) -> Dict[str, Any]:
    """Protect only services observed in every baseline sample."""
    if sample_count != SERVICE_SAMPLE_COUNT:
        raise ValueError("Service inventory requires exactly three samples")
    samples = []
    for index in range(sample_count):
        inventory = inventory_collector()
        samples.append(inventory)
        _emit_progress(progress_callback, {
            "kind": "service_sample",
            "stage": progress_stage,
            "sample_index": index + 1,
            "sample_count": sample_count,
            "system_service_count": len(inventory.get("system_services") or []),
            "user_service_count": len(inventory.get("user_services") or []),
        })
        if index < sample_count - 1:
            sleeper(sample_interval)

    def service_sets(field):
        return [set(sample.get(field) or []) for sample in samples]

    system_sets = service_sets("system_services")
    user_sets = service_sets("user_services")
    stable_system = set.intersection(*system_sets)
    stable_user = set.intersection(*user_sets)
    observed_system = set.union(*system_sets)
    observed_user = set.union(*user_sets)
    inventory = dict(samples[-1])
    inventory["system_services"] = sorted(stable_system)
    inventory["user_services"] = sorted(stable_user)
    inventory["service_baseline"] = {
        "sample_count": sample_count,
        "sample_interval_seconds": sample_interval,
        "membership_rule": "present_in_all_samples",
        "observed_system_services": sorted(observed_system),
        "observed_user_services": sorted(observed_user),
        "excluded_transient_system_services": sorted(observed_system - stable_system),
        "excluded_transient_user_services": sorted(observed_user - stable_user),
        "samples": [
            {
                "system_services": sorted(set(sample.get("system_services") or [])),
                "user_services": sorted(set(sample.get("user_services") or [])),
            }
            for sample in samples
        ],
    }
    return inventory


def check_serversense_lab_services(
    baseline_inventory: Dict[str, Any],
    gate: str,
    inventory_collector: Callable[[], Dict[str, Any]] = collect_serversense_lab_inventory,
    sleeper: Callable[[float], None] = time.sleep,
    sample_count: int = SERVICE_SAMPLE_COUNT,
    sample_interval: float = SERVICE_SAMPLE_INTERVAL_SECONDS,
    progress_callback: Optional[Callable[[Dict[str, Any]], None]] = None,
) -> Dict[str, Any]:
    """Confirm a protected service missing only when absent from all three samples."""
    current = collect_stable_service_inventory(
        inventory_collector=inventory_collector,
        sleeper=sleeper,
        sample_count=sample_count,
        sample_interval=sample_interval,
        progress_callback=progress_callback,
        progress_stage=gate,
    )
    metadata = current.get("service_baseline") or {}
    observed_system = set(metadata.get("observed_system_services") or [])
    observed_user = set(metadata.get("observed_user_services") or [])
    baseline_system = set(baseline_inventory.get("system_services") or [])
    baseline_user = set(baseline_inventory.get("user_services") or [])
    missing_system = sorted(baseline_system - observed_system)
    missing_user = sorted(baseline_user - observed_user)
    missing_services = sorted(set(missing_system) | set(missing_user))
    return {
        "gate": gate,
        "sample_count": sample_count,
        "sample_interval_seconds": sample_interval,
        "confirmation_rule": "missing_from_all_samples",
        "services_healthy": not missing_services,
        "missing_services": missing_services,
        "missing_system_services": missing_system,
        "missing_user_services": missing_user,
        "protected_system_services": sorted(baseline_system),
        "protected_user_services": sorted(baseline_user),
        "service_inventory": current,
    }


def _network_baseline() -> float:
    try:
        baseline = float(os.environ.get(
            "SERVERSENSE_NETWORK_BASELINE_KBPS",
            DEFAULT_NETWORK_BASELINE_KBPS,
        ))
    except (TypeError, ValueError) as error:
        raise ValueError("SERVERSENSE_NETWORK_BASELINE_KBPS must be numeric") from error
    if baseline <= 0:
        raise ValueError("SERVERSENSE_NETWORK_BASELINE_KBPS must be greater than zero")
    return baseline


def cpu_sample_breakdown(snapshot: Dict[str, Any]) -> Dict[str, Any]:
    cpu = snapshot["cpu"]
    aggregate = float(cpu.get("aggregate_pct", _metric_summary(snapshot)["cpu"]))
    busiest = float(cpu.get("max_core_pct", aggregate))
    process = float(cpu.get("max_lab_process_pct", 0.0))
    return {
        "aggregate_value": round(aggregate, 3),
        "max_core_value": round(busiest, 3),
        "max_process_value": round(process, 3),
        "process_core_equivalents": round(process / 100.0, 6),
        "logical_cpu_count": cpu.get("logical_cpu_count") or len(cpu.get("per_cpu_pct") or []) or None,
    }


def _diagnosis_value(metric: str, snapshot: Dict[str, Any]) -> float:
    summary = _metric_summary(snapshot)
    aggregate_cpu = summary["cpu"]
    max_core_cpu = float(snapshot["cpu"].get("max_core_pct", aggregate_cpu))
    max_lab_process_cpu = float(
        snapshot["cpu"].get("max_lab_process_pct", 0.0)
    )
    values = {
        "cpu": max(aggregate_cpu, max_core_cpu, max_lab_process_cpu),
        "memory": summary["memory"],
        "disk": summary["disk_busy"],
        "network": summary["network_rx"] + summary["network_tx"],
    }
    if metric not in values:
        raise ValueError("Unsupported serversense_lab diagnosis metric")
    return float(values[metric])


def diagnose_serversense_lab(
    metric: str,
    snapshot_collector: Callable[[], Dict[str, Any]] = collect_serversense_lab_snapshot,
    inventory_collector: Callable[[], Dict[str, Any]] = collect_serversense_lab_inventory,
    sleeper: Callable[[float], None] = time.sleep,
    sample_count: int = DIAGNOSIS_SAMPLE_COUNT,
    sample_interval: float = DIAGNOSIS_SAMPLE_INTERVAL_SECONDS,
    network_baseline: float = None,
    progress_callback: Optional[Callable[[Dict[str, Any]], None]] = None,
) -> Dict[str, Any]:
    if metric not in {"cpu", "memory", "disk", "network"}:
        raise ValueError("Unsupported serversense_lab diagnosis metric")
    if sample_count != DIAGNOSIS_SAMPLE_COUNT:
        raise ValueError("Diagnosis requires exactly three samples")

    if metric == "network":
        baseline = _network_baseline() if network_baseline is None else float(network_baseline)
        threshold = baseline * 2.0
    else:
        baseline = None
        threshold = ISSUE_THRESHOLDS[metric]

    snapshots: List[Dict[str, Any]] = []
    values: List[float] = []
    aggregate_values: List[float] = []
    max_core_values: List[float] = []
    max_lab_process_values: List[float] = []
    top_lab_processes: List[Dict[str, Any]] = []
    process_samples: List[Dict[str, Any]] = []
    cpu_samples: List[Dict[str, Any]] = []
    for index in range(sample_count):
        snapshot = snapshot_collector()
        snapshots.append(snapshot)
        value = round(_diagnosis_value(metric, snapshot), 3)
        values.append(value)
        progress = {
            "kind": "metric_sample",
            "stage": "diagnosis",
            "metric": metric,
            "sample_index": index + 1,
            "sample_count": sample_count,
            "value": value,
            "threshold": threshold,
        }
        if metric == "cpu":
            reading = cpu_sample_breakdown(snapshot)
            cpu_samples.append(reading)
            aggregate_values.append(reading["aggregate_value"])
            max_core_values.append(reading["max_core_value"])
            max_lab_process_values.append(reading["max_process_value"])
            top_process = snapshot["cpu"].get("top_lab_process")
            observed_processes = snapshot["cpu"].get("lab_processes")
            if not isinstance(observed_processes, list):
                observed_processes = [top_process] if top_process else []
            process_samples.extend(
                {**process, "sample_index": index + 1}
                for process in observed_processes if isinstance(process, dict)
            )
            if top_process:
                top_lab_processes.append(top_process)
                progress["top_process"] = {
                    key: top_process.get(key)
                    for key in (
                        "pid", "owner", "command", "cwd", "executable",
                        "cmdline", "cpu_pct", "owner_uid", "uids",
                    )
                    if top_process.get(key) is not None
                }
            progress.update(reading)
        _emit_progress(progress_callback, progress)
        if index < sample_count - 1:
            sleeper(sample_interval)

    if metric == "network":
        confirmed = baseline > 0 and all(value >= threshold for value in values)
        threshold_label = f"2x baseline ({threshold:.3f} KB/s)"
        reason = (
            f"Network traffic stayed at or above {threshold_label} for all three samples."
            if confirmed else
            f"Network traffic was not above {threshold_label} for all three samples."
        )
    else:
        confirmed = all(value >= threshold for value in values)
        subject = (
            "CPU aggregate, busiest-core, or governed-process utilization"
            if metric == "cpu" else metric.title()
        )
        reason = (
            f"{subject} stayed at or above {threshold:.1f}% for all three samples."
            if confirmed else
            f"{subject} did not stay at or above {threshold:.1f}% for all three samples."
        )

    return {
        "hostname": AGENT_SERVER_NAME,
        "execution_target": AGENT_SSH_TARGET,
        "metric": metric,
        "sample_count": sample_count,
        "sample_interval_seconds": sample_interval,
        "values": values,
        "cpu_samples": cpu_samples,
        "aggregate_values": aggregate_values,
        "max_core_values": max_core_values,
        "max_lab_process_values": max_lab_process_values,
        "top_lab_processes": top_lab_processes,
        "process_samples": process_samples,
        "process_groups": group_cpu_processes(process_samples),
        "measurement_basis": (
            "maximum of aggregate, busiest logical CPU, and governed lab-process utilization"
            if metric == "cpu" else "aggregate metric utilization"
        ),
        "threshold": threshold,
        "network_baseline": baseline,
        "issue_confirmed": confirmed,
        "reason": reason,
        "snapshots": snapshots,
        "service_inventory": collect_stable_service_inventory(
            inventory_collector=inventory_collector,
            sleeper=sleeper,
            progress_callback=progress_callback,
            progress_stage="service_baseline",
        ),
    }


def execute_serversense_lab_remediation(
    metric: str,
    attempt: int = 1,
    policy: Dict[str, Any] = None,
    tool_factory: Callable[[], ParamikoLabTool] = ParamikoLabTool,
) -> Dict[str, Any]:
    if metric not in {"cpu", "memory", "disk", "network"}:
        raise ValueError("Unsupported serversense_lab remediation metric")
    if not isinstance(attempt, int) or not 1 <= attempt <= 3:
        raise ValueError("Remediation attempt must be between 1 and 3")
    if policy is None:
        from .agent_policy_service import policy_for

        policy = policy_for(metric, attempt)
    if (
        policy.get("metric") != metric
        or policy.get("attempt") != attempt
        or not policy.get("action_id")
        or not isinstance(policy.get("parameters"), dict)
    ):
        raise ValueError("Remediation policy does not match metric and attempt")
    policy_payload = json.dumps({
        "action_id": policy["action_id"],
        "parameters": policy["parameters"],
    }, separators=(",", ":"), sort_keys=True)
    try:
        payload = tool_factory().execute_json_python(
            _REMOTE_POLICY_ACTION_SCRIPT,
            arguments=(metric, str(attempt), policy_payload),
            timeout=45,
        )
    except Exception as error:
        raise LabSshUnavailable(f"serversense_lab remediation failed: {error}") from error
    if (
        payload.get("hostname") != AGENT_SERVER_NAME
        or payload.get("metric") != metric
        or payload.get("attempt") != attempt
        or payload.get("action") != policy["action_id"]
    ):
        raise ValueError("serversense_lab returned a mismatched remediation result")
    payload["execution_target"] = AGENT_SSH_TARGET
    return payload


def validate_serversense_lab(
    metric: str,
    diagnosis: Dict[str, Any],
    baseline_inventory: Dict[str, Any],
    snapshot_collector: Callable[[], Dict[str, Any]] = collect_serversense_lab_snapshot,
    inventory_collector: Callable[[], Dict[str, Any]] = collect_serversense_lab_inventory,
    sleeper: Callable[[float], None] = time.sleep,
    sample_count: int = DIAGNOSIS_SAMPLE_COUNT,
    sample_interval: float = DIAGNOSIS_SAMPLE_INTERVAL_SECONDS,
    progress_callback: Optional[Callable[[Dict[str, Any]], None]] = None,
) -> Dict[str, Any]:
    if metric not in {"cpu", "memory", "disk", "network"}:
        raise ValueError("Unsupported serversense_lab validation metric")
    if sample_count != DIAGNOSIS_SAMPLE_COUNT:
        raise ValueError("Validation requires exactly three samples")

    threshold = float(diagnosis["threshold"])
    values = []
    snapshots = []
    cpu_samples = []
    for index in range(sample_count):
        snapshot = snapshot_collector()
        snapshots.append(snapshot)
        value = round(_diagnosis_value(metric, snapshot), 3)
        values.append(value)
        progress = {
            "kind": "metric_sample",
            "stage": "validation",
            "metric": metric,
            "sample_index": index + 1,
            "sample_count": sample_count,
            "value": value,
            "threshold": threshold,
        }
        if metric == "cpu":
            reading = cpu_sample_breakdown(snapshot)
            cpu_samples.append(reading)
            progress.update(reading)
        _emit_progress(progress_callback, progress)
        if index < sample_count - 1:
            sleeper(sample_interval)

    metric_healthy = all(value < threshold for value in values)
    service_check = check_serversense_lab_services(
        baseline_inventory,
        gate="post_action_validation",
        inventory_collector=inventory_collector,
        sleeper=sleeper,
        progress_callback=progress_callback,
    )
    current_inventory = service_check["service_inventory"]
    missing_services = service_check["missing_services"]
    services_healthy = service_check["services_healthy"]
    return {
        "hostname": AGENT_SERVER_NAME,
        "metric": metric,
        "sample_count": sample_count,
        "sample_interval_seconds": sample_interval,
        "values": values,
        "cpu_samples": cpu_samples,
        "aggregate_values": [sample["aggregate_value"] for sample in cpu_samples],
        "max_core_values": [sample["max_core_value"] for sample in cpu_samples],
        "max_lab_process_values": [sample["max_process_value"] for sample in cpu_samples],
        "threshold": threshold,
        "metric_healthy": metric_healthy,
        "services_healthy": services_healthy,
        "missing_services": missing_services,
        "service_check": service_check,
        "healthy": metric_healthy and services_healthy,
        "snapshots": snapshots,
        "service_inventory": current_inventory,
    }


def persist_serversense_lab_timescale(snapshot: Dict[str, Any], observed_at=None):
    observed_at = observed_at or timezone.now().replace(microsecond=0)
    hour = observed_at.replace(minute=0, second=0, microsecond=0)
    cpu = snapshot["cpu"]
    memory = snapshot["memory"]
    disk = snapshot["disk"]
    network = snapshot["network"]
    memory_used = 100.0 * (memory["memtotal"] - memory["available"]) / max(memory["memtotal"], 1)
    swap_used = 100.0 * (memory["swaptotal"] - memory["swapfree"]) / max(memory["swaptotal"], 1)

    with transaction.atomic():
        NmonCpu.objects.filter(time=observed_at, hostname=AGENT_SERVER_NAME).delete()
        NmonCpu.objects.create(
            time=observed_at,
            hostname=AGENT_SERVER_NAME,
            cpu_id="cpu_avg",
            **_timescale_cpu_fields(cpu),
        )
        NmonMemory.objects.filter(time=observed_at, hostname=AGENT_SERVER_NAME).delete()
        NmonMemory.objects.create(time=observed_at, hostname=AGENT_SERVER_NAME, **{
            key: memory[key] for key in ("memtotal", "memfree", "cached", "swaptotal", "swapfree")
        })
        NmonDisk.objects.filter(time=observed_at, hostname=AGENT_SERVER_NAME).delete()
        NmonDisk.objects.create(
            time=observed_at, hostname=AGENT_SERVER_NAME,
            disk_name=disk.get("name") or "aggregate",
            busy_pct=disk["busy_pct"], read_kbs=disk["read_kbs"], write_kbs=disk["write_kbs"],
        )
        NmonNetwork.objects.filter(time=observed_at, hostname=AGENT_SERVER_NAME).delete()
        NmonNetwork.objects.create(
            time=observed_at, hostname=AGENT_SERVER_NAME,
            interface=network.get("interface") or "aggregate",
            read_kbs=network["read_kbs"], write_kbs=network["write_kbs"],
            read_packets=network["read_packets"], write_packets=network["write_packets"],
        )

        NmonCpuAnalytics.objects.filter(time=hour, hostname=AGENT_SERVER_NAME).delete()
        NmonCpuAnalytics.objects.create(
            time=hour, hostname=AGENT_SERVER_NAME,
            avg_user_pct=cpu["user_pct"], avg_sys_pct=cpu["sys_pct"],
            avg_wait_pct=cpu["wait_pct"], avg_idle_pct=cpu["idle_pct"],
            cpu_saturation_events=int(100.0 - cpu["idle_pct"] >= 80),
            high_wait_events=int(cpu["wait_pct"] >= 15),
        )
        NmonMemoryAnalytics.objects.filter(time=hour, hostname=AGENT_SERVER_NAME).delete()
        NmonMemoryAnalytics.objects.create(
            time=hour, hostname=AGENT_SERVER_NAME,
            avg_mem_used_pct=memory_used, max_mem_used_pct=memory_used,
            avg_mem_free_mb=memory["available"], avg_swap_used_pct=swap_used,
            memory_pressure_events=int(memory_used >= 85),
            swap_activity_events=int(swap_used > 0),
        )
        NmonDiskAnalytics.objects.filter(time=hour, hostname=AGENT_SERVER_NAME).delete()
        NmonDiskAnalytics.objects.create(
            time=hour, hostname=AGENT_SERVER_NAME,
            disk_name=disk.get("name") or "aggregate",
            avg_busy_pct=disk["busy_pct"], max_busy_pct=disk["busy_pct"],
            total_read_mb=disk["read_kbs"] / 1024.0,
            total_write_mb=disk["write_kbs"] / 1024.0,
            high_utilization_events=int(disk["busy_pct"] >= 85),
        )
        NmonNetworkAnalytics.objects.filter(time=hour, hostname=AGENT_SERVER_NAME).delete()
        NmonNetworkAnalytics.objects.create(
            time=hour, hostname=AGENT_SERVER_NAME,
            interface=network.get("interface") or "aggregate",
            total_rx_mb=network["read_kbs"] / 1024.0,
            total_tx_mb=network["write_kbs"] / 1024.0,
            avg_rx_kbs=network["read_kbs"], avg_tx_kbs=network["write_kbs"],
            traffic_spike_events=int(network["read_kbs"] + network["write_kbs"] >= 50000),
        )
    return observed_at


def _timescale_cpu_fields(cpu: Dict[str, Any]) -> Dict[str, Any]:
    """Return only columns supported by the raw nmon_cpu table."""
    return {
        field: cpu[field]
        for field in ("user_pct", "sys_pct", "wait_pct", "idle_pct")
    }


def _metric_summary(snapshot: Dict[str, Any]) -> Dict[str, float]:
    memory = snapshot["memory"]
    return {
        "cpu": 100.0 - snapshot["cpu"]["idle_pct"],
        "memory": 100.0 * (memory["memtotal"] - memory["available"]) / max(memory["memtotal"], 1),
        "disk_busy": snapshot["disk"]["busy_pct"],
        "disk_read": snapshot["disk"]["read_kbs"],
        "disk_write": snapshot["disk"]["write_kbs"],
        "network_rx": snapshot["network"]["read_kbs"],
        "network_tx": snapshot["network"]["write_kbs"],
    }


def persist_serversense_lab_qdrant(snapshot, observed_at, vector_db_factory=NmonVectorDB):
    metrics = _metric_summary(snapshot)
    vector_db = vector_db_factory()
    vector_db.store_performance_snapshot(
        AGENT_SERVER_NAME, observed_at, metrics,
        metadata={"source": "ssh_live", "ssh_target": AGENT_SSH_TARGET},
    )
    vector_db.store_knowledge(
        doc_id="serversense_lab_current_snapshot",
        title="Current serversense_lab metric snapshot",
        content=(
            f"Observed {observed_at.isoformat()} from {AGENT_SSH_TARGET}. "
            f"CPU {metrics['cpu']:.1f}%, memory {metrics['memory']:.1f}%, "
            f"disk busy {metrics['disk_busy']:.1f}%, network receive "
            f"{metrics['network_rx']:.1f} KB/s and transmit {metrics['network_tx']:.1f} KB/s."
        ),
        category="live_lab_snapshot",
        hostname=AGENT_SERVER_NAME,
        extra_meta={"observed_at": observed_at.isoformat(), "source": "ssh_live"},
    )
    return metrics


def persist_serversense_lab_neo4j(snapshot, observed_at, graph_factory=Neo4jKnowledgeGraphService):
    graph = graph_factory()
    try:
        graph.upsert_serversense_lab(_metric_summary(snapshot), observed_at)
    finally:
        graph.close()


def persist_serversense_lab_snapshot(
    snapshot,
    timescale_writer=persist_serversense_lab_timescale,
    qdrant_writer=persist_serversense_lab_qdrant,
    neo4j_writer=persist_serversense_lab_neo4j,
):
    observed_at = timescale_writer(snapshot)
    metrics = qdrant_writer(snapshot, observed_at)
    neo4j_writer(snapshot, observed_at)
    return {
        "hostname": AGENT_SERVER_NAME,
        "ssh_target": AGENT_SSH_TARGET,
        "observed_at": observed_at.isoformat(),
        "metrics": metrics,
        "stores": {"timescaledb": "updated", "qdrant": "updated", "neo4j": "updated"},
    }


def sync_serversense_lab(
    collector=collect_serversense_lab_snapshot,
    timescale_writer=persist_serversense_lab_timescale,
    qdrant_writer=persist_serversense_lab_qdrant,
    neo4j_writer=persist_serversense_lab_neo4j,
):
    snapshot = collector()
    return persist_serversense_lab_snapshot(
        snapshot,
        timescale_writer=timescale_writer,
        qdrant_writer=qdrant_writer,
        neo4j_writer=neo4j_writer,
    )