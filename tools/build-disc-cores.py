#!/usr/bin/env python3
"""Build pinned Dreamcast/PSP Libretro candidates in a new laboratory audit."""
import argparse
import importlib.util
import json
import os
from pathlib import Path
import re
import shutil
import subprocess
import tempfile

spec = importlib.util.spec_from_file_location("build_mame", Path(__file__).with_name("build-mame.py"))
common = importlib.util.module_from_spec(spec)
spec.loader.exec_module(common)

# Source revisions used by EmuELEC's flycastsa/PPSSPPSDL recipes.
CORES = {
    "flycast": {
        "repo": "flyinghead/flycast", "revision": "bf2bd7efed41e9f3367a764c2d90fcaa9c38a1f9",
        "license": "LICENSE", "license_blob": "d159169d1050894d3ea3b98e1c965c4058208fe1",
        "modules": ["core/deps/" + name for name in ("asio", "libchdr", "rcheevos", "websocketpp", "xbyak")],
        "target": "flycast_libretro",
    },
    "ppsspp": {
        "repo": "hrydgard/ppsspp", "revision": "f8261ae7ff93baa30f94214965547ed0f124da14",
        "license": "LICENSE.TXT", "license_blob": "1c3210d9d1eaf47cc33a1e0c451f4704a765852d",
        "modules": ["libretro/libretro-common", "ext/SPIRV-Cross", "ext/cpu_features", "ext/glslang",
                    "ext/libchdr", "ext/lua", "ext/naett", "ext/rapidjson", "ext/rcheevos",
                    "ext/zstd", "ext/native/tools/prebuilt", "ext/OpenXR-SDK", "ext/miniupnp"],
        "target": "ppsspp_libretro",
    },
}


def cmake_options(core, arch, tools, sysroot):
    ng = arch == "ng"
    flags = "-march=armv8-a -fPIC" + (" -mfpu=neon-fp-armv8 -mfloat-abi=hard" if ng else " -mno-outline-atomics")
    result = {
        "CMAKE_SYSTEM_NAME": "Linux", "CMAKE_SYSTEM_PROCESSOR": "armv7" if ng else "aarch64",
        "CMAKE_SYSROOT": str(sysroot), "CMAKE_FIND_ROOT_PATH": str(sysroot),
        "CMAKE_FIND_ROOT_PATH_MODE_PROGRAM": "NEVER",
        "CMAKE_FIND_ROOT_PATH_MODE_LIBRARY": "ONLY",
        "CMAKE_FIND_ROOT_PATH_MODE_INCLUDE": "ONLY",
        "CMAKE_FIND_ROOT_PATH_MODE_PACKAGE": "ONLY",
        "CMAKE_C_COMPILER": tools["gcc"], "CMAKE_CXX_COMPILER": tools["g++"],
        "CMAKE_ASM_COMPILER": tools["gcc"], "CMAKE_AR": tools["ar"], "CMAKE_RANLIB": tools["ranlib"],
        "CMAKE_C_FLAGS_INIT": flags, "CMAKE_CXX_FLAGS_INIT": flags, "CMAKE_ASM_FLAGS_INIT": flags,
        "CMAKE_BUILD_TYPE": "Release", "CMAKE_POSITION_INDEPENDENT_CODE": "ON",
        "CMAKE_SHARED_LINKER_FLAGS_INIT": "-Wl,--no-undefined",
        "CMAKE_EXPORT_COMPILE_COMMANDS": "ON", "CMAKE_BUILD_RPATH": "", "CMAKE_SKIP_RPATH": "ON",
        "BUILD_SHARED_LIBS": "OFF", "LIBRETRO": "ON",
    }
    if core == "flycast":
        result.update(USE_GLES="ON", USE_GLES2="OFF", USE_OPENGL="ON", USE_VULKAN="OFF",
                      USE_OPENMP="OFF", USE_HOST_SDL="OFF", USE_HOST_LIBZIP="OFF",
                      USE_HOST_LIBCHDR="OFF", WITH_SYSTEM_ZLIB="OFF", WITH_SYSTEM_ZSTD="OFF",
                      USE_BREAKPAD="OFF", USE_LUA="OFF", USE_DISCORD="OFF", ENABLE_CTEST="OFF",
                      USE_DX9="OFF", USE_DX11="OFF")
    elif core == "ppsspp":
        result.update(ARMV7="ON" if ng else "OFF", ARM64="OFF" if ng else "ON",
                      USING_FBDEV="ON", USING_EGL="ON", USING_GLES2="ON", ARM_NO_VULKAN="ON",
                      VULKAN="OFF", USING_X11_VULKAN="OFF", USE_WAYLAND_WSI="OFF",
                      USE_SYSTEM_FFMPEG="ON", USE_FFMPEG="ON", USE_SYSTEM_LIBZIP="OFF",
                      USE_SYSTEM_LIBPNG="OFF", USE_SYSTEM_ZSTD="OFF", USE_SYSTEM_LIBSDL2="OFF",
                      USE_DISCORD="OFF", USE_MINIUPNPC="OFF", USE_ARMIPS="OFF",
                      HEADLESS="OFF", UNITTEST="OFF", OPENXR="OFF")
    else:
        raise ValueError(f"Unknown core: {core}")
    return [f"-D{key}={value}" for key, value in result.items()]


