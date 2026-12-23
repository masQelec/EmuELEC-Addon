#!/usr/bin/env python3
"""Build a pinned Beetle PCE Fast core with the existing CoreELEC SDK.

Artifacts and receipts only. Never installs binaries or changes GamingCloud.
"""
import argparse
import hashlib
import importlib.util
import json
from pathlib import Path
import re
import shutil
import subprocess
import tempfile

spec = importlib.util.spec_from_file_location("build_mame", Path(__file__).with_name("build-mame.py"))
common = importlib.util.module_from_spec(spec)
spec.loader.exec_module(common)

REPOSITORY = "https://github.com/libretro/beetle-pce-fast-libretro.git"
REVISION = "77103e4bff0b300341b932d2b56fd4e5f1797f65"
LICENSE_BLOB = "afd5a9471ab054bf72bb0d2403f417a5fa1b6f75"
CORE = "mednafen-pce-fast"
BINARY = "mednafen_pce_fast_libretro.so"
EXPORTS = {"retro_init", "retro_load_game", "retro_run", "retro_deinit"}


def git(*args, cwd=None):
    return subprocess.check_output(
        ["git", "-c", "protocol.file.allow=never", *args],
        cwd=cwd, text=True, stderr=subprocess.STDOUT).strip()


def checkout(source):
    source.mkdir(mode=0o700, parents=True)
    git("init", "--quiet", cwd=source)
    git("remote", "add", "origin", REPOSITORY, cwd=source)
    git("fetch", "--quiet", "--depth", "1", "origin", REVISION, cwd=source)
    git("checkout", "--quiet", "--detach", "FETCH_HEAD", cwd=source)
    if git("rev-parse", "HEAD", cwd=source) != REVISION:
        raise ValueError("Wrong pinned Beetle PCE revision")
    if git("status", "--porcelain", "--untracked-files=no", cwd=source):
        raise ValueError("Modified Beetle PCE sources")
    if git("hash-object", "COPYING", cwd=source) != LICENSE_BLOB:
        raise ValueError("Unexpected Beetle PCE license")
    if not (source / "Makefile").is_file() or not (source / "Makefile.common").is_file():
        raise ValueError("Incomplete pinned core source")
    return source


def build_command(arch, tools, sysroot, jobs):
    flags = "-march=armv8-a -fPIC" + (
        " -mfpu=neon-fp-armv8 -mfloat-abi=hard" if arch == "ng" else " -mno-outline-atomics")
    cc = f'{tools["gcc"]} --sysroot={sysroot}'
    cxx = f'{tools["g++"]} --sysroot={sysroot}'
    return ["env", f"CFLAGS={flags}", f"CXXFLAGS={flags}",
            "make", f"-j{jobs}", "platform=unix", "CACHE_CD=0",
            "HAVE_CDROM=0", f"CC={cc}", f"CXX={cxx}",
            f"AR={tools['ar']}", f"RANLIB={tools['ranlib']}",
            f"NM={tools['nm']}"]


def build(work, source, arch, tools, sysroot, jobs):
    if shutil.disk_usage(work).free < 15 * 1024**3:
        raise RuntimeError("Less than 15 GiB of free laboratory disk")
    area = work / arch / CORE
    area.mkdir(parents=True)
    # Isolate object files and compiler outputs between ARM32 and ARM64.
    tree = area / "source"
    shutil.copytree(source, tree, ignore=shutil.ignore_patterns(".git"))
    command = build_command(arch, tools, sysroot, jobs)
    common.run(command, tree, area / "build.log")
    binary = tree / BINARY
    common.verify_elf(binary, arch)
    symbols = subprocess.check_output([tools["readelf"], "--wide", "--dyn-syms", str(binary)], text=True)
    exports = {line.split()[-1].split("@")[0] for line in symbols.splitlines()
               if " GLOBAL " in line and " UND " not in line}
    if not EXPORTS <= exports:
        raise ValueError("Missing Libretro API symbols")
    dynamic = subprocess.check_output([tools["readelf"], "-d", str(binary)], text=True)
    needed = re.findall(r"Shared library: \[([^\]]+)\]", dynamic)
    if "RPATH" in dynamic or "RUNPATH" in dynamic:
        raise ValueError("Embedded runtime search path")
    directory = area / "artifact"
    directory.mkdir()
    target = directory / BINARY
    shutil.copyfile(binary, target)
    notice = directory / "COPYING"
    shutil.copyfile(source / "COPYING", notice)
    receipt = {"arch": arch, "core": CORE, "source": REPOSITORY, "revision": REVISION,
               "sha256": common.sha(target), "bytes": target.stat().st_size,
               "license_sha256": common.sha(notice), "license_git_blob": LICENSE_BLOB,
               "needed": needed, "sdk": tools["gcc"], "sysroot": str(sysroot),
               "command": command}
    (directory / "core-build.json").write_text(json.dumps(receipt, sort_keys=True, indent=2) + "\n")
    print(f"CORE_OK={arch}/{CORE} SHA256={receipt['sha256']} NEEDED={','.join(needed)}", flush=True)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--kodi-root", type=Path, required=True)
    parser.add_argument("--lab-root", type=Path, required=True)
    parser.add_argument("--arch", choices=("ng", "ne", "both"), default="both")
    parser.add_argument("--jobs", type=int, default=4, choices=range(1, 7))
    args = parser.parse_args()
    kodi = args.kodi_root.resolve(strict=True)
    audit = args.lab_root.resolve(strict=True) / "audit"
    if not audit.is_dir() or shutil.disk_usage(audit).free < 15 * 1024**3:
        parser.error("Audit directory absent or fewer than 15 GiB free")
    arches = list(common.ARCHES) if args.arch == "both" else [args.arch]
    sdks = {arch: common.sdk(kodi, arch) for arch in arches}
    work = Path(tempfile.mkdtemp(prefix="pce-fast-", dir=audit))
    print(f"OUTPUT={work}", flush=True)
    checkout(work / "sources" / "beetle-pce-fast")
    failures = []
    for arch in arches:
        try:
            print(f"BUILD={arch}/{CORE} LOG={work / arch / CORE / 'build.log'}", flush=True)
            build(work, work / "sources" / "beetle-pce-fast", arch, *sdks[arch], args.jobs)
        except (OSError, ValueError, RuntimeError, subprocess.SubprocessError) as error:
            print(f"CORE_FAILED={arch}/{CORE} {error}", flush=True)
            failures.append(arch)
    print(f"BUILD_COMPLETE={int(not failures)} FAILED={','.join(failures)}", flush=True)
    return int(bool(failures))


if __name__ == "__main__":
    raise SystemExit(main())
