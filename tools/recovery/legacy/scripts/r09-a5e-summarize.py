"""Extract pacing and resource ranges from the NG matrix log."""
from collections import defaultdict
import re
import sys
from pathlib import Path

cases = defaultdict(list)
pss = defaultdict(list)
active = None
for line in Path(sys.argv[1]).read_text().splitlines():
    if line.startswith("BEGIN "):
        active = line.split()[1]
    if line.startswith("RESULT "):
        entries = dict(part.split("=", 1) for part in line.split()[1:])
        cases[entries["mode"]].append(entries)
    match = re.search(r"Pss:\s+(\d+) kB", line)
    if active and match and line.startswith("SAMPLE "):
        pss[active].append(int(match[1]))
for mode in "abdc":
    rows = cases[mode]
    if not rows:
        continue
    for name in ("fps", "frame_p50", "frame_p95", "frame_p99", "swap_p50", "swap_p95", "swap_p99"):
        values = [float(row[name]) for row in rows]
        print(mode, name, len(values), min(values), max(values))
    if pss[mode]:
        print(mode, "pss_kib", len(pss[mode]), min(pss[mode]), max(pss[mode]))
for mode in "ad":
    values = [float(row["fps"]) for row in cases[mode]]
    if len(values) != 5 or any(not 47.5 <= value <= 52.5 for value in values):
        raise SystemExit(f"BLOCKED: caso {mode} no acredita cinco rondas dentro del ±5 % del modo 1080p50")
print("PASS: A y D dentro del ±5 % del refresco de 50 Hz")
