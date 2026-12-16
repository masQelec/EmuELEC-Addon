"""One-way Kodi userdata import. The shared private runtime is kept in place."""

import os
from pathlib import Path
import shutil
import stat
from tempfile import TemporaryDirectory

LEGACY_ID = "script.masqelec.retro.prototype"
ADDON_ID = "script.emuelec.masqelec"
RECEIPT = ".masqelec-r20-migrated"


def migrate_userdata(parent):
    parent = Path(parent)
    old = parent / LEGACY_ID
    new = parent / ADDON_ID
    for path in (old, new):
        if os.path.lexists(path) and not stat.S_ISDIR(path.lstat().st_mode):
            raise ValueError(f"Unsafe userdata directory: {path.name}")
    if not old.exists():
        return False
    if new.exists() and any(new.iterdir()):
        receipt = new / RECEIPT
        if not receipt.is_symlink() and receipt.is_file() and receipt.read_text() == LEGACY_ID + "\n":
            return False
        raise ValueError("Both addon profiles have data. Resolve the migration before starting.")
    with TemporaryDirectory(dir=parent, prefix=".emuelec-migrate-") as work:
        staged = Path(work) / ADDON_ID
        # The old installation remains the rollback copy. Never follow links out of it.
        for path in old.rglob("*"):
            if not (stat.S_ISDIR(path.lstat().st_mode) or stat.S_ISREG(path.lstat().st_mode)):
                raise ValueError(f"Unsupported userdata entry: {path.name}")
        shutil.copytree(old, staged, symlinks=True)
        for path in staged.rglob("*"):
            mode = path.lstat().st_mode
            if stat.S_ISREG(mode):
                with path.open("rb") as stream:
                    os.fsync(stream.fileno())
            elif not stat.S_ISDIR(mode):
                raise ValueError(f"Unsafe copied userdata: {path.name}")
        with (staged / RECEIPT).open("x") as stream:
            stream.write(LEGACY_ID + "\n")
            stream.flush()
            os.fsync(stream.fileno())
        for directory in (*[p for p in staged.rglob("*") if p.is_dir()], staged):
            fd = os.open(directory, os.O_DIRECTORY)
            try:
                os.fsync(fd)
            finally:
                os.close(fd)
        staged.rename(new)
        fd = os.open(parent, os.O_DIRECTORY)
        try:
            os.fsync(fd)
        finally:
            os.close(fd)
    return True


if __name__ == "__main__":
    import argparse

    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("addon_data", type=Path)
    args = parser.parse_args()
    print("MIGRATED" if migrate_userdata(args.addon_data) else "UNCHANGED")
