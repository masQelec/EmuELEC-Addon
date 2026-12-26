#!/usr/bin/env python3
"""Read-only, bounded sampling of an operator-started EmuELEC N64 session."""
import argparse
import json
import os
from pathlib import Path
import statistics
import stat
import time

PROC = Path("/proc")
SYS = Path("/sys")
GROUPS = {"/system.slice/masqelec-retro-frontend.service",
          "/system.slice/masqelec-retro-game.service"}
CORE = "mupen64plus_next_libretro.so"
OPTION_KEYS = {
    "mupen64plus-ThreadedRenderer", "mupen64plus-43screensize",
    "mupen64plus-169screensize", "mupen64plus-EnableNativeResFactor",
    "mupen64plus-HybridFilter", "mupen64plus-aspect",
    "mupen64plus-cpucore", "mupen64plus-rsp-plugin", "mupen64plus-rdp-plugin",
}


def read(path, limit=65536):
    try:
        with path.open("r", encoding="utf-8", errors="replace") as stream:
            return stream.read(limit).strip()
    except OSError:
        return None


def stat_row(raw):
    """Linux /proc/PID/stat: comm can contain spaces and parentheses."""
    try:
        left, right = raw.rsplit(")", 1)
        pid, name = left.split(" (", 1)
        fields = right.split()
        return {"pid": int(pid), "name": name, "start": int(fields[19]),
                "ticks": int(fields[11]) + int(fields[12]),
                "rss_pages": int(fields[21])}
    except (AttributeError, ValueError, IndexError):
        return None


def cpu_rows(raw):
    result = {}
    for line in (raw or "").splitlines():
        fields = line.split()
        if not fields:
            continue
        key, *values = fields
        if not (key == "cpu" or key.startswith("cpu") and key[3:].isdigit()):
            continue
        if len(values) >= 8:
            counters = list(map(int, values[:8]))
            # guest/guest_nice, if present, are already in user/nice.
            result[key] = (sum(counters), counters[3] + counters[4])
    return result


def numeric(raw):
    try:
        return int(raw)
    except (ValueError, TypeError):
        return None


def emulator(proc=PROC):
    candidates = []
    for path in proc.iterdir():
        if not path.name.isdecimal() or read(path / "comm", 128) != "retroarch":
            continue
        groups = read(path / "cgroup") or ""
        if not GROUPS.intersection(line.rsplit(":", 1)[-1] for line in groups.splitlines()):
            continue
        args = (read(path / "cmdline") or "").split("\0")
        try:
            if Path(args[args.index("-L") + 1]).name != CORE:
                continue
        except (ValueError, IndexError):
            continue
        # A command-line argument alone does not establish a loaded core.
        if not any(row.partition("/")[2].endswith("/" + CORE)
                   for row in (read(path / "maps", 2 * 1024 * 1024) or "").splitlines()):
            continue
        row = stat_row(read(path / "stat"))
        if row:
            candidates.append((path, row["start"]))
    if len(candidates) != 1:
        raise RuntimeError("Expected exactly one active EmuELEC N64 process with loaded core")
    return candidates[0]


def options_snapshot(path):
    # This file seeds the core options; RetroArch may prefer a .opt override.
    # Do not infer the effective renderer from this file; confirm in its menu.
    result = {}
    try:
        fd = os.open(path / "cwd" / "retroarch-core-options.cfg",
                     os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK)
        with os.fdopen(fd, "r", encoding="utf-8", errors="replace") as stream:
            info = os.fstat(stream.fileno())
            if not stat.S_ISREG(info.st_mode) or info.st_size > 65536:
                return result
            raw = stream.read(65536)
    except OSError:
        return result
    for line in raw.splitlines():
        key, sep, value = line.partition("=")
        key = key.strip()
        if sep and key in OPTION_KEYS:
            result[key] = value.strip().strip('"')[:80]
    return result


def sensors(sys=SYS):
    result = {"cpu_khz": {}, "thermal_raw": {}, "gpu_raw": {}}
    for path in sorted((sys / "devices/system/cpu").glob("cpu[0-9]*/cpufreq/scaling_cur_freq")):
        rate = numeric(read(path, 128))
        if rate is not None:
            result["cpu_khz"][path.parents[1].name] = rate
    for zone in sorted((sys / "class/thermal").glob("thermal_zone*")):
        value = numeric(read(zone / "temp", 128))
        if value is not None:
            name = read(zone / "type", 128) or zone.name
            result["thermal_raw"][zone.name + ":" + name] = value
    nodes = [sys / "class/mpgpu"]
    nodes.extend(path for path in sorted((sys / "class/devfreq").glob("*"))
                 if "gpu" in path.name.lower() or "mali" in path.name.lower())
    for node in nodes:
        for field in ("cur_freq", "max_freq", "utilization", "usage", "load", "busy_time", "total_time"):
            value = read(node / field, 128)
            if value is not None:
                result["gpu_raw"][node.name + "/" + field] = value
    return result


