"""Close ARM64 Vulkan dependencies without ever borrowing NG ARM32 libraries."""
from pathlib import Path
import hashlib
import os
import re
import subprocess
from tempfile import TemporaryDirectory

from native_runtime import LIB, LIBRARIES as NATIVE_LIBRARIES, PINNED
from native_runtime_overlay import read_checked
from retroarch_overlay import needed
from vulkan_runtime import PREFIX, NG_CORE, NG_SHARED, NG_EXTRA, ENGINE

NE_MANIFEST = "e56368034f22c4ea7c17a3238a70cade641cb36cf6b77541b895a802937ed63f"
SONAME = re.compile(r"[A-Za-z0-9_+.-]+\.so(?:\.[A-Za-z0-9_.-]+)*")


def manifest_records(path):
    raw = path.read_bytes()
    if len(raw) > 4 * 1024 * 1024:
        raise ValueError("Oversized dependency manifest")
    result = {}
    for line in raw.decode().splitlines():
        digest, name = line.split("  ", 1)
        name = name.removeprefix("./")
        if (not re.fullmatch(r"[a-f0-9]{64}", digest) or name in result
                or Path(name).as_posix() != name or Path(name).is_absolute()
                or ".." in Path(name).parts):
            raise ValueError("Invalid dependency manifest")
        result[name] = digest
    return result


def arm64(path, *, executable=False):
    with path.open("rb") as file:
        header = file.read(64)
    if (header[:7] != b"\x7fELF\x02\x01\x01" or len(header) != 64
            or int.from_bytes(header[18:20], "little") != 183):
        raise ValueError("Private Vulkan dependency is not AArch64: " + path.name)
    if not executable and int.from_bytes(header[16:18], "little") != 3:
        raise ValueError("Private Vulkan dependency must be a shared object")
    report = subprocess.check_output(["readelf", "-W", "-n", "-V", "-l", str(path)], text=True,
                                     env={**os.environ, "LC_ALL": "C"})
    versions = re.findall(r"OS: Linux, ABI: (\d+)\.(\d+)\.(\d+)", report)
    if any(tuple(map(int, v)) > (4, 9, 269) for v in versions):
        raise ValueError("Private Vulkan requires Linux 4.9-compatible ELF: " + path.name)
    if executable and (not versions or "Requesting program interpreter: /lib/ld-linux-aarch64.so.1" not in report):
        raise ValueError("Missing real private kernel ABI or ARM64 interpreter")
    # Reject newer numeric GLIBC requirements; the pinned R12 libc is 2.38.
    if any(tuple(map(int, v.split("."))) > (2, 38)
           for v in re.findall(r"Name: GLIBC_(\d+(?:\.\d+)+)", report)):
        raise ValueError("Private Vulkan dependency requires newer glibc: " + path.name)
    return needed(path)


def extra_closure(engine, provider, ne_runtime, extra_runtime, extra_sha, native):
    """Reuse the pinned NE core, shared R12 runtime, and original VK18B8 dependencies."""
    if not native or any(native.get(name) is None for name in NG_SHARED):
        raise ValueError("NG Vulkan requires the complete verified R12 native runtime")
    for name, digest in PINNED.items():
        if hashlib.sha256(native[name]).hexdigest() != digest:
            raise ValueError("NG private loader or Mali does not match R12")
    if hashlib.sha256((ne_runtime / "SHA256SUMS").read_bytes()).hexdigest() != NE_MANIFEST:
        raise ValueError("Expected the pinned NE runtime")
    core_name = "cores/snes9x_libretro.so"
    core = read_checked(ne_runtime / core_name, manifest_records(ne_runtime / "SHA256SUMS")[core_name])
    if not re.fullmatch(r"[a-f0-9]{64}", extra_sha) or hashlib.sha256(
            (extra_runtime / "SHA256SUMS").read_bytes()).hexdigest() != extra_sha:
        raise ValueError("Unverified VK18 private dependencies manifest")
    records = manifest_records(extra_runtime / "SHA256SUMS")
    with TemporaryDirectory(prefix="ng-vulkan-closure-") as work:
        work = Path(work)
        def stage(name, data):
            path = work / name
            path.write_bytes(data)
            return path
        files = {Path(name).name: stage(Path(name).name, native[name]) for name in NG_SHARED}
        for name in ("libvulkan.so.1", "libvulkan_panfrost.so"):
            files[name] = provider / name
        output = {NG_CORE: core}
        pending = [(engine / "retroarch-vulkan", True), (stage("snes9x_libretro.so", core), False)]
        pending.extend((p, False) for p in files.values())
        seen = set()
        while pending:
            path, executable = pending.pop()
            if path in seen:
                continue
            seen.add(path)
            for name in arm64(path, executable=executable):
                if name in files:
                    continue
                if not SONAME.fullmatch(name) or name not in {Path(n).name for n in records if n.startswith("lib/")}:
                    raise ValueError("Missing verified NG Vulkan dependency: " + name)
                if name in ("libEGL.so.1", "libGLESv2.so.2") or name in NATIVE_LIBRARIES:
                    raise ValueError("Unsafe private library alias/replacement: " + name)
                key = "lib/" + name
                data = read_checked(extra_runtime / key, records[key])
                output[NG_EXTRA + name] = data
                path = stage(name, data)
                files[name] = path
                pending.append((path, False))
        return output
