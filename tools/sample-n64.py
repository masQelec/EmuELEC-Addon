#!/usr/bin/env python3
"""Read-only, bounded physical sampling of EmuELEC N64 and Galaxy sessions."""
import argparse
import hashlib
import re
import subprocess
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
        raise RuntimeError("Game process exited or changed")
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
        raise RuntimeError("Game process exited during sampling")
    return result


def interval(before, after, hz, page_size):
    seconds = after["time"] - before["time"]
    if seconds <= 0 or before["process"]["start"] != after["process"]["start"]:
        raise RuntimeError("Invalid sample interval")
    tick_delta = after["process"]["ticks"] - before["process"]["ticks"]
    if tick_delta < 0:
        raise RuntimeError("Game CPU counter regressed")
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


GALAXY_GROUP = "/system.slice/masqelec-retro-game.service"
GALAXY_SHA256 = "50d70cc8d3a9588b24475bb102485960160b1712bffa28131f8e4d90760394bf"
GALAXY_MAP = re.compile(r"/run/masqelec-native-[0-9a-f]{16}/galaxy\.aarch64")
PROTECTED_MOUNTS = {
    "/storage/.mnt/cloud/1", "/storage/.mnt/cloud/2", "/storage/.mnt/cloud/3",
    "/storage/.mnt/tvshows/1", "/storage/.mnt/tvshows/2",
    "/storage/.mnt/videos/1", "/storage/.mnt/videos/2", "/storage/emulators",
}


def galaxy_mapping(raw):
    """Report one exact projected executable, not the private ld.so."""
    mappings = set()
    for line in (raw or "").splitlines():
        fields = line.split(None, 5)
        if len(fields) != 6 or not GALAXY_MAP.fullmatch(fields[5]):
            continue
        try:
            major, minor = (int(value, 16) for value in fields[3].split(":"))
            inode = int(fields[4])
            if inode <= 0:
                raise ValueError("Invalid mapped inode")
        except ValueError:
            raise RuntimeError("Invalid Galaxy mapping identity")
        mappings.add((fields[5], major, minor, inode))
    if len(mappings) > 1:
        raise RuntimeError("Ambiguous Galaxy executable mapping")
    return next(iter(mappings), None)


def galaxy_process(proc=PROC):
    candidates = []
    for path in proc.iterdir():
        if not path.name.isdecimal():
            continue
        groups = read(path / "cgroup") or ""
        if GALAXY_GROUP not in {line.rsplit(":", 1)[-1] for line in groups.splitlines()}:
            continue
        mapping = galaxy_mapping(read(path / "maps", 2 * 1024 * 1024))
        row = stat_row(read(path / "stat"))
        if mapping is not None and row:
            candidates.append((path, row["start"], mapping))
    if len(candidates) > 1:
        raise RuntimeError("Multiple Galaxy game processes")
    return candidates[0] if candidates else None


def galaxy_digest(path, start, mapping):
    name, major, minor, inode = mapping
    # The kernel's /proc/PID/root supplies the game's own mount namespace.
    # Check the mapped inode before and after the read; never hash ld.so.
    fd = os.open(path / "root" / name.lstrip("/"), os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK)
    with os.fdopen(fd, "rb") as stream:
        before = os.fstat(stream.fileno())
        if (not stat.S_ISREG(before.st_mode) or
                (os.major(before.st_dev), os.minor(before.st_dev), before.st_ino) != (major, minor, inode) or
                not 0 < before.st_size <= 64 * 1024 * 1024):
            raise RuntimeError("Galaxy mapped inode is not verified")
        sha = hashlib.file_digest(stream, "sha256").hexdigest()
        after = os.fstat(stream.fileno())
    row = stat_row(read(path / "stat"))
    if (not row or row["start"] != start or galaxy_mapping(read(path / "maps", 2 * 1024 * 1024)) != mapping
            or (before.st_size, before.st_mtime_ns, before.st_ctime_ns) !=
            (after.st_size, after.st_mtime_ns, after.st_ctime_ns)):
        raise RuntimeError("Galaxy changed while verifying executable")
    if sha != GALAXY_SHA256:
        raise RuntimeError("Unexpected Galaxy executable SHA256")
    return sha


