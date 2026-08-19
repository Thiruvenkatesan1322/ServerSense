"""Operational intelligence orchestration for ServerSense AI.

This module turns existing TimescaleDB analytics and Qdrant pattern metadata
into structured, reusable evidence for chatbot answers, APIs, and dashboards.
LLMs are deliberately excluded: every calculation here is deterministic.
"""
from __future__ import annotations

from collections import Counter, defaultdict
from datetime import datetime, timedelta
from typing import Any, Dict, Iterable, List, Optional

from django.db import connection

from . import correlation_service, forecast_service, statistical_anomaly_service


METRICS = ("cpu", "memory", "disk", "network")

_TEMPORAL_TERMS = {
    "again", "before", "history", "historical", "pattern", "recurring",
    "repeat", "repeated", "similar", "same behavior", "same behaviour",
    "happened previously", "previous incident",
}

_BASELINE_TERMS = {
    "abnormal", "anomaly", "baseline", "expected", "high", "low", "normal",
    "unusual", "typical",
}

_ACTION_TERMS = {
    "action", "fix", "playbook", "recommend", "remediate", "resolve",
    "solution", "what should", "what to do",
}

_BUSINESS_CONTEXT_INTENTS = {
    "trend", "forecast", "capacity", "root_cause", "recommendation",
    "troubleshooting", "full_analysis", "compound",
}

_METRIC_SQL = {
    "cpu": ("nmon_cpu_analytics", "avg_user_pct + avg_sys_pct + avg_wait_pct", "%"),
    "memory": ("nmon_memory_analytics", "avg_mem_used_pct", "%"),
    "disk": ("nmon_disk_analytics", "avg_busy_pct", "%"),
    "network": ("nmon_network_analytics", "avg_rx_kbs + avg_tx_kbs", "KB/s"),
}

_DIRECT_CITATION_EXPRESSIONS = {
    "cpu": (
        "avg_user_pct + avg_sys_pct + avg_wait_pct",
        "avg_user_pct + avg_sys_pct + avg_wait_pct",
        "avg_user_pct + avg_sys_pct + avg_wait_pct",
    ),
    "memory": ("avg_mem_used_pct", "avg_mem_used_pct", "max_mem_used_pct"),
    "disk": ("avg_busy_pct", "avg_busy_pct", "max_busy_pct"),
    "network": (
        "avg_rx_kbs + avg_tx_kbs",
        "avg_rx_kbs + avg_tx_kbs",
        "avg_rx_kbs + avg_tx_kbs",
    ),
}

_PLAYBOOKS = {
    "cpu_spike": {
        "title": "CPU saturation triage",
        "risk": "medium",
        "diagnosis": [
            "Identify the processes or threads consuming CPU during the cited window.",
            "Compare the window with recent deployments, cron jobs, and request-volume changes.",
            "Check CPU I/O wait to separate compute pressure from storage blocking.",
        ],
        "actions": [
            "Throttle or restart only the confirmed runaway worker.",
            "Rollback the related deployment when the spike began immediately after release.",
        ],
        "verify": "CPU returns to its time-aware baseline for two consecutive samples.",
        "rollback": "Restore the previous worker count or deployment version.",
    },
    "memory_leak": {
        "title": "Memory growth containment",
        "risk": "medium",
        "diagnosis": [
            "Confirm a sustained rising trend rather than a one-point peak.",
            "Inspect service heap, cache growth, and swap activation over the episode.",
            "Compare against earlier rising-memory windows and their resolutions.",
        ],
        "actions": [
            "Restart the affected service only after capturing diagnostic evidence.",
            "Apply memory or cache limits and schedule a permanent leak fix.",
        ],
        "verify": "Memory stabilizes below the segment baseline and swap stops increasing.",
        "rollback": "Restore prior memory-limit configuration if service health degrades.",
    },
    "disk_fill": {
        "title": "Storage saturation response",
        "risk": "high",
        "diagnosis": [
            "Identify whether read, write, or queue pressure dominates the episode.",
            "Correlate disk busy with CPU wait and scheduled batch activity.",
            "Check filesystem capacity and log-growth rate before remediation.",
        ],
        "actions": [
            "Throttle concurrent batch workers and move non-critical I/O off the busy window.",
            "Rotate or archive logs only under the approved retention policy.",
        ],
        "verify": "Disk busy and CPU wait remain below their baselines for one hour.",
        "rollback": "Restore the original batch concurrency if completion SLAs are threatened.",
    },
    "network_saturation": {
        "title": "Network saturation investigation",
        "risk": "medium",
        "diagnosis": [
            "Determine whether RX, TX, or bidirectional traffic is abnormal.",
            "Compare against backup, replication, and cache-failover schedules.",
            "Inspect packet errors and upstream load-balancer distribution when available.",
        ],
        "actions": [
            "Rate-limit the confirmed source or rebalance traffic to healthy peers.",
            "Warm caches before failover to avoid an origin traffic surge.",
        ],
        "verify": "Throughput returns to the normal time segment without packet loss growth.",
        "rollback": "Remove the temporary rate limit if it causes request failures.",
    },
    "noisy_neighbor": {
        "title": "Intermittent resource contention",
        "risk": "low",
        "diagnosis": [
            "Confirm simultaneous short-lived CPU and memory bursts.",
            "Compare affected hosts and hypervisor or tenant placement when available.",
        ],
        "actions": [
            "Apply resource reservations or move the workload to isolated capacity.",
        ],
        "verify": "Burst frequency decreases across the next comparable time segments.",
        "rollback": "Return to the previous placement if latency or cost increases unexpectedly.",
    },
    "general": {
        "title": "Evidence-first performance triage",
        "risk": "low",
        "diagnosis": [
            "Validate the cited metric window and compare it with the time-aware baseline.",
            "Check correlated metrics and retrieve the closest historical incident.",
        ],
        "actions": ["Apply the lowest-risk reversible action supported by the evidence."],
        "verify": "All affected metrics return to their expected time-aware ranges.",
        "rollback": "Undo the action if the measured condition does not improve.",
    },
}


def time_segment(hour: int) -> str:
    if 5 <= hour < 12:
        return "morning"
    if 12 <= hour < 17:
        return "afternoon"
    if 17 <= hour < 21:
        return "evening"
    return "night"


def requested_time_segment(question: str) -> Optional[str]:
    text = (question or "").lower()
    for segment in ("morning", "afternoon", "evening", "night"):
        if segment in text:
            return segment
    return None


def requested_percentage(question: str) -> Optional[float]:
    import re
    match = re.search(r"\b(\d{1,3}(?:\.\d+)?)\s*%", question or "")
    return float(match.group(1)) if match else None


def requested_peak_baseline_verdict(question: str) -> bool:
    """Return True when a baseline question asks to judge an observed peak."""
    text = (question or "").lower()
    return (
        any(term in text for term in ("spike", "peak", "maximum", "highest"))
        and any(term in text for term in ("normal", "abnormal", "typical", "expected"))
    )


