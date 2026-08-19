import json

from django.core.management.base import BaseCommand, CommandError

from nmon_monitor.services.serversense_lab_service import diagnose_serversense_lab


class Command(BaseCommand):
    help = "Run the production three-sample CPU diagnosis against serversense_lab."

    def handle(self, *args, **options):
        try:
            diagnosis = diagnose_serversense_lab("cpu")
        except Exception as error:
            raise CommandError(f"CPU diagnosis failed: {error}") from error

        result = {
            "server": diagnosis["hostname"],
            "metric": diagnosis["metric"],
            "aggregate_cpu_pct": diagnosis.get("aggregate_values") or [],
            "busiest_core_cpu_pct": diagnosis.get("max_core_values") or [],
            "governed_process_cpu_pct": diagnosis.get("max_lab_process_values") or [],
            "decision_values_pct": diagnosis.get("values") or [],
            "threshold_pct": diagnosis["threshold"],
            "issue_confirmed": diagnosis["issue_confirmed"],
            "reason": diagnosis["reason"],
            "top_lab_processes": [
                snapshot.get("cpu", {}).get("top_lab_process")
                for snapshot in diagnosis.get("snapshots") or []
            ],
        }
        self.stdout.write(json.dumps(result, indent=2, default=str))