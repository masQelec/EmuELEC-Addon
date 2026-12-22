#!/usr/bin/env python3
"""Build a batch of pinned platform cores without changing the existing SDK."""
import argparse
import hashlib
import importlib.util
import json
from pathlib import Path
import re
import shutil
import subprocess
import tarfile
import tempfile
import urllib.request

# Reuse the already exercised SDK, static ABI gate and logging helpers.
spec = importlib.util.spec_from_file_location("build_mame", Path(__file__).with_name("build-mame.py"))
common = importlib.util.module_from_spec(spec)
spec.loader.exec_module(common)

# Pin the source archives from the existing KodiELEC/EmuELEC recipes.
# Fields: upstream, revision, archive SHA-256, license path, output basename, cache package.
CORES = {
    "picodrive": ("kodi-game/picodrive", "d96dd4cd76576a557c9e902b5f1e3f5f9dc22e3a",
                  "90db059f7b448a13f03a380519a7d4fec63a923d14430163c31958aeb9f1ec51",
                  "COPYING", "picodrive_libretro.so", "libretro-picodrive"),
    "melonds": ("libretro/melonds", "7a3c11ff970cd36ca806961fae6db94b30dd5401",
                "382d7522a626a7bd590b4d5dca0d76a2dd0805f41ab6ec130b683ee45b4a937d",
                "LICENSE", "melonds_libretro.so", "melonds"),
    "mupen64plus-next": ("libretro/mupen64plus-libretro-nx", "222acbd3f98391458a047874d0372fe78e14fe94",
                         "9e55fa83f2313f9b80a369d77457ec216e5774ef2d486083ad8661aa94a4dbd1",
                         "LICENSE", "mupen64plus_next_libretro.so", "mupen64plus-nx"),
}


REUSE_PINS = {
    ("ne", "melonds"): (
        "316a08d0ae3412e4f70199f73afa82369a3a5b7a06b08f0221bac84735ad7ce9",
        "94a9ed024d3859793618152ea559a168bbcbb5e2",
        {"libstdc++.so.6", "libm.so.6", "libgcc_s.so.1", "libc.so.6"}),
    ("ng", "picodrive"): (
        "89c9f2b88fe44e12dc43473249829fc92f394c9307903d33b934e7832c9f4f0d",
        "c0f5a3ca8346a5d12bc1a66214ff208aadc0abc0",
        {"libm.so.6", "libc.so.6"}),
    ("ne", "picodrive"): (
        "53c5d1476dff4ec8d72dc78880f65197251efb2cdfb7b99f26864f06107a9f35",
        "c0f5a3ca8346a5d12bc1a66214ff208aadc0abc0",
        {"libm.so.6", "libc.so.6"}),
    ("ng", "melonds"): (
        "8dfea14ac9dbd6ebc91752f4184cf2a5f25116ee91e77e7573ba4a8f8e550c05",
        "94a9ed024d3859793618152ea559a168bbcbb5e2",
        {"libstdc++.so.6", "libm.so.6", "libgcc_s.so.1", "libc.so.6"}),
    ("ne", "mupen64plus-next"): (
        "27c4ecf37e651154abdc18c3303c1ad3a458a685b843e2a225584ac73e47dd80",
        "d159169d1050894d3ea3b98e1c965c4058208fe1",
        {"libMali.so", "libstdc++.so.6", "libm.so.6", "libgcc_s.so.1", "libc.so.6"}),
    ("ng", "mupen64plus-next"): (
        "c1b83e60be6bbcd8bc513b1471c22a8a469253b8eb25ba6365688b520ac4311f",
        "d159169d1050894d3ea3b98e1c965c4058208fe1",
        {"libEGL.so", "libGLESv2.so", "libstdc++.so.6", "libm.so.6", "libgcc_s.so.1", "libc.so.6"}),
}


def retry_paths(retry):
    return () if retry is None else (retry,) if isinstance(retry, Path) else tuple(retry)