def sdk_environment(sysroot):
    env = os.environ.copy()
    # Do not let host headers, libraries or pkgconfig metadata contaminate the target.
    for key in ("CFLAGS", "CXXFLAGS", "CPPFLAGS", "LDFLAGS", "ASFLAGS", "CPATH",
                "C_INCLUDE_PATH", "CPLUS_INCLUDE_PATH", "LIBRARY_PATH",
                "PKG_CONFIG_PATH", "CMAKE_PREFIX_PATH", "CMAKE_TOOLCHAIN_FILE"):
        env.pop(key, None)
    env["PKG_CONFIG_SYSROOT_DIR"] = str(sysroot)
    env["PKG_CONFIG_LIBDIR"] = os.pathsep.join(str(sysroot / path) for path in
        ("usr/lib/pkgconfig", "usr/share/pkgconfig", "lib/pkgconfig", "usr/lib64/pkgconfig", "lib64/pkgconfig"))
    return env


def run(command, cwd, log, *, env=None):
    with log.open("ab") as stream:
        stream.write(("\n" + repr(command) + "\n").encode())
        stream.flush()
        subprocess.run(command, cwd=cwd, env=env, stdout=stream, stderr=subprocess.STDOUT, check=True)


def git(source, *arguments):
    return subprocess.check_output(["git", "-C", str(source), *arguments], text=True).strip()


def checkout(work, core):
    spec = CORES[core]
    source = work / "sources" / core
    existing = source.exists()
    source.mkdir(parents=True, exist_ok=True)
    log = source.parent / f"{core}.log"
    if not existing:
        run(["git", "init", "--quiet"], source, log)
        run(["git", "remote", "add", "origin", f"https://github.com/{spec['repo']}.git"], source, log)
        run(["git", "fetch", "--depth", "1", "origin", spec["revision"]], source, log)
        run(["git", "checkout", "--detach", spec["revision"]], source, log)
    elif git(source, "status", "--porcelain", "--untracked-files=no"):
        raise ValueError("Existing source has tracked changes")
    if git(source, "rev-parse", "HEAD") != spec["revision"]:
        raise ValueError("Source revision mismatch")
    # Only the submodules used by these Libretro configurations, not the standalone SDL/Vulkan trees.
    run(["git", "-c", "protocol.file.allow=never", "submodule", "update", "--init", "--recursive",
         "--depth", "1", "--jobs", "4", "--", *spec["modules"]], source, log)
    status = git(source, "submodule", "status", "--recursive", "--", *spec["modules"])
    if any(row.startswith(("-", "+", "U")) for row in status.splitlines()):
        raise ValueError("Submodule checkout is not the pinned gitlink")
    if git(source, "hash-object", spec["license"]) != spec["license_blob"]:
        raise ValueError("License blob mismatch")
    if core == "ppsspp" and not (source / "ext/OpenXR-SDK/include/openxr/openxr.h").is_file():
        raise ValueError("Pinned OpenXR headers missing")
    if core == "ppsspp" and not all((source / "ext/miniupnp/miniupnpc/include" / name).is_file()
                                    for name in ("miniwget.h", "miniupnpc.h", "upnpcommands.h")):
        raise ValueError("Pinned MiniUPnP headers missing")
    print(f"SOURCE_OK={core} REVISION={spec['revision']} SUBMODULES={len(status.splitlines())}", flush=True)
    return source, status


def shared_libraries(dynamic):
    return re.findall(r"Shared library: \[([^\]]+)\]", dynamic)


