import django
import os

os.environ.setdefault('DJANGO_SETTINGS_MODULE', 'nmon_project.settings')
django.setup()

from nmon_monitor.models import NmonCpuAnalytics
from django.db.models import Avg, F

print("="*60)
print("TESTING CPU FORMULA")
print("="*60)

# Show sample records
print("\nSample CPU records (first 5):")
for rec in NmonCpuAnalytics.objects.all()[:5]:
    total = rec.avg_user_pct + rec.avg_sys_pct + rec.avg_wait_pct
    print(f"  user={rec.avg_user_pct:.1f}% + sys={rec.avg_sys_pct:.1f}% + wait={rec.avg_wait_pct:.1f}% = TOTAL {total:.1f}%")

# Method 1: Backend formula (what we use)
result = NmonCpuAnalytics.objects.aggregate(
    avg_cpu=Avg(F('avg_user_pct') + F('avg_sys_pct') + F('avg_wait_pct'))
)
print(f"\n✅ Backend Formula: Avg(F('user') + F('sys') + F('wait'))")
print(f"   Result: {result['avg_cpu']:.2f}%")

# Method 2: Manual calculation (averaging each component separately)
manual = NmonCpuAnalytics.objects.aggregate(
    u=Avg('avg_user_pct'),
    s=Avg('avg_sys_pct'),
    w=Avg('avg_wait_pct')
)
manual_total = manual['u'] + manual['s'] + manual['w']
print(f"\n✅ Manual: Avg('user') + Avg('sys') + Avg('wait')")
print(f"   Avg(user)={manual['u']:.2f}% + Avg(sys)={manual['s']:.2f}% + Avg(wait)={manual['w']:.2f}%")
print(f"   Result: {manual_total:.2f}%")

# Compare
print(f"\n{'='*60}")
if abs(result['avg_cpu'] - manual_total) < 0.01:
    print("✓ BOTH METHODS GIVE THE SAME RESULT!")
    print("  This is because: Avg(A+B+C) = Avg(A) + Avg(B) + Avg(C)")
else:
    print("✗ DIFFERENT RESULTS - something is wrong!")

print(f"{'='*60}")
