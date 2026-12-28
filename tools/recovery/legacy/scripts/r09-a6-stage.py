"""Create temporary diagnostic payloads; leave installed 0.0.6 untouched."""
from pathlib import Path
import shutil
import subprocess

root = Path("build/r09-a6")
source = Path("build/r09-a5e/frontend")
addon = "/storage/.kodi/addons/script.masqelec.retro.prototype"
for mode in ("resident", "handoff"):
    stage = root / mode
    shutil.copytree(source, stage, dirs_exist_ok=True)
    (stage / "runtime").mkdir(exist_ok=True)
    runner = Path("scripts/r09-a5d-run.py").read_text()
    needle = '            self.call(SYSTEMD_RUN, f"--unit={FRONTEND}", *profile_options(self, "b"),'
    overlay = ['("retro-kodi-launch", "runtime/retro-kodi-launch")', '("nes.cfg", "config/nes.cfg")']
    if mode == "handoff":
        overlay += ['("frontend.sh", "runtime/frontend.sh")',
                    '("emulationstation", "bin/emulationstation")']
    runner = runner.replace(needle, '            overlays = [' + ", ".join(overlay) + ']\n' + needle, 1)
    runner = runner.replace('                      str(installed), "--frontend")',
                            '''                      *(f"--property=BindReadOnlyPaths={STAGE / 'runtime' / src}:{ADDON / dst}"
                        for src, dst in overlays),
                      str(installed), "--frontend")''', 1)
    (stage / "run.py").write_text(runner)
    shutil.copyfile("scripts/r09-a6-observe.py", stage / "observe.py")
    config = Path("runtime/prototype/config/nes.cfg").read_text()
    assert 'video_threaded = "false"' in config
    config = config.replace('input_menu_toggle_gamepad_combo = "3"', 'input_menu_toggle_gamepad_combo = "4"')
    (stage / "runtime/nes.cfg").write_text(config + 'statistics_show = "false"\ninput_quit_gamepad_combo = "8"\n')
    launcher = Path("runtime/prototype/retro-kodi-launch").read_text()
    compare = 'cmp -s "$1" "$root/fixtures/masqelec-test.nes" || exit 2'
    assert launcher.count(compare) == 1
    launcher = launcher.replace(compare, """actual=$(sha256sum -- "$1") || exit 2
expected=$(sha256sum -- "$root/fixtures/masqelec-test.nes") || exit 2
[ "${actual%% *}" = "${expected%% *}" ] || exit 2""")
    line = '"$root/bin/retroarch" --config'
    assert launcher.count(line) == 1
    (stage / "runtime/retro-kodi-launch").write_text(launcher.replace(line, '"$root/bin/retroarch" --verbose --config'))
    if mode == "handoff":
        shutil.copyfile(root / "emulationstation", stage / "runtime/emulationstation")
        frontend = Path("runtime/prototype/frontend.sh").read_text()
        # Inline the small wrapper so no new path in the installed tree is needed.
        final = 'exec "$root/bin/emulationstation" --home "$state" --no-splash'
        assert frontend.count(final) == 1
        handoff = Path("scripts/r09-a6-handoff.sh").read_text().split('root=$1\n', 1)[1]
        (stage / "runtime/frontend.sh").write_text(frontend.replace(final, handoff))
    files = sorted(path for path in stage.rglob("*") if path.is_file() and path.name != "SHA256SUMS"
                   and "__pycache__" not in path.parts)
    for path in files:
        path.chmod(0o755 if path.parent.name == "runtime" and path.suffix != ".cfg" else 0o644)
    manifest = subprocess.check_output(["sha256sum", *(str(path.relative_to(stage)) for path in files)], cwd=stage)
    stage.joinpath("SHA256SUMS").write_bytes(manifest)
    stage.joinpath("SHA256SUMS").chmod(0o644)
    subprocess.run(["tar", "--sort=name", "--mtime=@0", "--owner=0", "--group=0", "-cf",
                    str(root.resolve() / f"{mode}-ng.tar"), "SHA256SUMS",
                    *(str(path.relative_to(stage)) for path in files)], cwd=stage, check=True)
