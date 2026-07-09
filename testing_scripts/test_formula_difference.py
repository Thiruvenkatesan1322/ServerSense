import django
import os

os.environ.setdefault('DJANGO_SETTINGS_MODULE', 'nmon_project.settings')
django.setup()

from nmon_monitor.models import NmonCpuAnalytics
from django.db.models import Avg, F

print("="*60)
print("FORMULA COMPARISON")
print("="*60)

# What the formula ACTUALLY does:
# AVG(user + sys + wait)
result1 = NmonCpuAnalytics.objects.aggregate(
    avg_cpu=Avg(F('avg_user_pct') + F('avg_sys_pct') + F('avg_wait_pct'))
)
print("\n✅ ACTUAL FORMULA: AVG(user + sys + wait)")
print("   Meaning: Add the 3 values for EACH record, then average those totals")
print(f"   Result: {result1['avg_cpu']:.2f}%")

# What you THINK it means:
# (AVG(user) + AVG(sys) + AVG(wait)) / 3
manual = NmonCpuAnalytics.objects.aggregate(
    u=Avg('avg_user_pct'),
    s=Avg('avg_sys_pct'),
    w=Avg('avg_wait_pct')
)
wrong_result = (manual['u'] + manual['s'] + manual['w']) / 3
print(f"\n❌ WHAT YOU THINK: (AVG(user) + AVG(sys) + AVG(wait)) / 3")
print(f"   ({manual['u']:.2f}% + {manual['s']:.2f}% + {manual['w']:.2f}%) / 3")
print(f"   Result: {wrong_result:.2f}%")

print("\n" + "="*60)
print("EXAMPLE WITH 3 RECORDS:")
print("="*60)
records = list(NmonCpuAnalytics.objects.all()[:3])
print("\nRecord 1: user=6.6%, sys=19.4%, wait=0.0%  → Total=26.0%")
print("Record 2: user=6.2%, sys=23.6%, wait=0.0%  → Total=29.8%")
print("Record 3: user=4.4%, sys=19.5%, wait=0.3%  → Total=24.2%")

print("\n✅ CORRECT: AVG(26.0 + 29.8 + 24.2) = AVG(80.0) = 26.67%")
print("   This is the average TOTAL CPU usage")

print("\n❌ WRONG: (AVG(6.6,6.2,4.4) + AVG(19.4,23.6,19.5) + AVG(0,0,0.3)) / 3")
print("         = (5.73 + 20.83 + 0.10) / 3 = 8.89%")
print("   This divides by 3 which makes no sense!")

print("\n" + "="*60)
print("WHY DIVIDING BY 3 IS WRONG:")
print("CPU components are PARTS of total CPU, not separate metrics!")
print("user + sys + wait = TOTAL CPU USAGE (not 3 separate things)")
print("="*60)
