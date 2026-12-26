#!/usr/bin/env python3
"""Explicit offline Spanish preference change for the accredited Galaxy USB pilot."""
import argparse
from copy import copy
import hashlib
import os
from pathlib import Path
import re
import secrets
import shutil
import stat
import subprocess
import sys
import uuid
from zipfile import ZipFile

# The MASTER already has the authenticated USB persistence implementation.
INSTALLED = Path("/storage/.kodi/addons/script.emuelec.masqelec/runtime")
if __name__ == "__main__" and INSTALLED.is_dir():
    sys.path.insert(0, str(INSTALLED))

from usb_persistence import MAX_BYTES, archive_path, snapshot, transfer, volume_path
from path_trust import descriptor_mount
from storage import observed_mounts

SETTINGS = "saves/settings.txt"
OPTION_LIMIT = 65536
VARIANT = "RMGE01-r0-s1"
MARKER = b"RMGE01 revision 0, setup 1"


def spanish(raw):
    if len(raw) > OPTION_LIMIT:
        raise ValueError("Oversized Galaxy settings")
    lines = raw.splitlines(keepends=True)
    found = [i for i, line in enumerate(lines) if line.startswith(b"language=")]
    if not found:
        return None, raw + (b"\n" if raw and not raw.endswith(b"\n") else b"") + b"language=1\n"
    if len(found) != 1:
        raise ValueError("Ambiguous Galaxy language entries")
    i = found[0]
    match = re.fullmatch(rb"(language=[ \t]*)([0-9]+)([ \t]*(?:\r\n|\n|\r)?)", lines[i])
    if not match:
        raise ValueError("Unrecognised Galaxy language syntax")
    old = int(match[2])
    if old == 1:
        return old, raw
    lines[i] = match[1] + b"1" + match[3]
    return old, b"".join(lines)


def rewrite(original, target):
    """Preserve all other members and verify the resulting snapshot."""
    original.seek(0)
    with ZipFile(original) as before:
        members = before.infolist()
        names = {m.filename for m in members}
        if (len(members) > 4096 or len(names) != len(members)
                or sum(m.file_size for m in members) > MAX_BYTES
                or any(not archive_path(m.filename) or m.is_dir()
                       or m.filename.split("/", 1)[0] not in {"saves", "shadercache"}
                       or "/" not in m.filename for m in members)):
            raise ValueError("Invalid native USB snapshot")
        if SETTINGS in names and before.getinfo(SETTINGS).file_size > OPTION_LIMIT:
            raise ValueError("Oversized Galaxy settings")
        raw = before.read(SETTINGS) if SETTINGS in names else b""
        old, revised = spanish(raw)
        if old == 1:
            return old, False
        with ZipFile(target, "w") as after:
            after.comment = before.comment
            for member in members:
                if member.filename == SETTINGS:
                    after.writestr(copy(member), revised)
                else:
                    with before.open(member) as source, after.open(copy(member), "w") as dest:
                        shutil.copyfileobj(source, dest, length=256 * 1024)
            if SETTINGS not in names:
                after.writestr(SETTINGS, revised)
        if target.tell() > MAX_BYTES:
            raise ValueError("Revised snapshot exceeds persistence limit")
        target.seek(0)
        with ZipFile(target) as after:
            if after.testzip() is not None or after.read(SETTINGS) != revised:
                raise ValueError("Revised snapshot verification failed")
            if set(after.namelist()) != names | {SETTINGS}:
                raise ValueError("Revised snapshot member set changed")
            for name in names - {SETTINGS}:
                with before.open(name) as a, after.open(name) as b:
                    if hashlib.file_digest(a, "sha256").digest() != hashlib.file_digest(b, "sha256").digest():
                        raise ValueError("Unexpected change to a personal file")
    return old, True