def capture(path, start, proc=PROC, sys=SYS):
    row = stat_row(read(path / "stat"))
    if not row or row["start"] != start:
        raise RuntimeError("N64 process exited or changed")
    threads = {}
    for task in (path / "task").iterdir():
        info = stat_row(read(task / "stat"))
        if info:
            threads[info["pid"]] = info
    result = {"time": time.monotonic(), "process": row, "threads": threads,
              "cpu": cpu_rows(read(proc / "stat")), "sensors": sensors(sys)}
    # Reject a PID reuse/process exit during collection.
    current = stat_row(read(path / "stat"))
    if not current or current["start"] != start:
        raise RuntimeError("N64 process exited during sampling")
    return result


def interval(before, after, hz, page_size):
    seconds = after["time"] - before["time"]
    if seconds <= 0 or before["process"]["start"] != after["process"]["start"]:
        raise RuntimeError("Invalid sample interval")
    tick_delta = after["process"]["ticks"] - before["process"]["ticks"]
    if tick_delta < 0:
        raise RuntimeError("N64 CPU counter regressed")
    scale = 100 / (seconds * hz)
    busy = {}
    for key, (total, idle) in after["cpu"].items():
        if key in before["cpu"]:
            old_total, old_idle = before["cpu"][key]
            dt, di = total - old_total, idle - old_idle
            if dt > 0 and 0 <= di <= dt:
                busy[key] = round(100 * (dt - di) / dt, 2)
    threads = []
    for tid, info in after["threads"].items():
        old = before["threads"].get(tid)
        if old is not None and old["start"] == info["start"] and old["ticks"] <= info["ticks"]:
            threads.append({"tid": tid, "start": info["start"], "name": info["name"],
                            "cpu_pct_one_core": round((info["ticks"] - old["ticks"]) * scale, 2)})
    return {"seconds": round(seconds, 3), "cpu_pct_one_core": round(tick_delta * scale, 2),
            "system_cpu_busy_pct": busy, "threads": threads,
            "rss_mib": round(after["process"]["rss_pages"] * page_size / 1048576, 2),
            **after["sensors"]}


def summarize(rows):
    def stats(values):
        return {"mean": round(statistics.mean(values), 2), "min": min(values), "max": max(values)}
    groups = {}
    for row in rows:
        for thread in row["threads"]:
            item = groups.setdefault((thread["tid"], thread["start"]), (thread["name"], []))
            item[1].append(thread["cpu_pct_one_core"])
    hot = sorted(({"tid": tid, "name": name, "sample_count": len(values), **stats(values)}
                  for (tid, _), (name, values) in groups.items()),
                 key=lambda row: row["mean"], reverse=True)[:8]
    ranges = {}
    for field in ("system_cpu_busy_pct", "cpu_khz", "thermal_raw"):
        values = {}
        for row in rows:
            for key, value in row[field].items():
                values.setdefault(key, []).append(value)
        ranges[field] = {key: stats(v) for key, v in values.items()}
    gpu = {}
    for row in rows:
        for key, value in row["gpu_raw"].items():
            gpu.setdefault(key, set()).add(value)
    return {"samples": len(rows), "seconds": round(sum(row["seconds"] for row in rows), 2),
            "cpu_pct_one_core": stats([r["cpu_pct_one_core"] for r in rows]),
            "rss_mib": stats([r["rss_mib"] for r in rows]), "hot_threads": hot,
            **ranges, "gpu_raw_observed": {key: sorted(v)[:20] for key, v in gpu.items()}}


def emit(event, data):
    print(json.dumps({"event": event, **data}, sort_keys=True), flush=True)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--label", choices=("single", "threaded"), required=True,
                        help="Operator-confirmed mode, not automatically verified")
    parser.add_argument("--seconds", type=int, default=60, choices=range(15, 121),
                        metavar="15..120")
    args = parser.parse_args()
    try:
        path, start = emulator()
        emit("start", {"label": args.label, "pid": int(path.name),
                       "hdmi": read(SYS / "class/display/mode", 128),
                       "seed_options_not_effective_proof": options_snapshot(path)})
        hz, page_size = os.sysconf("SC_CLK_TCK"), os.sysconf("SC_PAGE_SIZE")
        previous = capture(path, start)
        rows = []
        next_sample = time.monotonic() + 1
        for _ in range(args.seconds):
            time.sleep(max(0, next_sample - time.monotonic()))
            current = capture(path, start)
            detail = interval(previous, current, hz, page_size)
            emit("sample", detail)
            rows.append(detail)
            previous = current
            next_sample += 1
        emit("complete", {"label": args.label, "hdmi": read(SYS / "class/display/mode", 128),
                          **summarize(rows)})
    except (RuntimeError, OSError, ValueError) as error:
        emit("incomplete", {"reason": str(error)})
        return 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
