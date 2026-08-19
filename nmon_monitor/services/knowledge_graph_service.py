"""Persist validated ServerSense graph datasets and export reference workbooks."""
from __future__ import annotations

import json
import re
from collections import defaultdict
from pathlib import Path
from typing import Any, Dict, Iterable

from openpyxl import Workbook
from openpyxl.styles import Font, PatternFill
from openpyxl.utils import get_column_letter

import config

from .knowledge_graph_dataset_service import KnowledgeGraphDataset


_TOKEN = re.compile(r"^[A-Za-z][A-Za-z0-9_]*$")


def _safe_token(value: str) -> str:
    if not _TOKEN.fullmatch(value or ""):
        raise ValueError(f"Unsafe graph token: {value!r}")
    return value


def _excel_value(value: Any) -> Any:
    if isinstance(value, (dict, list, tuple)):
        return json.dumps(value, sort_keys=True, default=str)
    return value


def export_dataset_to_excel(dataset: KnowledgeGraphDataset, output_path: Path) -> Path:
    summary = dataset.validate()
    output_path = Path(output_path)
    output_path.parent.mkdir(parents=True, exist_ok=True)
    workbook = Workbook()
    workbook.remove(workbook.active)
    header_fill = PatternFill("solid", fgColor="F5D84F")

    overview = workbook.create_sheet("Overview")
    overview.append(["Item", "Count"])
    overview.append(["Total nodes", summary["nodes"]])
    overview.append(["Total relationships", summary["relationships"]])
    for label, count in summary["labels"].items():
        overview.append([label, count])

    for label, rows in sorted(dataset.nodes.items()):
        sheet = workbook.create_sheet(label[:31])
        columns = ["id"] + sorted({key for row in rows for key in row if key != "id"})
        sheet.append(columns)
        for row in rows:
            sheet.append([_excel_value(row.get(column)) for column in columns])

    relationships = workbook.create_sheet("Relationships")
    relationship_columns = [
        "source_label", "source_id", "type", "target_label",
        "target_id", "properties_json",
    ]
    relationships.append(relationship_columns)
    for row in dataset.relationships:
        relationships.append([row.get(column) for column in relationship_columns])

    for sheet in workbook.worksheets:
        sheet.freeze_panes = "A2"
        sheet.auto_filter.ref = sheet.dimensions
        for cell in sheet[1]:
            cell.font = Font(bold=True, color="191816")
            cell.fill = header_fill
        for index, column_cells in enumerate(sheet.columns, 1):
            width = min(60, max(12, max(len(str(cell.value or "")) for cell in column_cells) + 2))
            sheet.column_dimensions[get_column_letter(index)].width = width

    workbook.save(output_path)
    return output_path


