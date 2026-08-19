import json
from pathlib import Path

from django.core.management.base import BaseCommand, CommandError
from openpyxl import load_workbook


class Command(BaseCommand):
    help = "Verify the generated agent orchestration workbook and report coverage."

    def add_arguments(self, parser):
        parser.add_argument(
            "--input",
            default="files/ServerSense_Agent_Orchestration.xlsx",
            help="Workbook path to verify.",
        )

    def handle(self, *args, **options):
        path = Path(options["input"])
        if not path.is_file():
            raise CommandError(f"Workbook not found: {path}")
        workbook = load_workbook(path, read_only=True, data_only=True)
        try:
            result = {
                "path": str(path),
                "size_bytes": path.stat().st_size,
                "sheets": len(workbook.sheetnames),
                "coverage_rows": {
                    sheet: max(0, workbook[sheet].max_row - 1)
                    for sheet in workbook.sheetnames
                },
            }
        finally:
            workbook.close()
        required = {
            "Agent Catalog": 4,
            "SSH Command Reference": 50,
            "SOP Catalog": 4,
            "Policy Engine": 12,
            "Runbook CPU": 12,
            "Runbook MEMORY": 12,
            "Runbook DISK": 12,
            "Runbook NETWORK": 12,
        }
        missing = {
            sheet: minimum
            for sheet, minimum in required.items()
            if result["coverage_rows"].get(sheet, 0) < minimum
        }
        if missing:
            raise CommandError(f"Workbook coverage is incomplete: {missing}")
        self.stdout.write(self.style.SUCCESS(json.dumps(result, indent=2)))