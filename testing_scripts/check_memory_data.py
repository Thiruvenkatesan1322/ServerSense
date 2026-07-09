import django
import os

os.environ.setdefault('DJANGO_SETTINGS_MODULE', 'nmon_project.settings')
django.setup()

from nmon_monitor.models import NmonMemoryAnalytics
from django.db.models import Count, Min, Max
from datetime import datetime
from django.utils import timezone

# Check Server4 memory data
stats = NmonMemoryAnalytics.objects.filter(hostname='Sampleserver4').aggregate(
    total=Count('time'),
    min_date=Min('time'),
    max_date=Max('time')
)

print(f"Server4 Memory Records: {stats['total']}")
print(f"Date Range: {stats['min_date']} to {stats['max_date']}")

# Check specific date range Jan 4-12
jan4_12 = NmonMemoryAnalytics.objects.filter(
    hostname='Sampleserver4',
    time__gte='2026-01-04',
    time__lte='2026-01-12 23:59:59'
).count()

print(f"\nRecords for Jan 4-12: {jan4_12}")

# Check Jan 4-10 only
jan4_10 = NmonMemoryAnalytics.objects.filter(
    hostname='Sampleserver4',
    time__gte='2026-01-04',
    time__lte='2026-01-10 23:59:59'
).count()

print(f"Records for Jan 4-10: {jan4_10}")

# Calculate expected rows
print(f"\nExpected for 7 days (Jan 4-10) at hourly: 7 * 24 = 168 rows")
print(f"Expected for 9 days (Jan 4-12) at hourly: 9 * 24 = 216 rows")
print(f"\nActual shows 10,080 which is: 10080/24 = {10080/24} hours = {10080/24/24:.1f} days")
