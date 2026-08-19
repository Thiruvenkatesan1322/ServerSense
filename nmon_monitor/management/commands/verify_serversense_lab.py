import json

from django.core.management.base import BaseCommand

from nmon_monitor.models import (
    NmonCpuAnalytics,
    NmonDiskAnalytics,
    NmonMemoryAnalytics,
    NmonNetworkAnalytics,
)
from nmon_monitor.services.knowledge_graph_service import Neo4jKnowledgeGraphService
from vector_db_service import (
    INCIDENT_COLLECTION,
    KNOWLEDGE_COLLECTION,
    NORMAL_COLLECTION,
    PERF_COLLECTION,
    TIMESERIES_COLLECTION,
    NmonVectorDB,
)


class Command(BaseCommand):
    help = "Verify serversense_lab coverage in TimescaleDB, Qdrant, and Neo4j."

    def handle(self, *args, **options):
        hostname = "serversense_lab"
        models = (
            NmonCpuAnalytics,
            NmonMemoryAnalytics,
            NmonDiskAnalytics,
            NmonNetworkAnalytics,
        )
        timescale = {
            model._meta.db_table: model.objects.filter(hostname=hostname).count()
            for model in models
        }

        vector_db = NmonVectorDB()
        zero_vector = [0.0] * vector_db.store.dim
        qdrant = {}
        for collection in (
            PERF_COLLECTION,
            KNOWLEDGE_COLLECTION,
            NORMAL_COLLECTION,
            INCIDENT_COLLECTION,
            TIMESERIES_COLLECTION,
        ):
            qdrant[collection] = len(vector_db.store.query(
                collection,
                zero_vector,
                n_results=100,
                where={"hostname": hostname},
            ))

        graph = Neo4jKnowledgeGraphService()
        try:
            context = graph.serversense_lab_agent_context()
        finally:
            graph.close()
        neo4j = {
            "hostname": context.get("hostname"),
            "metrics": len([item for item in context.get("metrics") or [] if item.get("metric")]),
            "runbooks": len([item for item in context.get("runbooks") or [] if item.get("id")]),
            "policies": len([item for item in context.get("policies") or [] if item.get("id")]),
        }

        self.stdout.write(json.dumps({
            "hostname": hostname,
            "timescaledb": timescale,
            "qdrant": qdrant,
            "neo4j": neo4j,
        }, indent=2, default=str))