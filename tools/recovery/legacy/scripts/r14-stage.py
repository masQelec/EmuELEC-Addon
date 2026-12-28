"""Stage R14 LAB trees from the verified R09 base packages."""
import hashlib
from pathlib import Path
import shutil
import stat
import subprocess
import sys
import zipfile

lab = Path(__file__).resolve().parents[1]
output = Path(sys.argv[1]).absolute()
output.mkdir()
r09 = lab / "build/r09-a9-dec14-stats/handoff"
addon = lab / "build/r13-addon"
out = lab / "audit/r14"
subprocess.run(["sha256sum", "--quiet", "-c", "SHA256SUMS"], cwd=r09, check=True)
subprocess.run(["sha256sum", "--quiet", "-c", "SHA256SUMS.r09-a5b"],
               cwd=lab / "releases", check=True)
name = "script.masqelec.retro.prototype"
for arch in ("ng", "ne"):
    target = output / arch
    target.mkdir()
    with zipfile.ZipFile(lab / f"releases/{name}-0.0.6-{arch}.zip") as archive:
        archive.extractall(target)
        for member in archive.infolist():
            if not member.is_dir():
                mode = stat.S_IMODE(member.external_attr >> 16)
                if mode:
                    (target / member.filename).chmod(mode)
    root = target / name
    subprocess.run(["sha256sum", "--quiet", "-c", "SHA256SUMS"], cwd=root, check=True)
    (target / "base-SHA256SUMS").write_bytes((root / "SHA256SUMS").read_bytes())
    for src, dst in (("runtime/av.nes", "fixtures/masqelec-test.nes"),
                     ("runtime/retro-kodi-launch", "runtime/retro-kodi-launch"),
                     ("runtime/nes.cfg", "config/nes.cfg")):
        shutil.copy2(r09 / src, root / dst)
    if arch == "ng":
        for src, dst in (("runtime/watch", "bin/compare-libretro"), ("runtime/seccomp-launch", "runtime/seccomp-launch")):
            shutil.copy2(r09 / src, root / dst)
    else:
        # The NE watchdog is the same R09 source built for the native ABI.
        shutil.copy2(lab / "build/r09-a2c-ne/runtime/seccomp-launch", root / "runtime/seccomp-launch")
        shutil.copy2(out / arch / "watch", root / "bin/compare-libretro")
    shutil.copy2(out / arch / "emulationstation", root / "bin/emulationstation")
    launcher = (r09 / "runtime/frontend.sh").read_text()
    start = 'cat > "$state/.emulationstation/es_systems.cfg"'
    end = 'export MASQELEC_PILOT_PROGRESS'
    assert launcher.count(start) == launcher.count(end) == 1
    launcher = launcher.replace(start, 'if [ ! -e "$state/.r14/profile.json" ]; then\n' + start)
    launcher = launcher.replace(end, '''else
    [ -f "$state/.emulationstation/es_systems.cfg" ]
    export MASQELEC_R14_PROFILE="$state/.r14/profile.json"
fi
run_es() {
    if [ -n "${MASQELEC_R14_PROFILE:-}" ]; then
        exec /usr/bin/python3 -IB "$root/runtime/r14/profiles.py" "$root/bin/emulationstation" "$@"
    else
        exec "$root/bin/emulationstation" "$@"
    fi
}
''' + end)
    original = '"$root/bin/emulationstation" --home "$state" --no-splash --no-startup-game &'
    assert launcher.count(original) == 1
    launcher = launcher.replace(original, 'run_es --home "$state" --no-splash --no-startup-game &')
    existing = root / "runtime/frontend.sh"
    existing.write_text(launcher)
    existing.chmod(0o755)
    for part in ("r13", "r14"):
        shutil.copytree(addon / part, root / "runtime" / part,
                        ignore=shutil.ignore_patterns("__pycache__", "kodi", "*.md"))
    if (addon / "r13/kodi/resources").is_dir():
        shutil.copytree(addon / "r13/kodi/resources", root / "resources", dirs_exist_ok=True)
    shutil.copy2(addon / "r13/gaming_v1.py", root / "runtime/gaming_v1.py")
    supervisor = (lab / "runtime/prototype/supervisor.py").read_text()
    needle = 'self.call(SYSTEMD_RUN, f"--unit={FRONTEND}", *self.runtime_options(),'
    assert supervisor.count(needle) == 1
    supervisor = supervisor.replace(needle, '''profile_b = [f"--property=DeviceAllow=/dev/fb{index} rw" for index in (1, 2, 3)]
        self.call(SYSTEMD_RUN, f"--unit={FRONTEND}", *self.runtime_options(), *profile_b,''')
    (root / "runtime/supervisor.py").write_text(supervisor)
    lines = []
    for path in sorted(root.rglob("*")):
        if path.is_file() and path.name != "SHA256SUMS":
            with path.open("rb") as stream:
                digest = hashlib.file_digest(stream, "sha256").hexdigest()
            lines.append(f"{digest}  {path.relative_to(root)}\n")
    (root / "SHA256SUMS").write_text("".join(lines))
    subprocess.run(["sha256sum", "--quiet", "-c", "SHA256SUMS"], cwd=root, check=True)
    subprocess.run(["sh", "-n", root / "runtime/frontend.sh"], check=True)
    print(f"{arch} manifests=PASS files={len(lines)}")
