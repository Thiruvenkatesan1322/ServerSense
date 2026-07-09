from django.apps import AppConfig


class NmonMonitorConfig(AppConfig):
    default_auto_field = 'django.db.models.BigAutoField'
    name = 'nmon_monitor'
    verbose_name = 'NMON Performance Monitor'

    def ready(self):
        # Connect signals (auto-create UserProfile + UserPreference on User create)
        from . import signals  # noqa: F401

