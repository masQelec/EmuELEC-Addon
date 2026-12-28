#!/usr/bin/env python3
"""Stage the six-round protocol using the verified R12 lab runner."""
from pathlib import Path
import shutil
import sys

source = Path("build/r12-smg-opt")
protocol = Path(__file__).with_name("r12-smg-benchmark-protocol.py")
stage = Path(sys.argv[1])
stage.mkdir()
for name in ("activity_gate.py", "trace.py", "display.py", "restore-cloud.py",
             "metrics.py", "smg-launch", "libsmg-frames.so"):
    shutil.copyfile(source / name, stage / name)
    (stage / name).chmod((source / name).stat().st_mode & 0o755)
shutil.copyfile(protocol, stage / "protocol.py")


def replace(text, old, new):
    if text.count(old) != 1:
        raise ValueError(f"Runner cambió: {old}")
    return text.replace(old, new)


run = (source / "run.py").read_text()
start = run.index("TRIALS = {")
end = run.index("\nDATA =", start)
run = run[:start] + ('from protocol import CASES, GAME_SECONDS, PRE_GAME_SECONDS, read_markers\n'
                     'TRIALS = {case: (f"1080p{case[:2]}hz", ()) for case in CASES}\n') + run[end:]
run = replace(run, "105 if interactive else 56", "PRE_GAME_SECONDS + GAME_SECONDS")
run = replace(run, "end = time.monotonic() + seconds",
              "begin = time.monotonic()\n                end = begin + seconds")
run = replace(run, '                    if thermal_hot():',
              '''                    rows = read_markers(STAGE, trial)
                    game = next((r["ns"] for r in rows if r["phase"] == "gameplay"), None)
                    if game is not None and time.monotonic_ns() >= game + GAME_SECONDS * 10**9:
                        print("GAMEPLAY_COMPLETE", trial, game, game + GAME_SECONDS * 10**9, flush=True)
                        break
                    if game is None and time.monotonic() - begin >= PRE_GAME_SECONDS:
                        print("GAMEPLAY_UNMARKED", trial, flush=True)
                        break
                    if thermal_hot():''')
run = replace(run, "150 + len(cases) * (155 if interactive else 106)",
              "150 + len(cases) * (PRE_GAME_SECONDS + GAME_SECONDS + 55)")
(stage / "run.py").write_text(run)
prepare = replace((source / "prepare.py").read_text(),
                  'TRIALS = ("50-warm", "60-warm", "50-cold", "50-vsync-off", "50-audio-1024")',
                  "from protocol import CASES as TRIALS")
(stage / "prepare.py").write_text(prepare)
window = replace((source / "window.sh").read_text(),
                 "test \"$boot\" = 'f9dfb064-526d-4183-b733-33dcb13b4278'",
                 'test "$boot" = "$2"')
window = replace(window, "--on-active=1150s", "--on-active=1600s")
(stage / "window.sh").write_text(window)
(stage / "plan.txt").write_text("interactive\n50-1\n60-1\n50-2\n60-2\n50-3\n60-3\n")
for path in stage.iterdir():
    path.chmod(path.stat().st_mode & 0o755)
