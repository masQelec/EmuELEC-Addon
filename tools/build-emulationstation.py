"""Build the complete pinned EmulationStation tree without historical objects."""

import argparse
import hashlib
import json
import os
from pathlib import Path
import shutil
import subprocess
import tarfile

import package as pkg

TOOLS = Path(__file__).resolve().parent
PIN = pkg.FRONTEND_SOURCE
PUGI = "7247a823b72259a2b814696838d02f7424a8ce0e"
PATCHES = tuple(TOOLS / "src" / name for name in pkg.FRONTEND_PATCHES)
TARGETS = {
    "ng": ("ng.arm", "armv8a-libreelec-linux-gnueabihf", "armv8-a"),
    "ne": ("ne.aarch64", "aarch64-libreelec-linux-gnu", "aarch64"),
}


def run(argv, cwd, evidence, env=None):
    with evidence.open("wb") as stream:
        result = subprocess.run(argv, cwd=cwd, env=env, stdout=stream, stderr=subprocess.STDOUT)
    if result.returncode:
        raise SystemExit(f"Build failed: {evidence}")
    print(evidence.name, "PASS", flush=True)


def git(source, *args):
    return subprocess.check_output(["git", "-C", str(source), *args], text=True).strip()


def locked_archive(lab):
    name = f"pugixml-{PUGI}.tar.gz"
    lock = TOOLS / "recovery/legacy/metadata/SOURCE-SHA256SUMS"
    expected = [line.split()[0] for line in lock.read_text().splitlines()
                if line.split()[-1] == name]
    archive = lab / "sources" / name
    if len(expected) != 1 or pkg.sha(archive) != expected[0]:
        raise ValueError("Unaccredited pugixml archive")
    return archive


def source_tree(pinned, archive, source):
    if git(pinned, "rev-parse", PIN + "^{commit}") != PIN:
        raise ValueError("Wrong pinned EmulationStation commit")
    if git(pinned, "rev-parse", PIN + ":external/pugixml") != PUGI:
        raise ValueError("Wrong pinned pugixml revision")
    source.mkdir()
    with subprocess.Popen(["git", "-C", str(pinned), "archive", PIN],
                          stdout=subprocess.PIPE) as process:
        with tarfile.open(fileobj=process.stdout, mode="r|*") as inputs:
            inputs.extractall(source, filter="data")
        if process.wait():
            raise ValueError("EmulationStation git archive failed")
    pugixml = source / "external/pugixml"
    pugixml.mkdir(parents=True, exist_ok=True)
    subprocess.run(["tar", "-xf", str(archive), "--strip-components=1", "-C", str(pugixml)],
                   check=True)
    for patch in PATCHES:
        command = ["git", "apply", "--unidiff-zero", "--ignore-space-change"]
        subprocess.run(command + ["--check", str(patch)], cwd=source, check=True)
        subprocess.run(command + [str(patch)], cwd=source, check=True)


