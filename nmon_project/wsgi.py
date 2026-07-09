"""
WSGI config for NMON Performance Monitoring project.
"""

import os

from django.core.wsgi import get_wsgi_application

os.environ.setdefault('DJANGO_SETTINGS_MODULE', 'nmon_project.settings')

application = get_wsgi_application()
