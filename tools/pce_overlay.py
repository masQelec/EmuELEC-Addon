"""Verified opt-in Beetle PCE Fast core overlay for NG and NE."""
import hashlib
import importlib.util
import json
from pathlib import Path

spec = importlib.util.spec_from_file_location("build_pce", Path(__file__).with_name("build-pce-fast.py"))
builder = importlib.util.module_from_spec(spec)
spec.loader.exec_module(builder)


def verified_files(work, arch):
    source = Path(work) / arch / builder.CORE / "artifact"
    receipt = json.loads((source / "core-build.json").read_bytes())
    binary = source / builder.BINARY
    notice_path = source / "COPYING"
    binary_bytes = binary.read_bytes()
    notice = notice_path.read_bytes()
    blob = hashlib.sha1(f"blob {len(notice)}\0".encode() + notice).hexdigest()
    if (receipt.get("arch") != arch or receipt.get("core") != builder.CORE
            or receipt.get("source") != builder.REPOSITORY
            or receipt.get("revision") != builder.REVISION
            or receipt.get("bytes") != len(binary_bytes)
            or receipt.get("sha256") != hashlib.sha256(binary_bytes).hexdigest()
            or receipt.get("license_sha256") != hashlib.sha256(notice).hexdigest()
            or receipt.get("license_git_blob") != builder.LICENSE_BLOB
            or blob != builder.LICENSE_BLOB
            or not isinstance(receipt.get("needed"), list)
            or not all(isinstance(s, str) for s in receipt["needed"])):
        raise ValueError(f"Unverified PCE candidate: {arch}")
    builder.common.verify_elf(binary, arch)
    return {
        "cores/" + builder.BINARY: binary_bytes,
        "licenses/" + builder.CORE + "/COPYING": notice,
        "licenses/" + builder.CORE + "/source.json": (
            json.dumps({"source": builder.REPOSITORY, "revision": builder.REVISION,
                        "binary_sha256": receipt["sha256"],
                        "license_git_blob": builder.LICENSE_BLOB,
                        "license": "GPL-2.0-only"},
                       sort_keys=True, indent=2) + "\n").encode(),
    }
