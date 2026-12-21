#!/usr/bin/env python3
"""Build standalone Libretro MAME candidates with the existing KodiELEC SDK."""
import argparse
import hashlib
import json
from pathlib import Path
import re
import shutil
import struct
import subprocess
import tarfile
import tempfile
import urllib.request

# Source/version/hash from KodiELEC coreelec-21 package.mk, not moving upstream HEAD.
CORES = {
    "mame2003_plus": ("mame2003-plus-libretro", "465e91a8d325dbf29ae668938cb9fa71715d1a2e",
                     "590c5cb06125655f456d315012a2959ad420b1e7c9520a6220867ac0ca2922a5", "LICENSE.md"),
    "mame2010": ("mame2010-libretro", "c5b413b71e0a290c57fc351562cd47ba75bac105",
                 "38270732ef2b503583e96a3c83cd5ba8d4ca6510d1f24f2b00bf6703eb74070d", "docs/license.txt"),
}
ARCHES = {
    "ng": ("Amlogic-ng.arm", "armv8a-libreelec-linux-gnueabihf", 1, 40),
    "ne": ("Amlogic-ne.aarch64", "aarch64-libreelec-linux-gnu", 2, 183),
}


def sha(path):
    with path.open("rb") as stream:
        return hashlib.file_digest(stream, "sha256").hexdigest()


def sdk(kodi, arch):
    build, triple, _, _ = ARCHES[arch]
    root = kodi / f"build.CoreELEC-{build}-21/toolchain"
    sysroot = root / triple / "sysroot"
    tools = {name: str(root / "bin" / f"{triple}-{name}")
             for name in ("gcc", "g++", "ar", "ranlib", "nm", "readelf")}
    if not sysroot.is_dir() or not all(Path(p).is_file() for p in tools.values()):
        raise RuntimeError(f"Incomplete {arch} SDK: {root}")
    machine = subprocess.check_output([tools["gcc"], "-dumpmachine"], text=True).strip()
    if machine != triple:
        raise RuntimeError(f"Unexpected compiler target {machine}")
    return tools, sysroot


def get_archive(kodi, work, core):
    repo, commit, expected, _ = CORES[core]
    cache = kodi / "sources" / f"libretro-{core}"
    for path in sorted(cache.glob("*.tar.gz")):
        if sha(path) == expected:
            return path
    dest = work / f"{repo}-{commit}.tar.gz"
    url = f"https://github.com/libretro/{repo}/archive/{commit}.tar.gz"
    print(f"DOWNLOAD={url}", flush=True)
    with urllib.request.urlopen(url, timeout=120) as response, dest.open("xb") as stream:
        shutil.copyfileobj(response, stream)
    if sha(dest) != expected:
        raise ValueError(f"Source archive SHA-256 mismatch: {dest}")
    return dest


def verify_elf(path, arch):
    with path.open("rb") as stream:
        header = stream.read(64)
    _, _, cls, machine = ARCHES[arch]
    if (len(header) < 64 or header[:4] != b"\x7fELF" or header[4:7] != bytes((cls, 1, 1))
            or struct.unpack_from("<HH", header, 16) != (3, machine)):
        raise ValueError(f"Wrong ELF type/architecture: {path}")
    if arch == "ng" and struct.unpack_from("<I", header, 36)[0] & 0x600 != 0x400:
        raise ValueError(f"Wrong ARM float ABI: {path}")


def run(args, cwd, log):
    with log.open("ab") as stream:
        stream.write(("\n" + repr(args) + "\n").encode())
        stream.flush()
        result = subprocess.run(args, cwd=cwd, stdout=stream, stderr=subprocess.STDOUT)
    if result.returncode:
        raise RuntimeError(f"Build failed ({result.returncode}): {log}")


