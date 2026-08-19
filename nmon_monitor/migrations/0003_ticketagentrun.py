import django.db.models.deletion
from django.conf import settings
from django.db import migrations, models


class Migration(migrations.Migration):

    dependencies = [
        migrations.swappable_dependency(settings.AUTH_USER_MODEL),
        ('nmon_monitor', '0002_operatorfeedback'),
    ]

    operations = [
        migrations.CreateModel(
            name='TicketAgentRun',
            fields=[
                ('id', models.BigAutoField(auto_created=True, primary_key=True, serialize=False, verbose_name='ID')),
                ('run_id', models.CharField(db_index=True, max_length=64, unique=True)),
                ('ticket_text', models.TextField()),
                ('status', models.CharField(choices=[
                    ('running', 'Running'),
                    ('awaiting_approval', 'Awaiting Approval'),
                    ('approved', 'Approved'),
                    ('rejected', 'Rejected'),
                    ('failed', 'Failed'),
                ], db_index=True, default='running', max_length=32)),
                ('state', models.JSONField(blank=True, default=dict)),
                ('proposed_action', models.JSONField(blank=True, default=dict)),
                ('decision_comment', models.CharField(blank=True, max_length=500)),
                ('decided_at', models.DateTimeField(blank=True, null=True)),
                ('created_at', models.DateTimeField(auto_now_add=True)),
                ('updated_at', models.DateTimeField(auto_now=True)),
                ('decided_by', models.ForeignKey(blank=True, null=True, on_delete=django.db.models.deletion.SET_NULL, related_name='ticket_agent_decisions', to=settings.AUTH_USER_MODEL)),
                ('session', models.ForeignKey(blank=True, null=True, on_delete=django.db.models.deletion.SET_NULL, related_name='ticket_agent_runs', to='nmon_monitor.chatsession')),
                ('user', models.ForeignKey(on_delete=django.db.models.deletion.CASCADE, related_name='ticket_agent_runs', to=settings.AUTH_USER_MODEL)),
            ],
            options={
                'db_table': 'serversense_ticket_agent_run',
                'ordering': ['-created_at'],
                'indexes': [
                    models.Index(fields=['user', '-created_at'], name='serversense_agent_user_idx'),
                    models.Index(fields=['status', '-updated_at'], name='serversense_agent_status_idx'),
                ],
            },
        ),
    ]