def archive_for(work, roots, core, retry=None):
    repo, revision, digest, _, _, package = CORES[core]
    for directory in retry_paths(retry):
        prior = directory / f"{core}-{revision}.tar.gz"
        if prior.is_file():
            if common.sha(prior) != digest:
                raise ValueError(f"Prior archive SHA-256 mismatch: {prior}")
            print(f"ARCHIVE_REUSED={prior}", flush=True)
            return prior
    for root in roots:
        for folder in (root / "sources" / package, root / "sources" / f"libretro-{core}"):
            for path in sorted(folder.glob("*.tar.gz")):
                if common.sha(path) == digest:
                    return path
    url = f"https://github.com/{repo}/archive/{revision}.tar.gz"
    destination = work / f"{core}-{revision}.tar.gz"
    print(f"DOWNLOAD={url}", flush=True)
    with urllib.request.urlopen(url, timeout=120) as response, destination.open("xb") as stream:
        shutil.copyfileobj(response, stream)
    if common.sha(destination) != digest:
        raise ValueError(f"Source SHA-256 mismatch: {destination}")
    return destination


def command_for(core, arch, tools, sysroot, jobs):
    ng = arch == "ng"
    cc, cxx = (f'{tools[name]} --sysroot={sysroot}' for name in ("gcc", "g++"))
    flags = "-march=armv8-a" + (" -mfpu=neon-fp-armv8 -mfloat-abi=hard" if ng else "")
    if core in {"mupen64plus-next", "melonds"} and not ng:
        # GCC 13 outlined atomics were unresolved at NE link time.
        # Emit baseline ARMv8 atomics directly; do not add a runtime libgcc variant.
        flags += " -mno-outline-atomics"
    cxx_flags = flags + (" -include functional" if core == "melonds" else "")
    command = ["env", f"CFLAGS={flags}", f"CXXFLAGS={cxx_flags}", "make", f"-j{jobs}",
               f"CC={cc}", f"CXX={cxx}", f"AR={tools['ar']}", f"RANLIB={tools['ranlib']}",
               f"NM={tools['nm']}"]
    if core == "picodrive":
        # Conservative C cores on NG; no build-time host Cyclone generator or extra assembler.
        # The SH2 dynarec behavior/performance must still be measured on target.
        command += ["-f", "Makefile.libretro",
                    "platform=armv8-neon-hardfloat" if ng else "platform=arm64",
                    "ARCH=arm" if ng else "ARCH=aarch64", "NO_ARM_ASM=1",
                    # The upstream fallback ??? expands to filenames (e.g. jni) in a tarball.
                    f"GIT_REVISION=-{CORES[core][1][:7]}",
                    f"AS={Path(tools['gcc']).with_name(Path(tools['gcc']).name.removesuffix('gcc') + 'as')}"]
    elif core == "melonds":
        # Prevent host uname from selecting x86 OpenGL or x86 JIT.
        # Preinclude C++ <functional> before the old core's bind macro can shadow std::bind.
        command += ["platform=unix", "ARCH=arm" if ng else "ARCH=arm64",
                    "HAVE_NEON=1", "HAVE_OPENGL=0", "HAVE_OPENGLES3=0", "HAVE_WIFI=0"]
    elif core == "mupen64plus-next":
        # GLideN64 GLES3, no Vulkan/parallel RDP. Target graphics must be verified physically.
        command += ["platform=AMLG12B" if ng else "platform=arm64_cortex_a53_gles3",
                    "HAVE_PARALLEL_RDP=0", "HAVE_PARALLEL_RSP=0", "LLE=0", "HAVE_THR_AL=0"]
    else:
        raise ValueError("Unsupported core")
    return command


