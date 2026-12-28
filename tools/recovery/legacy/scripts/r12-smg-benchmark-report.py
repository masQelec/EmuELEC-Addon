#!/usr/bin/env python3
"""Compare marked gameplay separately from presentation before gameplay."""
import csv
import importlib.util
import json
from pathlib import Path
import re
import sys

lab = Path(__file__).resolve().parents[1]
spec = importlib.util.spec_from_file_location("smg_frames", lab / "build/r12-smg-opt/frame-summary.py")
frames = importlib.util.module_from_spec(spec)
spec.loader.exec_module(frames)
cases = ("50-1", "60-1", "50-2", "60-2", "50-3", "60-3")


def rows(path):
    if not path.is_file():
        return []
    return [json.loads(row) for row in path.read_text().splitlines() if row.startswith("{")]


def summary(stamps):
    result = frames.window(stamps)
    if result is None:
        return None
    diff = [b-a for a,b in zip(stamps, stamps[1:])]
    result["over_33_33ms"] = sum(d > 33_330_000 for d in diff)
    result["over_50ms"] = sum(d > 50_000_000 for d in diff)
    return result


def compare(folder):
    journal = rows(folder / "journal.jsonl")
    starts, finishes, underruns = {}, {}, []
    for row in journal:
        message = row.get("MESSAGE", "")
        if not isinstance(message, str):
            continue
        if entry := re.fullmatch(r"TRIAL_BEGIN (\S+) (\d+) (\S+)", message):
            starts[entry[1]] = (int(entry[2]), entry[3])
        if entry := re.fullmatch(r"GAMEPLAY_COMPLETE (\S+) (\d+) (\d+)", message):
            finishes[entry[1]] = (int(entry[2]), int(entry[3]))
        if "(snd_pcm_recover) underrun occurred" in message:
            underruns.append(int(row["__MONOTONIC_TIMESTAMP"]) * 1000)
    result = {}
    for case in cases:
        trace = folder / f"{case}.csv"
        if case not in starts or not trace.is_file():
            continue
        with trace.open(newline="") as stream:
            stamps = [int(x["monotonic_completion_ns"]) for x in csv.DictReader(stream)
                      if (x["monotonic_completion_ns"] or "").isdecimal()]
        start, hdmi = starts[case]
        samples = rows(folder / f"{case}.jsonl")
        markers = rows(folder / f"{case}.phases.jsonl")
        end = stamps[-1] if stamps else start
        ranges = [("launch", start)] + [(r["phase"], r["ns"]) for r in markers]
        ranges.append(("end", finishes.get(case, (None, end))[1]))
        phases = {}
        for (phase, first), (_, last) in zip(ranges, ranges[1:]):
            if phase == "gameplay" and case not in finishes:
                continue
            present = summary([t for t in stamps if first <= t < last])
            temperature = {}
            memory = []
            for sample in samples:
                if not first <= sample["time_ns"] < last:
                    continue
                for zone, raw in sample["thermal_millic"].items():
                    if raw and raw.isdecimal():
                        temperature[zone] = max(temperature.get(zone, 0), int(raw)/1000)
                data = [proc for proc in sample["processes"] if proc["service"] == "masqelec-retro-frontend.service"]
                if data and all("Pss" in proc for proc in data):
                    memory.append(sum(int(proc["Pss"].split()[0]) for proc in data)/1024)
            phases[phase] = {"duration_seconds": round((last-first)/1e9, 3),
                             "presentation": present, "PSs_peak_MiB": max(memory, default=None),
                             "temperature_peak_C": temperature,
                             "alsa_underruns": sum(first <= t < last for t in underruns)}
        result[case] = {"hdmi": hdmi, "phases": phases, "unclassified_session": summary(stamps),
                        "simulation_hz_measured": None,
                        "gameplay_window_completed": case in finishes,
                        "strict_scene_markers": {"menu", "loading", "gameplay"} <= {r["phase"] for r in markers}}
    return result


if __name__ == "__main__":
    print(json.dumps(compare(Path(sys.argv[1])), indent=2))
