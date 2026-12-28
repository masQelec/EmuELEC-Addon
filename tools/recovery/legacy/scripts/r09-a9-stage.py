"""Stage resident and handoff workloads through the installed supervisor."""
import argparse
from pathlib import Path
import shutil
import subprocess

parser = argparse.ArgumentParser(description=__doc__)
parser.add_argument("--output", type=Path, default=Path("build/r09-a9"))
parser.add_argument("--dynamic-boot", action="store_true")
parser.add_argument("--frame-statistics", action="store_true",
                    help="Enable RetroArch's native debug-level frame-time statistics.")
parser.add_argument("--initialization-faults", action="store_true",
                    help="Include isolated frontend and emulator initialization failures.")
args = parser.parse_args()
base = Path("build/r09-a9")
output = args.output
if (args.dynamic_boot or args.frame_statistics or args.initialization_faults) and output.resolve() == base.resolve():
    parser.error("Use a separate output directory for updated diagnostics.")
previous = Path("build/r09-a6/av-retry")
fragments = Path("experiments/r09-a9")
modes = ("resident", "handoff", "es-term", "es-kill", "es-timeout",
         "ra-term", "ra-kill", "ra-timeout")
if args.initialization_faults:
    modes += ("es-init", "ra-init")
for mode in modes:
    stage = output / mode
    shutil.copytree(previous, stage, dirs_exist_ok=True, ignore=shutil.ignore_patterns("__pycache__"))
    runtime = stage / "runtime"
    if args.frame_statistics:
        config = runtime / "nes.cfg"
        with config.open("a") as stream:
            stream.write('\nfrontend_log_level = "0"\n')
    shutil.copyfile(base / "emulationstation", runtime / "emulationstation")
    shutil.copyfile(base / "watch", runtime / "watch")
    launcher = (previous / "runtime/retro-kodi-launch").read_text()
    assert launcher.count("\nstatus=0\n") == 1
    (runtime / "retro-kodi-launch").write_text(launcher.split("\nstatus=0\n")[0] + "\n" +
                                             (fragments / "frame-run.sh").read_text())
    frontend = (previous / "runtime/frontend.sh").read_text()
    final = 'exec "$root/bin/emulationstation" --home "$state" --no-splash'
    assert frontend.count(final) == 1
    prelude = '''export MASQELEC_PILOT_PROGRESS="$runtime/r09-a9-progress"
printf '0\\n' > "$MASQELEC_PILOT_PROGRESS"
'''
    if mode != "handoff":
        end = final + " --no-startup-game"
    else:
        end = Path("scripts/r09-a6-handoff.sh").read_text().split("root=$1\n", 1)[1]
        end = end.replace("masqelec-test.nes", "masqelec-av-test.nes")
    (runtime / "frontend.sh").write_text(frontend.replace(final, prelude + end))
    run = stage / "run.py"
    runner = run.read_text().replace("RuntimeMaxSec=480s", "RuntimeMaxSec=570s").replace(
        "duration = 550 if", "duration = 645 if")
    needle = '("emulationstation", "bin/emulationstation")'
    assert runner.count(needle) == 1
    runner = runner.replace(needle, needle + ', ("watch", "bin/compare-libretro")')
    if mode not in {"resident", "handoff"}:
        target, method = mode.split("-")
        unit_limit = 3 if mode == "es-timeout" else 45
        runner = runner.replace("RuntimeMaxSec=570s", f"RuntimeMaxSec={unit_limit}s")
        if method in {"term", "kill"}:
            runner = runner.replace("import activity_gate", "import activity_gate\nfrom fault import inject")
            runner = runner.replace("            return super().wait_frontend()",
                                    f"            inject(self, {target!r}, {method!r})\n"
                                    "            return super().wait_frontend()")
        if mode == "es-init":
            frontend_script = runtime / "frontend.sh"
            command = final + " --no-startup-game"
            data = frontend_script.read_text()
            assert data.count(command) == 1
            frontend_script.write_text(data.replace(
                command, "printf 'A9 FAULT es INIT\\n' >&2\nexit 78"))
        # A handled RA SIGTERM may exit normally. Complete one round to restore deterministically.
        if target == "ra":
            launch = runtime / "retro-kodi-launch"
            data = launch.read_text()
            assert data.count('"$part" > "$next"') == 1
            data = data.replace('"$part" > "$next"', '5 > "$next"')
            if method == "timeout":
                assert data.count('compare-libretro" 105') == 1
                data = data.replace('compare-libretro" 105', 'compare-libretro" 4')
            elif method == "init":
                assert data.count("/cores/fceumm_libretro.so") == 1
                data = data.replace("/cores/fceumm_libretro.so", "/cores/r09-absent-fixture.so")
            launch.write_text(data)
        shutil.copyfile("scripts/r09-a9-fault.py", stage / "fault.py")
    run.write_text(runner)
    observe = stage / "observe.py"
    observer = observe.read_text().replace("time.monotonic() + 530", "time.monotonic() + 630")
    if args.dynamic_boot:
        observer = observer.replace("import os", "import os\nimport sys", 1)
        start = observer.index("expected = ")
        end = observer.index("\n", start)
        observer = observer[:start] + "expected = sys.argv[1]" + observer[end:]
    observe.write_text(observer)
    files = sorted(path for path in stage.rglob("*") if path.is_file() and path.name != "SHA256SUMS")
    for path in files:
        path.chmod(0o755 if path.name in {"frontend.sh", "retro-kodi-launch", "seccomp-launch", "emulationstation", "watch"} else 0o644)
    paths = [str(path.relative_to(stage)) for path in files]
    manifest = stage / "SHA256SUMS"
    manifest.write_bytes(subprocess.check_output(["sha256sum", *paths], cwd=stage))
    manifest.chmod(0o644)
    subprocess.run(["tar", "--sort=name", "--mtime=@0", "--owner=0", "--group=0", "-cf",
                    str((output / (mode + "-ng.tar")).resolve()), "SHA256SUMS", *paths], cwd=stage, check=True)