def compile_one(work, core, arch, archive, tools, sysroot, jobs):
    repo, commit, digest, license_file = CORES[core]
    if shutil.disk_usage(work).free < 15 * 1024**3:
        raise RuntimeError("Less than 15 GiB free before the next compilation")
    area = work / arch / core
    area.mkdir(parents=True)
    with tarfile.open(archive, "r:gz") as source:
        source.extractall(area, filter="data")
    roots = list(area.iterdir())
    if len(roots) != 1 or not (roots[0] / "Makefile").is_file():
        raise ValueError("Unexpected archive layout")
    src = roots[0]
    cc = f'{tools["gcc"]} --sysroot={sysroot}'
    flags = "-march=armv8-a" + (" -mfpu=neon-fp-armv8 -mfloat-abi=hard" if arch == "ng" else "")
    opts = ["platform=unix", f"CC={cc}", f"CXX={tools['g++']} --sysroot={sysroot}",
            f"LD={cc}", f"AR={tools['ar']}",
            f"RANLIB={tools['ranlib']}", f"NM={tools['nm']}"]
    if core == "mame2003_plus":
        # Match the KodiELEC recipe: ARCH empty and compiler-controlled ABI.
        opts += ["ARCH=", f"NATIVE_CC={cc}"]
        # These flags are environment inputs, so the upstream Makefile can append its own.
        opts = ["env", f"CFLAGS={flags}", "make"] + opts
    else:
        opts = ["make"] + opts + ["ARM_ENABLED=1",
                "PTR64=0" if arch == "ng" else "PTR64=1",
                "LCPU=arm" if arch == "ng" else "LCPU=arm64",
                f"PLATCFLAGS={flags}"]
        run(opts + ["maketree"], src, area / "build.log")
    print(f"BUILD={arch}/{core} LOG={area / 'build.log'}", flush=True)
    run(opts + [f"-j{jobs}"], src, area / "build.log")
    binary = src / f"{core}_libretro.so"
    verify_elf(binary, arch)
    symbols = subprocess.check_output([tools["readelf"], "--wide", "--dyn-syms", str(binary)], text=True)
    exports = {line.split()[-1].split("@")[0] for line in symbols.splitlines()
               if " GLOBAL " in line and " UND " not in line}
    if not {"retro_init", "retro_load_game", "retro_run", "retro_deinit"} <= exports:
        raise ValueError(f"Missing Libretro exports: {binary}")
    dynamic = subprocess.check_output([tools["readelf"], "-d", str(binary)], text=True)
    dependencies = re.findall(r"Shared library: \[([^\]]+)\]", dynamic)
    out = area / "artifact"
    out.mkdir()
    target = out / binary.name
    shutil.copyfile(binary, target)
    shutil.copyfile(src / license_file, out / Path(license_file).name)
    receipt = {"arch": arch, "core": core, "source": repo, "revision": commit,
               "archive_sha256": digest, "sha256": sha(target), "bytes": target.stat().st_size,
               "sdk": tools["gcc"], "sysroot": str(sysroot), "needed": dependencies,
               "compiler": subprocess.check_output([tools["gcc"], "--version"], text=True).splitlines()[0],
               "license_sha256": sha(out / Path(license_file).name)}
    (out / "core-build.json").write_text(json.dumps(receipt, sort_keys=True, indent=2) + "\n")
    print(f"CORE_OK={arch}/{core} SHA256={receipt['sha256']} NEEDED={','.join(dependencies)}", flush=True)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--kodi-root", required=True, type=Path)
    parser.add_argument("--lab-root", required=True, type=Path)
    parser.add_argument("--arch", choices=(*ARCHES, "both"), default="both")
    parser.add_argument("--core", choices=(*CORES, "both"), default="mame2003_plus")
    parser.add_argument("--jobs", type=int, default=4, choices=range(1, 7))
    args = parser.parse_args()
    kodi = args.kodi_root.resolve(strict=True)
    audit = args.lab_root.resolve(strict=True) / "audit"
    if not audit.is_dir():
        parser.error("Existing lab audit directory required")
    if shutil.disk_usage(audit).free < 15 * 1024**3:
        parser.error("Less than 15 GiB available; preserve the existing laboratory")
    arches = list(ARCHES) if args.arch == "both" else [args.arch]
    cores = list(CORES) if args.core == "both" else [args.core]
    sdks = {arch: sdk(kodi, arch) for arch in arches}
    work = Path(tempfile.mkdtemp(prefix="mame-cores-", dir=audit))
    print(f"OUTPUT={work}", flush=True)
    for core in cores:
        archive = get_archive(kodi, work, core)
        for arch in arches:
            compile_one(work, core, arch, archive, *sdks[arch], args.jobs)
    print("BUILD_COMPLETE=1", flush=True)


if __name__ == "__main__":
    main()
