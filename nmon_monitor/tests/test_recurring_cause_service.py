from datetime import timedelta
from types import SimpleNamespace

from django.test import SimpleTestCase
from django.test import TestCase
from django.contrib.auth import get_user_model
from django.utils import timezone

from nmon_monitor.managed_models import TicketAgentRun
from nmon_monitor.services.recurring_cause_service import analyze_recurring_cause


def state_for(command="python3", cwd="/home/thiru/serversense_lab_tasks/cpu", pid=100):
    return {
        "run_id": f"run-{pid}",
        "metric": "cpu",
        "attempt": 1,
        "diagnosis": {
            "top_lab_processes": [{
                "command": command,
                "cwd": cwd,
                "pid": pid,
                "cpu_pct": 99.0,
            }],
        },
        "attempt_history": [],
    }


def historical_run(run_id, observed_at, status, process_state):
    return SimpleNamespace(
        run_id=run_id,
        created_at=observed_at,
        status=status,
        state=process_state,
    )


class RecurringCauseServiceTests(SimpleTestCase):
    def test_same_command_and_cwd_recurs_even_when_pid_changes(self):
        now = timezone.now()
        current = state_for(pid=300)
        runs = [
            historical_run(
                "old-1", now - timedelta(days=5), "resolved", state_for(pid=101)
            ),
            historical_run(
                "old-2", now - timedelta(days=2), "escalated", state_for(pid=202)
            ),
            historical_run(
                "old-3", now - timedelta(days=1), "resolved", state_for(pid=203)
            ),
        ]

        result = analyze_recurring_cause(current, now=now, runs=runs)

        self.assertTrue(result["recurring"])
        self.assertEqual(result["prior_occurrences"], 3)
        self.assertEqual(result["occurrences_including_current"], 4)
        self.assertEqual(result["historical_pids"], [101, 202, 203])
        self.assertEqual(result["identity_evidence_strength_pct"], 60.0)
        self.assertTrue(result["root_cause_not_proven"])
        self.assertEqual(result["outcomes"], {"resolved": 2, "escalated": 1})

    def test_different_cwd_is_not_treated_as_same_process_cause(self):
        now = timezone.now()
        current = state_for(cwd="/home/thiru/serversense_lab_tasks/cpu-a")
        runs = [
            historical_run(
                "old-1",
                now - timedelta(days=1),
                "resolved",
                state_for(cwd="/home/thiru/serversense_lab_tasks/cpu-b", pid=101),
            ),
            historical_run(
                "old-2",
                now - timedelta(hours=4),
                "resolved",
                state_for(cwd="/home/thiru/serversense_lab_tasks/cpu-b", pid=102),
            ),
        ]

        result = analyze_recurring_cause(current, now=now, runs=runs)

        self.assertFalse(result["recurring"])
        self.assertEqual(result["prior_occurrences"], 0)

    def test_two_weak_prior_occurrences_do_not_trigger_warning(self):
        now = timezone.now()
        result = analyze_recurring_cause(
            state_for(pid=300),
            now=now,
            runs=[
                historical_run(
                    "old-1", now - timedelta(days=1), "resolved", state_for(pid=100)
                ),
                historical_run(
                    "old-2", now - timedelta(hours=4), "resolved", state_for(pid=101)
                ),
            ],
        )

        self.assertFalse(result["recurring"])
        self.assertEqual(result["minimum_prior_occurrences"], 3)
        self.assertEqual(len(result["timeline"]), 2)
        self.assertEqual(result["match_basis"], "command_cwd")
        self.assertEqual(result["identity_evidence_strength_pct"], 60.0)
        self.assertEqual(result["outcomes"], {"resolved": 2})
        self.assertTrue(result["root_cause_not_proven"])

    def test_no_issue_history_does_not_count_as_recurring_incident(self):
        now = timezone.now()
        runs = [
            historical_run(
                f"old-{index}",
                now - timedelta(hours=index),
                "no_issue",
                state_for(pid=100 + index),
            )
            for index in range(1, 5)
        ]

        result = analyze_recurring_cause(state_for(pid=300), now=now, runs=runs)

        self.assertFalse(result["recurring"])
        self.assertEqual(result["prior_occurrences"], 0)


class RecurringCauseDatabaseTests(TestCase):
    def test_last_seven_days_of_ticket_runs_feed_warning(self):
        user = get_user_model().objects.create_user("recurrence-reviewer")
        now = timezone.now()
        for index, status in enumerate(
            ("resolved", "escalated", "resolved"), start=1
        ):
            run = TicketAgentRun.objects.create(
                run_id=f"historical-{index}",
                user=user,
                ticket_text="Recurring CPU",
                status=status,
                state=state_for(pid=100 + index),
            )
            TicketAgentRun.objects.filter(pk=run.pk).update(
                created_at=now - timedelta(days=index),
                updated_at=now - timedelta(days=index),
            )

        result = analyze_recurring_cause(state_for(pid=999), now=now)

        self.assertTrue(result["recurring"])
        self.assertEqual(result["prior_occurrences"], 3)
        self.assertEqual(result["outcomes"], {"escalated": 1, "resolved": 2})