def _severity_rank(value: str) -> int:
    return {"critical": 4, "high": 3, "moderate": 2, "low": 1}.get(value, 0)


def _max_severity(values: Iterable[str]) -> str:
    return max(values, key=_severity_rank, default="low")


def _parse_time(value: Any) -> Optional[datetime]:
    if isinstance(value, datetime):
        return value
    if isinstance(value, str):
        try:
            return datetime.fromisoformat(value.replace("Z", "+00:00"))
        except ValueError:
            return None
    return None


def should_use_temporal_retrieval(question: str, intent: str) -> bool:
    """Return True only when historical pattern context is relevant."""
    text = (question or "").lower()
    if any(term in text for term in _TEMPORAL_TERMS):
        return True
    return intent in {"comparison", "historical_search", "recurrence", "recommendation", "root_cause", "troubleshooting"}


def temporal_match_constraints(question: str) -> Dict[str, str]:
    """Extract explicit metric trend and time-segment constraints."""
    import re
    text = (question or "").lower()
    constraints: Dict[str, str] = {}
    metric_terms = {
        "cpu": r"cpu|processor|load",
        "memory": r"memory|mem|ram",
        "disk_busy": r"disk|storage|i/o|io",
        "network_rx": r"network|traffic|rx|throughput",
    }
    trend_terms = {
        "stable": r"stable|steady|flat|unchanged",
        "rising": r"increasing|rising|growing|climbing|upward",
        "falling": r"decreasing|falling|declining|dropping|downward",
    }
    for metric, metric_pattern in metric_terms.items():
        for trend, trend_pattern in trend_terms.items():
            if (
                re.search(rf"(?:{trend_pattern})\s+(?:{metric_pattern})", text)
                or re.search(rf"(?:{metric_pattern}).{{0,24}}(?:{trend_pattern})", text)
            ):
                constraints[f"{metric}_trend"] = trend
                break
    segment = requested_time_segment(question)
    if segment:
        constraints["tod_segment"] = segment
    return constraints


def filter_temporal_matches(
    matches: Iterable[Dict[str, Any]], constraints: Dict[str, str]
) -> List[Dict[str, Any]]:
    if not constraints:
        return list(matches)
    filtered = []
    for match in matches:
        metadata = match.get("metadata") or {}
        if all(str(metadata.get(key, "")).lower() == value for key, value in constraints.items()):
            filtered.append(match)
    return filtered


def should_use_time_aware_baseline(question: str, intent: str) -> bool:
    text = (question or "").lower()
    return any(term in text for term in _BASELINE_TERMS) or intent in {
        "alerts", "baseline", "recommendation", "root_cause", "troubleshooting", "full_analysis"
    }


def should_use_playbook(question: str, intent: str) -> bool:
    text = (question or "").lower()
    return any(term in text for term in _ACTION_TERMS) or intent in {
        "alerts", "compound", "recommendation", "root_cause", "troubleshooting"
    }


def calculate_time_aware_baselines(rows: Iterable[Dict[str, Any]]) -> Dict[str, Any]:
    """Calculate hourly, weekday, and time-segment baselines from metric rows."""
    groups: Dict[str, Dict[Any, List[float]]] = {
        "hour": defaultdict(list),
        "weekday": defaultdict(list),
        "segment": defaultdict(list),
    }
    values: List[float] = []
    for row in rows:
        timestamp = _parse_time(row.get("time"))
        value = row.get("value")
        if timestamp is None or value is None:
            continue
        numeric = float(value)
        values.append(numeric)
        groups["hour"][timestamp.hour].append(numeric)
        groups["weekday"][timestamp.strftime("%A")].append(numeric)
        groups["segment"][time_segment(timestamp.hour)].append(numeric)

    def summarize(group: Dict[Any, List[float]]) -> Dict[str, Dict[str, float]]:
        result = {}
        for key, samples in group.items():
            ordered = sorted(samples)
            index = min(len(ordered) - 1, int(round(0.95 * (len(ordered) - 1))))
            mean = sum(samples) / len(samples)
            variance = sum((sample - mean) ** 2 for sample in samples) / len(samples)
            result[str(key)] = {
                "count": len(samples),
                "mean": round(mean, 2),
                "std": round(variance ** 0.5, 2),
                "p95": round(ordered[index], 2),
                "min": round(ordered[0], 2),
                "max": round(ordered[-1], 2),
            }
        return result

    overall = None
    if values:
        mean = sum(values) / len(values)
        variance = sum((sample - mean) ** 2 for sample in values) / len(values)
        overall = {"count": len(values), "mean": round(mean, 2), "std": round(variance ** 0.5, 2)}
    return {"overall": overall, **{name: summarize(group) for name, group in groups.items()}}


def cluster_anomaly_episodes(
    anomaly_result: Optional[Dict[str, Any]], max_gap_hours: int = 2
) -> List[Dict[str, Any]]:
    """Group adjacent anomaly points into operational incident episodes."""
    if not anomaly_result or not anomaly_result.get("anomalies"):
        return []
    points = []
    for anomaly in anomaly_result["anomalies"]:
        timestamp = _parse_time(anomaly.get("time"))
        if timestamp is not None:
            points.append({**anomaly, "time": timestamp})
    points.sort(key=lambda item: item["time"])
    if not points:
        return []

    grouped: List[List[Dict[str, Any]]] = [[points[0]]]
    for point in points[1:]:
        if point["time"] - grouped[-1][-1]["time"] <= timedelta(hours=max_gap_hours):
            grouped[-1].append(point)
        else:
            grouped.append([point])

    episodes = []
    unit = anomaly_result.get("unit", "")
    for index, group in enumerate(grouped, 1):
        start, end = group[0]["time"], group[-1]["time"]
        peak = max(group, key=lambda item: abs(float(item.get("z", 0))))
        episodes.append({
            "episode_id": f"{anomaly_result.get('metric', 'metric')}-{start.isoformat()}",
            "metric": anomaly_result.get("metric"),
            "label": anomaly_result.get("label"),
            "unit": unit,
            "start": start.isoformat(),
            "end": end.isoformat(),
            "duration_minutes": max(0, int((end - start).total_seconds() / 60)),
            "samples": len(group),
            "peak_value": peak.get("value"),
            "peak_z": peak.get("z"),
            "direction": Counter(item.get("direction", "spike") for item in group).most_common(1)[0][0],
            "severity": _max_severity(item.get("severity", "low") for item in group),
            "evidence": [
                {
                    "time": item["time"].isoformat(),
                    "value": item.get("value"),
                    "z": item.get("z"),
                    "baseline": item.get("baseline"),
                }
                for item in group
            ],
            "sequence": index,
        })
    return episodes


