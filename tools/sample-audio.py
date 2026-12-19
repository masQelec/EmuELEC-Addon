"""Read-only HDMI and ALSA sampling during an operator-started GBA game."""
import json
from pathlib import Path
import time

PROC = Path("/proc")
CARDS = PROC / "asound"
JOURNAL = Path("/storage/.config/masqelec-retro-prototype-supervisor/state.json")
GROUPS = {"/system.slice/masqelec-retro-frontend.service", "/system.slice/masqelec-retro-game.service"}


def read(path):
    try:
        return path.read_text().strip()
    except OSError:
        return None


def emulator():
    for process in PROC.iterdir():
        if not process.name.isdecimal() or read(process / "comm") != "retroarch":
            continue
        groups = read(process / "cgroup") or ""
        if not GROUPS.intersection(line.rsplit(":", 1)[-1] for line in groups.splitlines()):
            continue
        command = read(process / "cmdline") or ""
        if any(arg.endswith("/cores/mgba_libretro.so") for arg in command.split("\0")):
            return process
    return None


def capture(process):
    pcm = {}
    for status in sorted(CARDS.glob("card*/pcm*p/sub*/status")):
        content = read(status)
        if content and content != "closed":
            pcm[str(status.parent.relative_to(CARDS))] = {
                "status": content,
                "hw_params": read(status.with_name("hw_params")),
                "sw_params": read(status.with_name("sw_params")),
            }
    descriptors = []
    for fd in (process / "fd").glob("*"):
        try:
            target = str(fd.readlink())
        except OSError:
            continue
        if target.startswith("/dev/snd/pcm"):
            descriptors.append(target)
    return {
        "monotonic": time.monotonic(),
        "pid": process.name,
        "hdmi": read(Path("/sys/class/display/mode")),
        "snd": sorted(set(descriptors)),
        "pcm": pcm,
        "schedstat": read(process / "schedstat"),
        "loadavg": read(PROC / "loadavg"),
    }


def main():
    status = json.loads(JOURNAL.read_text())
    process = emulator()
    if status["phase"] != "RUNNING" or process is None:
        raise SystemExit("No active EmuELEC GBA game")
    deadline = time.monotonic() + 30
    while time.monotonic() < deadline:
        current = json.loads(JOURNAL.read_text())
        if not process.exists() or current["launch_ui"] != status["launch_ui"] or current["phase"] != "RUNNING":
            break
        print(json.dumps(capture(process)), flush=True)
        time.sleep(0.25)


if __name__ == "__main__":
    main()
