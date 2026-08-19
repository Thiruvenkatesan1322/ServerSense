from django.db import migrations, models


class Migration(migrations.Migration):
    dependencies = [
        ("nmon_monitor", "0003_ticketagentrun"),
    ]

    operations = [
        migrations.AlterField(
            model_name="ticketagentrun",
            name="status",
            field=models.CharField(
                choices=[
                    ("running", "Running"),
                    ("awaiting_approval", "Awaiting Approval"),
                    ("approved", "Approved"),
                    ("rejected", "Rejected"),
                    ("failed", "Failed"),
                    ("no_issue", "No Issue"),
                    ("resolved", "Resolved"),
                    ("escalated", "Escalated"),
                ],
                db_index=True,
                default="running",
                max_length=32,
            ),
        ),
    ]