def analyze_pattern_recurrence(matches: Iterable[Dict[str, Any]]) -> List[Dict[str, Any]]:
    """Aggregate vector matches into frequency and severity summaries."""
    grouped: Dict[tuple, List[Dict[str, Any]]] = defaultdict(list)
    for match in matches:
        metadata = match.get("metadata") or {}
        key = (
            metadata.get("hostname", "unknown"),
            metadata.get("window_type", "window"),
            metadata.get("tod_segment", "unknown"),
            metadata.get("day_of_week", "unknown"),
        )
        grouped[key].append(match)

    summaries = []
    for (hostname, window_type, segment, weekday), items in grouped.items():
        starts = sorted(filter(None, (_parse_time((item.get("metadata") or {}).get("start")) for item in items)))
        spike_metrics = []
        max_values = {}
        for metric in METRICS:
            if metric == "network":
                if any(
                    bool((item.get("metadata") or {}).get("network_rx_spike"))
                    or bool((item.get("metadata") or {}).get("network_tx_spike"))
                    for item in items
                ):
                    spike_metrics.append("network")
                values = []
                for item in items:
                    metadata = item.get("metadata") or {}
                    rx = float(metadata.get("network_rx_max") or 0)
                    tx = float(metadata.get("network_tx_max") or 0)
                    if rx or tx:
                        values.append(rx + tx)
                if values:
                    max_values["network"] = round(max(values), 2)
                continue
            meta_key = "disk_busy" if metric == "disk" else metric
            if any(bool((item.get("metadata") or {}).get(f"{meta_key}_spike")) for item in items):
                spike_metrics.append(metric)
            values = [
                float((item.get("metadata") or {}).get(f"{meta_key}_max"))
                for item in items
                if (item.get("metadata") or {}).get(f"{meta_key}_max") is not None
            ]
            if values:
                max_values[metric] = round(max(values), 2)
        max_pct = max((value for key, value in max_values.items() if key != "network"), default=0)
        network_max = max_values.get("network", 0)
        severity = (
            "critical" if max_pct >= 90 or network_max >= 50000
            else "high" if max_pct >= 80 or network_max >= 10000
            else "moderate" if spike_metrics
            else "low"
        )
        summaries.append({
            "hostname": hostname,
            "window_type": window_type,
            "time_segment": segment,
            "day_of_week": weekday,
            "frequency": len(items),
            "first_seen": starts[0].isoformat() if starts else None,
            "last_seen": starts[-1].isoformat() if starts else None,
            "average_similarity": round(sum(float(item.get("similarity", item.get("relevance", 0))) for item in items) / len(items), 3),
            "spike_metrics": spike_metrics,
            "max_values": max_values,
            "severity": severity,
        })
    summaries.sort(key=lambda item: (item["frequency"], item["average_similarity"]), reverse=True)
    return summaries


def build_evidence_citations(
    hostname: str,
    matches: Iterable[Dict[str, Any]],
    episodes: Iterable[Dict[str, Any]] = (),
    limit: int = 6,
) -> List[Dict[str, Any]]:
    """Normalize retrieved windows and anomaly episodes into UI-safe citations."""
    citations = []
    for match in matches:
        metadata = match.get("metadata") or {}
        citations.append({
            "source": "timeseries_patterns",
            "hostname": metadata.get("hostname", hostname),
            "start": metadata.get("start"),
            "end": metadata.get("end"),
            "window_type": metadata.get("window_type"),
            "time_segment": metadata.get("tod_segment"),
            "similarity": round(float(match.get("similarity", match.get("relevance", 0))), 3),
            "summary": match.get("document", "")[:320],
        })
    for episode in episodes:
        citations.append({
            "source": "anomaly_episode",
            "hostname": hostname,
            "start": episode.get("start"),
            "end": episode.get("end"),
            "metric": episode.get("metric"),
            "severity": episode.get("severity"),
            "summary": (
                f"{episode.get('label') or episode.get('metric')} {episode.get('direction')} "
                f"peaked at {episode.get('peak_value')}{episode.get('unit', '')}."
            ),
        })
    return citations[:limit]


def select_playbook(incident_type: Optional[str], confidence: Optional[float] = None) -> Dict[str, Any]:
    """Return a structured, governed recommendation playbook."""
    key = (incident_type or "general").lower().strip()
    playbook = dict(_PLAYBOOKS.get(key, _PLAYBOOKS["general"]))
    playbook["incident_type"] = key
    playbook["confidence"] = round(float(confidence), 3) if confidence is not None else None
    playbook["approval_required"] = playbook["risk"] in {"medium", "high"}
    return playbook


def get_time_aware_baselines(hostname: str, metric: str, start_date=None, end_date=None) -> Dict[str, Any]:
    if metric not in _METRIC_SQL:
        raise ValueError(f"Unsupported metric: {metric}")
    table, expression, unit = _METRIC_SQL[metric]
    clauses = ["hostname = %s"]
    params: List[Any] = [hostname]
    if start_date is not None:
        clauses.append("time >= %s")
        params.append(start_date)
    if end_date is not None:
        clauses.append("time <= %s")
        params.append(end_date)
    sql = f"""
        SELECT time, AVG({expression}) AS value
        FROM {table}
        WHERE {' AND '.join(clauses)}
        GROUP BY time
        ORDER BY time
    """
    with connection.cursor() as cursor:
        cursor.execute(sql, params)
        rows = [{"time": row[0], "value": row[1]} for row in cursor.fetchall()]
    return {"hostname": hostname, "metric": metric, "unit": unit, **calculate_time_aware_baselines(rows)}


def build_direct_metric_citations(
    hostname: str,
    metrics: Iterable[str],
    start_date=None,
    end_date=None,
) -> List[Dict[str, Any]]:
    """Build citations from exact analytics rows used by a metric/date query."""
    citations = []
    for metric in metrics:
        if metric not in _METRIC_SQL:
            continue
        table, _expression, unit = _METRIC_SQL[metric]
        average_expression, minimum_expression, maximum_expression = (
            _DIRECT_CITATION_EXPRESSIONS[metric]
        )
        clauses = ["hostname = %s"]
        params: List[Any] = [hostname]
        if start_date is not None:
            clauses.append("time >= %s")
            params.append(start_date)
        if end_date is not None:
            clauses.append("time < %s")
            params.append(end_date)
        sql = f"""
                 SELECT COUNT(*), MIN(time), MAX(time), AVG({average_expression}),
                     MIN({minimum_expression}), MAX({maximum_expression})
            FROM {table}
            WHERE {' AND '.join(clauses)}
        """
        with connection.cursor() as cursor:
            cursor.execute(sql, params)
            count, first, last, average, minimum, maximum = cursor.fetchone()
        if not count:
            continue
        citations.append({
            "source": table,
            "hostname": hostname,
            "metric": metric,
            "start": first.isoformat() if first else None,
            "end": last.isoformat() if last else None,
            "rows": count,
            "summary": (
                f"{count} hourly {metric} analytics rows; average {float(average):.1f}{unit}, "
                f"minimum {float(minimum):.1f}{unit}, peak {float(maximum):.1f}{unit}."
            ),
        })
    return citations