def counters(raw, allowed):
    result = {}
    for line in (raw or "").splitlines():
        key, sep, value = line.partition(":")
        if sep and key in allowed:
            count = numeric(value.strip())
            if count is not None and count >= 0:
                result[key] = count
    return result


def net_counters(raw):
    result = {}
    for line in (raw or "").splitlines():
        key, sep, value = line.partition(":")
        if not sep or key.strip() == "lo":
            continue
        fields = value.split()
        if len(fields) >= 16:
            rx, tx = numeric(fields[0]), numeric(fields[8])
            if rx is not None and tx is not None and rx >= 0 and tx >= 0:
                result[key.strip()] = {"rx_bytes": rx, "tx_bytes": tx}
    return result


def iowait_counter(raw):
    for line in (raw or "").splitlines():
        fields = line.split()
        if fields and fields[0] == "cpu" and len(fields) >= 9:
            try:
                values = list(map(int, fields[1:9]))
                return {"total": sum(values), "iowait": values[4]}
            except ValueError:
                return None
    return None


def galaxy_capture(path, start, mapping, proc=PROC, sys=SYS):
    result = capture(path, start, proc, sys)
    if galaxy_mapping(read(path / "maps", 2 * 1024 * 1024)) != mapping:
        raise RuntimeError("Galaxy mapping changed")
    result["io"] = counters(read(path / "io"), {"rchar", "syscr", "read_bytes", "write_bytes"})
    result["network"] = net_counters(read(proc / "net/dev"))
    result["iowait"] = iowait_counter(read(proc / "stat"))
    return result


def counter_delta(before, after):
    return {key: value - before[key] for key, value in after.items()
            if key in before and value >= before[key]}


def galaxy_interval(before, after, hz, page_size):
    row = interval(before, after, hz, page_size)
    row["process_io_delta"] = counter_delta(before["io"], after["io"])
    row["system_net_delta"] = {key: counter_delta(before["network"][key], values)
                               for key, values in after["network"].items() if key in before["network"]}
    a, b = before["iowait"], after["iowait"]
    row["system_iowait_pct"] = None
    if a and b:
        dtotal, dwait = b["total"] - a["total"], b["iowait"] - a["iowait"]
        if dtotal > 0 and 0 <= dwait <= dtotal:
            row["system_iowait_pct"] = round(100 * dwait / dtotal, 2)
    return row


def protected_snapshot(proc=PROC, sys=SYS):
    processes = {key: [] for key in ("kodi.bin", "rclone", "tvheadend")}
    for path in proc.iterdir():
        if path.name.isdecimal():
            name = read(path / "comm", 128)
            if name in processes:
                row = stat_row(read(path / "stat"))
                if row and row["name"] == name:
                    processes[name].append({"pid": row["pid"], "start": row["start"]})
    for rows in processes.values():
        rows.sort(key=lambda item: item["pid"])
    mounts = {}
    for line in (read(proc / "self/mountinfo", 1024 * 1024) or "").splitlines():
        left, sep, right = line.partition(" - ")
        fields, fs = left.split(), right.split()
        if sep and len(fields) >= 6 and len(fs) >= 3 and fields[4] in PROTECTED_MOUNTS:
            target = fields[4]
            if target in mounts:
                raise RuntimeError("Ambiguous protected mount")
            mounts[target] = {"id": fields[0], "parent": fields[1], "device": fields[2],
                              "root": fields[3], "options": fields[5],
                              "fstype": fs[0], "source": fs[1], "super_options": fs[2],
                              "ro": "ro" in fields[5].split(",")}
    result = subprocess.run(["systemctl", "show", "masqelec-cloud-backend.service",
                             "-p", "MainPID", "-p", "NRestarts", "-p", "ActiveState",
                             "-p", "SubState"], capture_output=True, text=True, timeout=5)
    backend = dict(line.split("=", 1) for line in result.stdout.splitlines() if "=" in line)
    return {"monotonic": time.monotonic(), "boot_id": read(proc / "sys/kernel/random/boot_id", 128),
            "hdmi": read(sys / "class/display/mode", 128), "processes": processes,
            "backend": backend if result.returncode == 0 else None, "mounts": mounts,
            "all_eight_ro": set(mounts) == PROTECTED_MOUNTS and all(m["ro"] for m in mounts.values())}