def idle():
    for unit in ("masqelec-retro-supervisor.service", "masqelec-retro-frontend.service",
                 "masqelec-retro-game.service"):
        details = dict(line.split("=", 1) for line in subprocess.check_output(
            ["systemctl", "show", unit, "-p", "ActiveState", "-p", "MainPID"],
            text=True).splitlines())
        if details.get("ActiveState") not in {"inactive", "failed"} or details.get("MainPID") != "0":
            raise ValueError("Return normally to Kodi and leave EmuELEC closed")
    if any(Path("/run").glob("masqelec-native-*/unsaved-state")):
        raise ValueError("Native USB state pending in RAM; do not edit the snapshot")
    subprocess.run(["systemctl", "is-active", "--quiet", "kodi.service"], check=True)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--uuid", required=True, type=uuid.UUID)
    parser.add_argument("--mount", required=True, type=Path)
    args = parser.parse_args()
    ident = "usb-" + str(args.uuid)
    volume = args.mount
    if os.geteuid() != 0 or not volume.is_absolute() or ".." in volume.parts:
        raise ValueError("Run as root on the MASTER with an absolute USB mount")
    idle()
    mounts = [m for m in observed_mounts() if m.root == volume and m.fs == "ext4" and not m.readonly]
    if len(mounts) != 1:
        raise ValueError("Expected the admitted ext4 USB")
    mount = mounts[0]
    blkid = subprocess.check_output(["blkid", mount.device], text=True)
    if f'UUID="{args.uuid}"' not in blkid:
        raise ValueError("USB UUID mismatch")
    with volume_path(volume, mount.mount_id, ("emulators", "roms", "ports", "smg", "gamedata"), reading=True) as parent:
        fd = os.open(".prepared", os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK, dir_fd=parent)
        with os.fdopen(fd, "rb") as stream:
            info = os.fstat(fd)
            if (not stat.S_ISREG(info.st_mode) or info.st_nlink != 1 or info.st_size > 64
                    or descriptor_mount(fd) != mount.mount_id or stream.read(65).strip() != MARKER):
                raise ValueError("Unexpected Galaxy content variant")
    token = hashlib.sha256(f"native-usb:{ident}:super-mario-galaxy:{VARIANT}".encode()).hexdigest()
    name = token + ".zip"
    parents = ("emulators", "personal", "emuelec-v1", ident, "ports")
    with volume_path(volume, mount.mount_id, parents) as parent:
        with snapshot(parent, mount.mount_id, name) as (original, size, digest):
            if original is None:
                raise ValueError("No current Galaxy snapshot; no files modified")
            temporary = ".pending-language-" + secrets.token_hex(8)
            fd = os.open(temporary, os.O_CREAT | os.O_EXCL | os.O_RDWR, 0o600, dir_fd=parent)
            try:
                with os.fdopen(fd, "w+b") as target:
                    old, changed = rewrite(original, target)
                    print("GALAXY_SETTINGS_FILE=" + SETTINGS, flush=True)
                    print("GALAXY_PREVIOUS_LANGUAGE=" + ("absent" if old is None else str(old)), flush=True)
                    if not changed:
                        print("GALAXY_LANGUAGE_ALREADY_1=YES")
                        return
                    target.flush()
                    os.fsync(target.fileno())
                # Save the exact previous ZIP on the same USB before replacing it.
                backup = name + ".before-spanish-" + digest[:16] + ".bak"
                try:
                    fd = os.open(backup, os.O_CREAT | os.O_EXCL | os.O_WRONLY, 0o600, dir_fd=parent)
                except FileExistsError:
                    fd = os.open(backup, os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK, dir_fd=parent)
                    with os.fdopen(fd, "rb") as stream:
                        if not stat.S_ISREG(os.fstat(fd).st_mode) or descriptor_mount(fd) != mount.mount_id or hashlib.file_digest(stream, "sha256").hexdigest() != digest:
                            raise ValueError("Existing language backup does not match the snapshot")
                else:
                    try:
                        with os.fdopen(fd, "wb") as stream:
                            original.seek(0)
                            if transfer(original, stream, size) != digest:
                                raise ValueError("Snapshot changed while backing it up")
                            stream.flush()
                            os.fsync(stream.fileno())
                    except BaseException:
                        os.unlink(backup, dir_fd=parent)
                        raise
                os.fsync(parent)
                idle()
                with volume_path(volume, mount.mount_id, parents) as visible:
                    if not os.path.samestat(os.fstat(visible), os.fstat(parent)):
                        raise ValueError("USB directory changed")
                with snapshot(parent, mount.mount_id, name) as (_, _, current):
                    if current != digest:
                        raise ValueError("Snapshot changed while preparing Spanish")
                os.replace(temporary, name, src_dir_fd=parent, dst_dir_fd=parent)
                os.fsync(parent)
                print("GALAXY_LANGUAGE=1")
                print("GALAXY_BACKUP=" + str(volume.joinpath(*parents, backup)))
                print("GALAXY_LANGUAGE_CHANGE=PASS")
            finally:
                try:
                    os.unlink(temporary, dir_fd=parent)
                except FileNotFoundError:
                    pass


if __name__ == "__main__":
    main()
