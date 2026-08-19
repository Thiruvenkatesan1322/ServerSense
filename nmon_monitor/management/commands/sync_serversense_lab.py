import json

from django.core.management.base import BaseCommand, CommandError

from nmon_monitor.services.serversense_lab_service import (
    LabSshUnavailable,
    sync_serversense_lab,
)


class Command(BaseCommand):
    help = "Collect serversense_lab and synchronize TimescaleDB, Qdrant, and Neo4j."

    def handle(self, *args, **options):
        try:
            result = sync_serversense_lab()
        except LabSshUnavailable as error:
            raise CommandError(str(error)) from error
        self.stdout.write(self.style.SUCCESS(json.dumps(result, indent=2)))