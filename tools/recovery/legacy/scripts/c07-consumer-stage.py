"""Stage the existing NG/NE consumer and audit its ELF closure without compiling."""
import argparse
import hashlib
import json
from pathlib import Path
import re
import subprocess
import zipfile


LAB = Path(__file__).resolve().parents[1]
KODI = LAB.parent / "KodiELEC"
PREFIX = "script.masqelec.retro.prototype/"
PACKAGE = {
    "ng": "6a826585eee7f55d4501c89e037e11df62826e456698a5a5e5e8f7e69d6e8a0e",
    "ne": "f266fbd935f915a4696e7763bb29dfcc89af647a9a1ce08e5155d5b5e9f08675",
}
CORE = {
    "ng": "8ef1e6db1f95f2501be9632c4359009b691c424b16946cfe93dd3d4af736ae19",
    "ne": "68b919510053b84ff29121c5bed62657e282db0d11c23c152c98c3614f870fd6",
}
ABI = {
    "ng": ("ELF32", "ARM", "ld-linux-armhf.so.3", "arm", "armv8a-libreelec-linux-gnueabihf"),
    "ne": ("ELF64", "AArch64", "ld-linux-aarch64.so.1", "aarch64", "aarch64-libreelec-linux-gnu"),
}
BINARIES = ("bin/emulationstation", "bin/retroarch", "bin/compare-libretro")
NEEDED = re.compile(r"Shared library: \[([^\]]+)\]")
RUNPATH = re.compile(r"Library (?:runpath|rpath): \[([^\]]+)\]")
VERSIONS = re.compile(r"Name: ((?:GLIBC|GLIBCXX|CXXABI|GCC)_[\d.]+)")


def sha(path):
    with path.open("rb") as stream:
        return hashlib.file_digest(stream, "sha256").hexdigest()


def elf(*args):
    return subprocess.check_output(["readelf", *map(str, args)], text=True, env={"PATH": "/usr/bin:/bin", "LC_ALL": "C"})


def audit(target, location):
    bits, machine, interpreter, arch, triplet = ABI[target]
    build = KODI / f"build.CoreELEC-Amlogic-{target}.{arch}-21"
    sysroot = build / "toolchain" / triplet / "sysroot"
    firmware = build / "image/system/usr/lib"
    library_paths = (location / "lib", firmware, sysroot / "usr/lib", sysroot / "lib")
    core = location / "cores/pcsx_rearmed_libretro.so"
    if not any((path / interpreter).is_file() for path in library_paths[1:]):
        raise ValueError(f"Missing {target} interpreter in the accredited sysroot")
    wanted = [(location / path, True) for path in BINARIES] + [(core, False)]
    checked = set()
    requirements = set()
    paths = {}
    while wanted:
        path, executable = wanted.pop()
        if path in checked:
            continue
        checked.add(path)
        header = elf("-h", path)
        if not re.search(rf"Class:\s+{bits}\b", header) or not re.search(rf"Machine:\s+{machine}\s*$", header, re.M):
            raise ValueError(f"Unmatched {target} ELF: {path.name}")
        if target == "ng" and "hard-float ABI" not in header:
            raise ValueError(f"Missing NG hard-float flag: {path.name}")
        if executable and f"/lib/{interpreter}" not in elf("-l", path):
            raise ValueError(f"Wrong program interpreter: {path.name}")
        dynamic = elf("-d", path)
        needed = NEEDED.findall(dynamic)
        additional = []
        for value in RUNPATH.findall(dynamic):
            for entry in value.split(":"):
                if entry.startswith("/usr/lib/"):
                    additional.append(firmware / entry.removeprefix("/usr/lib/"))
                elif entry.startswith("$ORIGIN/"):
                    additional.append(path.parent / entry.removeprefix("$ORIGIN/"))
        version_needs = elf("-V", path).partition("Version needs section")[2]
        requirements.update(VERSIONS.findall(version_needs))
        for soname in needed:
            candidates = [folder / soname for folder in (*library_paths, *additional)
                          if (folder / soname).is_file()]
            if not candidates and soname in {"libEGL.so", "libGLESv2.so", "libMali.so"}:
                # The installed boot selects the provider; inspect a known build-tree representative.
                gpu = "dvalin" if target == "ng" else "gondul"
                provider = firmware / f"libMali.{gpu}.so"
                if provider.is_file():
                    paths[soname] = "Mali representative; target runtime selection pending"
                    wanted.append((provider, False))
                    continue
            if not candidates:
                raise ValueError(f"Missing {target} dependency {soname}")
            selected = candidates[0]
            paths[soname] = ("private" if selected.is_relative_to(location)
                             else "firmware-tree" if selected.is_relative_to(firmware) else "sysroot")
            wanted.append((selected, False))
    available = set()
    for path in checked:
        output = elf("-V", path).split("Version needs section", 1)[0]
        available.update(VERSIONS.findall(output))
    if requirements - available:
        raise ValueError(f"Unavailable {target} symbol versions: {sorted(requirements - available)}")
    symbols = elf("--dyn-syms", "--wide", core)
    for symbol in ("retro_api_version", "retro_load_game", "retro_set_environment", "retro_run", "retro_get_memory_data"):
        if not re.search(rf"\bFUNC\s+GLOBAL\s+DEFAULT\s+\d+\s+{symbol}\s*$", symbols, re.M):
            raise ValueError(f"Missing PCSX entry {symbol}")
    return {"elf": bits, "machine": machine, "interpreter": interpreter, "dependencies": paths,
            "symbol_versions": sorted(requirements), "elf_count": len(checked), "sysroot": str(sysroot),
            "firmware_libraries": str(firmware),
            "binaries": {name: sha(location / name) for name in BINARIES}, "pcsx_sha256": sha(core)}


def stage(target, output):
    archive = LAB / f"releases/script.masqelec.retro.prototype-0.0.6-{target}.zip"
    core = LAB / f"build/r06-{target}/cores/pcsx_rearmed_libretro.so"
    if sha(archive) != PACKAGE[target] or sha(core) != CORE[target]:
        raise ValueError(f"Accredited {target} archive or core changed")
    root = output / target
    root.mkdir(mode=0o700)
    with zipfile.ZipFile(archive) as source:
        for info in source.infolist():
            if not info.filename.startswith(PREFIX):
                continue
            name = info.filename.removeprefix(PREFIX)
            if name not in BINARIES and not (name.startswith("lib/") and len(Path(name).parts) == 2):
                continue
            destination = root / name
            destination.parent.mkdir(exist_ok=True)
            destination.write_bytes(source.read(info))
            destination.chmod(0o700 if name in BINARIES else 0o400)
    (root / "cores").mkdir(mode=0o700)
    (root / "cores" / core.name).write_bytes(core.read_bytes())
    return audit(target, root)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("output", type=Path)
    args = parser.parse_args()
    root = args.output.resolve()
    root.mkdir(mode=0o700)
    report = {target: stage(target, root) for target in ABI}
    (root / "abi-evidence.json").write_text(json.dumps(report, indent=2, sort_keys=True) + "\n")
    for target, result in report.items():
        print(f"PASS {target}: {result['elf']} {result['machine']}, {result['elf_count']} ELF in the link closure")


if __name__ == "__main__":
    main()