def build(work, core, arch, source, modules, tools, sysroot, jobs, configure_only):
    spec = CORES[core]
    area = work / arch / core
    area.mkdir(parents=True, exist_ok=True)
    builddir = area / "cmake"
    log = area / "build.log"
    env = sdk_environment(sysroot)
    options = cmake_options(core, arch, tools, sysroot)
    configure = ["cmake", "-S", str(source), "-B", str(builddir), "-G", "Ninja", *options]
    print(f"CONFIGURE={arch}/{core} LOG={log}", flush=True)
    run(configure, area, log, env=env)
    print(f"CONFIGURE_OK={arch}/{core}", flush=True)
    if configure_only:
        return
    print(f"BUILD={arch}/{core} LOG={log}", flush=True)
    run(["cmake", "--build", str(builddir), "--target", spec["target"], "--parallel", str(jobs)],
        area, log, env=env)
    binaries = list(builddir.rglob(f"{spec['target']}.so"))
    if len(binaries) != 1:
        raise ValueError(f"Expected exactly one {spec['target']}.so: {binaries}")
    binary = binaries[0]
    common.verify_elf(binary, arch)
    symbols = subprocess.check_output([tools["readelf"], "--wide", "--dyn-syms", str(binary)], text=True)
    exports = {line.split()[-1].split("@")[0] for line in symbols.splitlines()
               if " GLOBAL " in line and " UND " not in line}
    if not {"retro_init", "retro_load_game", "retro_run", "retro_deinit"} <= exports:
        raise ValueError("Libretro exports missing")
    dynamic = subprocess.check_output([tools["readelf"], "-d", str(binary)], text=True)
    needed = shared_libraries(dynamic)
    if not needed or "(RPATH)" in dynamic or "(RUNPATH)" in dynamic:
        raise ValueError("Unexpected dynamic dependencies or runtime search path")
    output = area / "artifact"
    output.mkdir(exist_ok=True)
    target = output / binary.name
    shutil.copyfile(binary, target)
    shutil.copyfile(source / spec["license"], output / spec["license"])
    receipt = {"arch": arch, "core": core, "source": spec["repo"], "revision": spec["revision"],
               "submodules": modules.splitlines(), "sha256": common.sha(target), "bytes": target.stat().st_size,
               "needed": needed, "sdk": tools["gcc"], "sysroot": str(sysroot),
               "compiler": subprocess.check_output([tools["gcc"], "--version"], text=True).splitlines()[0],
               "license_sha256": common.sha(output / spec["license"]), "configure": configure}
    (output / "core-build.json").write_text(json.dumps(receipt, sort_keys=True, indent=2) + "\n")
    print(f"CORE_OK={arch}/{core} SHA256={receipt['sha256']} NEEDED={','.join(needed)}", flush=True)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--kodi-root", type=Path, required=True)
    parser.add_argument("--lab-root", type=Path, required=True)
    parser.add_argument("--core", action="append", choices=tuple(CORES))
    parser.add_argument("--arch", choices=(*common.ARCHES, "both"), default="both")
    parser.add_argument("--jobs", type=int, choices=range(1, 7), default=4)
    parser.add_argument("--configure-only", action="store_true")
    parser.add_argument("--resume", type=Path, help="Resume an existing disc-cores audit in place")
    args = parser.parse_args()
    audit = args.lab_root.resolve(strict=True) / "audit"
    kodi = args.kodi_root.resolve(strict=True)
    if not audit.is_dir() or shutil.disk_usage(audit).free < 20 * 1024**3:
        parser.error("Existing audit and at least 20 GiB free required")
    if not all(shutil.which(tool) for tool in ("git", "cmake", "ninja", "pkg-config")):
        parser.error("Host git, cmake, ninja and pkg-config required")
    arches = list(common.ARCHES) if args.arch == "both" else [args.arch]
    sdks = {arch: common.sdk(kodi, arch) for arch in arches}
    if args.resume:
        work = args.resume.resolve(strict=True)
        if work.parent != audit.resolve() or not work.name.startswith("disc-cores-") or not work.is_dir():
            parser.error("Resume must identify an existing disc-cores audit")
    else:
        work = Path(tempfile.mkdtemp(prefix="disc-cores-", dir=audit))
    print(f"OUTPUT={work}", flush=True)
    failures = []
    for core in dict.fromkeys(args.core or CORES):
        try:
            source, modules = checkout(work, core)
        except (OSError, ValueError, subprocess.SubprocessError) as error:
            print(f"SOURCE_FAILED={core} LOG={work / 'sources' / (core + '.log')} {error}", flush=True)
            failures.append(core)
            continue
        for arch in arches:
            try:
                if shutil.disk_usage(work).free < 15 * 1024**3:
                    raise RuntimeError("Less than 15 GiB available")
                build(work, core, arch, source, modules, *sdks[arch], args.jobs, args.configure_only)
            except (OSError, RuntimeError, ValueError, subprocess.SubprocessError) as error:
                print(f"CORE_FAILED={arch}/{core} LOG={work / arch / core / 'build.log'} {error}", flush=True)
                failures.append(f"{arch}/{core}")
    label = "CONFIGURE_COMPLETE" if args.configure_only else "BUILD_COMPLETE"
    print(f"{label}={int(not failures)} FAILED={','.join(failures)}", flush=True)
    return int(bool(failures))


if __name__ == "__main__":
    raise SystemExit(main())