def get_incident_episodes(hostname: str, metrics=None, start_date=None, end_date=None) -> List[Dict[str, Any]]:
    results = statistical_anomaly_service.detect_server_anomalies(
        hostname, metrics or list(METRICS), start_date, end_date
    )
    episodes = []
    for result in results.values():
        episodes.extend(cluster_anomaly_episodes(result))
    episodes.sort(key=lambda item: item["start"])
    return episodes


def build_capacity_forecasts(hostname: str, metrics=None, horizon_hours=720) -> List[Dict[str, Any]]:
    forecasts = []
    for metric in metrics or METRICS:
        result = forecast_service.forecast_metric(hostname, metric, horizon_hours=horizon_hours)
        if result:
            forecasts.append(result)
    forecasts.sort(key=lambda item: item.get("hours_to_threshold") is None)
    return forecasts


def build_root_cause_timeline(hostname: str, start_date=None, end_date=None) -> Dict[str, Any]:
    episodes = get_incident_episodes(hostname, start_date=start_date, end_date=end_date)
    correlations = correlation_service.correlate_metrics(
        hostname, start_date=start_date, end_date=end_date, min_abs_r=0.0
    )
    events = []
    for episode in episodes:
        events.append({
            "time": episode["start"],
            "type": "anomaly_start",
            "metric": episode["metric"],
            "severity": episode["severity"],
            "text": f"{episode['label']} {episode['direction']} began",
        })
        if episode["end"] != episode["start"]:
            events.append({
                "time": episode["end"],
                "type": "anomaly_end",
                "metric": episode["metric"],
                "severity": episode["severity"],
                "text": f"{episode['label']} episode ended",
            })
    events.sort(key=lambda item: item["time"])
    return {
        "hostname": hostname,
        "events": events,
        "episodes": episodes,
        "drivers": (correlations or {}).get("pairs", []),
        "evidence_points": sum(episode["samples"] for episode in episodes),
    }


def find_recurring_patterns(query: str, hostname=None, n_results=20, vector_db=None) -> Dict[str, Any]:
    if vector_db is None:
        from vector_db_service import NmonVectorDB
        vector_db = NmonVectorDB()
    matches = vector_db.find_similar_timeseries(
        description=query, hostname=hostname, n_results=n_results
    )
    return {
        "query": query,
        "hostname": hostname,
        "matches": matches,
        "recurrence": analyze_pattern_recurrence(matches),
    }


def compare_patterns_across_servers(query: str, n_results=50, vector_db=None) -> Dict[str, Any]:
    result = find_recurring_patterns(query, hostname=None, n_results=n_results, vector_db=vector_db)
    per_server: Dict[str, List[Dict[str, Any]]] = defaultdict(list)
    for match in result["matches"]:
        per_server[(match.get("metadata") or {}).get("hostname", "unknown")].append(match)
    servers = []
    for hostname, matches in per_server.items():
        similarities = [float(match.get("similarity", 0)) for match in matches]
        servers.append({
            "hostname": hostname,
            "matches": len(matches),
            "average_similarity": round(sum(similarities) / len(similarities), 3),
            "best_similarity": round(max(similarities), 3),
            "recurrence": analyze_pattern_recurrence(matches),
        })
    servers.sort(key=lambda item: (item["matches"], item["best_similarity"]), reverse=True)
    return {"query": query, "servers": servers, "total_matches": len(result["matches"])}


def historical_pattern_search(query: str, hostname=None, n_results=10, vector_db=None) -> Dict[str, Any]:
    result = find_recurring_patterns(query, hostname, n_results, vector_db)
    result["citations"] = build_evidence_citations(hostname or "all", result["matches"])
    return result


def _infer_incident_type(question: str, episodes: Iterable[Dict[str, Any]]) -> str:
    text = (question or "").lower()
    if "memory" in text and any(word in text for word in ("leak", "climb", "rising", "growth")):
        return "memory_leak"
    if "disk" in text or "storage" in text or "i/o" in text:
        return "disk_fill"
    if "network" in text or "traffic" in text or "bandwidth" in text:
        return "network_saturation"
    if "cpu" in text or "processor" in text or "load" in text:
        return "cpu_spike"
    metrics = Counter(episode.get("metric") for episode in episodes)
    dominant = metrics.most_common(1)[0][0] if metrics else None
    return {
        "cpu": "cpu_spike", "memory": "memory_leak",
        "disk": "disk_fill", "network": "network_saturation",
    }.get(dominant, "general")


def get_server_business_context(hostname: str) -> Dict[str, Any]:
    from .knowledge_graph_service import KnowledgeGraphQuestionService

    return KnowledgeGraphQuestionService().business_context(hostname)


def should_use_business_context(intent: str, bundle: Dict[str, Any]) -> bool:
    if intent in _BUSINESS_CONTEXT_INTENTS:
        return True
    if intent in {"alerts", "episodes"}:
        return bool(bundle.get("episodes"))
    if intent in {"recurrence", "historical_search"}:
        return bool(bundle.get("recurrence") or bundle.get("pattern_matches"))
    if intent == "baseline":
        return any(
            item.get("classification") == "above_expected_range"
            for item in bundle.get("baseline_assessments") or []
        )
    return False


def attach_business_context(
    bundle: Dict[str, Any], hostname: str, intent: str
) -> Dict[str, Any]:
    if not hostname or not should_use_business_context(intent, bundle):
        return bundle
    try:
        context = get_server_business_context(hostname)
    except Exception as error:
        bundle["knowledge_graph_unavailable"] = str(error)
        return bundle
    if not context:
        return bundle
    measured_incident = bool(bundle.get("episodes"))
    context["impact_basis"] = (
        "measured_technical_incident" if measured_incident else "potential_risk"
    )
    bundle["business_context"] = context
    evidence = context.get("evidence")
    if evidence:
        bundle.setdefault("evidence_citations", []).append(evidence)
    return bundle


