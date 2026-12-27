"""Build-time admission of the private ARM64 Vulkan provider.

No installation, device access or activation is performed here.
The driver must be built from the separately maintained masQelec fork.
"""
import argparse
import hashlib
import json
from pathlib import Path
import re
import subprocess

SOURCE_COMMIT = "2f43c3a4bac4773242bd7ee6424bde26b2a1bfff"
FILES = {"libvulkan.so.1": "libvulkan.so.1",
         "libvulkan_panfrost.so": None}


def inspect(path, soname):
    if path.is_symlink() or not path.is_file():
        raise ValueError("Expected a regular provider file: " + str(path))
    data = path.read_bytes()
    if (len(data) < 64 or data[:7] != b"\x7fELF\x02\x01\x01"
            or int.from_bytes(data[16:18], "little") != 3
            or int.from_bytes(data[18:20], "little") != 183):
        raise ValueError("Expected an AArch64 shared object")
    report = subprocess.check_output(["readelf", "-W", "-d", str(path)], text=True)
    if re.search(r"\((?:RUNPATH|RPATH)\)", report):
        raise ValueError("Unexpected embedded library path")
    if soname and not re.search(r"\(SONAME\).*?\[" + re.escape(soname) + r"\]", report):
        raise ValueError("Unexpected Vulkan loader SONAME")
    return {"sha256": hashlib.sha256(data).hexdigest(),
            "bytes": len(data),
            "needed": sorted(set(re.findall(r"\(NEEDED\).*?\[([^\]]+)\]", report)))}


def receipt(directory, commit, driver_sha, loader_sha):
    if not re.fullmatch(r"[0-9a-f]{40}", commit):
        raise ValueError("Full driver source commit required")
    if not re.fullmatch(r"[0-9a-f]{64}", driver_sha):
        raise ValueError("Expected driver digest required")
    if not re.fullmatch(r"[0-9a-f]{64}", loader_sha):
        raise ValueError("Expected loader digest from the validated manifest required")
    files = {name: inspect(directory / name, soname) for name, soname in FILES.items()}
    if files["libvulkan.so.1"]["sha256"] != loader_sha:
        raise ValueError("Unaccredited Vulkan loader")
    if files["libvulkan_panfrost.so"]["sha256"] != driver_sha:
        raise ValueError("Vulkan driver digest mismatch")
    return {"schema": "emuelec-vulkan-provider/1", "abi": "aarch64",
            "source": "https://github.com/masQelec/mali-panvk",
            "commit": commit, "files": files}


def verified_build_provider(directory):
    """Check the local build receipt before an isolated experimental engine build.

    It is intentionally not an admission to the production runtime.
    """
    path = directory / "receipt.json"
    if path.is_symlink() or not path.is_file():
        raise ValueError("Missing Vulkan build receipt")
    stored = json.loads(path.read_bytes())
    if not isinstance(stored, dict) or stored.get("commit") != SOURCE_COMMIT:
        raise ValueError("Unexpected Vulkan source commit")
    files = stored.get("files")
    if not isinstance(files, dict) or set(files) != set(FILES):
        raise ValueError("Unexpected Vulkan build files")
    actual = receipt(directory, SOURCE_COMMIT,
                     files["libvulkan_panfrost.so"]["sha256"],
                     files["libvulkan.so.1"]["sha256"])
    if actual != stored:
        raise ValueError("Vulkan build receipt mismatch")
    return actual


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("directory", type=Path)
    parser.add_argument("commit")
    parser.add_argument("driver_sha")
    parser.add_argument("loader_sha", help="SHA256 from the validated VK16 loader manifest")
    args = parser.parse_args()
    print(json.dumps(receipt(args.directory, args.commit, args.driver_sha, args.loader_sha),
                     indent=2, sort_keys=True))