def build(work, core, arch, source, tools, sysroot, jobs):
    if shutil.disk_usage(work).free < 15 * 1024**3:
        raise RuntimeError("Less than 15 GiB available; preserve the laboratory")
    repo, revision, digest, license_name, binary_name, _ = CORES[core]
    area = work / arch / core
    area.mkdir(parents=True)
    with tarfile.open(source, "r:gz") as archive:
        archive.extractall(area, filter="data")
    roots = list(area.iterdir())
    if len(roots) != 1 or not (roots[0] / "Makefile").is_file():
        raise ValueError("Unexpected source layout")
    src = roots[0]
    command = command_for(core, arch, tools, sysroot, jobs)
    print(f"BUILD={arch}/{core} LOG={area / 'build.log'}", flush=True)
    common.run(command, src, area / "build.log")
    binary = src / binary_name
    common.verify_elf(binary, arch)
    symbols = subprocess.check_output([tools["readelf"], "--wide", "--dyn-syms", str(binary)], text=True)
    exports = {line.split()[-1].split("@")[0] for line in symbols.splitlines()
               if " GLOBAL " in line and " UND " not in line}
    if not {"retro_init", "retro_load_game", "retro_run", "retro_deinit"} <= exports:
        raise ValueError(f"Missing Libretro exports: {binary}")
    dynamic = subprocess.check_output([tools["readelf"], "-d", str(binary)], text=True)
    needed = re.findall(r"Shared library: \[([^\]]+)\]", dynamic)
    out = area / "artifact"
    out.mkdir()
    target = out / binary_name
    shutil.copyfile(binary, target)
    shutil.copyfile(src / license_name, out / Path(license_name).name)
    receipt = {"arch": arch, "core": core, "source": repo, "revision": revision,
               "archive_sha256": digest, "sha256": common.sha(target), "bytes": target.stat().st_size,
               "needed": needed, "sdk": tools["gcc"], "sysroot": str(sysroot),
               "compiler": subprocess.check_output([tools["gcc"], "--version"], text=True).splitlines()[0],
               "license_sha256": common.sha(out / Path(license_name).name), "command": command}
    (out / "core-build.json").write_text(json.dumps(receipt, sort_keys=True, indent=2) + "\n")
    print(f"CORE_OK={arch}/{core} SHA256={receipt['sha256']} NEEDED={','.join(needed)}", flush=True)


def verified_artifact(source, core, arch):
    """Check exact reported binaries, upstream notice and ABI before reuse or packaging."""
    expected, license_blob, needed = REUSE_PINS[(arch, core)]
    repo, revision, archive, license_name, binary_name, _ = CORES[core]
    raw = (source / "core-build.json").read_bytes()
    receipt = json.loads(raw)
    binary = source / binary_name
    license_path = source / Path(license_name).name
    data = binary.read_bytes()
    license_data = license_path.read_bytes()
    blob = hashlib.sha1(f"blob {len(license_data)}\0".encode() + license_data).hexdigest()
    if (receipt.get("arch") != arch or receipt.get("core") != core
            or receipt.get("source") != repo or receipt.get("revision") != revision
            or receipt.get("archive_sha256") != archive
            or receipt.get("sha256") != expected or hashlib.sha256(data).hexdigest() != expected
            or receipt.get("bytes") != len(data)
            or set(receipt.get("needed", ())) != needed
            or receipt.get("license_sha256") != hashlib.sha256(license_data).hexdigest()
            or blob != license_blob):
        raise ValueError(f"Prior core does not match the reviewed pin: {arch}/{core}")
    common.verify_elf(binary, arch)
    return {binary_name: data, Path(license_name).name: license_data, "core-build.json": raw}


def reuse_candidate(retry, work, core, arch):
    """Reuse only previously reported, pinned successful binaries."""
    pin = REUSE_PINS.get((arch, core))
    if not retry_paths(retry) or pin is None:
        return False
    expected, _, needed = pin
    source = next((directory / arch / core / "artifact" for directory in retry_paths(retry)
                   if (directory / arch / core / "artifact").is_dir()), None)
    if source is None:
        return False
    files = verified_artifact(source, core, arch)
    output = work / arch / core / "artifact"
    output.mkdir(parents=True)
    for name, data in files.items():
        (output / name).write_bytes(data)
    (output.parent / "reuse.json").write_text(json.dumps({"source": str(source), "sha256": expected}) + "\n")
    print(f"CORE_REUSED={arch}/{core} SHA256={expected} NEEDED={','.join(sorted(needed))}", flush=True)
    return True