def format_business_context(bundle: Dict[str, Any]) -> str:
    context = bundle.get("business_context") or {}
    if not context or context.get("display_mode") == "compact_metric":
        return ""
    lines = ["**Business Context**"]
    lines.append(
        f"- **Workload:** {context.get('workload') or 'Not mapped'} on "
        f"{context.get('hostname')}; managed by {context.get('team') or 'Not mapped'}."
    )
    owners = ", ".join(context.get("owners") or []) or "Not assigned"
    admins = ", ".join(context.get("admins") or []) or "Not assigned"
    lines.append(f"- **Ownership:** {owners}; admin: {admins}.")
    services = context.get("business_services") or []
    service_names = ", ".join(service.get("name") for service in services)
    if context.get("impact_basis") == "measured_technical_incident":
        lines.append(
            "- **Measured technical incident exposure:** An anomaly episode was observed; "
            f"mapped services are {service_names or 'not mapped'}. This identifies business "
            "exposure, not confirmed customer impact."
        )
    else:
        lines.append(
            f"- **Potential business impact:** Continued degradation could affect "
            f"{service_names or 'the mapped workload'}."
        )
    for service in services:
        if service.get("customer_impact"):
            lines.append(
                f"- **{service['name']} risk:** {service['customer_impact']} "
                f"(criticality {service.get('criticality')}; RTO "
                f"{service.get('rto_minutes')} min; RPO {service.get('rpo_minutes')} min)."
            )
    affected = [
        item for item in context.get("affected_workloads") or []
        if item and item != context.get("workload")
    ]
    if affected:
        lines.append(f"- **Dependent workloads:** {', '.join(affected[:8])}.")
    return "\n".join(lines)


def enrich_answer_with_business_context(answer: str, bundle: Dict[str, Any]) -> str:
    section = format_business_context(bundle)
    if not section or "**Business Context**" in (answer or ""):
        return answer
    return f"{(answer or '').rstrip()}\n\n{section}".strip()


def assess_metric_observations(
    observations: Dict[str, Dict[str, Any]]
) -> List[Dict[str, Any]]:
    assessments = []
    for metric, values in observations.items():
        average = float(values.get("average") or 0)
        peak = float(values.get("peak") or average)
        events = int(values.get("events") or 0)
        if metric == "cpu":
            if average >= 80 or peak >= 95:
                severity = "high"
                impact = "Sustained CPU pressure can cause request queuing, slower response times, and reduced throughput."
            elif average >= 60 or peak >= 85 or events > 0:
                severity = "elevated"
                impact = "CPU pressure may cause intermittent latency and throughput degradation during peaks."
            else:
                severity = "normal"
                impact = "CPU-related performance impact is not indicated by this window."
        elif metric == "memory":
            if average >= 85 or peak >= 95 or events >= 10:
                severity = "high"
                impact = "Memory pressure can increase garbage collection or paging and may lead to slowdowns or out-of-memory risk."
            elif average >= 70 or peak >= 85 or events > 0:
                severity = "elevated"
                impact = "Elevated memory may increase paging or garbage-collection latency during peaks."
            else:
                severity = "normal"
                impact = "Memory-pressure impact is not indicated by this window."
        elif metric == "disk":
            if average >= 70 or peak >= 90:
                severity = "high"
                impact = "High disk busy time can increase I/O wait and slow database, application, or batch operations."
            elif average >= 50 or peak >= 70 or events > 0:
                severity = "elevated"
                impact = "Disk contention may delay I/O-intensive requests or scheduled jobs during peaks."
            else:
                severity = "normal"
                impact = "Disk-contention impact is not indicated by this window."
        elif metric == "network":
            if events >= 10:
                severity = "high"
                impact = "Repeated traffic spikes may increase transfer latency, timeouts, or upstream/downstream congestion."
            elif events > 0:
                severity = "elevated"
                impact = "Traffic spikes may cause intermittent network latency or slower data transfers."
            else:
                severity = "normal"
                impact = "No traffic-spike impact is indicated; throughput alone does not prove congestion."
        else:
            continue
        assessments.append({
            "metric": metric,
            "severity": severity,
            "average": round(average, 2),
            "peak": round(peak, 2),
            "events": events,
            "impact": impact,
        })
    return assessments


def attach_metric_interpretation(
    bundle: Dict[str, Any], hostname: str,
    observations: Dict[str, Dict[str, Any]],
) -> Dict[str, Any]:
    assessments = assess_metric_observations(observations)
    if not assessments:
        return bundle
    bundle["metric_assessments"] = assessments
    if not any(item["severity"] in {"elevated", "high"} for item in assessments):
        return bundle
    try:
        context = get_server_business_context(hostname)
    except Exception as error:
        bundle["knowledge_graph_unavailable"] = str(error)
        return bundle
    if context:
        context["impact_basis"] = "potential_risk"
        context["display_mode"] = "compact_metric"
        bundle["business_context"] = context
        if context.get("evidence"):
            bundle.setdefault("evidence_citations", []).append(context["evidence"])
    return bundle


def format_metric_interpretation(bundle: Dict[str, Any]) -> str:
    assessments = bundle.get("metric_assessments") or []
    if not assessments:
        return ""
    lines = ["**Metric Interpretation**"]
    for assessment in assessments:
        lines.append(
            f"- **{assessment['metric'].upper()} — {assessment['severity']}:** "
            f"{assessment['impact']}"
        )
    context = bundle.get("business_context") or {}
    if context.get("display_mode") == "compact_metric":
        mapped_services = (
            context.get("direct_business_services")
            or context.get("business_services")
            or []
        )
        services = ", ".join(
            item.get("name") for item in mapped_services
            if item.get("name")
        )
        lines.append(
            f"- **Mapped exposure:** {context.get('workload') or 'Mapped workload'} on "
            f"{context.get('hostname')} supports {services or 'mapped business services'}; "
            f"managed by {context.get('team') or 'an unmapped team'}. This is potential "
            "exposure, not confirmed business impact."
        )
    return "\n".join(lines)


def enrich_metric_answer(answer: str, bundle: Dict[str, Any]) -> str:
    section = format_metric_interpretation(bundle)
    if not section or "**Metric Interpretation**" in (answer or ""):
        return answer
    return f"{(answer or '').rstrip()}\n\n{section}".strip()


