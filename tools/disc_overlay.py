"""Explicit development overlay for the four accredited disc core binaries."""
import hashlib
import importlib.util
import json
from pathlib import Path
import subprocess

spec = importlib.util.spec_from_file_location("build_disc_cores", Path(__file__).with_name("build-disc-cores.py"))
builder = importlib.util.module_from_spec(spec)
spec.loader.exec_module(builder)

PINS = {
    ("ng", "flycast"): "d4b7fd07e0d06cb0486f75130d3ef455e8be1af6d5d0c9fb58664cf622664c2d",
    ("ne", "flycast"): "7ea6b133a6be14034ba7f413d24d6d3d1957bd16019842f7b06919c4b13a2f66",
    ("ng", "ppsspp"): "2ecb19b2c2afb090d052adea020217866ff718dec5f6d440821f319cd2e6dcbb",
    ("ne", "ppsspp"): "def9707a4028899990e3e4ed8786f36a839a6be9c4dcef999623f0ad3239219b",
}


def digest(data):
    return hashlib.sha256(data).hexdigest()


def verified_files(work, arch):
    result = {}
    work = Path(work)
    for core, spec in builder.CORES.items():
        area = work / arch / core / "artifact"
        binary = area / (spec["target"] + ".so")
        license_path = area / spec["license"]
        receipt = json.loads((area / "core-build.json").read_bytes())
        data, license_data = binary.read_bytes(), license_path.read_bytes()
        builder.common.verify_elf(binary, arch)
        if (digest(data) != PINS[arch, core] or receipt["sha256"] != digest(data)
                or receipt["bytes"] != len(data) or receipt["arch"] != arch
                or receipt["core"] != core or receipt["revision"] != spec["revision"]
                or receipt["source"] != spec["repo"]
                or receipt["license_sha256"] != digest(license_data)
                or hashlib.sha1(f"blob {len(license_data)}\0".encode() + license_data).hexdigest() != spec["license_blob"]):
            raise ValueError(f"Disc artifact mismatch: {arch}/{core}")
        result[f"cores/{binary.name}"] = data
        result[f"licenses/{core}/{spec['license']}"] = license_data
        result[f"licenses/{core}/source.json"] = (json.dumps(receipt, sort_keys=True, indent=2) + "\n").encode()
    # Read assets directly from the pinned Git object, never from mutable working files.
    source = work / "sources/ppsspp"
    revision = builder.CORES["ppsspp"]["revision"]
    rows = subprocess.check_output(["git", "-C", str(source), "ls-tree", "-r", "-z", revision, "--", "assets"]).split(b"\0")
    for row in filter(None, rows):
        meta, raw_name = row.split(b"\t", 1)
        mode, kind, oid = meta.split()
        name = raw_name.decode("utf-8")
        path = Path(name)
        # The pinned web debugger is an optional gitlink, not a Libretro asset.
        if (name, mode, kind, oid) == ("assets/debugger", b"160000", b"commit",
                                      b"9776332f720c854ef26f325a0cf9e32c02115a9c"):
            continue
        if mode not in {b"100644", b"100755"} or kind != b"blob" or path.parts[0] != "assets" or ".." in path.parts:
            raise ValueError(f"Unexpected PPSSPP asset: {name} ({mode!r}, {kind!r})")
        data = subprocess.check_output(["git", "-C", str(source), "cat-file", "blob", oid.decode()])
        if hashlib.sha1(f"blob {len(data)}\0".encode() + data).hexdigest() != oid.decode():
            raise ValueError("PPSSPP asset blob mismatch")
        result["system/PPSSPP/" + path.relative_to("assets").as_posix()] = data
    if "system/PPSSPP/compat.ini" not in result:
        raise ValueError("Missing PPSSPP assets")
    return result
