from django.db import migrations, models


class Migration(migrations.Migration):
    dependencies = [
        ("nmon_monitor", "0005_agent_learning_loop"),
    ]

    operations = [
        migrations.AddField(
            model_name="agentpolicyproposal",
            name="confidence_pct",
            field=models.FloatField(default=0.0),
        ),
    ]