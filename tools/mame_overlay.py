"""Explicit, non-commercial lab overlay of the four reviewed MAME builds."""
import hashlib
import json
from pathlib import Path
import struct

# The exact binaries reported by the maintainer after the cross-compilation.
BINARIES = {
    "ng": {"mame2003_plus": "e86c0cce4adfa826ac3c070aad42919f9dad756788f844fb35177a34cad87c4a",
           "mame2010": "774be9383d79f0c5555374a5bde4fab82a8026472c05ecb10072ec8479f4b31c"},
    "ne": {"mame2003_plus": "da92b4b07a0ad1d483e3ad7bb24da537f5670561dc7faa8bfc07990595259ed8",
           "mame2010": "e904879fc0c2a7615d838d3374a66adbb6ac3cbcb58cad5b3104955915879c55"},
}
SOURCES = {
    "mame2003_plus": (
        "mame2003-plus-libretro", "465e91a8d325dbf29ae668938cb9fa71715d1a2e",
        "590c5cb06125655f456d315012a2959ad420b1e7c9520a6220867ac0ca2922a5",
        "LICENSE.md", "11af6f413517d1d65cd5cafbe3984be20dc2a64f",
        {"libm.so.6", "libc.so.6"}),
    "mame2010": (
        "mame2010-libretro", "c5b413b71e0a290c57fc351562cd47ba75bac105",
        "38270732ef2b503583e96a3c83cd5ba8d4ca6510d1f24f2b00bf6703eb74070d",
        "license.txt", "a522d34b6e50dea7ef1aedfb69a108c4973bc231",
        {"libstdc++.so.6", "libz.so.1", "libm.so.6", "libgcc_s.so.1", "libc.so.6"}),
}


def digest(data):
    return hashlib.sha256(data).hexdigest()


def verified_files(work, arch):
    """Return only exact pinned binaries and notices; no arbitrary overlay paths."""
    result = {}
    for core, expected in BINARIES[arch].items():
        repo, revision, archive, license_name, license_blob, needed = SOURCES[core]
        directory = Path(work) / arch / core / "artifact"
        receipt = json.loads((directory / "core-build.json").read_bytes())
        name = f"{core}_libretro.so"
        data = (directory / name).read_bytes()
        license_data = (directory / license_name).read_bytes()
        license_hash = hashlib.sha1(f"blob {len(license_data)}\0".encode() + license_data).hexdigest()
        if (receipt.get("arch") != arch or receipt.get("core") != core
                or receipt.get("source") != repo or receipt.get("revision") != revision
                or receipt.get("archive_sha256") != archive
                or receipt.get("sha256") != expected or digest(data) != expected
                or receipt.get("bytes") != len(data)
                or set(receipt.get("needed", ())) != needed
                or receipt.get("license_sha256") != digest(license_data)
                or license_hash != license_blob):
            raise ValueError(f"Unverified MAME build: {arch}/{core}")
        cls, machine = (1, 40) if arch == "ng" else (2, 183)
        if (len(data) < 64 or data[:7] != b"\x7fELF" + bytes((cls, 1, 1))
                or struct.unpack_from("<HH", data, 16) != (3, machine)
                or (arch == "ng" and struct.unpack_from("<I", data, 36)[0] & 0x600 != 0x400)):
            raise ValueError(f"Wrong MAME ABI: {arch}/{core}")
        result[f"cores/{name}"] = data
        result[f"licenses/{core}/{license_name}"] = license_data
        result[f"licenses/{core}/source.json"] = (json.dumps({
            "source": f"https://github.com/libretro/{repo}/archive/{revision}.tar.gz",
            "revision": revision, "archive_sha256": archive, "binary_sha256": expected,
            "noncommercial": True,
        }, indent=2, sort_keys=True) + "\n").encode()
    return result
