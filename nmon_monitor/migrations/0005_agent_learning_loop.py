import django.db.models.deletion
import uuid

from django.conf import settings
from django.db import migrations, models


class Migration(migrations.Migration):
    dependencies = [
        ("nmon_monitor", "0004_ticketagentrun_orchestration_statuses"),
        migrations.swappable_dependency(settings.AUTH_USER_MODEL),
    ]

    operations = [
        migrations.AlterField(
            model_name="auditlog",
            name="action",
            field=models.CharField(choices=[
                ("login", "Login"), ("logout", "Logout"),
                ("login_failed", "Login Failed"), ("register", "Register"),
                ("approve_user", "Approve User"), ("reject_user", "Reject User"),
                ("delete_user", "Delete User"), ("role_change", "Role Change"),
                ("chatbot_query", "Chatbot Query"), ("export_csv", "Export CSV"),
                ("export_pdf", "Export PDF"), ("api_key_create", "API Key Created"),
                ("api_key_delete", "API Key Deleted"), ("api_key_used", "API Key Used"),
                ("policy_proposal_create", "Policy Proposal Created"),
                ("policy_proposal_approve", "Policy Proposal Approved"),
                ("policy_proposal_reject", "Policy Proposal Rejected"),
                ("policy_rollback", "Policy Rolled Back"),
            ], max_length=50),
        ),
        migrations.CreateModel(
            name="AgentPerformanceSnapshot",
            fields=[
                ("id", models.BigAutoField(auto_created=True, primary_key=True, serialize=False, verbose_name="ID")),
                ("window_start", models.DateTimeField(db_index=True)),
                ("window_end", models.DateTimeField(db_index=True)),
                ("metric", models.CharField(db_index=True, max_length=16)),
                ("action_id", models.CharField(db_index=True, max_length=96)),
                ("attempt", models.PositiveSmallIntegerField()),
                ("sample_size", models.PositiveIntegerField(default=0)),
                ("resolved_count", models.PositiveIntegerField(default=0)),
                ("escalated_count", models.PositiveIntegerField(default=0)),
                ("service_regression_count", models.PositiveIntegerField(default=0)),
                ("rejected_count", models.PositiveIntegerField(default=0)),
                ("positive_feedback_count", models.PositiveIntegerField(default=0)),
                ("negative_feedback_count", models.PositiveIntegerField(default=0)),
                ("average_attempts", models.FloatField(default=0.0)),
                ("average_duration_seconds", models.FloatField(default=0.0)),
                ("average_reward", models.FloatField(default=0.0)),
                ("reward_components", models.JSONField(blank=True, default=dict)),
                ("metadata", models.JSONField(blank=True, default=dict)),
                ("created_at", models.DateTimeField(auto_now_add=True)),
            ],
            options={
                "db_table": "serversense_agent_performance_snapshot",
                "ordering": ["-window_end", "metric", "attempt"],
            },
        ),
        migrations.CreateModel(
            name="AgentPolicyProposal",
            fields=[
                ("id", models.BigAutoField(auto_created=True, primary_key=True, serialize=False, verbose_name="ID")),
                ("proposal_id", models.UUIDField(default=uuid.uuid4, editable=False, unique=True)),
                ("status", models.CharField(choices=[("pending", "Pending"), ("approved", "Approved"), ("rejected", "Rejected"), ("rolled_back", "Rolled Back")], db_index=True, default="pending", max_length=24)),
                ("window_start", models.DateTimeField()),
                ("window_end", models.DateTimeField()),
                ("minimum_comparable_runs", models.PositiveIntegerField(default=20)),
                ("sample_size", models.PositiveIntegerField(default=0)),
                ("base_policy_version", models.CharField(max_length=64)),
                ("proposed_policy_version", models.CharField(max_length=64, unique=True)),
                ("proposed_changes", models.JSONField(default=dict)),
                ("proposed_configuration", models.JSONField(default=dict)),
                ("evidence", models.JSONField(default=dict)),
                ("shadow_evaluation", models.JSONField(default=dict)),
                ("review_comment", models.CharField(blank=True, max_length=500)),
                ("created_at", models.DateTimeField(auto_now_add=True)),
                ("reviewed_at", models.DateTimeField(blank=True, null=True)),
                ("created_by", models.ForeignKey(blank=True, null=True, on_delete=django.db.models.deletion.SET_NULL, related_name="created_agent_policy_proposals", to=settings.AUTH_USER_MODEL)),
                ("reviewed_by", models.ForeignKey(blank=True, null=True, on_delete=django.db.models.deletion.SET_NULL, related_name="reviewed_agent_policy_proposals", to=settings.AUTH_USER_MODEL)),
            ],
            options={
                "db_table": "serversense_agent_policy_proposal",
                "ordering": ["-created_at"],
            },
        ),
        migrations.CreateModel(
            name="AgentPolicyVersion",
            fields=[
                ("id", models.BigAutoField(auto_created=True, primary_key=True, serialize=False, verbose_name="ID")),
                ("version", models.CharField(max_length=64, unique=True)),
                ("configuration", models.JSONField(default=dict)),
                ("is_active", models.BooleanField(db_index=True, default=False)),
                ("activated_at", models.DateTimeField(blank=True, null=True)),
                ("deactivated_at", models.DateTimeField(blank=True, null=True)),
                ("created_at", models.DateTimeField(auto_now_add=True)),
                ("activated_by", models.ForeignKey(blank=True, null=True, on_delete=django.db.models.deletion.SET_NULL, related_name="activated_agent_policy_versions", to=settings.AUTH_USER_MODEL)),
                ("proposal", models.OneToOneField(blank=True, null=True, on_delete=django.db.models.deletion.PROTECT, related_name="policy_version", to="nmon_monitor.agentpolicyproposal")),
            ],
            options={
                "db_table": "serversense_agent_policy_version",
                "ordering": ["-created_at"],
            },
        ),
        migrations.AddConstraint(
            model_name="agentperformancesnapshot",
            constraint=models.UniqueConstraint(fields=("window_start", "window_end", "metric", "action_id", "attempt"), name="unique_agent_performance_cohort"),
        ),
        migrations.AddIndex(
            model_name="agentperformancesnapshot",
            index=models.Index(fields=["metric", "action_id", "-window_end"], name="serversense_metric_de307b_idx"),
        ),
        migrations.AddIndex(
            model_name="agentpolicyproposal",
            index=models.Index(fields=["status", "-created_at"], name="serversense_status_a5e0b0_idx"),
        ),
        migrations.AddIndex(
            model_name="agentpolicyproposal",
            index=models.Index(fields=["window_start", "window_end"], name="serversense_window__b19c2c_idx"),
        ),
        migrations.AddConstraint(
            model_name="agentpolicyversion",
            constraint=models.UniqueConstraint(condition=models.Q(("is_active", True)), fields=("is_active",), name="single_active_agent_policy_version"),
        ),
    ]