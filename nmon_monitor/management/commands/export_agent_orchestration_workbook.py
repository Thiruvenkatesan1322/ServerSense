from pathlib import Path

from django.core.management.base import BaseCommand

from nmon_monitor.services.agent_orchestration_workbook_service import (
    WORKBOOK_VERSION,
    export_agent_orchestration_workbook,
)


class Command(BaseCommand):
    help = "Export the governed four-agent orchestration, SOPs, and runbooks to Excel."

    def add_arguments(self, parser):
        parser.add_argument(
            "--output",
            default="files/ServerSense_Agent_Orchestration.xlsx",
            help="Workbook output path.",
        )

    def handle(self, *args, **options):
        output = Path(options["output"])
        try:
            path = export_agent_orchestration_workbook(output)
        except PermissionError:
            path = export_agent_orchestration_workbook(
                output.with_name(f"{output.stem}_{WORKBOOK_VERSION}{output.suffix}")
            )
            self.stdout.write(self.style.WARNING(
                f"Default workbook is open; wrote versioned copy instead: {path}"
            ))
        self.stdout.write(self.style.SUCCESS(f"Agent orchestration workbook saved: {path}"))