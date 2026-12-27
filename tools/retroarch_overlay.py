"""Verify the explicit local R23 RetroArch build receipt (not physical proof)."""
import hashlib
import json
from pathlib import Path
import struct
import re
import subprocess
import sys

SOURCE = "850cc561968846b08a268421bf904d680724f303"
PATCH = Path(__file__).resolve().parent / "src/retroarch-r23.patch"


def digest(data):
    return hashlib.sha256(data).hexdigest()


def receipt(directory, arch, filename="retroarch"):
    binary = directory / filename
    if binary.is_symlink() or not binary.is_file():
        raise ValueError("Invalid RetroArch binary")
    data = binary.read_bytes()
    expected = {"ng": (1, 40), "ne": (2, 183)}[arch]
    if (len(data) < 64 or data[:4] != b"\x7fELF" or data[5:7] != b"\x01\x01"
            or (data[4], struct.unpack_from("<H", data, 18)[0]) != expected):
        raise ValueError("RetroArch ABI mismatch")
    if arch == "ng" and struct.unpack_from("<I", data, 36)[0] & 0x600 != 0x400:
        raise ValueError("RetroArch ARM hard-float required")
    if b"Salir del juego?\nAceptar: salir\nAtras: cancelar" in data:
        raise ValueError("Obsolete R23 confirmation implementation found")
    if b"MASQELEC_UNIVERSAL_MENU_V1" not in data:
        raise ValueError("Missing independent pause menu in RetroArch build")
    return {"arch": arch, "source": SOURCE, "patch_sha256": digest(PATCH.read_bytes()),
            "sha256": digest(data)}, data


def needed(path):
    report = subprocess.check_output(["readelf", "-W", "-d", str(path)], text=True)
    if re.search(r"\((?:RUNPATH|RPATH)\)", report):
        raise ValueError("Unexpected RetroArch library search path")
    return set(re.findall(r"\(NEEDED\).*?\[([^\]]+)\]", report))


def verified_bytes(directory, arch, reference=None):
    expected, data = receipt(directory, arch)
    if b"MASQELEC_VULKAN_MENU_V1" in data:
        raise ValueError("Experimental Vulkan binary cannot replace GLES")
    path = directory / "retroarch-build.json"
    if path.is_symlink() or json.loads(path.read_bytes()) != expected:
        raise ValueError("Incorrect RetroArch build receipt")
    if reference is not None and needed(directory / "retroarch") != needed(reference):
        raise ValueError("RetroArch shared-library dependency continuity failed")
    return data


if __name__ == "__main__":
    arch, directory = sys.argv[1:]
    directory = Path(directory)
    information, _ = receipt(directory, arch)
    with (directory / "retroarch-build.json").open("x") as stream:
        json.dump(information, stream, indent=2, sort_keys=True)
        stream.write("\n")
    print(json.dumps(information, sort_keys=True))