def build_chat_intelligence_bundle(
    question: str,
    hostname: Optional[str],
    intent: str,
    metrics: Optional[Iterable[str]] = None,
    vector_db=None,
) -> Dict[str, Any]:
    """Build structured intelligence for one chatbot answer.

    The function deliberately limits expensive work by intent. Temporal recall
    is the shared evidence layer; forecasts, episodes, timelines, and fleet
    comparisons are only calculated when the question needs them.
    """
    valid_host = hostname if hostname and hostname not in {"all", "general", "comparison"} else None
    metric_list = [metric for metric in (metrics or []) if metric in METRICS]
    use_temporal = (
        vector_db is not None
        and should_use_temporal_retrieval(question, intent)
    )
    if use_temporal:
        if intent == "historical_search":
            constraints = temporal_match_constraints(question)
            matches = vector_db.find_similar_timeseries(
                description=question,
                hostname=valid_host,
                filters=constraints,
                n_results=30,
            )
            near_matches = []
            if not matches:
                near_matches = vector_db.find_similar_timeseries(
                    description=question,
                    hostname=valid_host,
                    n_results=8,
                )
            pattern_result = {
                "matches": matches,
                "near_matches": near_matches,
                "recurrence": analyze_pattern_recurrence(matches),
                "citations": build_evidence_citations(
                    valid_host or "all", matches, limit=10
                ),
            }
            bundle_constraints = constraints
        else:
            pattern_result = historical_pattern_search(
                question, valid_host, n_results=12, vector_db=vector_db
            )
            bundle_constraints = {}
    else:
        pattern_result = {"recurrence": [], "citations": [], "matches": []}
    bundle: Dict[str, Any] = {}
    if use_temporal:
        bundle.update({
            "recurrence": pattern_result["recurrence"][:6],
            "evidence_citations": pattern_result["citations"][:6],
            "pattern_matches": pattern_result["matches"][:6],
            "near_matches": pattern_result.get("near_matches", [])[:6],
            "search_constraints": bundle_constraints,
        })

    if valid_host and should_use_time_aware_baseline(question, intent):
        baseline_metrics = metric_list or (list(METRICS) if intent in {"full_analysis", "recommendation"} else [])
        baselines = {}
        for metric in baseline_metrics:
            baseline = get_time_aware_baselines(valid_host, metric)
            baselines[metric] = {
                "unit": baseline["unit"],
                "overall": baseline["overall"],
                "segment": baseline["segment"],
                "weekday": baseline["weekday"],
            }
        bundle["time_aware_baselines"] = baselines

        segment_name = requested_time_segment(question)
        observed = requested_percentage(question)
        use_segment_peak = observed is None and requested_peak_baseline_verdict(question)
        assessments = []
        if segment_name:
            for metric, baseline in baselines.items():
                segment = baseline["segment"].get(segment_name)
                if not segment:
                    continue
                assessed_value = segment["max"] if use_segment_peak else observed
                if assessed_value is None:
                    classification = "reference_range"
                    statement = (
                        f"The expected {segment_name} range is {segment['min']}–{segment['p95']}"
                        f"{baseline['unit']}; average {segment['mean']}{baseline['unit']} "
                        f"and observed maximum {segment['max']}{baseline['unit']}."
                    )
                elif assessed_value <= segment["p95"]:
                    classification = "within_expected_range"
                    statement = (
                        f"{assessed_value:.1f}{baseline['unit']} is within the expected {segment_name} "
                        f"range; the average is {segment['mean']}{baseline['unit']} and the observed p95 "
                        f"is {segment['p95']}{baseline['unit']}."
                    )
                else:
                    classification = "above_expected_range"
                    subject = "The observed peak" if use_segment_peak else f"{assessed_value:.1f}{baseline['unit']}"
                    statement = (
                        f"{subject} of {assessed_value:.1f}{baseline['unit']} is above the {segment_name} p95 "
                        f"of {segment['p95']}{baseline['unit']} and is abnormal for this time segment."
                        if use_segment_peak else
                        f"{subject} is above the {segment_name} p95 "
                        f"of {segment['p95']}{baseline['unit']} and is abnormal for this time segment."
                    )
                assessments.append({
                    "metric": metric,
                    "segment": segment_name,
                    "observed": assessed_value,
                    "unit": baseline["unit"],
                    "mean": segment["mean"],
                    "p95": segment["p95"],
                    "count": segment["count"],
                    "classification": classification,
                    "statement": statement,
                })
        bundle["baseline_assessments"] = assessments
        if assessments:
            baseline_citations = bundle.setdefault("evidence_citations", [])
            for assessment in assessments:
                table = _METRIC_SQL[assessment["metric"]][0]
                baseline_citations.append({
                    "source": table,
                    "hostname": valid_host,
                    "metric": assessment["metric"],
                    "time_segment": assessment["segment"],
                    "rows": assessment["count"],
                    "summary": (
                        f"{assessment['segment']} {assessment['metric']} baseline from "
                        f"{assessment['count']} hourly rows: mean {assessment['mean']}"
                        f"{assessment['unit']}, p95 {assessment['p95']}{assessment['unit']}."
                    ),
                })

    episode_intents = {"alerts", "episodes", "root_cause", "troubleshooting", "full_analysis", "recommendation"}
    forecast_intents = {"forecast", "trend", "capacity", "recommendation", "full_analysis"}
    timeline_intents = {"root_cause", "troubleshooting"}
    if valid_host and intent in episode_intents:
        episodes = get_incident_episodes(valid_host, metric_list or None)
        bundle["episodes"] = episodes[:12]
        bundle["evidence_citations"] = build_evidence_citations(
            valid_host, pattern_result["matches"], episodes, limit=8
        )
    else:
        episodes = []

    if valid_host and intent in forecast_intents:
        bundle["forecasts"] = build_capacity_forecasts(valid_host, metric_list or None)
    if valid_host and intent in timeline_intents:
        bundle["root_cause_timeline"] = build_root_cause_timeline(valid_host)
    if intent == "comparison" or any(term in question.lower() for term in ("across server", "other server", "which server")):
        bundle["cross_server_patterns"] = compare_patterns_across_servers(
            question, n_results=40, vector_db=vector_db
        )["servers"][:10]

    has_alert_evidence = bool(episodes or pattern_result["matches"])
    if should_use_playbook(question, intent) and (intent != "alerts" or has_alert_evidence):
        incident_type = _infer_incident_type(question, episodes)
        confidence = None
        if pattern_result["matches"]:
            confidence = pattern_result["matches"][0].get("similarity")
        bundle["playbook"] = select_playbook(incident_type, confidence)
    return attach_business_context(bundle, valid_host, intent)