def probe_sdk(arch, sysroot):
    """Report likely inputs for PSP/Flycast; presence is not ABI/runtime accreditation."""
    libraries = ("GLESv2", "EGL", "SDL2", "avcodec", "avformat", "avutil",
                 "swscale", "swresample", "zip", "png", "z", "asound")
    roots = (sysroot / "usr/lib", sysroot / "lib", sysroot / "usr/lib64", sysroot / "lib64")
    present = {name: any(any(root.glob(f"lib{name}*.so*")) for root in roots) for name in libraries}
    headers = ("GLES2/gl2.h", "GLES3/gl3.h", "EGL/egl.h", "SDL2/SDL.h",
               "libavcodec/avcodec.h", "zip.h", "alsa/asoundlib.h")
    header_status = {name: (sysroot / "usr/include" / name).is_file()
                     or (sysroot / "usr/include/ffmpeg" / name).is_file() for name in headers}
    print(f"SDK_PROBE={arch} " + json.dumps({"libraries": present, "headers": header_status},
                                           sort_keys=True), flush=True)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--kodi-root", required=True, type=Path)
    parser.add_argument("--lab-root", required=True, type=Path)
    parser.add_argument("--reference-root", type=Path)
    parser.add_argument("--retry-from", type=Path, action="append", default=[],
                        help="reuse verified archives and pinned successful cores; repeat for prior audits")
    parser.add_argument("--core", action="append", choices=tuple(CORES), help="select one or more; default all")
    parser.add_argument("--arch", choices=(*common.ARCHES, "both"), default="both")
    parser.add_argument("--jobs", type=int, default=4, choices=range(1, 7))
    args = parser.parse_args()
    kodi = args.kodi_root.resolve(strict=True)
    audit = args.lab_root.resolve(strict=True) / "audit"
    if not audit.is_dir() or shutil.disk_usage(audit).free < 15 * 1024**3:
        parser.error("Existing audit directory and at least 15 GiB free required")
    retry = [path.resolve(strict=True) for path in args.retry_from]
    if any(not path.is_dir() or not path.is_relative_to(audit) or path == audit for path in retry):
        parser.error("Retry source must be a prior directory within the laboratory audit")
    roots = [kodi]
    if args.reference_root:
        roots.append(args.reference_root.resolve(strict=True))
    arches = list(common.ARCHES) if args.arch == "both" else [args.arch]
    sdks = {arch: common.sdk(kodi, arch) for arch in arches}
    if not retry:
        for arch, (_, sysroot) in sdks.items():
            probe_sdk(arch, sysroot)
    work = Path(tempfile.mkdtemp(prefix="platform-cores-", dir=audit))
    print(f"OUTPUT={work}", flush=True)
    failures = []
    for core in dict.fromkeys(args.core or CORES):
        try:
            source = archive_for(work, roots, core, retry)
        except (OSError, ValueError) as error:
            print(f"SOURCE_FAILED={core} {error}", flush=True)
            failures.append(core)
            continue
        for arch in arches:
            try:
                if not reuse_candidate(retry, work, core, arch):
                    build(work, core, arch, source, *sdks[arch], args.jobs)
            except (OSError, RuntimeError, ValueError, tarfile.TarError, subprocess.SubprocessError) as error:
                print(f"CORE_FAILED={arch}/{core} {error}", flush=True)
                failures.append(f"{arch}/{core}")
    print(f"BUILD_COMPLETE={int(not failures)} FAILED={','.join(failures)}", flush=True)
    return int(bool(failures))


if __name__ == "__main__":
    raise SystemExit(main())
