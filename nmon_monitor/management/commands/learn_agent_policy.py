import json

from django.contrib.auth import get_user_model
from django.core.management.base import BaseCommand, CommandError

from nmon_monitor.services.agent_learning_service import (
    DEFAULT_MINIMUM_COMPARABLE_RUNS,
    DEFAULT_WINDOW_DAYS,
    generate_weekly_policy_proposal,
)


class Command(BaseCommand):
    help = "Build a pending governed policy proposal from recent agent outcomes."

    def add_arguments(self, parser):
        parser.add_argument("--days", type=int, default=DEFAULT_WINDOW_DAYS)
        parser.add_argument("--min-runs", type=int, default=DEFAULT_MINIMUM_COMPARABLE_RUNS)
        parser.add_argument("--created-by", default="")

    def handle(self, *args, **options):
        if options["days"] != DEFAULT_WINDOW_DAYS:
            raise CommandError("The governed learning window must be exactly seven days")
        if options["min_runs"] < DEFAULT_MINIMUM_COMPARABLE_RUNS:
            raise CommandError("--min-runs cannot be lower than 20")
        creator = None
        if options["created_by"]:
            creator = get_user_model().objects.filter(
                username=options["created_by"]
            ).first()
            if creator is None:
                raise CommandError("--created-by user was not found")
        result = generate_weekly_policy_proposal(
            created_by=creator,
            window_days=options["days"],
            minimum_comparable_runs=options["min_runs"],
        )
        proposal = result.get("proposal")
        payload = {
            "created": bool(proposal),
            "reason": result.get("reason"),
            "records": result["summary"]["records"],
            "cohorts": len(result["summary"]["cohorts"]),
            "proposal_id": str(proposal.proposal_id) if proposal else None,
            "proposed_policy_version": (
                proposal.proposed_policy_version if proposal else None
            ),
            "proposal_confidence_pct": (
                proposal.confidence_pct if proposal else None
            ),
            "changes": proposal.proposed_changes if proposal else [],
            "shadow_evaluation": result["shadow_evaluation"],
        }
        self.stdout.write(json.dumps(payload, indent=2, default=str))