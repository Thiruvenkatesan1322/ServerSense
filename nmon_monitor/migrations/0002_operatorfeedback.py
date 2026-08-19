import django.db.models.deletion
from django.conf import settings
from django.db import migrations, models


class Migration(migrations.Migration):

    dependencies = [
        migrations.swappable_dependency(settings.AUTH_USER_MODEL),
        ('nmon_monitor', '0001_initial'),
    ]

    operations = [
        migrations.CreateModel(
            name='OperatorFeedback',
            fields=[
                ('id', models.BigAutoField(auto_created=True, primary_key=True, serialize=False, verbose_name='ID')),
                ('rating', models.CharField(choices=[
                    ('helpful', 'Helpful'), ('not_helpful', 'Not Helpful'),
                    ('correct_incident', 'Correct Incident'), ('wrong_match', 'Wrong Match'),
                    ('resolution_worked', 'Resolution Worked'),
                    ('resolution_failed', 'Resolution Failed'),
                ], max_length=32)),
                ('comment', models.CharField(blank=True, max_length=500)),
                ('context', models.JSONField(blank=True, default=dict, help_text='Retrieved vector ids, incident type, playbook, server, and metric context.')),
                ('created_at', models.DateTimeField(auto_now_add=True, db_index=True)),
                ('message', models.ForeignKey(blank=True, null=True, on_delete=django.db.models.deletion.CASCADE, related_name='operator_feedback', to='nmon_monitor.chatmessage')),
                ('user', models.ForeignKey(on_delete=django.db.models.deletion.CASCADE, related_name='operator_feedback', to=settings.AUTH_USER_MODEL)),
            ],
            options={
                'db_table': 'serversense_operator_feedback',
                'ordering': ['-created_at'],
                'indexes': [
                    models.Index(fields=['rating', '-created_at'], name='serversense_rating_fe7942_idx'),
                    models.Index(fields=['user', '-created_at'], name='serversense_user_id_82794a_idx'),
                ],
            },
        ),
    ]