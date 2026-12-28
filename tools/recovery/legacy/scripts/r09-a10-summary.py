"""Summarize the first and last workload rounds using journal and /proc observations."""
import re
from pathlib import Path
from statistics import median
import sys

log = (line for path in sys.argv[1:] for line in Path(path).read_text().splitlines())
samples = []
rounds = {}
current = None
for line in log:
    sample = re.match(r"sample ([\d.]+) MemAvailable:\s*(\d+) kB.*temp_mC \[(.*)\]", line)
    if sample:
        current = {"time": float(sample[1]), "mem": int(sample[2]),
                   "temp": [int(item) / 1000 for item in re.findall(r"\d+", sample[3])],
                   "processes": {}}
        samples.append(current)
    proc = re.match(r"^(\d+) pss_kib (\d+) cpu_user_system_ticks \['(\d+)', '(\d+)'\]", line)
    if proc and current:
        name = "es" if "Name:\\temulationstatio" in line else "ra"
        rss = re.search(r"VmRSS:\\t\s*(\d+)", line)
        current["processes"][name] = {
            "pid": int(proc[1]), "pss": int(proc[2]), "ticks": int(proc[3]) + int(proc[4]),
            "rss": int(rss[1]) if rss else None, "gpu": "/dev/fb" in line or "/dev/mali" in line,
        }
    start = re.search(r"A9 RA_START round=(\d+) t=([\d.]+)", line)
    if start:
        rounds.setdefault(int(start[1]), {})["begin"] = float(start[2])
    end = re.search(r"A9 RA_EXIT round=(\d+) t=([\d.]+) status=(\d+)", line)
    if end:
        rounds.setdefault(int(end[1]), {}).update(end=float(end[2]), status=int(end[3]))
    present = re.search(r"A9 ES_PRESENT after=(\d+) t=([\d.]+)", line)
    if present:
        rounds.setdefault(int(present[1]), {})["present"] = float(present[2])
    metric = re.search(r"Average monitor Hz: ([\d.]+) Hz\. \(([\d.]+) % frame time", line)
    if metric and rounds:
        rounds[max(rounds)]["monitor_hz"] = float(metric[1])
        rounds[max(rounds)]["frame_deviation_pct"] = float(metric[2])

for number, details in sorted(rounds.items()):
    if number == 0:
        continue
    print("round", number, details)
    if "end" in details and "present" in details:
        print("  es_return_s", round(details["present"] - details["end"], 3))
    if "begin" not in details or "end" not in details:
        if number != 1 or "end" not in details:
            continue
        observed = next((s["time"] for s in samples
                         if s["time"] < details["end"] and "ra" in s["processes"]), None)
        if observed is None:
            continue
        print("  first_ra_sample_s", observed)
    else:
        observed = details["begin"]
        if details.get("status") == 0 and details["end"] > observed:
            print("  workload_frames_per_wall_second", round(4200 / (details["end"] - observed), 3))
    stable = [s for s in samples if observed + 5 <= s["time"] <= details["end"] - 2
              and "ra" in s["processes"]]
    if not stable:
        continue
    print("  mem_available_kib_median", median(s["mem"] for s in stable))
    print("  max_temp_c", max((t for s in stable for t in s["temp"]), default=None))
    for role in ("es", "ra"):
        series = [(s["time"], s["processes"][role]) for s in stable if role in s["processes"]]
        if not series:
            print(" ", role, "not_observed")
            continue
        pss = median(p["pss"] for _, p in series)
        rss = [p["rss"] for _, p in series if p["rss"] is not None]
        first, last = series[0], series[-1]
        cpu = ((last[1]["ticks"] - first[1]["ticks"]) / (last[0] - first[0])
               if last[0] > first[0] and last[1]["pid"] == first[1]["pid"] else None)
        print(" ", role, "pss_kib_median", pss, "rss_kib_median", median(rss) if rss else None,
              "cpu_ticks_s", cpu, "gpu_fd", any(p["gpu"] for _, p in series))

if set(rounds) - {0} != {1, 2, 3, 4, 5} or any(
    rounds[number].get("status") != 0 or "present" not in rounds[number]
    for number in range(1, 6)
):
    raise SystemExit("INCOMPLETE: cinco rondas correctas no acreditadas")
