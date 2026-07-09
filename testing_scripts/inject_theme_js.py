"""One-shot helper: inject theme.js into all main templates. Safe to re-run."""
import os
import re

FILES = [
    'analytics.html', 'arch.html', 'cpu_metrics.html', 'dashboard.html',
    'disk_metrics.html', 'home.html', 'memory_metrics.html', 'network_metrics.html',
]
BASE = os.path.join(os.path.dirname(__file__), '..', 'templates')

for f in FILES:
    p = os.path.join(BASE, f)
    if not os.path.exists(p):
        print('MISSING:', f)
        continue
    with open(p, 'r', encoding='utf-8') as fp:
        content = fp.read()
    if 'js/theme.js' in content:
        print('SKIP (has theme.js):', f)
        continue
    if 'tailwind.min.js' in content:
        new_content = re.sub(
            r'(<script[^>]*tailwind\.min\.js[^>]*></script>)',
            r'\1\n  <script src="{% static \'js/theme.js\' %}"></script>',
            content, count=1
        )
    else:
        new_content = re.sub(
            r'(</title>)',
            r'\1\n  {% load static %}\n  <script src="{% static \'js/theme.js\' %}"></script>',
            content, count=1
        )
    if new_content != content:
        with open(p, 'w', encoding='utf-8') as fp:
            fp.write(new_content)
        print('UPDATED:', f)
    else:
        print('NO MATCH:', f)
