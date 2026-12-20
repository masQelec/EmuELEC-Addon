#!/usr/bin/env python3
"""Create only the two project directories and validate systemd's private parent."""
from pathlib import Path
import stat

from profile_storage import PROFILE_PARENT, private_parent as prepare_userdata


def private_parent(path):
    path.mkdir(mode=0o700, exist_ok=True)
    s = path.lstat()
    if not stat.S_ISDIR(s.st_mode) or s.st_uid != 0 or stat.S_IMODE(s.st_mode) != 0o700:
        raise RuntimeError(f"Invalid private directory: {path}")


def main():
    prepare_userdata()
    persistent = PROFILE_PARENT
    private = Path("/var/lib/private")
    for parent in (persistent.parent, private.parent):
        s = parent.lstat()
        if not stat.S_ISDIR(s.st_mode) or s.st_uid != 0 or s.st_mode & 0o022:
            raise RuntimeError(f"Unsafe system parent: {parent}")
    for parent, suffix in ((persistent, "data"), (private, "masqelec_retro")):
        private_parent(parent)
        data = parent / suffix
        data.mkdir(mode=0o700, exist_ok=True)
        s = data.lstat()
        if not stat.S_ISDIR(s.st_mode) or s.st_mode & 0o077:
            raise RuntimeError(f"Unsafe project data: {data}")


if __name__ == "__main__":
    main()
