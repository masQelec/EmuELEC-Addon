"""Admit an explicit locally supplied, accredited R12 ARM64 runtime.

Only explicitly authorized local engine builds may be packaged; never game data.
"""
from pathlib import Path
import hashlib
import json
import os
import stat
import struct
import sys

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "addon/runtime"))
from native_registry import elf_abi
from native_runtime import LIBRARIES, ALIASES, LIB, LAUNCHER, RECEIPT, PINNED, parse_manifest, ENGINE, ENGINE_LIMIT


def identity(info):
    return (info.st_dev, info.st_ino, info.st_mode, info.st_size,
            info.st_mtime_ns, info.st_ctime_ns)


def read_checked(path, digest):
    if path.resolve(strict=True) != path.absolute():
        raise ValueError("Native runtime path contains a symlink")
    fd = os.open(path, os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK)
    with os.fdopen(fd, "rb") as source:
        before = os.fstat(source.fileno())
        if not stat.S_ISREG(before.st_mode) or before.st_size > 128 * 1024 * 1024:
            raise ValueError("Invalid native runtime file")
        data = source.read()
        if (hashlib.sha256(data).hexdigest() != digest
                or identity(before) != identity(os.fstat(source.fileno()))):
            raise ValueError("Native runtime SHA256 mismatch: " + str(path))
        return data


def static_arm64(data):
    if elf_abi(data[:64]) != "aarch64":
        raise ValueError("Native launcher ABI mismatch")
    # ELF64 program headers: deny PT_INTERP and PT_DYNAMIC, require PT_LOAD.
    phoff = struct.unpack_from("<Q", data, 32)[0]
    entsize, count = struct.unpack_from("<HH", data, 54)
    if (struct.unpack_from("<H", data, 16)[0] != 2 or phoff < 64 or
            entsize != 56 or not 1 <= count <= 128 or phoff + entsize * count > len(data)):
        raise ValueError("Invalid native launcher program headers")
    types = {struct.unpack_from("<I", data, phoff + index * entsize)[0] for index in range(count)}
    if types & {2, 3} or 1 not in types:
        raise ValueError("Native launcher must be statically linked")


def verified_files(runtime, runtime_sha, launcher, launcher_sha, arch, *, engine=None, engine_sha=None):
    if (engine is None) != (engine_sha is None):
        raise ValueError("Packaged engine and SHA256 must be supplied together")
    if arch != "ng":
        raise ValueError("Native runtime overlay is NG-only until NE is physically qualified")
    runtime, launcher = runtime.absolute(), launcher.absolute()
    path = runtime / "SHA256SUMS"
    records = parse_manifest(read_checked(path, runtime_sha))
    output = {}
    for name in LIBRARIES:
        source_name = "lib/" + name
        if source_name not in records:
            raise ValueError("Missing native library: " + name)
        data = read_checked(runtime / source_name, records[source_name])
        if elf_abi(data[:64]) != "aarch64":
            raise ValueError("Native library ABI mismatch: " + name)
        target = LIB + name
        if target in PINNED and records[source_name] != PINNED[target]:
            raise ValueError("Unaccredited R12 graphics provider or loader")
        output[target] = data
    data = read_checked(launcher, launcher_sha)
    static_arm64(data)
    output[LAUNCHER] = data
    # Bind the same verified Mali inode to both logical names in the game
    # namespace; no duplicate 44 MiB driver and no package symlink.
    for name in ALIASES:
        output[LIB + name] = b""
    if engine is not None:
        data = read_checked(engine.absolute(), engine_sha)
        if not 64 <= len(data) <= ENGINE_LIMIT or elf_abi(data[:64]) != "aarch64":
            raise ValueError("Invalid packaged engine ABI or size")
        if struct.unpack_from("<H", data, 16)[0] not in {2, 3}:
            raise ValueError("Packaged engine must be ELF executable or PIE")
        output[ENGINE] = data
    receipt = {"schema": "emuelec-native-runtime/2" if engine is not None else "emuelec-native-runtime/1", "platform": arch,
               "source_manifest_sha256": runtime_sha,
               "files": {name: hashlib.sha256(data).hexdigest() for name, data in output.items()}}
    output[RECEIPT] = (json.dumps(receipt, sort_keys=True, indent=2) + "\n").encode()
    return output
