"""A/B-safe addon swap. Never starts the supervisor or stops Kodi."""
import hashlib
import json
import os
from pathlib import Path, PurePosixPath
import secrets
import stat
import subprocess
import sys
from zipfile import ZipFile

NAME = "script.masqelec.retro.prototype"
ROOT = Path("/storage")
TARGET = ROOT / ".kodi/addons" / NAME
STATE = ROOT / ".config/masqelec-retro-prototype-supervisor/state.json"
DIGEST = "6a826585eee7f55d4501c89e037e11df62826e456698a5a5e5e8f7e69d6e8a0e"
OLD_MANIFEST = "f87e55c09f7d52f3f2004d73f4f8532e14e77e989ef10ff5ac09f81e35d8ecbb"
NEW_MANIFEST = "a5f57bb0ad4d6c4dd6239679096b57e7896ed6bad7c14f01adf297f3ed2a09c8"


def run(*args, cwd=None):
    cmd = subprocess.run(args, cwd=cwd, capture_output=True, check=True, text=True, timeout=30)
    return cmd.stdout.strip()


def sha(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


def snapshot(expected_boot):
    assert Path("/proc/sys/kernel/random/boot_id").read_text().strip() == expected_boot
    pids = []
    for unit in ("kodi.service", "service.tvheadend43.service", "bluetooth.service"):
        assert run("systemctl", "is-active", unit) == "active"
        pid = run("systemctl", "show", "-p", "MainPID", "--value", unit)
        assert int(pid) > 0
        pids.append(pid)
    for unit in ("masqelec-retro-supervisor.service", "masqelec-retro-frontend.service"):
        assert run("systemctl", "show", "-p", "MainPID", "--value", unit) == "0"
    if STATE.exists():
        state = json.loads(STATE.read_text())
        assert not state["restore_pending"] and not state["frontend_pending"]
    return pids


def validate(path, digest):
    assert sha(path / "SHA256SUMS") == digest
    assert "FAILED" not in run("sha256sum", "-c", "SHA256SUMS", cwd=path)
    for p in (path, *path.rglob("*")):
        info = p.lstat()
        assert info.st_uid == info.st_gid == 0
        assert not info.st_mode & (0o022 | stat.S_ISUID | stat.S_ISGID)
        assert stat.S_ISREG(info.st_mode) or stat.S_ISDIR(info.st_mode)


def main():
    os.umask(0o022)
    archive, boot = sys.argv[1:]
    archive = Path(archive)
    assert sha(archive) == DIGEST
    before = snapshot(boot)
    validate(TARGET, OLD_MANIFEST)
    data = ROOT / ".masqelec-retro/data"
    inode = data.stat().st_ino
    rollback = ROOT / (".masqelec-a56-rollback-" + secrets.token_hex(4))
    rollback.mkdir(mode=0o700)
    stage = rollback / "candidate"
    stage.mkdir(mode=0o755)
    with ZipFile(archive) as z:
        assert not z.testzip()
        seen = set()
        for item in z.infolist():
            parts = PurePosixPath(item.filename).parts
            mode = item.external_attr >> 16
            assert len(parts) > 1 and parts[0] == NAME and ".." not in parts
            assert parts not in seen and stat.S_ISREG(mode) and stat.S_IMODE(mode) in {0o644, 0o755}
            seen.add(parts)
            entry = stage.joinpath(*parts[1:])
            entry.parent.mkdir(mode=0o755, parents=True, exist_ok=True)
            entry.write_bytes(z.read(item))
            entry.chmod(stat.S_IMODE(mode))
    validate(stage, NEW_MANIFEST)
    for p in (stage / "recovery").iterdir():
        assert p.read_bytes() == (Path("/storage/.config/system.d") / p.name).read_bytes()
    assert before == snapshot(boot)
    previous = rollback / "0.0.5"
    print(f"ROLLBACK={previous}", flush=True)
    TARGET.rename(previous)
    swapped = False
    try:
        stage.rename(TARGET)
        swapped = True
        validate(TARGET, NEW_MANIFEST)
        assert data.stat().st_ino == inode
        assert before == snapshot(boot)
        print(run("kodi-send", "--action=UpdateLocalAddons"), flush=True)
        print(run("/usr/bin/python3", "-B", str(TARGET / "runtime/supervisor.py"),
                  "isolation-check", "--authorize-device"), flush=True)
        assert before == snapshot(boot)
    except Exception:
        if swapped:
            TARGET.rename(rollback / "0.0.6-rejected")
        previous.rename(TARGET)
        run("kodi-send", "--action=UpdateLocalAddons")
        raise
    print("UPDATE PASS; PID Kodi/TVH/BlueZ", before, "inode datos", inode, flush=True)


if __name__ == "__main__":
    main()
