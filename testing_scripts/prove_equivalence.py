print("="*70)
print("PROVING: AVG(A+B+C) = AVG(A) + AVG(B) + AVG(C)")
print("="*70)

# Example data
data = [
    {"user": 20, "sys": 15, "wait": 5},
    {"user": 25, "sys": 10, "wait": 3},
    {"user": 30, "sys": 12, "wait": 4},
]

print("\nSample Data:")
for i, d in enumerate(data, 1):
    print(f"  Hour {i}: user={d['user']}%, sys={d['sys']}%, wait={d['wait']}%")

print("\n" + "="*70)
print("METHOD 1: AVG(user + sys + wait)")
print("="*70)

totals = [d['user'] + d['sys'] + d['wait'] for d in data]
print(f"\nStep 1: Calculate totals for each hour")
for i, total in enumerate(totals, 1):
    print(f"  Hour {i}: {data[i-1]['user']} + {data[i-1]['sys']} + {data[i-1]['wait']} = {total}%")

avg_method1 = sum(totals) / len(totals)
print(f"\nStep 2: Average the totals")
print(f"  ({' + '.join(map(str, totals))}) / {len(totals)} = {avg_method1:.2f}%")

print("\n" + "="*70)
print("METHOD 2: AVG(user) + AVG(sys) + AVG(wait)")
print("="*70)

avg_user = sum(d['user'] for d in data) / len(data)
avg_sys = sum(d['sys'] for d in data) / len(data)
avg_wait = sum(d['wait'] for d in data) / len(data)

print(f"\nStep 1: Average each component separately")
print(f"  AVG(user) = ({' + '.join(str(d['user']) for d in data)}) / {len(data)} = {avg_user:.2f}%")
print(f"  AVG(sys)  = ({' + '.join(str(d['sys']) for d in data)}) / {len(data)} = {avg_sys:.2f}%")
print(f"  AVG(wait) = ({' + '.join(str(d['wait']) for d in data)}) / {len(data)} = {avg_wait:.2f}%")

avg_method2 = avg_user + avg_sys + avg_wait
print(f"\nStep 2: Add the averages")
print(f"  {avg_user:.2f} + {avg_sys:.2f} + {avg_wait:.2f} = {avg_method2:.2f}%")

print("\n" + "="*70)
print("RESULT:")
print("="*70)
print(f"Method 1 (our formula): {avg_method1:.2f}%")
print(f"Method 2 (3 averages):  {avg_method2:.2f}%")
print(f"\n✅ THEY ARE THE SAME!")
print("="*70)

print("\nWHY THEY'RE EQUIVALENT:")
print("  AVG(A+B+C) = (sum(A) + sum(B) + sum(C)) / n")
print("  AVG(A) + AVG(B) + AVG(C) = sum(A)/n + sum(B)/n + sum(C)/n")
print("                            = (sum(A) + sum(B) + sum(C)) / n")
print("\n  Both expand to the same mathematical expression!")
print("="*70)
