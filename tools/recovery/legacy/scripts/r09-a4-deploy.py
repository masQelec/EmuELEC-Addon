"""Controlled NG installation. It never invokes the addon or stops Kodi."""
import hashlib
import os
import pathlib
import re
import shutil
import stat
import subprocess
import sys
import tempfile
import time
from zipfile import ZipFile

A = "script.masqelec.retro.prototype"
ROOT = pathlib.Path("/storage")
ADDONS = ROOT / ".kodi/addons"
UNITDIR = ROOT / ".config/system.d"
UNITS = ("masqelec-retro-storage.service", "var-lib-private-masqelec_retro.mount",
         "masqelec-retro-boot-recovery.service", "masqelec-retro-boot-recovery.timer")


def run(*args, check=True):
    p = subprocess.run(args, text=True, capture_output=True, timeout=30, check=False)
    print("+", *args, "\n", p.stdout, p.stderr, "exit", p.returncode, flush=True)
    if check and p.returncode:
        p.check_returncode()
    return p


def pid(unit):
    return subprocess.check_output(["systemctl", "show", "-p", "MainPID", "--value", unit],
                                   text=True, timeout=5).strip()


def boot():
    return pathlib.Path("/proc/sys/kernel/random/boot_id").read_text().strip()


def gate(expected, kodi_pid, tvh_pid):
    assert boot() == expected, "Cambio de boot ID"
    for unit, original in (("kodi.service", kodi_pid), ("service.tvheadend43.service", tvh_pid)):
        assert original.isdecimal() and int(original) and pid(unit) == original, unit
        run("systemctl", "is-active", "--quiet", unit)
    for name in ("masqelec-retro-supervisor.service", "masqelec-retro-frontend.service"):
        assert run("systemctl", "is-active", "--quiet", name, check=False).returncode != 0


def main():
    os.umask(0o022)
    source, expected_sha, expected_boot = sys.argv[1:]
    bundle = pathlib.Path(source)
    assert hashlib.sha256(bundle.read_bytes()).hexdigest() == expected_sha
    assert 'COREELEC_ARCH="Amlogic-ng.arm"' in pathlib.Path("/etc/os-release").read_text()
    kodi_pid, tvh_pid = pid("kodi.service"), pid("service.tvheadend43.service")
    print("boot", expected_boot, "Kodi", kodi_pid, "TVH", tvh_pid, flush=True)
    gate(expected_boot, kodi_pid, tvh_pid)
    for parent in (ROOT, ADDONS.parent, ADDONS, UNITDIR):
        info = parent.lstat()
        assert stat.S_ISDIR(info.st_mode) and info.st_uid == info.st_gid == 0
        assert not info.st_mode & (0o002 if parent == UNITDIR else 0o022)
    work = pathlib.Path(tempfile.mkdtemp(prefix=".masqelec-a4-", dir=ROOT))
    work.chmod(0o700)
    stage, previous, units_backup = work / A, work / "previous-addon", work / "unit-backups"
    units_backup.mkdir()
    with ZipFile(bundle) as z:
        assert not z.testzip()
        for item in z.infolist():
            parts = pathlib.PurePosixPath(item.filename).parts
            mode = item.external_attr >> 16
            assert parts[0] == A and ".." not in parts and stat.S_ISREG(mode)
            assert stat.S_IMODE(mode) in {0o644, 0o755}
            path = work.joinpath(*parts)
            path.parent.mkdir(exist_ok=True, parents=True, mode=0o755)
            path.write_bytes(z.read(item))
            path.chmod(stat.S_IMODE(mode))
    run("sh", "-c", 'cd "$1" && sha256sum -c SHA256SUMS', "manifest", str(stage))
    dest = ADDONS / A
    if dest.exists() or dest.is_symlink():
        assert stat.S_ISDIR(dest.lstat().st_mode)
        dest.rename(previous)
    for name in UNITS:
        target = UNITDIR / name
        if target.exists() or target.is_symlink():
            assert stat.S_ISREG(target.lstat().st_mode)
            shutil.copy2(target, units_backup / name)
    print("affected backups", work, flush=True)
    gate(expected_boot, kodi_pid, tvh_pid)
    stage.rename(dest)
    for name in UNITS:
        temporary = UNITDIR / (name + ".r09-a4")
        assert not temporary.exists() and not temporary.is_symlink()
        shutil.copyfile(dest / "recovery" / name, temporary)
        temporary.chmod(0o644)
        temporary.replace(UNITDIR / name)
    run("systemctl", "daemon-reload")
    gate(expected_boot, kodi_pid, tvh_pid)
    for name in UNITS:
        run("systemctl", "show", "-p", "LoadState", "-p", "FragmentPath", name)
    run("kodi-send", "--action=UpdateLocalAddons")
    run("/usr/bin/python3", "-B", str(dest / "runtime/supervisor.py"), "inspect")
    run("systemctl", "start", "var-lib-private-masqelec_retro.mount")
    gate(expected_boot, kodi_pid, tvh_pid)
    proof = run("/usr/bin/python3", "-B", str(dest / "runtime/supervisor.py"), "isolation-check",
                "--authorize-device", check=False)
    gate(expected_boot, kodi_pid, tvh_pid)
    # Recognition is an observation of Kodi's own database, opened read-only.
    import sqlite3
    databases = sorted((ROOT / ".kodi/userdata/Database").glob("Addons*.db"),
                       key=lambda p: int(re.search(r"(\d+)$", p.stem)[1]))
    recognized = False
    if databases:
        for _ in range(10):
            with sqlite3.connect(databases[-1].as_uri() + "?mode=ro", uri=True) as db:
                row = db.execute("SELECT addonID, enabled FROM installed WHERE addonID=?", (A,)).fetchone()
            if row:
                recognized = True
                print("Kodi database ADDON", row, flush=True)
                break
            time.sleep(.5)
    print("A4 installed; Kodi recognition:", recognized, "canary:", proof.returncode, flush=True)
    return 0 if recognized and not proof.returncode else 2


if __name__ == "__main__":
    sys.exit(main())
