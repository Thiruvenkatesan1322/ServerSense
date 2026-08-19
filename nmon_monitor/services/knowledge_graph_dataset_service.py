"""Build the ServerSense knowledge-graph dataset without storing raw samples."""
from __future__ import annotations

import json
from collections import Counter
from datetime import datetime
from typing import Any, Dict, Iterable, List

from . import correlation_service, operational_intelligence_service


METRIC_TYPES = {
    "cpu": "%",
    "memory": "%",
    "disk": "%",
    "network": "KB/s",
}

TEAM_DEFINITIONS = {
    "ai-automation": {
        "name": "AI Automation Team",
        "servers": (1, 2, 3),
        "agents": ("Qualys", "Control-M", "ITM"),
    },
    "middleware": {
        "name": "Middleware Team",
        "servers": (4, 5, 6),
        "agents": ("Qualys", "Control-M", "SCOM"),
    },
    "database": {
        "name": "Database Team",
        "servers": (7, 8),
        "agents": ("Qualys", "Control-M", "ITM"),
    },
    "backup": {
        "name": "Backup Team",
        "servers": (9, 10),
        "agents": ("Qualys", "Control-M", "SCOM"),
    },
}

WORKLOADS = {
    1: ("Payment Fraud AI", "ai_use_case", ("payments",)),
    2: ("Payment Automation", "ai_use_case", ("payments",)),
    3: ("Order Intelligence", "ai_use_case", ("orders",)),
    4: ("Payment API", "middleware", ("payments",)),
    5: ("Order API", "middleware", ("orders",)),
    6: ("Enterprise Integration", "middleware", ("payments", "orders")),
    7: ("Payment Database", "database", ("payments",)),
    8: ("Order Database", "database", ("orders",)),
    9: ("Payment Backup", "backup", ("payments",)),
    10: ("Order Backup", "backup", ("orders",)),
}

DEPENDENCIES = (
    (1, 4), (2, 4), (3, 5), (4, 7), (5, 8),
    (6, 7), (6, 8), (7, 9), (8, 10),
)

BUSINESS_SERVICES = {
    "payments": {
        "name": "Payments",
        "criticality": "critical",
        "impact_statement": "Payment authorization and settlement may be delayed or unavailable.",
        "customer_impact": "Customers may be unable to complete payments.",
        "financial_impact": "high",
        "regulatory_impact": "high",
        "rto_minutes": 30,
        "rpo_minutes": 5,
    },
    "orders": {
        "name": "Orders",
        "criticality": "high",
        "impact_statement": "Order capture, fulfilment, and status updates may be delayed.",
        "customer_impact": "Customers may see delayed order processing.",
        "financial_impact": "high",
        "regulatory_impact": "medium",
        "rto_minutes": 60,
        "rpo_minutes": 15,
    },
}

AGENT_PURPOSES = {
    "Qualys": "Vulnerability management",
    "Control-M": "Workload scheduling and automation",
    "ITM": "Infrastructure monitoring",
    "SCOM": "Infrastructure monitoring",
}


def _hostname(number: int) -> str:
    return f"prod-server-{number:02d}"


def _json_safe(value: Any) -> Any:
    if isinstance(value, datetime):
        return value.isoformat()
    if isinstance(value, dict):
        return {key: _json_safe(item) for key, item in value.items()}
    if isinstance(value, (list, tuple)):
        return [_json_safe(item) for item in value]
    return value


class KnowledgeGraphDataset:
    def __init__(self):
        self.nodes: Dict[str, List[Dict[str, Any]]] = {}
        self.relationships: List[Dict[str, Any]] = []

    def add_node(self, label: str, node_id: str, **properties):
        self.nodes.setdefault(label, []).append({
            "id": node_id,
            **{key: _json_safe(value) for key, value in properties.items()},
        })

    def add_relationship(
        self,
        source_label: str,
        source_id: str,
        relationship_type: str,
        target_label: str,
        target_id: str,
        **properties,
    ):
        self.relationships.append({
            "source_label": source_label,
            "source_id": source_id,
            "type": relationship_type,
            "target_label": target_label,
            "target_id": target_id,
            "properties_json": json.dumps(_json_safe(properties), sort_keys=True),
        })

    def validate(self):
        known = set()
        for label, rows in self.nodes.items():
            for row in rows:
                key = (label, row["id"])
                if key in known:
                    raise ValueError(f"Duplicate graph node: {label}/{row['id']}")
                known.add(key)
        dangling = []
        for rel in self.relationships:
            source = (rel["source_label"], rel["source_id"])
            target = (rel["target_label"], rel["target_id"])
            if source not in known or target not in known:
                dangling.append(f"{source} -[{rel['type']}]-> {target}")
        if dangling:
            raise ValueError("Dangling relationships: " + "; ".join(dangling[:5]))
        return {
            "nodes": sum(len(rows) for rows in self.nodes.values()),
            "relationships": len(self.relationships),
            "labels": {label: len(rows) for label, rows in sorted(self.nodes.items())},
        }


