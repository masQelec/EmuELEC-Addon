#!/usr/bin/env python3
"""Read archive metadata and selected ELF headers without launching payloads."""
from collections import Counter
import hashlib
import json
from pathlib import Path
import subprocess
import sys
import tarfile
import tempfile

ELFS = {"lbhub", "lbintro", "libSDL2-2.0.so.0", "fsck.exfat", "sunshine"}
for argument in sys.argv[1:]:
    path = Path(argument)
    with path.open("rb") as stream:
        print(path.name, path.stat().st_size, hashlib.file_digest(stream, "sha256").hexdigest())
    with tarfile.open(path) as archive:
        members = archive.getmembers()
        print("members", len(members), "payload_bytes", sum(m.size for m in members))
        for member in members:
            if not member.isfile() or member.size > 24 * 1024 * 1024:
                continue
            name = Path(member.name).name
            if name not in ELFS | {"oldbits.json", "catalog_snapshot.json"}:
                continue
            with archive.extractfile(member) as stream:
                raw = stream.read()
            if name == "catalog_snapshot.json":
                games = json.loads(raw)["games"]
                print("catalog", len(games), "keys", sorted(games[0]))
                print("states", Counter(item.get("status") for item in games))
                print("build_fields", Counter(k for g in games for k, v in g.items()
                                              if v and ("build" in k or k == "packages")))
            elif name == "oldbits.json":
                data = json.loads(raw)
                print("manifest", {k: data[k] for k in (
                    "id", "version", "binary", "binary_md5", "exe_sha256", "disc_size", "disc_parts")})
            else:
                print(member.name, member.size, hashlib.sha256(raw).hexdigest(),
                      hashlib.md5(raw, usedforsecurity=False).hexdigest(), flush=True)
                with tempfile.NamedTemporaryFile() as binary:
                    binary.write(raw)
                    binary.flush()
                    result = subprocess.check_output(
                        ["readelf", "--wide", "-h", "-l", "-d", "-V", binary.name], text=True)
                    for line in result.splitlines():
                        if any(marker in line for marker in (
                            "Class:", "Machine:", "interpreter:", "NEEDED", "SONAME",
                            "RPATH", "RUNPATH", "Name: GLIBC", "Name: CXXABI", "no dynamic")):
                            print(line.strip())
