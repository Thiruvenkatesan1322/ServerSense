"""Test: check why 'what is the cpu of server3 on jan3' is getting blocked."""
from guardrails import check_input

tests = [
    "what is the cpu of server3 on jan3",
    "show me CPU usage",
    "what is the memory of server1",
    "any alerts?",
    "hello",
]
for q in tests:
    is_safe, msg = check_input(q)
    state = "ALLOWED" if is_safe else "BLOCKED"
    print(f"{state:7s} | {q}")