class KnowledgeGraphDatasetBuilder:
    def build(self, include_operational: bool = True) -> KnowledgeGraphDataset:
        dataset = KnowledgeGraphDataset()
        self._add_organization(dataset)
        self._add_business_topology(dataset)
        self._add_metric_references(dataset)
        if include_operational:
            self._add_operational_intelligence(dataset)
        dataset.validate()
        return dataset

    def _add_organization(self, dataset: KnowledgeGraphDataset):
        for team_id, definition in TEAM_DEFINITIONS.items():
            dataset.add_node("Team", team_id, name=definition["name"])
            for role in ("owner", "admin"):
                person_id = f"{team_id}-{role}"
                dataset.add_node(
                    "Person",
                    person_id,
                    name=f"{definition['name']} {role.title()}",
                    role=role,
                    placeholder=True,
                )
                dataset.add_relationship(
                    "Person", person_id,
                    "OWNS" if role == "owner" else "ADMINS",
                    "Team", team_id,
                    primary=True,
                )

        for agent_name, purpose in AGENT_PURPOSES.items():
            dataset.add_node("OpsAgent", agent_name.lower().replace("-", "_"), name=agent_name, purpose=purpose)

        for team_id, definition in TEAM_DEFINITIONS.items():
            for number in definition["servers"]:
                hostname = _hostname(number)
                dataset.add_node("Server", hostname, hostname=hostname, environment="production", status="active")
                dataset.add_relationship("Team", team_id, "MANAGES", "Server", hostname)
                for agent_name in definition["agents"]:
                    agent_id = agent_name.lower().replace("-", "_")
                    dataset.add_relationship(
                        "Server", hostname, "HAS_AGENT", "OpsAgent", agent_id,
                        status="installed", health="healthy",
                    )

    def _add_business_topology(self, dataset: KnowledgeGraphDataset):
        for service_id, properties in BUSINESS_SERVICES.items():
            impact_id = f"impact:{service_id}"
            dataset.add_node("BusinessService", service_id, name=properties["name"])
            dataset.add_node("ImpactProfile", impact_id, **properties)
            dataset.add_relationship("BusinessService", service_id, "HAS_IMPACT_PROFILE", "ImpactProfile", impact_id)

        for number, (name, workload_type, services) in WORKLOADS.items():
            workload_id = f"workload:{number:02d}"
            hostname = _hostname(number)
            dataset.add_node("Workload", workload_id, name=name, workload_type=workload_type)
            dataset.add_relationship("Server", hostname, "HOSTS", "Workload", workload_id)
            for service_id in services:
                dataset.add_relationship("Workload", workload_id, "DELIVERS", "BusinessService", service_id)

        for source, target in DEPENDENCIES:
            dataset.add_relationship(
                "Workload", f"workload:{source:02d}", "DEPENDS_ON",
                "Workload", f"workload:{target:02d}", criticality="required",
            )

    def _add_metric_references(self, dataset: KnowledgeGraphDataset):
        for metric, unit in METRIC_TYPES.items():
            dataset.add_node("MetricType", metric, name=metric, unit=unit)
        for number in range(1, 11):
            hostname = _hostname(number)
            for metric, unit in METRIC_TYPES.items():
                metric_id = f"{hostname}:{metric}"
                dataset.add_node("ServerMetric", metric_id, hostname=hostname, metric=metric, unit=unit)
                dataset.add_relationship("Server", hostname, "HAS_METRIC", "ServerMetric", metric_id)
                dataset.add_relationship("ServerMetric", metric_id, "INSTANCE_OF", "MetricType", metric)

    def _add_operational_intelligence(self, dataset: KnowledgeGraphDataset):
        patterns: Counter = Counter()
        pattern_incidents: List[tuple] = []
        incident_playbooks = {
            "cpu": "cpu_spike",
            "memory": "memory_leak",
            "disk": "disk_fill",
            "network": "network_saturation",
        }
        for incident_type in sorted(set(incident_playbooks.values())):
            playbook = operational_intelligence_service.select_playbook(incident_type)
            playbook_id = f"playbook:{incident_type}"
            dataset.add_node(
                "Playbook", playbook_id,
                incident_type=incident_type,
                title=playbook["title"],
                risk=playbook["risk"],
                approval_required=playbook["approval_required"],
                verify=playbook["verify"],
                rollback=playbook["rollback"],
            )
            action_order = 0
            for category in ("diagnosis", "actions"):
                for description in playbook[category]:
                    action_order += 1
                    action_id = f"action:{incident_type}:{action_order}"
                    dataset.add_node(
                        "Action", action_id, category=category,
                        order=action_order, description=description,
                    )
                    dataset.add_relationship(
                        "Playbook", playbook_id, "CONTAINS", "Action", action_id,
                        order=action_order, category=category,
                    )

        for number in range(1, 11):
            hostname = _hostname(number)
            service_ids = WORKLOADS[number][2]
            host_episodes = []
            for metric in METRIC_TYPES:
                metric_id = f"{hostname}:{metric}"
                baseline = operational_intelligence_service.get_time_aware_baselines(hostname, metric)
                if baseline.get("overall"):
                    baseline_id = f"baseline:{metric_id}:overall"
                    dataset.add_node("Baseline", baseline_id, scope="overall", unit=baseline["unit"], **baseline["overall"])
                    dataset.add_relationship("ServerMetric", metric_id, "HAS_BASELINE", "Baseline", baseline_id)
                for segment, values in (baseline.get("segment") or {}).items():
                    baseline_id = f"baseline:{metric_id}:{segment}"
                    dataset.add_node("Baseline", baseline_id, scope=segment, unit=baseline["unit"], **values)
                    dataset.add_relationship("ServerMetric", metric_id, "HAS_BASELINE", "Baseline", baseline_id)

                forecasts = operational_intelligence_service.build_capacity_forecasts(hostname, [metric])
                if forecasts:
                    forecast_id = f"forecast:{metric_id}"
                    dataset.add_node("Forecast", forecast_id, hostname=hostname, **forecasts[0])
                    dataset.add_relationship("ServerMetric", metric_id, "HAS_FORECAST", "Forecast", forecast_id)

                episodes = operational_intelligence_service.get_incident_episodes(hostname, [metric])
                for episode in episodes:
                    episode_id = f"{hostname}:{episode['episode_id']}"
                    incident_id = f"incident:{episode_id}"
                    evidence_id = f"evidence:{episode_id}"
                    episode_properties = {
                        key: value for key, value in episode.items()
                        if key not in {"evidence", "label"}
                    }
                    episode_properties["metric_label"] = episode.get("label")
                    dataset.add_node(
                        "AnomalyEpisode", episode_id, **episode_properties
                    )
                    dataset.add_node(
                        "Incident", incident_id, incident_type=f"{metric}_anomaly",
                        status="observed", severity=episode["severity"],
                        start=episode["start"], end=episode["end"],
                    )
                    dataset.add_node(
                        "EvidenceWindow", evidence_id, source="timescaledb",
                        source_table=operational_intelligence_service._METRIC_SQL[metric][0],
                        hostname=hostname, metric=metric,
                        start=episode["start"], end=episode["end"],
                    )
                    dataset.add_relationship("ServerMetric", metric_id, "HAD_EPISODE", "AnomalyEpisode", episode_id)
                    dataset.add_relationship("AnomalyEpisode", episode_id, "PART_OF", "Incident", incident_id)
                    dataset.add_relationship("Incident", incident_id, "AFFECTS", "Server", hostname)
                    dataset.add_relationship("Incident", incident_id, "SUPPORTED_BY", "EvidenceWindow", evidence_id)
                    dataset.add_relationship(
                        "Incident", incident_id, "RECOMMENDED_PLAYBOOK",
                        "Playbook", f"playbook:{incident_playbooks[metric]}",
                    )
                    for service_id in service_ids:
                        dataset.add_relationship("Incident", incident_id, "IMPACTS", "BusinessService", service_id, severity=episode["severity"])
                    start = datetime.fromisoformat(episode["start"])
                    segment = operational_intelligence_service.time_segment(start.hour)
                    pattern_id = f"pattern:{hostname}:{metric}:{segment}"
                    patterns[(pattern_id, hostname, metric, segment)] += 1
                    pattern_incidents.append((incident_id, pattern_id))
                    host_episodes.append({**episode, "graph_id": episode_id})

            host_episodes.sort(key=lambda item: item["start"])
            for current, following in zip(host_episodes, host_episodes[1:]):
                current_end = datetime.fromisoformat(current["end"])
                following_start = datetime.fromisoformat(following["start"])
                delta_minutes = int((following_start - current_end).total_seconds() / 60)
                if delta_minutes <= 0:
                    dataset.add_relationship(
                        "AnomalyEpisode", current["graph_id"], "OVERLAPS",
                        "AnomalyEpisode", following["graph_id"],
                        minutes=abs(delta_minutes),
                    )
                else:
                    dataset.add_relationship(
                        "AnomalyEpisode", current["graph_id"], "PRECEDES",
                        "AnomalyEpisode", following["graph_id"],
                        gap_minutes=delta_minutes,
                    )

            correlations = correlation_service.correlate_metrics(
                hostname, metrics=list(METRIC_TYPES), min_abs_r=0.0,
            ) or {"pairs": []}
            for pair in correlations["pairs"]:
                dataset.add_relationship(
                    "ServerMetric", f"{hostname}:{pair['a']}", "CORRELATED_WITH",
                    "ServerMetric", f"{hostname}:{pair['b']}",
                    r=pair["r"], strength=pair["strength"],
                    lead=pair["lead"], lead_hours=pair["lead_hours"],
                    evidence_points=correlations.get("points"),
                )

        for (pattern_id, hostname, metric, segment), frequency in patterns.items():
            dataset.add_node(
                "Pattern", pattern_id, hostname=hostname, metric=metric,
                time_segment=segment, frequency=frequency,
            )
        for incident_id, pattern_id in pattern_incidents:
            dataset.add_relationship("Incident", incident_id, "MATCHES", "Pattern", pattern_id)

        self._add_feedback(dataset)

    def _add_feedback(self, dataset: KnowledgeGraphDataset):
        try:
            from nmon_monitor.managed_models import OperatorFeedback
            feedback_rows = OperatorFeedback.objects.select_related("message").all()
        except Exception:
            return

        playbook_ids = {
            row["id"] for row in dataset.nodes.get("Playbook", [])
        }
        pattern_ids = {
            row["id"] for row in dataset.nodes.get("Pattern", [])
        }
        for feedback in feedback_rows:
            feedback_id = f"feedback:{feedback.id}"
            context = feedback.context or {}
            dataset.add_node(
                "Feedback", feedback_id,
                rating=feedback.rating,
                comment=feedback.comment,
                created_at=feedback.created_at,
                message_id=feedback.message_id,
                context_json=json.dumps(_json_safe(context), sort_keys=True),
            )
            playbook = context.get("playbook") or {}
            incident_type = playbook.get("incident_type") if isinstance(playbook, dict) else None
            playbook_id = f"playbook:{incident_type}" if incident_type else None
            if playbook_id in playbook_ids:
                dataset.add_relationship(
                    "Feedback", feedback_id, "RATES", "Playbook", playbook_id,
                    rating=feedback.rating,
                )
            for recurrence in context.get("recurrence") or []:
                if not isinstance(recurrence, dict):
                    continue
                hostname = recurrence.get("hostname")
                segment = recurrence.get("time_segment")
                for metric in recurrence.get("spike_metrics") or []:
                    pattern_id = f"pattern:{hostname}:{metric}:{segment}"
                    if pattern_id in pattern_ids:
                        dataset.add_relationship(
                            "Feedback", feedback_id, "RATES", "Pattern", pattern_id,
                            rating=feedback.rating,
                        )