def format_chat_intelligence(bundle: Dict[str, Any]) -> str:
    """Render a concise prompt-grounding section from a chat intelligence bundle."""
    if not bundle:
        return ""
    lines = ["**Operational Intelligence Evidence**"]
    recurrence = bundle.get("recurrence") or []
    if recurrence:
        top = recurrence[0]
        lines.append(
            f"- Recurrence: {top['frequency']} matching {top['time_segment']} "
            f"{top['window_type']} windows on {top['hostname']} "
            f"(similarity {top['average_similarity']:.3f}, severity {top['severity']})."
        )
    baselines = bundle.get("time_aware_baselines") or {}
    assessments = bundle.get("baseline_assessments") or []
    for assessment in assessments:
        lines.append(
            f"- Baseline assessment: {assessment['statement']} "
            f"({assessment['count']} hourly points)."
        )
    preferred_segment = assessments[0]["segment"] if assessments else None
    for metric, baseline in list(baselines.items())[:2]:
        segment_name = preferred_segment if preferred_segment in baseline["segment"] else None
        segment = baseline["segment"].get(segment_name) if segment_name else None
        if segment:
            lines.append(
                f"- Time-aware baseline: {metric} during {segment_name} averages "
                f"{segment['mean']}{baseline['unit']} (p95 {segment['p95']}{baseline['unit']}, "
                f"{segment['count']} hourly points)."
            )
        elif baseline.get("overall"):
            overall = baseline["overall"]
            lines.append(
                f"- Overall baseline: {metric} averages {overall['mean']}{baseline['unit']} "
                f"(standard deviation {overall['std']}{baseline['unit']}, "
                f"{overall['count']} hourly points)."
            )
    episodes = bundle.get("episodes") or []
    if episodes:
        top = max(episodes, key=lambda item: _severity_rank(item.get("severity", "low")))
        lines.append(
            f"- Incident episode: {top['label']} {top['direction']} from {top['start']} "
            f"to {top['end']}; peak {top['peak_value']}{top['unit']}, severity {top['severity']}."
        )
    forecasts = bundle.get("forecasts") or []
    for forecast in forecasts[:2]:
        eta = f", threshold ETA {forecast['eta_text']}" if forecast.get("eta_text") else ""
        lines.append(
            f"- Forecast: {forecast['metric']} is {forecast['direction']} at "
            f"{forecast['slope_per_day']:+}{forecast['unit']}/day; "
            f"projected {forecast['forecast_end_value']}{forecast['unit']}{eta}."
        )
    timeline = bundle.get("root_cause_timeline") or {}
    for driver in (timeline.get("drivers") or [])[:2]:
        lead = (
            f"; {driver['lead_label']} leads by ~{driver['lead_hours']}h"
            if driver.get("lead_label") and driver.get("lead_hours") else ""
        )
        lines.append(
            f"- Driver: {driver['a_label']} vs {driver['b_label']} r={driver['r']} "
            f"({driver['strength']}){lead}."
        )
    citations = bundle.get("evidence_citations") or []
    for index, citation in enumerate(citations[:3], 1):
        if citation.get("start"):
            evidence_scope = (
                f"{citation.get('start')} to {citation.get('end') or citation.get('start')}"
            )
        elif citation.get("source") == "neo4j":
            evidence_scope = "relationship context"
        else:
            evidence_scope = "supporting evidence"
        lines.append(
            f"- Evidence [{index}]: {citation.get('source')} · {citation.get('hostname')} · "
            f"{evidence_scope} · {citation.get('summary')}"
        )
    playbook = bundle.get("playbook")
    if playbook:
        lines.append(
            f"- Playbook: {playbook['title']} (risk {playbook['risk']}, "
            f"approval required: {'yes' if playbook['approval_required'] else 'no'})."
        )
    return "\n".join(lines)


def format_baseline_answer(hostname: str, bundle: Dict[str, Any]) -> str:
    assessments = bundle.get("baseline_assessments") or []
    if not assessments:
        return f"A time-aware baseline comparison could not be calculated for {hostname}."
    lines = [f"**Time-Aware Baseline Assessment - {hostname}**"]
    for assessment in assessments:
        verdict = {
            "within_expected_range": "Yes - normal and within expected range",
            "above_expected_range": "No - abnormal and above expected range",
            "reference_range": "Expected range",
        }.get(assessment["classification"], "Baseline")
        lines.append(
            f"- **{assessment['metric'].upper()}: {verdict}.** {assessment['statement']} "
            f"Based on {assessment['count']} hourly {assessment['segment']} observations."
        )
    return "\n".join(lines)


def format_recurrence_answer(hostname: str, bundle: Dict[str, Any]) -> str:
    recurrence = bundle.get("recurrence") or []
    if not recurrence:
        return f"No sufficiently similar recurring temporal patterns were found for {hostname}."
    lines = [f"**Recurring Pattern Analysis - {hostname}**"]
    for item in recurrence[:5]:
        lines.append(
            f"- {item['frequency']} matching {item['day_of_week']} {item['time_segment']} "
            f"{item['window_type']} windows; average similarity {item['average_similarity']:.3f}, "
            f"severity {item['severity']}. First seen {item['first_seen']}; last seen {item['last_seen']}."
        )
    return "\n".join(lines)


def format_historical_search_answer(hostname: str, bundle: Dict[str, Any]) -> str:
    matches = bundle.get("pattern_matches") or []
    near_matches = bundle.get("near_matches") or []
    constraints = bundle.get("search_constraints") or {}
    target = hostname if hostname not in {"all", "comparison", "general"} else "all servers"
    if not matches:
        criteria = ", ".join(
            f"{key.replace('_trend', '').replace('_', ' ')}={value}"
            for key, value in constraints.items()
        ) or "the requested behavior"
        lines = [
            f"**Historical Pattern Search - {target}**",
            f"No exact historical windows matched {criteria}.",
        ]
        if near_matches:
            lines.append("**Closest available windows:**")
            for index, match in enumerate(near_matches[:5], 1):
                metadata = match.get("metadata") or {}
                lines.append(
                    f"{index}. {metadata.get('start')} to {metadata.get('end')} — "
                    f"CPU {metadata.get('cpu_trend', 'unknown')}, "
                    f"Memory {metadata.get('memory_trend', 'unknown')}; "
                    f"similarity {float(match.get('similarity', 0)):.3f}."
                )
        return "\n".join(lines)
    lines = [f"**Historical Pattern Search - {target}**"]
    for index, match in enumerate(matches[:8], 1):
        metadata = match.get("metadata") or {}
        trends = []
        for metric, label in (
            ("cpu", "CPU"), ("memory", "Memory"),
            ("disk_busy", "Disk"), ("network_rx", "Network"),
        ):
            trend = metadata.get(f"{metric}_trend")
            if trend:
                trends.append(f"{label} {trend}")
        lines.append(
            f"{index}. **{metadata.get('hostname', 'unknown')}** — "
            f"{metadata.get('start')} to {metadata.get('end')} "
            f"({metadata.get('tod_segment', metadata.get('window_type', 'window'))}); "
            f"similarity {float(match.get('similarity', 0)):.3f}. "
            f"{', '.join(trends)}."
        )
    return "\n".join(lines)


def format_episode_answer(hostname: str, bundle: Dict[str, Any]) -> str:
    episodes = bundle.get("episodes") or []
    if not episodes:
        return f"No grouped anomaly episodes were detected for {hostname}."
    lines = [f"**Incident Episodes - {hostname}**"]
    for episode in episodes[:8]:
        lines.append(
            f"- **{episode['label']} ({episode['severity']})**: {episode['start']} to "
            f"{episode['end']}; duration {episode['duration_minutes']} minutes; "
            f"peak {episode['peak_value']}{episode['unit']} across {episode['samples']} anomaly points."
        )
    return "\n".join(lines)


