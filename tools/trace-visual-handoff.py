#!/usr/bin/env python3
"""Read-only, bounded HDMI/OSD trace for a physical KodiELEC launch/return.

Run over SSH with Kodi active. Use the same game and output settings before
and after a candidate update. No device opens, sysfs writes or service changes.
"""
import argparse
from datetime import datetime
from pathlib import Path
import re
import subprocess
import time

NODES = (
    "display/mode", "display2/mode",
    "amhdmitx/amhdmitx0/disp_mode", "amhdmitx/amhdmitx0/attr",
    "amhdmitx/amhdmitx0/ready", "amhdmitx/amhdmitx0/hpd_state",
    "amhdmitx/amhdmitx0/phy",
    "graphics/fb0/blank", "graphics/fb0/mode", "graphics/fb0/virtual_size",
    "graphics/fb0/bits_per_pixel", "graphics/fb0/pan",
    "graphics/fb1/blank", "video/disable_video",
)
KERNEL = re.compile(r"hdmitx|amhdmi|vout|fb0|osd.*(?:blank|enable)|(?:set|change).*mode", re.I)
SESSION = re.compile(r"R2[67] VISUAL|A6 ES_(?:START|EXIT|FAILED)|R15 GAME_(?:START|EXIT|FAILED)|"
                     r"R21 (?:PANEL|RETURN_SCREEN)|fondo de transici.n|fondo de regreso|"
                     r"Starting Kodi|Stopping Kodi|Started Kodi|Stopped Kodi|"
                     r"masqelec-retro-frontend.service:|R22 GALAXY_HANDOFF", re.I)
KODI = re.compile(r"R26 VISUAL|SetDisplayResolution|SetNativeResolution|"
                  r"SetFullScreen|SetVideoResolution|CWinSystemAmlogic|EGL.*(?:mode|resolution)", re.I)


def sample(root=Path("/sys/class")):
    values = {}
    for name in NODES:
        try:
            with (root / name).open("r", encoding="ascii", errors="replace") as stream:
                value = " ".join(stream.read(512).split())
            values[name] = value or "(empty)"
        except OSError:
            # Missing/unsupported nodes vary with kernel and ABI.
            values[name] = "(unavailable)"
    return values


def changes(previous, current):
    return {key: value for key, value in current.items() if previous.get(key) != value}


def print_matches(command, pattern):
    try:
        output = subprocess.run(command, capture_output=True, text=True,
                                errors="replace", timeout=15, check=False)
        if output.returncode:
            print("JOURNAL_UNAVAILABLE", output.returncode, flush=True)
            return
        for line in output.stdout.splitlines():
            if pattern.search(line):
                print(line[:1024])
    except (OSError, subprocess.SubprocessError) as error:
        print("JOURNAL_UNAVAILABLE", type(error).__name__, flush=True)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--seconds", type=int, default=120, choices=range(5, 301), metavar="5..300")
    args = parser.parse_args()
    since = datetime.now().strftime("%Y-%m-%d %H:%M:%S")
    start = time.monotonic()
    stop = start + args.seconds
    previous = {}
    print(f"TRACE_BEGIN local={since} monotonic={start:.3f} seconds={args.seconds}", flush=True)
    print("Inicia EmuELEC, entra y sal de un juego, vuelve a Kodi. No cambies los ajustes.", flush=True)
    try:
        while time.monotonic() < stop:
            current = sample()
            observed = changes(previous, current)
            if observed:
                now = time.monotonic()
                for key, value in observed.items():
                    print(f"{now:.3f} {key}={value}", flush=True)
                previous = current
            time.sleep(0.10)
    except KeyboardInterrupt:
        pass
    print(f"TRACE_END monotonic={time.monotonic():.3f}", flush=True)
    journal = ["journalctl", "-b", "--since", since, "-o", "short-monotonic", "--no-pager"]
    print("===== KERNEL HDMI/OSD =====")
    print_matches(journal + ["-k"], KERNEL)
    print("===== SUPERVISOR/FRONTEND/GAME =====")
    print_matches(journal + ["-u", "kodi.service", "-u", "masqelec-retro-supervisor.service",
                             "-u", "masqelec-retro-frontend.service",
                             "-u", "masqelec-retro-game.service"], SESSION)
    print("===== KODI DISPLAY =====")
    # Kodi rotates its log on restart; read both generations, only display lines.
    for name in ("kodi.old.log", "kodi.log"):
        try:
            with (Path("/storage/.kodi/temp") / name).open(errors="replace") as stream:
                stream.seek(0, 2)
                stream.seek(max(0, stream.tell() - 1024 * 1024))
                # Text seek offsets are raw byte offsets; ignore a partial first line.
                if stream.tell():
                    stream.readline()
                for line in stream:
                    if line[:19] >= since and KODI.search(line):
                        print(line.rstrip()[:1024])
        except OSError:
            continue
    print("VISUAL_TRACE=COMPLETE", flush=True)


if __name__ == "__main__":
    main()