class Neo4jKnowledgeGraphService:
    def __init__(self, password: str = None):
        from neo4j import GraphDatabase

        resolved_password = password or config.NEO4J_PASSWORD
        if not resolved_password:
            raise ValueError("NEO4J_PASSWORD is not configured")
        self.database = config.NEO4J_DATABASE
        self.driver = GraphDatabase.driver(
            config.NEO4J_URI,
            auth=(config.NEO4J_USER, resolved_password),
        )

    def close(self):
        self.driver.close()

    def verify_connectivity(self):
        self.driver.verify_connectivity()

    def upsert_serversense_lab(self, metrics: Dict[str, float], observed_at):
        """Upsert only the fixed lab topology and its current metric values."""
        rows = [
            {"id": f"serversense_lab:{metric}", "metric": metric, "value": float(value)}
            for metric, value in metrics.items()
            if metric in {"cpu", "memory", "disk_busy", "network_rx", "network_tx"}
        ]
        with self.driver.session(database=self.database) as session:
            session.run(
                "MERGE (t:Team {id: 'serversense-lab'}) "
                "SET t.name = 'ServerSense Lab', t.scope = 'single-host lab' "
                "MERGE (s:Server {id: 'serversense_lab'}) "
                "SET s.hostname = 'serversense_lab', s.environment = 'lab', "
                "s.status = 'active', s.ssh_target = 'thiru@192.168.36.129', "
                "s.is_production = coalesce(s.is_production, false), "
                "s.tier = coalesce(s.tier, 'tier3'), "
                "s.last_observed_at = $observed_at "
                "MERGE (w:Workload {id: 'serversense-lab-host'}) "
                "SET w.name = 'ServerSense Lab Host', w.workload_type = 'lab server' "
                "MERGE (t)-[:MANAGES]->(s) MERGE (s)-[:HOSTS]->(w)",
                observed_at=observed_at.isoformat(),
            ).consume()
            session.run(
                "MATCH (s:Server {id: 'serversense_lab'}) "
                "UNWIND $rows AS row "
                "MERGE (m:ServerMetric {id: row.id}) "
                "SET m.hostname = 'serversense_lab', m.metric = row.metric, "
                "m.current_value = row.value, m.observed_at = $observed_at "
                "MERGE (s)-[:HAS_METRIC]->(m)",
                rows=rows,
                observed_at=observed_at.isoformat(),
            ).consume()

    def upsert_serversense_lab_sops(self, documents):
        """Upsert versioned SOPs and immutable policy levels for the fixed lab."""
        sop_rows = [{
            "id": document["id"],
            "title": document["title"],
            "metric": document["metric"],
            "version": document["version"],
            "diagnosis": document["diagnosis"],
        } for document in documents]
        policy_rows = [{
            "sop_id": document["id"],
            "id": policy["policy_id"],
            "metric": policy["metric"],
            "attempt": policy["attempt"],
            "action_id": policy["action_id"],
            "risk": policy["risk"],
            "parameters_json": json.dumps(policy["parameters"], sort_keys=True),
            "verification": policy["verification"],
            "rollback": policy["rollback"],
            "approval_required": policy["approval_required"],
        } for document in documents for policy in document["policies"]]
        with self.driver.session(database=self.database) as session:
            session.run(
                "MATCH (s:Server {id: 'serversense_lab'}) "
                "UNWIND $rows AS row "
                "MERGE (r:Runbook {id: row.id}) "
                "SET r.title = row.title, r.metric = row.metric, "
                "r.version = row.version, r.diagnosis = row.diagnosis, r.governed = true "
                "MERGE (s)-[:HAS_RUNBOOK]->(r)",
                rows=sop_rows,
            ).consume()
            session.run(
                "UNWIND $rows AS row "
                "MATCH (r:Runbook {id: row.sop_id}) "
                "MERGE (p:RemediationPolicy {id: row.id}) "
                "SET p.metric = row.metric, p.attempt = row.attempt, "
                "p.action_id = row.action_id, p.risk = row.risk, "
                "p.parameters_json = row.parameters_json, "
                "p.verification = row.verification, p.rollback = row.rollback, "
                "p.approval_required = row.approval_required "
                "MERGE (r)-[:HAS_POLICY_LEVEL {attempt: row.attempt}]->(p)",
                rows=policy_rows,
            ).consume()

    def serversense_lab_agent_context(self) -> Dict[str, Any]:
        query = """
        MATCH (s:Server {id: 'serversense_lab'})
        OPTIONAL MATCH (t:Team)-[:MANAGES]->(s)
        OPTIONAL MATCH (s)-[:HOSTS]->(w:Workload)
        OPTIONAL MATCH (s)-[:HAS_METRIC]->(m:ServerMetric)
        OPTIONAL MATCH (s)-[:HAS_RUNBOOK]->(r:Runbook)-[:HAS_POLICY_LEVEL]->(p:RemediationPolicy)
        RETURN s.hostname AS hostname, s.ssh_target AS ssh_target,
               t.name AS team, w.name AS workload,
               collect(DISTINCT {metric: m.metric, value: m.current_value,
                                 observed_at: m.observed_at}) AS metrics,
               collect(DISTINCT {id: r.id, title: r.title, metric: r.metric,
                                 version: r.version}) AS runbooks,
               collect(DISTINCT {id: p.id, metric: p.metric, attempt: p.attempt,
                                 action_id: p.action_id, risk: p.risk,
                                 parameters_json: p.parameters_json}) AS policies
        """
        with self.driver.session(database=self.database) as session:
            row = session.run(query).single()
        return dict(row) if row else {}

    def serversense_lab_risk_context(self, deployment_window_hours: int = 24) -> Dict[str, Any]:
        """Read graph risk factors for the fixed lab host (production, tier,
        active incidents, recent deployments)."""
        from datetime import datetime, timedelta, timezone

        cutoff = (
            datetime.now(timezone.utc) - timedelta(hours=deployment_window_hours)
        ).isoformat()
        query = """
        MATCH (s:Server {id: 'serversense_lab'})
        OPTIONAL MATCH (s)-[:HOSTS]->(:Workload)-[:DELIVERS]->(:BusinessService)-[:HAS_IMPACT_PROFILE]->(p:ImpactProfile)
        OPTIONAL MATCH (i:Incident)-[:AFFECTS]->(s) WHERE i.end IS NULL
        OPTIONAL MATCH (d:Deployment)-[:DEPLOYED_TO]->(s) WHERE d.at >= $cutoff
        RETURN s.environment AS environment, s.is_production AS is_production,
               s.tier AS tier,
               collect(DISTINCT p.criticality) AS criticalities,
               collect(DISTINCT {id: i.id, incident_type: i.incident_type,
                                 severity: i.severity, start: i.start}) AS incidents,
               collect(DISTINCT {id: d.id, at: d.at, reference: d.reference}) AS deployments
        """
        with self.driver.session(database=self.database) as session:
            row = session.run(query, cutoff=cutoff).single()
        if not row:
            return {}
        data = dict(row)
        return {
            "environment": data.get("environment"),
            "is_production": bool(data.get("is_production")),
            "tier": data.get("tier"),
            "criticalities": [value for value in (data.get("criticalities") or []) if value],
            "active_incidents": [item for item in (data.get("incidents") or []) if item.get("id")],
            "recent_deployments": [item for item in (data.get("deployments") or []) if item.get("id")],
        }

    def ingest(self, dataset: KnowledgeGraphDataset) -> Dict[str, Any]:
        expected = dataset.validate()
        self.verify_connectivity()
        with self.driver.session(database=self.database) as session:
            session.run("MATCH ()-[r:OWNERS]->() DELETE r").consume()
            for label in sorted(dataset.nodes):
                safe_label = _safe_token(label)
                constraint = _safe_token(f"serversense_{label.lower()}_id")
                session.run(
                    f"CREATE CONSTRAINT `{constraint}` IF NOT EXISTS "
                    f"FOR (n:`{safe_label}`) REQUIRE n.id IS UNIQUE"
                ).consume()
                rows = [
                    {"id": row["id"], "properties": {key: value for key, value in row.items() if key != "id"}}
                    for row in dataset.nodes[label]
                ]
                session.run(
                    f"UNWIND $rows AS row MERGE (n:`{safe_label}` {{id: row.id}}) "
                    "SET n += row.properties",
                    rows=rows,
                ).consume()

            grouped = defaultdict(list)
            for rel in dataset.relationships:
                key = (rel["source_label"], rel["type"], rel["target_label"])
                grouped[key].append({
                    "source_id": rel["source_id"],
                    "target_id": rel["target_id"],
                    "properties": json.loads(rel["properties_json"]),
                })
            for (source_label, rel_type, target_label), rows in grouped.items():
                source = _safe_token(source_label)
                relation = _safe_token(rel_type)
                target = _safe_token(target_label)
                session.run(
                    f"UNWIND $rows AS row "
                    f"MATCH (a:`{source}` {{id: row.source_id}}) "
                    f"MATCH (b:`{target}` {{id: row.target_id}}) "
                    f"MERGE (a)-[r:`{relation}`]->(b) SET r += row.properties",
                    rows=rows,
                ).consume()

        actual = self.counts()
        return {"expected": expected, "actual": actual}

    def counts(self) -> Dict[str, Any]:
        with self.driver.session(database=self.database) as session:
            node_count = session.run("MATCH (n) RETURN count(n) AS count").single()["count"]
            relationship_count = session.run("MATCH ()-[r]->() RETURN count(r) AS count").single()["count"]
            labels = {
                row["label"]: row["count"]
                for row in session.run(
                    "MATCH (n) UNWIND labels(n) AS label "
                    "RETURN label, count(*) AS count ORDER BY label"
                )
            }
        return {
            "nodes": node_count,
            "relationships": relationship_count,
            "labels": labels,
        }

    def sample_paths(self) -> Iterable[Dict[str, Any]]:
        query = """
        MATCH (t:Team)-[:MANAGES]->(s:Server)-[:HOSTS]->(w:Workload)-[:DELIVERS]->(b:BusinessService)
        RETURN t.name AS team, s.hostname AS server, w.name AS workload, b.name AS business_service
        ORDER BY server
        """
        with self.driver.session(database=self.database) as session:
            return [dict(row) for row in session.run(query)]

    def run_read(self, query: str, **parameters) -> list[Dict[str, Any]]:
        allowed_queries = {
            KnowledgeGraphQuestionService._query(query_type)
            for query_type in KnowledgeGraphQuestionService.QUERY_TYPES
        }
        if query not in allowed_queries:
            raise ValueError("Knowledge-graph query is not an approved read template")
        with self.driver.session(database=self.database) as session:
            return [dict(row) for row in session.run(query, **parameters)]


