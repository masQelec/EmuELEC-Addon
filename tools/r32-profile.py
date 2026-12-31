#!/usr/bin/env python3
"""Read-only CPU sampling on MASTER; percentages are relative to one core."""
import argparse
import json
import os
from pathlib import Path
import statistics
import subprocess
import time


def sample(pid):
    fields = Path("/proc/{}/stat".format(pid)).read_text().rsplit(")", 1)[1].split()
    return int(fields[19]), int(fields[11]) + int(fields[12]), int(fields[13]) + int(fields[14])


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--seconds", type=int, default=60)
    parser.add_argument("--interval", type=float, default=1)
    args = parser.parse_args()
    if not 10 <= args.seconds <= 1800 or not 0.25 <= args.interval <= 5:
        parser.error("seconds: 10–1800; interval: 0.25–5")
    pid = int(subprocess.check_output(
        ["systemctl", "show", "-p", "MainPID", "--value", "masqelec-retro-supervisor.service"],
        text=True).strip())
    if pid <= 0:
        raise SystemExit("Supervisor not running")
    hz = os.sysconf("SC_CLK_TCK")
    started = time.monotonic()
    previous_at, previous = started, sample(pid)
    own, total = [], []
    while time.monotonic() - started < args.seconds:
        time.sleep(args.interval)
        current_at, current = time.monotonic(), sample(pid)
        if current[0] != previous[0]:
            raise SystemExit("Supervisor changed during measurement")
        factor = 100 / (hz * (current_at - previous_at))
        own.append((current[1] - previous[1]) * factor)
        total.append((current[1] - previous[1] + current[2] - previous[2]) * factor)
        previous_at, previous = current_at, current
    def stats(values):
        return {"mean": round(statistics.mean(values), 2),
                "median": round(statistics.median(values), 2),
                "peak": round(max(values), 2)}
    print(json.dumps({"pid": pid, "samples": len(own), "seconds": round(previous_at-started, 2),
                      "one_core_percent": stats(own),
                      "including_reaped_children_percent": stats(total)}, sort_keys=True))


if __name__ == "__main__":
    main()