def galaxy_run(args):
    emit("waiting", {"label": args.label, "monotonic": time.monotonic(), "hdmi": read(SYS / "class/display/mode", 128)})
    deadline = time.monotonic() + args.wait
    candidate = galaxy_process()
    while candidate is None and time.monotonic() < deadline:
        time.sleep(0.25)
        candidate = galaxy_process()
    if candidate is None:
        raise RuntimeError("Galaxy did not appear before observer deadline")
    path, start, mapping = candidate
    # An observed executable mapping is NOT the first rendered frame.
    emit("mapped", {"label": args.label, "pid": int(path.name), "monotonic": time.monotonic(),
                    "mapping": mapping})
    hz, page_size = os.sysconf("SC_CLK_TCK"), os.sysconf("SC_PAGE_SIZE")
    previous = galaxy_capture(path, start, mapping)
    rows = []
    for _ in range(args.seconds):
        time.sleep(1)
        current = galaxy_capture(path, start, mapping)
        detail = galaxy_interval(previous, current, hz, page_size)
        emit("sample", detail)
        rows.append(detail)
        previous = current
    # Hash after the timed sample, not during startup; this read must not
    # masquerade as a game read or contaminate the measured counters.
    digest = galaxy_digest(path, start, mapping)
    emit("identity", {"label": args.label, "sha256": digest, "hdmi": read(SYS / "class/display/mode", 128)})
    summary = summarize(rows)
    waits = [row["system_iowait_pct"] for row in rows if row["system_iowait_pct"] is not None]
    summary["system_iowait_mean_pct"] = round(statistics.mean(waits), 2) if waits else None
    summary["system_iowait_samples"] = len(waits)
    for field in ("cpu_pct_one_core", "rss_mib"):
        summary[field]["median"] = round(statistics.median(row[field] for row in rows), 2)
    def totals(samples):
        values = {}
        for sample in samples:
            for key, value in sample.items():
                values.setdefault(key, []).append(value)
        return {key: {"total": sum(v), "intervals": len(v)} for key, v in values.items()}
    summary["process_io_delta"] = totals(row["process_io_delta"] for row in rows)
    interfaces = set().union(*(row["system_net_delta"] for row in rows))
    summary["system_net_delta"] = {name: totals(row["system_net_delta"].get(name, {}) for row in rows)
                                   for name in sorted(interfaces)}
    emit("complete", {"label": args.label, "sha256": digest,
                      "hdmi": read(SYS / "class/display/mode", 128),
                      "first_frame_fps_frametime": "NOT_MEASURED_BY_PROCFS", **summary})
    return 0

def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--label", help="Operator-confirmed mode, not automatically verified")
    parser.add_argument("--galaxy", action="store_true", help="Opt-in R22 local observer")
    parser.add_argument("--snapshot", action="store_true", help="Protected resources before/after game")
    parser.add_argument("--wait", type=int, default=120, choices=range(5, 181),
                        metavar="5..180")
    parser.add_argument("--seconds", type=int, default=60, choices=range(15, 121),
                        metavar="15..120")
    args = parser.parse_args()
    if args.snapshot:
        if args.galaxy or args.label:
            parser.error("--snapshot is a separate read-only operation")
    elif args.galaxy:
        if args.label not in {"local-1", "local-2", "local-3"}:
            parser.error("Use --label local-1, local-2 or local-3")
    elif args.label not in {"single", "threaded"}:
        parser.error("Use --label single or threaded")
    try:
        if args.snapshot:
            snapshot = protected_snapshot()
            emit("snapshot", snapshot)
            backend = snapshot["backend"] or {}
            return 0 if (snapshot["all_eight_ro"] and snapshot["boot_id"] and snapshot["hdmi"]
                         and backend.get("ActiveState") == "active"
                         and (numeric(backend.get("MainPID")) or 0) > 0
                         and all(snapshot["processes"].values())) else 1
        if args.galaxy:
            return galaxy_run(args)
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
    except (RuntimeError, OSError, ValueError, subprocess.SubprocessError) as error:
        emit("incomplete", {"reason": str(error)})
        return 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