def format_forecast_answer(hostname: str, bundle: Dict[str, Any]) -> str:
    forecasts = bundle.get("forecasts") or []
    if not forecasts:
        return f"A capacity forecast could not be calculated for {hostname}; at least 48 hourly points are required."
    lines = [f"**Capacity Forecast - {hostname}**"]
    for forecast in forecasts:
        days = forecast["forecast_horizon_hours"] / 24
        lines.append(
            f"- **{forecast['metric'].upper()}**: current 24-hour average "
            f"{forecast['current']}{forecast['unit']}; trend {forecast['direction']} "
            f"({forecast['slope_per_day']:+}{forecast['unit']}/day)."
        )
        lines.append(
            f"  {days:.0f}-day projection: {forecast['forecast_end_value']}"
            f"{forecast['unit']} (95% confidence range {forecast['forecast_low']}–"
            f"{forecast['forecast_high']}{forecast['unit']})."
        )
        if forecast.get("eta_text"):
            lines.append(
                f"  Estimated time to {forecast['threshold']}{forecast['unit']}: "
                f"**{forecast['eta_text']}**."
            )
        elif forecast.get("threshold") is not None:
            lines.append(
                f"  The current trend does not project a reach of "
                f"{forecast['threshold']}{forecast['unit']} within the forecast model."
            )
    return "\n".join(lines)


def format_root_cause_answer(
    hostname: str,
    bundle: Dict[str, Any],
    requested_metrics: Optional[Iterable[str]] = None,
    question: str = "",
) -> str:
    """Render metric-level RCA without inventing process/application causes."""
    timeline = bundle.get("root_cause_timeline") or {}
    drivers = timeline.get("drivers") or []
    requested = set(requested_metrics or [])

    def requested_pair(text: str):
        import re
        lowered = (text or "").lower()
        candidates = []
        terms = (
            ("cpu_wait", r"\b(?:cpu\s+)?(?:i/?o\s+)?wait\b"),
            ("memory", r"\b(?:memory|mem|ram)\b"),
            ("disk", r"\b(?:disk|storage|i/?o)\b"),
            ("network", r"\b(?:network|traffic|bandwidth|throughput)\b"),
            ("swap", r"\bswap\b"),
            ("cpu", r"\b(?:cpu|processor|load)\b"),
        )
        for priority, (metric, pattern) in enumerate(terms):
            match = re.search(pattern, lowered)
            if match:
                candidates.append((match.start(), priority, metric))
        ordered = []
        for _position, _priority, metric in sorted(candidates):
            if metric not in ordered:
                ordered.append(metric)
        return tuple(ordered[:2]) if len(ordered) >= 2 else None

    pair = requested_pair(question)
    exact_driver = None
    if pair:
        exact_driver = next(
            (
                driver for driver in drivers
                if {driver.get("a"), driver.get("b")} == set(pair)
            ),
            None,
        )
    if requested:
        relevant = [
            driver for driver in drivers
            if driver.get("a") in requested or driver.get("b") in requested
        ]
        drivers = relevant or drivers

    lines = [f"**Root Cause Analysis - {hostname}**"]
    if pair:
        labels = {
            "cpu": "CPU utilisation", "cpu_wait": "CPU I/O wait",
            "memory": "Memory used", "disk": "Disk busy",
            "network": "Network throughput", "swap": "Swap used",
        }
        left, right = pair
        if exact_driver:
            r_value = exact_driver["r"]
            moves_together = "Yes" if r_value >= 0.5 else "No"
            lines.append(
                f"**Direct verdict:** {moves_together} — {labels[left]} and "
                f"{labels[right]} have r={r_value} ({exact_driver['strength']} "
                f"{'positive' if r_value > 0 else 'inverse'} correlation)."
            )
            if exact_driver.get("lead_label") and exact_driver.get("lead_hours"):
                lines.append(
                    f"**Lead/lag:** {exact_driver['lead_label']} leads by approximately "
                    f"{exact_driver['lead_hours']} hour(s)."
                )
            else:
                lines.append(
                    "**Lead/lag:** No consistent lead direction was established; "
                    "the data does not show that one reliably preceded the other."
                )
        else:
            lines.append(
                f"**Direct verdict:** No measurable relationship was available for "
                f"{labels[left]} versus {labels[right]}."
            )
    if drivers:
        lines.append("**Measured metric relationships:**")
        ordered_drivers = ([exact_driver] if exact_driver else []) + [
            driver for driver in drivers if driver is not exact_driver
        ]
        for driver in ordered_drivers[:5]:
            direction = "positive" if driver["r"] > 0 else "inverse"
            lead = ""
            if driver.get("lead_label") and driver.get("lead_hours"):
                lead = (
                    f" {driver['lead_label']} leads by approximately "
                    f"{driver['lead_hours']} hour(s), making it the earlier metric-level signal."
                )
            else:
                lead = " No consistent lead/lag direction was established."
            lines.append(
                f"- **{driver['a_label']} vs {driver['b_label']}**: r={driver['r']} "
                f"({driver['strength']}, {direction} correlation).{lead}"
            )
    else:
        lines.append(
            "No moderate or strong cross-metric correlation was found in the hourly data, "
            "so a metric-level driver cannot be established."
        )

    episodes = timeline.get("episodes") or []
    if episodes:
        lines.append("**Relevant anomaly episodes:**")
        for episode in episodes[:4]:
            lines.append(
                f"- {episode['label']} ({episode['severity']}): {episode['start']} to "
                f"{episode['end']}; peak {episode['peak_value']}{episode['unit']}."
            )

    lines.append(
        "**RCA boundary:** This identifies metric-level relationships only. "
        "The exact process, service, deployment, query, or job cannot be proven "
        "without process telemetry, application logs, and change-event data."
    )
    return "\n".join(lines)


def get_platform_health(vector_db=None) -> Dict[str, Any]:
    if vector_db is None:
        from vector_db_service import NmonVectorDB
        vector_db = NmonVectorDB()
    tables = [definition[0] for definition in _METRIC_SQL.values()]
    table_stats = []
    with connection.cursor() as cursor:
        for metric, (table, _expression, _unit) in _METRIC_SQL.items():
            cursor.execute(f"SELECT COUNT(*), MIN(time), MAX(time), COUNT(DISTINCT hostname) FROM {table}")
            count, earliest, latest, hosts = cursor.fetchone()
            table_stats.append({
                "metric": metric,
                "table": table,
                "rows": count,
                "earliest": earliest.isoformat() if earliest else None,
                "latest": latest.isoformat() if latest else None,
                "hosts": hosts,
            })
    vector_stats = vector_db.get_collection_stats()
    latest_values = [_parse_time(item["latest"]) for item in table_stats if item["latest"]]
    latest = max(filter(None, latest_values), default=None)
    return {
        "status": "healthy" if all(item["rows"] > 0 for item in table_stats) else "degraded",
        "metrics": table_stats,
        "vector_db": vector_stats,
        "latest_metric_time": latest.isoformat() if latest else None,
        "tables_checked": tables,
    }
