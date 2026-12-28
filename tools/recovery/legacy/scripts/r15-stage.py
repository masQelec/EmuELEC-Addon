"""Preserve an R14 LAB candidate and stage only R15 deltas."""
import hashlib
import json
from pathlib import Path
import shutil
import stat
import subprocess
import sys

lab = Path(__file__).resolve().parents[1]
output = Path(sys.argv[1]).absolute()
output.mkdir()
r14 = lab / "audit/r14/candidates-4977fdf"
addon = lab / "build/r13-addon"
out = lab / "audit/r15"
name = "script.masqelec.retro.prototype"


def sha(path):
    with path.open("rb") as stream:
        return hashlib.file_digest(stream, "sha256").hexdigest()


for arch in ("ng", "ne"):
    base = r14 / arch / name
    subprocess.run(["sha256sum", "--quiet", "-c", "SHA256SUMS"], cwd=base, check=True)
    root = output / arch / name
    shutil.copytree(base, root)
    launcher = lab / "audit/r18-fix3/launcher" / arch / "runtime/seccomp-launch"
    shutil.copy2(launcher, root / "runtime/seccomp-launch")
    shutil.copy2(out / arch / "emulationstation", root / "bin/emulationstation")
    shutil.copytree(addon / "r15", root / "runtime/r15", ignore=shutil.ignore_patterns("__pycache__"))
    shutil.copy2(addon / "r13/path_trust.py", root / "runtime/r13")
    for path in ("runtime/gaming_v1.py", "runtime/r13/gaming_v1.py"):
        shutil.copy2(addon / "r13/gaming_v1.py", root / path)
    for module in ("library.py", "profiles.py"):
        shutil.copy2(addon / "r14" / module, root / "runtime/r14" / module)
    native = root / "runtime/native_ports"
    native.mkdir()
    shutil.copy2(lab / "runtime/native-ports/registry.py", native)
    core = lab / f"build/c07-a9-candidate-final/{arch}/cores/pcsx_rearmed_libretro.so"
    shutil.copy2(core, root / "cores")
    # Keep the R09 timing and input profile. Remove the fixture-specific core options.
    settings = (root / "config/nes.cfg").read_text()
    (root / "config/pcsx.cfg").write_text(settings + '\nvideo_force_aspect = "true"\n')
    files = ("bin/retroarch", "cores/fceumm_libretro.so", "cores/pcsx_rearmed_libretro.so",
             "config/nes.cfg", "config/pcsx.cfg")
    for path in files:
        file = root / path
        file.chmod(stat.S_IMODE(file.stat().st_mode) & ~0o022)
    plan = {"platform": (root / "platform.txt").read_text().strip(),
            "sha256": {path: sha(root / path) for path in files}, "native_abis": []}
    (root / "r15-engines.json").write_text(json.dumps(plan, sort_keys=True, indent=2) + "\n")

    supervisor = (lab / "runtime/prototype/supervisor.py").read_text()
    needle = 'self.call(SYSTEMD_RUN, f"--unit={FRONTEND}", *self.runtime_options(), *scope,'
    assert supervisor.count(needle) == 1
    supervisor = supervisor.replace(needle, '''profile_b = [f"--property=DeviceAllow=/dev/fb{index} rw" for index in (1, 2, 3)]
        self.call(SYSTEMD_RUN, f"--unit={FRONTEND}", *self.runtime_options(), *profile_b, *scope,''')
    (root / "runtime/supervisor.py").write_text(supervisor)

    frontend = root / "runtime/frontend.sh"
    shutil.copyfile(addon / "r15/frontend.sh", frontend)
    shutil.copyfile(addon / "r15/kodi_entry.py", root / "default.py")
    manifest = "".join(f"{sha(path)}  {path.relative_to(root)}\n" for path in sorted(root.rglob("*"))
                       if path.is_file() and path.name != "SHA256SUMS")
    (root / "SHA256SUMS").write_text(manifest)
    subprocess.run(["sh", "-n", frontend], check=True)
    subprocess.run(["sha256sum", "--quiet", "-c", "SHA256SUMS"], cwd=root, check=True)
    print(arch, "integrity=PASS")
