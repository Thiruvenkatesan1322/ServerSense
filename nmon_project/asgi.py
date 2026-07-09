"""
ASGI config for NMON Performance Monitoring project.
"""

import os

from django.core.asgi import get_asgi_application

os.environ.setdefault('DJANGO_SETTINGS_MODULE', 'nmon_project.settings')

application = get_asgi_application()
