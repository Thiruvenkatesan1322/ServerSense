import os, sys
os.environ.setdefault('DJANGO_SETTINGS_MODULE', 'nmon_project.settings')
sys.path.insert(0, '.')
import django
django.setup()

from nmon_monitor.views import calculate_trend_forecast, format_trend_forecast

t = calculate_trend_forecast('Sampleserver4')
if t is None:
    print("RESULT: None - no trend data!")
else:
    print("TREND DATA:")
    for k, v in t.items():
        print(f"  {k}: {v}")
    print("\nFORMATTED OUTPUT:")
    print(format_trend_forecast(t))