def cross_environment(kodi, arch):
    platform, target, cpu = TARGETS[arch]
    sdk = (kodi / f"build.CoreELEC-Amlogic-{platform}-21/toolchain").resolve(strict=True)
    env = os.environ.copy()
    for name in ("CPATH", "C_INCLUDE_PATH", "CPLUS_INCLUDE_PATH", "LIBRARY_PATH",
                 "GCC_EXEC_PREFIX", "COMPILER_PATH", "CFLAGS", "CXXFLAGS", "CPPFLAGS",
                 "LDFLAGS", "CMAKE_PREFIX_PATH", "CMAKE_TOOLCHAIN_FILE",
                 "PKG_CONFIG_PATH", "PKG_CONFIG_DIR", "PKG_CONFIG_SYSTEM_INCLUDE_PATH",
                 "PKG_CONFIG_SYSTEM_LIBRARY_PATH"):
        env.pop(name, None)
    env.update(PATH=f"{sdk}/bin:{env['PATH']}", LC_ALL="C", CCACHE_DISABLE="1")
    for var, tool in (("CC", "gcc"), ("CXX", "g++"), ("AR", "ar"), ("RANLIB", "ranlib")):
        path = sdk / "bin" / f"{target}-{tool}"
        if not path.is_file():
            raise ValueError(f"Missing target tool: {path}")
        env[var] = str(path)
    def cc(*arguments):
        return subprocess.check_output([env["CC"], *arguments], env=env, text=True).strip()
    sysroot = Path(cc("-print-sysroot")).resolve(strict=True)
    if cc("-dumpmachine") != target or sysroot != (sdk / target / "sysroot").resolve(strict=True):
        raise ValueError("Unexpected SDK or target sysroot")
    env.update(PKG_CONFIG="/usr/bin/pkg-config", PKG_CONFIG_PATH="",
               PKG_CONFIG_SYSROOT_DIR=str(sysroot),
               PKG_CONFIG_LIBDIR=f"{sysroot}/usr/lib/pkgconfig:{sysroot}/usr/share/pkgconfig")
    flags = ["-DCMAKE_SYSTEM_NAME=Linux", f"-DCMAKE_SYSTEM_PROCESSOR={cpu}",
             f"-DCMAKE_SYSROOT={sysroot}", "-DCMAKE_FIND_ROOT_PATH_MODE_PROGRAM=NEVER",
             "-DCMAKE_FIND_ROOT_PATH_MODE_LIBRARY=ONLY",
             "-DCMAKE_FIND_ROOT_PATH_MODE_INCLUDE=ONLY",
             "-DCMAKE_FIND_ROOT_PATH_MODE_PACKAGE=ONLY"]
    return env, sysroot, flags


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("arch", choices=TARGETS)
    parser.add_argument("output", type=Path, help="parent for a new target directory")
    parser.add_argument("--lab-root", type=Path, required=True,
                        help="root containing verified sources and rebuilt dependency prefixes")
    parser.add_argument("--es-source", type=Path, help="git repository containing the pinned revision")
    parser.add_argument("--kodi-root", type=Path, help="KodiELEC tree containing target SDKs")
    parser.add_argument("--jobs", type=int, default=2)
    args = parser.parse_args()
    if args.jobs < 1:
        parser.error("--jobs must be positive")
    lab = args.lab_root.resolve(strict=True)
    pinned = args.es_source or lab / "build/r13-es"
    if not pinned.is_dir() and args.es_source is None:
        pinned = lab.parent / "emuelec-emulationstation"
    pinned = pinned.resolve(strict=True)
    kodi = (args.kodi_root or lab.parent / "KodiELEC").resolve(strict=True)
    archive = locked_archive(lab)
    env, sysroot, flags = cross_environment(kodi, args.arch)
    prefix = (lab / f"build/r04-{args.arch}/prefix").resolve(strict=True)
    sdl = (lab / f"build/r03-{args.arch}/prefix").resolve(strict=True)
    vlc = (lab / f"build/r04-{args.arch}/vlc-portable-root/usr").resolve(strict=True)
    for path in (prefix / "lib/libfreeimage.so", prefix / "lib/libSDL2_mixer.so",
                 sdl / "lib/libSDL2.so", sdl / "include/SDL2/SDL.h",
                 vlc / "lib/libvlc.so", vlc / "include/vlc/vlc.h",
                 vlc / "lib/pkgconfig/libvlc.pc"):
        if not path.is_file():
            raise ValueError(f"Missing rebuilt EmulationStation dependency: {path}")
    patch_hashes = {patch.name: pkg.sha(patch) for patch in PATCHES}
    dest = args.output.resolve() / args.arch
    dest.mkdir(parents=True, exist_ok=False)
    source = dest / "src"
    source_tree(pinned, archive, source)
    env["R27_VLC"] = str(vlc)
    wrapper = dest / "pkg-config"
    wrapper.write_text("""#!/bin/bash
set -eu
for arg in "$@"; do
    if [[ $arg == libvlc* ]]; then
        export PKG_CONFIG_SYSROOT_DIR="$R27_VLC/.." PKG_CONFIG_LIBDIR="$R27_VLC/lib/pkgconfig"
        break
    fi
done
exec /usr/bin/pkg-config "$@"
""")
    wrapper.chmod(0o755)
    cmake = ["cmake", "-S", str(source), "-B", str(source / "build"), "-G", "Ninja", *flags,
             f"-DCMAKE_FIND_ROOT_PATH={sysroot};{prefix};{sdl};{vlc}",
             f"-DCMAKE_PREFIX_PATH={prefix};{sdl};{vlc}",
             f"-DCMAKE_EXE_LINKER_FLAGS=-Wl,-rpath-link,{prefix}/lib -Wl,-rpath-link,{vlc}/lib -Wl,-rpath-link,{sysroot}/usr/lib",
             f"-DPKG_CONFIG_EXECUTABLE={wrapper}", f"-DSDL2_INCLUDE_DIR={sdl}/include/SDL2",
             f"-DSDL2_LIBRARY_TEMP={sdl}/lib/libSDL2.so", "-DSDL2_BUILDING_LIBRARY=ON",
             "-DCMAKE_BUILD_TYPE=Release", "-DCMAKE_SKIP_RPATH=ON", "-DGLES2=ON",
             "-DENABLE_EMUELEC=1", "-DDISABLE_KODI=ON", "-DENABLE_TTS=OFF", "-DCEC=OFF",
             "-DCMAKE_POLICY_VERSION_MINIMUM=3.5", f"-DCMAKE_CXX_FLAGS=-I{vlc}/include",
             "-DSCREENSCRAPER_DEV_LOGIN="]
    run(cmake, source, dest / "configure.log", env)
    run(["cmake", "--build", str(source / "build"), "--target", "emulationstation",
         "--parallel", str(args.jobs)], source, dest / "build.log", env)
    binary = dest / "emulationstation"
    shutil.copyfile(source / "emulationstation", binary)
    binary.chmod(0o755)
    dynamic = subprocess.check_output(["readelf", "-d", str(binary)], env=env, text=True)
    (dest / "dynamic.txt").write_text(dynamic)
    if "(RPATH)" in dynamic or "(RUNPATH)" in dynamic:
        raise ValueError("Frontend contains a build-time library search path")
    data = binary.read_bytes()
    pkg.validate_frontend_data(data, args.arch)
    if patch_hashes != {patch.name: pkg.sha(patch) for patch in PATCHES}:
        raise ValueError("Patch inputs changed during build")
    digest = hashlib.sha256(data).hexdigest()
    receipt = {"arch": args.arch, "source": PIN, "sha256": digest, "patches": patch_hashes}
    (dest / "frontend-build.json").write_text(json.dumps(receipt, sort_keys=True) + "\n")
    pkg.frontend_bytes(dest, args.arch)
    print(f"FRONTEND_SHA256={digest}\nFRONTEND_{args.arch}=BUILD_PASS", flush=True)


if __name__ == "__main__":
    main()