class KnowledgeGraphUnavailableError(RuntimeError):
    pass


class KnowledgeGraphQuestionService:
    QUERY_TYPES = (
        "ownership", "agents", "missing_agent", "impact_profile",
        "workload", "impact", "dependencies", "incidents",
        "playbooks", "correlations", "overview", "business_context",
    )
    _TEAMS = {
        "ai automation": "ai-automation",
        "middleware": "middleware",
        "database": "database",
        "backup": "backup",
    }
    _AGENTS = {
        "qualys": "Qualys",
        "control-m": "Control-M",
        "control m": "Control-M",
        "itm": "ITM",
        "scom": "SCOM",
    }

    def __init__(self, graph: Neo4jKnowledgeGraphService = None):
        self.graph = graph
        self._owns_graph = graph is None

    @staticmethod
    def _server(question: str):
        if re.search(r"\bserversense[_ -]lab\b", question.lower()):
            return "serversense_lab"
        match = re.search(
            r"(?:prod[\s_-]*)?(?:server|sever|serve[a-z]?)[\s_-]*0*(\d{1,2})\b",
            question.lower(),
        )
        if not match:
            return None
        number = int(match.group(1))
        return f"prod-server-{number:02d}" if 1 <= number <= 10 else None

    @classmethod
    def _team(cls, question: str):
        lowered = question.lower()
        return next((team for phrase, team in cls._TEAMS.items() if phrase in lowered), None)

    @classmethod
    def _agent(cls, question: str):
        lowered = question.lower()
        return next((agent for phrase, agent in cls._AGENTS.items() if phrase in lowered), None)

    @staticmethod
    def _service(question: str):
        lowered = question.lower()
        if re.search(r"\bpayments?\b", lowered):
            return "payments"
        if re.search(r"\borders?\b", lowered):
            return "orders"
        return None

    @staticmethod
    def _metric(question: str):
        lowered = question.lower()
        for metric, terms in {
            "cpu": ("cpu", "processor"),
            "memory": ("memory", " ram ", " mem "),
            "disk": ("disk", "storage"),
            "network": ("network", "traffic"),
        }.items():
            if any(term in f" {lowered} " for term in terms):
                return metric
        return None

    def _query_type(self, question: str) -> str:
        lowered = question.lower()
        if "missing" in lowered and self._agent(question):
            return "missing_agent"
        if "agent" in lowered or self._agent(question):
            return "agents"
        if any(term in lowered for term in ("rto", "rpo", "impact profile", "criticality")):
            return "impact_profile"
        if any(term in lowered for term in ("owner", "owns", "admin", "which team", "who manages", "managed by")):
            return "ownership"
        if any(term in lowered for term in ("dependency", "dependencies", "depends", "dependency path")):
            return "dependencies"
        if any(term in lowered for term in ("business impact", "what is affected", "what will be affected", "if server", "if prod")):
            return "impact"
        if "playbook" in lowered or "runbook" in lowered:
            return "playbooks"
        if "incident" in lowered or "anomal" in lowered:
            return "incidents"
        if "correlat" in lowered or "metric relationship" in lowered:
            return "correlations"
        if any(term in lowered for term in ("workload", "what runs", "hosted", "hosts")):
            return "workload"
        return "overview"

    def answer(self, question: str) -> Dict[str, Any]:
        query_type = self._query_type(question)
        parameters = {
            "server": self._server(question),
            "team": self._team(question),
            "agent": self._agent(question),
            "service": self._service(question),
            "metric": self._metric(question),
        }
        graph = self.graph
        try:
            if graph is None:
                graph = Neo4jKnowledgeGraphService()
            rows = graph.run_read(self._query(query_type), **parameters)
        except Exception as error:
            raise KnowledgeGraphUnavailableError(str(error)) from error
        finally:
            if self._owns_graph and graph is not None:
                graph.close()

        answer = self._format(query_type, rows, parameters)
        evidence = [
            {
                "source": "neo4j",
                "query_type": query_type,
                "hostname": row.get("server") or parameters["server"],
                "summary": self._row_summary(row),
            }
            for row in rows[:10]
        ]
        return {
            "answer": answer,
            "query_type": query_type,
            "entities": {key: value for key, value in parameters.items() if value},
            "evidence": evidence,
            "rows": rows,
        }

    def business_context(self, hostname: str) -> Dict[str, Any]:
        if hostname != "serversense_lab" and not re.fullmatch(
            r"prod-server-(?:0[1-9]|10)", hostname or ""
        ):
            return {}
        graph = self.graph
        try:
            if graph is None:
                graph = Neo4jKnowledgeGraphService()
            rows = graph.run_read(
                self._query("business_context"),
                server=hostname,
            )
        except Exception as error:
            raise KnowledgeGraphUnavailableError(str(error)) from error
        finally:
            if self._owns_graph and graph is not None:
                graph.close()
        if not rows:
            return {}
        row = rows[0]
        services = [
            service for service in (row.get("business_services") or [])
            if service.get("id")
        ]
        direct_services = [
            service for service in (row.get("direct_business_services") or [])
            if service.get("id")
        ]
        return {
            "hostname": row.get("server") or hostname,
            "team": row.get("team"),
            "owners": row.get("owners") or [],
            "admins": row.get("admins") or [],
            "workload": row.get("workload"),
            "affected_workloads": row.get("affected_workloads") or [],
            "business_services": services,
            "direct_business_services": direct_services,
            "evidence": {
                "source": "neo4j",
                "hostname": hostname,
                "query_type": "business_context",
                "summary": self._business_context_summary(row, services),
            },
        }

    def agent_context(self, hostname: str) -> Dict[str, Any]:
        if hostname != "serversense_lab":
            return {}
        graph = self.graph
        try:
            if graph is None:
                graph = Neo4jKnowledgeGraphService()
            return graph.serversense_lab_agent_context()
        except Exception as error:
            raise KnowledgeGraphUnavailableError(str(error)) from error
        finally:
            if self._owns_graph and graph is not None:
                graph.close()

    def agent_risk_context(self, hostname: str) -> Dict[str, Any]:
        if hostname != "serversense_lab":
            return {}
        graph = self.graph
        try:
            if graph is None:
                graph = Neo4jKnowledgeGraphService()
            return graph.serversense_lab_risk_context()
        except Exception as error:
            raise KnowledgeGraphUnavailableError(str(error)) from error
        finally:
            if self._owns_graph and graph is not None:
                graph.close()

    @staticmethod
    def _business_context_summary(row, services):
        service_names = ", ".join(service["name"] for service in services)
        return (
            f"{row.get('server')} hosts {row.get('workload')}; managed by "
            f"{row.get('team')}; mapped business services: {service_names or 'none'}."
        )

    @staticmethod
    def _query(query_type: str) -> str:
        queries = {
            "ownership": """
                MATCH (t:Team) OPTIONAL MATCH (t)-[:MANAGES]->(managed:Server)
                WITH t, collect(DISTINCT managed.id) AS servers
                WHERE ($server IS NOT NULL AND $server IN servers) OR ($team IS NOT NULL AND t.id = $team)
                OPTIONAL MATCH (owner:Person)-[:OWNS]->(t)
                OPTIONAL MATCH (admin:Person)-[:ADMINS]->(t)
                RETURN t.name AS team, servers, collect(DISTINCT owner.name) AS owners,
                       collect(DISTINCT admin.name) AS admins
            """,
            "agents": """
                MATCH (s:Server)
                WHERE $server IS NULL OR s.id = $server
                OPTIONAL MATCH (s)-[r:HAS_AGENT]->(a:OpsAgent)
                WITH s, r, a
                WHERE $agent IS NULL OR a.name = $agent
                RETURN s.hostname AS server, a.name AS agent, a.purpose AS purpose,
                       r.status AS status, r.health AS health ORDER BY server, agent
            """,
            "missing_agent": """
                MATCH (s:Server)
                WHERE $agent IS NOT NULL AND NOT (s)-[:HAS_AGENT]->(:OpsAgent {name: $agent})
                RETURN s.hostname AS server, $agent AS missing_agent ORDER BY server
            """,
            "impact_profile": """
                MATCH (b:BusinessService)-[:HAS_IMPACT_PROFILE]->(p:ImpactProfile)
                WHERE $service IS NULL OR b.id = $service
                RETURN b.name AS business_service, p.criticality AS criticality,
                       p.rto_minutes AS rto_minutes, p.rpo_minutes AS rpo_minutes,
                       p.customer_impact AS customer_impact, p.financial_impact AS financial_impact,
                       p.regulatory_impact AS regulatory_impact ORDER BY business_service
            """,
            "workload": """
                MATCH (t:Team)-[:MANAGES]->(s:Server)-[:HOSTS]->(w:Workload)
                WHERE $server IS NULL OR s.id = $server
                OPTIONAL MATCH (w)-[:DELIVERS]->(b:BusinessService)
                RETURN s.hostname AS server, t.name AS team, w.name AS workload,
                       w.workload_type AS workload_type, collect(DISTINCT b.name) AS business_services
                ORDER BY server
            """,
            "impact": """
                MATCH (s:Server)-[:HOSTS]->(root:Workload)
                WHERE $server IS NULL OR s.id = $server
                OPTIONAL MATCH (dependent:Workload)-[:DEPENDS_ON*0..5]->(root)
                OPTIONAL MATCH (dependent)-[:DELIVERS]->(b:BusinessService)
                OPTIONAL MATCH (b)-[:HAS_IMPACT_PROFILE]->(p:ImpactProfile)
                RETURN s.hostname AS server, root.name AS failed_workload,
                       collect(DISTINCT dependent.name) AS affected_workloads,
                       collect(DISTINCT b.name) AS business_services,
                       collect(DISTINCT p.customer_impact) AS customer_impacts
                ORDER BY server
            """,
            "dependencies": """
                MATCH (source:Workload)-[:DELIVERS]->(b:BusinessService)
                WHERE $service IS NULL OR b.id = $service
                MATCH path=(source)-[:DEPENDS_ON*0..5]->(target:Workload)
                RETURN b.name AS business_service, source.name AS source_workload,
                       [node IN nodes(path) | node.name] AS dependency_path,
                       length(path) AS depth ORDER BY business_service, source_workload, depth DESC
            """,
            "incidents": """
                MATCH (i:Incident)-[:AFFECTS]->(s:Server)
                                WHERE $server IS NULL OR s.id = $server
                                OPTIONAL MATCH (i)-[:IMPACTS]->(b:BusinessService)
                                WITH i, s, collect(DISTINCT b) AS services
                                WHERE $service IS NULL OR any(service IN services WHERE service.id = $service)
                RETURN i.id AS incident, i.incident_type AS incident_type,
                       i.severity AS severity, i.start AS start, i.end AS end,
                                             s.hostname AS server, [service IN services | service.name] AS business_services
                ORDER BY start DESC LIMIT 20
            """,
            "playbooks": """
                MATCH (i:Incident)-[:RECOMMENDED_PLAYBOOK]->(p:Playbook)
                                WHERE $metric IS NULL OR i.incident_type = $metric + '_anomaly'
                                OPTIONAL MATCH (i)-[:AFFECTS]->(s:Server)
                                WITH p, collect(DISTINCT s.id) AS servers
                                WHERE $server IS NULL OR $server IN servers
                RETURN DISTINCT p.id AS playbook, p.title AS title, p.risk AS risk,
                       p.approval_required AS approval_required,
                       p.verify AS verify, p.rollback AS rollback ORDER BY title
            """,
            "correlations": """
                MATCH (s:Server)-[:HAS_METRIC]->(left:ServerMetric)-[r:CORRELATED_WITH]->(right:ServerMetric)
                WHERE $server IS NULL OR s.id = $server
                OPTIONAL MATCH (s)-[:HOSTS]->(:Workload)-[:DELIVERS]->(b:BusinessService)
                WITH s, left, r, right, collect(DISTINCT b.id) AS services
                WHERE $service IS NULL OR $service IN services
                RETURN DISTINCT s.hostname AS server, left.metric AS metric_a,
                       right.metric AS metric_b, r.r AS correlation,
                       r.strength AS strength, r.lead AS lead, r.lead_hours AS lead_hours
                ORDER BY abs(r.r) DESC LIMIT 20
            """,
            "overview": """
                MATCH (t:Team)-[:MANAGES]->(s:Server)-[:HOSTS]->(w:Workload)
                OPTIONAL MATCH (w)-[:DELIVERS]->(b:BusinessService)
                RETURN t.name AS team, s.hostname AS server, w.name AS workload,
                       collect(DISTINCT b.name) AS business_services ORDER BY server
            """,
            "business_context": """
                MATCH (t:Team)-[:MANAGES]->(s:Server)-[:HOSTS]->(root:Workload)
                WHERE s.id = $server
                OPTIONAL MATCH (owner:Person)-[:OWNS]->(t)
                WITH t, s, root, collect(DISTINCT owner.name) AS owners
                OPTIONAL MATCH (admin:Person)-[:ADMINS]->(t)
                WITH t, s, root, owners, collect(DISTINCT admin.name) AS admins
                 OPTIONAL MATCH (root)-[:DELIVERS]->(direct:BusinessService)-[:HAS_IMPACT_PROFILE]->(direct_profile:ImpactProfile)
                 WITH t, s, root, owners, admins,
                     collect(DISTINCT {
                        id: direct.id, name: direct.name, criticality: direct_profile.criticality,
                        customer_impact: direct_profile.customer_impact,
                        rto_minutes: direct_profile.rto_minutes, rpo_minutes: direct_profile.rpo_minutes
                     }) AS direct_business_services
                OPTIONAL MATCH (dependent:Workload)-[:DEPENDS_ON*0..5]->(root)
                 WITH t, s, root, owners, admins, direct_business_services,
                     collect(DISTINCT dependent) AS dependents
                UNWIND dependents AS dependent
                OPTIONAL MATCH (dependent)-[:DELIVERS]->(b:BusinessService)-[:HAS_IMPACT_PROFILE]->(p:ImpactProfile)
                RETURN t.name AS team, s.hostname AS server, root.name AS workload,
                      owners, admins, direct_business_services,
                       collect(DISTINCT dependent.name) AS affected_workloads,
                       collect(DISTINCT {
                           id: b.id, name: b.name, criticality: p.criticality,
                           impact_statement: p.impact_statement,
                           customer_impact: p.customer_impact,
                           financial_impact: p.financial_impact,
                           regulatory_impact: p.regulatory_impact,
                           rto_minutes: p.rto_minutes, rpo_minutes: p.rpo_minutes
                       }) AS business_services
            """,
        }
        return queries[query_type]

    @staticmethod
    def _row_summary(row: Dict[str, Any]) -> str:
        return "; ".join(
            f"{key.replace('_', ' ')}: {value}"
            for key, value in row.items()
            if value not in (None, [], "")
        )[:400]

    def _format(self, query_type: str, rows: list[Dict[str, Any]], parameters: Dict[str, Any]) -> str:
        title = "**Knowledge Graph Answer**"
        if not rows:
            if query_type == "missing_agent" and parameters.get("agent"):
                return (
                    f"{title}\nNo servers are missing {parameters['agent']}; "
                    "it is installed on all mapped servers."
                )
            target = parameters.get("server") or parameters.get("service") or parameters.get("agent") or "the request"
            return f"{title}\nNo matching knowledge-graph relationships were found for {target}."

        lines = [title]
        if query_type == "ownership":
            row = rows[0]
            lines.extend([
                f"- **Team:** {row['team']}",
                f"- **Owner:** {', '.join(row['owners']) or 'Not assigned'}",
                f"- **Admin:** {', '.join(row['admins']) or 'Not assigned'}",
                f"- **Servers:** {', '.join(row['servers'])}",
                "- Owner/admin names are placeholders until real contacts are supplied.",
            ])
        elif query_type in {"agents", "missing_agent"}:
            for row in rows:
                if query_type == "missing_agent":
                    lines.append(f"- {row['server']} is missing {row['missing_agent']}.")
                else:
                    lines.append(
                        f"- **{row['server']}**: {row.get('agent') or 'No agent'}"
                        f" ({row.get('purpose') or 'unknown purpose'}; {row.get('status') or 'unknown status'})."
                    )
        elif query_type == "impact_profile":
            for row in rows:
                lines.append(
                    f"- **{row['business_service']}**: {row['criticality']} criticality; "
                    f"RTO {row['rto_minutes']} min; RPO {row['rpo_minutes']} min; "
                    f"customer impact: {row['customer_impact']}"
                )
        elif query_type == "workload":
            for row in rows:
                lines.append(
                    f"- **{row['server']}** ({row['team']}): {row['workload']} "
                    f"delivers {', '.join(row['business_services']) or 'no mapped business service'}."
                )
        elif query_type == "impact":
            for row in rows:
                lines.append(
                    f"- If **{row['server']} / {row['failed_workload']}** fails, affected workloads: "
                    f"{', '.join(row['affected_workloads'])}; business services: "
                    f"{', '.join(row['business_services']) or 'none mapped'}."
                )
                for impact in row.get("customer_impacts") or []:
                    lines.append(f"  Customer impact: {impact}")
        elif query_type == "dependencies":
            for row in rows[:15]:
                lines.append(f"- **{row['business_service']}**: {' -> '.join(row['dependency_path'])}")
        elif query_type == "incidents":
            for row in rows[:10]:
                lines.append(
                    f"- **{row['incident_type']}** on {row['server']} ({row['severity']}): "
                    f"{row['start']} to {row['end']}; impacts {', '.join(row['business_services']) or 'no mapped service'}."
                )
        elif query_type == "playbooks":
            for row in rows:
                lines.append(
                    f"- **{row['title']}** ({row['risk']} risk; approval required: "
                    f"{'yes' if row['approval_required'] else 'no'}). Verify: {row['verify']}"
                )
        elif query_type == "correlations":
            for row in rows[:10]:
                lead = f"; {row['lead']} leads by {row['lead_hours']}h" if row.get("lead") else ""
                lines.append(
                    f"- **{row['server']}**: {row['metric_a']} vs {row['metric_b']} "
                    f"correlation r={row['correlation']} ({row['strength']}){lead}."
                )
        else:
            for row in rows:
                lines.append(
                    f"- **{row['team']}**: {row['server']} hosts {row['workload']} "
                    f"for {', '.join(row['business_services']) or 'no mapped service'}."
                )
        return "\n".join(lines)