"""Build, export, ingest, and verify the ServerSense Neo4j knowledge graph."""
import getpass
import json
from pathlib import Path

from django.core.management.base import BaseCommand, CommandError

import config
from nmon_monitor.services.knowledge_graph_dataset_service import (
    KnowledgeGraphDatasetBuilder,
)
from nmon_monitor.services.knowledge_graph_service import (
    Neo4jKnowledgeGraphService,
    export_dataset_to_excel,
)


class Command(BaseCommand):
    help = "Export the ServerSense graph to Excel, ingest it into Neo4j, and verify counts."

    def add_arguments(self, parser):
        parser.add_argument(
            "--excel",
            default="files/ServerSense_Knowledge_Graph.xlsx",
            help="Reference workbook output path.",
        )
        parser.add_argument(
            "--core-only",
            action="store_true",
            help="Export/ingest organization, business, agents, and metric references only.",
        )
        parser.add_argument(
            "--export-only",
            action="store_true",
            help="Create and validate the workbook without connecting to Neo4j.",
        )

    def handle(self, *args, **options):
        include_operational = not options["core_only"]
        self.stdout.write("Building knowledge-graph dataset...")
        dataset = KnowledgeGraphDatasetBuilder().build(
            include_operational=include_operational
        )
        summary = dataset.validate()
        workbook = export_dataset_to_excel(dataset, Path(options["excel"]))
        self.stdout.write(self.style.SUCCESS(
            f"Excel reference saved: {workbook} "
            f"({summary['nodes']} nodes, {summary['relationships']} relationships)"
        ))

        if options["export_only"]:
            return

        password = config.NEO4J_PASSWORD
        if not password:
            password = getpass.getpass("Neo4j password: ")
        if not password:
            raise CommandError("Neo4j password is required")

        service = Neo4jKnowledgeGraphService(password=password)
        try:
            result = service.ingest(dataset)
            sample_paths = list(service.sample_paths())
        except Exception as error:
            raise CommandError(f"Neo4j ingestion failed: {error}") from error
        finally:
            service.close()

        expected = result["expected"]
        actual = result["actual"]
        missing_labels = {
            label: count
            for label, count in expected["labels"].items()
            if actual["labels"].get(label, 0) < count
        }
        if missing_labels or actual["relationships"] < expected["relationships"]:
            raise CommandError(
                "Neo4j verification failed: " + json.dumps({
                    "missing_labels": missing_labels,
                    "expected_relationships": expected["relationships"],
                    "actual_relationships": actual["relationships"],
                }, sort_keys=True)
            )

        self.stdout.write(self.style.SUCCESS(
            f"Neo4j verified: {actual['nodes']} total nodes, "
            f"{actual['relationships']} total relationships"
        ))
        self.stdout.write("Sample business paths:")
        for row in sample_paths[:10]:
            self.stdout.write(
                f"- {row['team']} -> {row['server']} -> "
                f"{row['workload']} -> {row['business_service']}"
            )