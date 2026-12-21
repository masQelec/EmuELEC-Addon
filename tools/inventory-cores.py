#!/usr/bin/env python3
"""Inventory existing ARM libretro builds without modifying the build tree."""
import argparse
import hashlib
import json
import os
from pathlib import Path
import struct

def inspect(path):
    with path.open("rb") as stream:
        header = stream.read(64)
        if len(header) < 52 or header[:4] != b"\x7fELF" or header[5:7] != b"\x01\x01":
            return None
        machine = struct.unpack_from("<H", header, 18)[0]
        if struct.unpack_from("<H", header, 16)[0] != 3:
            return None
        if (header[4], machine) == (1, 40):
            if struct.unpack_from("<I", header, 36)[0] & 0x600 != 0x400:
                return None
            arch = "ng"
        elif (header[4], machine) == (2, 183):
            arch = "ne"
        else:
            return None
        stream.seek(0)
        digest = hashlib.file_digest(stream, "sha256").hexdigest()
    return {"arch": arch, "core": path.name, "path": str(path),
            "sha256": digest, "bytes": path.stat().st_size}

def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("root", type=Path)
    args = parser.parse_args()
    root = args.root.resolve(strict=True)
    records = []
    errors = []
    for directory, subdirs, files in os.walk(root, followlinks=False):
        subdirs[:] = sorted(d for d in subdirs if d not in {".git", "__pycache__"})
        for name in sorted(files):
            if not name.endswith("_libretro.so"):
                continue
            path = Path(directory) / name
            if path.is_symlink() or not path.is_file():
                continue
            try:
                record = inspect(path)
                if record:
                    records.append(record)
            except OSError as error:
                errors.append({"path": str(path), "error": str(error)})
    print(json.dumps({"cores": records, "errors": errors}, indent=2))
    return int(bool(errors))

if __name__ == "__main__":
    raise SystemExit(main())
