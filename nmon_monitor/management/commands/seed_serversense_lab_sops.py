import json

from django.core.management.base import BaseCommand

from nmon_monitor.services.agent_policy_service import seed_serversense_lab_sops


class Command(BaseCommand):
    help = "Seed governed serversense_lab SOPs and policy levels into Qdrant and Neo4j."

    def handle(self, *args, **options):
        result = seed_serversense_lab_sops()
        self.stdout.write(self.style.SUCCESS(json.dumps(result, indent=2)))