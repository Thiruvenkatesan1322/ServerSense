import django
import os

os.environ.setdefault('DJANGO_SETTINGS_MODULE', 'nmon_project.settings')
django.setup()

from nmon_monitor.models import NmonCpuAnalytics

print("="*70)
print("MANUAL CPU CALCULATION EXAMPLE")
print("="*70)

# Get 10 sample records
records = list(NmonCpuAnalytics.objects.all()[:10])

print(f"\nShowing {len(records)} sample records:\n")
print(f"{'Hour':<5} {'User%':<8} {'System%':<8} {'Wait%':<8} {'Total CPU%':<12}")
print("-" * 70)

totals = []
for i, rec in enumerate(records, 1):
    total = rec.avg_user_pct + rec.avg_sys_pct + rec.avg_wait_pct
    totals.append(float(total))
    print(f"{i:<5} {rec.avg_user_pct:<8} {rec.avg_sys_pct:<8} {rec.avg_wait_pct:<8} {total:<12}")

print("\n" + "="*70)
print("MANUAL CALCULATION:")
print("="*70)

print(f"\nStep 1: Sum all totals")
sum_totals = sum(totals)
print(f"  {' + '.join([f'{t:.1f}' for t in totals])} = {sum_totals:.2f}")

print(f"\nStep 2: Divide by number of hours")
manual_avg = sum_totals / len(totals)
print(f"  {sum_totals:.2f} / {len(totals)} = {manual_avg:.2f}%")

print("\n" + "="*70)
print(f"✅ MANUAL RESULT: {manual_avg:.2f}%")
print("="*70)

# Compare with database query
from django.db.models import Avg, F
db_result = NmonCpuAnalytics.objects.filter(
    pk__in=[rec.pk for rec in records]
).aggregate(
    avg_cpu=Avg(F('avg_user_pct') + F('avg_sys_pct') + F('avg_wait_pct'))
)

print(f"✅ DATABASE RESULT: {db_result['avg_cpu']:.2f}%")
print(f"✅ MATCH: {abs(manual_avg - float(db_result['avg_cpu'])) < 0.01}")
print("="*70)
