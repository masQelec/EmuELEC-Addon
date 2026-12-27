"""Static admission of the R25 native ARM64 engine and its private ELF closure."""
import os
from pathlib import Path
import re
import subprocess
from tempfile import TemporaryDirectory

from native_runtime import ENGINE, LIB, LIBRARIES, ALIASES
from native_registry import elf_abi

SONAME = re.compile(r"[A-Za-z0-9_+.-]+\.so(?:\.[A-Za-z0-9_.-]+)*")
INTERPRETER = "/lib/ld-linux-aarch64.so.1"


def report(path, option):
    return subprocess.check_output(
        ["readelf", "-W", option, str(path)], text=True,
        env={**os.environ, "LC_ALL": "C"})


def version_tables(text):
    section = None
    provider = None
    definitions, requirements = set(), {}
    for line in text.splitlines():
        if line.startswith("Version "):
            section = ("definitions" if line.startswith("Version definition section")
                       else "needs" if line.startswith("Version needs section") else None)
            provider = None
        if section == "needs":
            match = re.search(r"\bFile:\s+(\S+)", line)
            if match:
                provider = match.group(1)
        if section in ("definitions", "needs"):
            match = re.search(r"\bName:\s+(\S+)", line)
            if match:
                if section == "definitions":
                    definitions.add(match.group(1))
                elif provider:
                    requirements.setdefault(provider, set()).add(match.group(1))
                else:
                    raise ValueError("Unassociated ELF version requirement")
    return definitions, requirements


def audit(files):
    """Audit the exact bytes admitted by native_runtime_overlay; no host library fallback."""
    engine = files[ENGINE]
    if b"pause-native.bin\0" not in engine:
        raise ValueError("Missing R25 native pause adapter")
    with TemporaryDirectory(prefix="native-engine-audit-") as work:
        root = Path(work)
        staged = {}
        for name in LIBRARIES:
            data = files[LIB + name]
            if elf_abi(data[:64]) != "aarch64":
                raise ValueError("Private native dependency ABI mismatch: " + name)
            path = root / name
            path.write_bytes(data)
            staged[name] = path
        for alias in ALIASES:
            staged[alias] = staged["libMali.so"]
        binary = root / "engine"
        binary.write_bytes(engine)
        if elf_abi(engine[:64]) != "aarch64":
            raise ValueError("Native engine must be AArch64")
        if int.from_bytes(engine[16:18], "little") != 3:
            raise ValueError("R25 native engine must be PIE")
        program = report(binary, "-l")
        if f"Requesting program interpreter: {INTERPRETER}]" not in program:
            raise ValueError("Unexpected native engine interpreter")
        pending = [binary, staged["ld-linux-aarch64.so.1"]]
        seen = set()
        tables = {}
        def versions(path):
            if path not in tables:
                tables[path] = version_tables(report(path, "-V"))
            return tables[path]
        while pending:
            path = pending.pop()
            if path in seen:
                continue
            seen.add(path)
            notes = report(path, "-n")
            abis = [tuple(map(int, abi)) for abi in re.findall(
                r"OS: Linux, ABI: (\d+)\.(\d+)\.(\d+)", notes)]
            if (path == binary and (4, 9, 0) not in abis
                    or any(abi > (4, 9, 269) for abi in abis)):
                raise ValueError("Incompatible private kernel ABI: " + path.name)
            dynamic = report(path, "-d")
            if re.search(r"\((RPATH|RUNPATH)\)", dynamic):
                raise ValueError("Embedded native library search path: " + path.name)
            names = set(re.findall(r"\(NEEDED\).*?\[([^\]]+)\]", dynamic))
            if path == binary and not {"libMali.so", "libSDL2-2.0.so.0", "libc.so.6"} <= names:
                raise ValueError("Missing private graphics/audio/libc dependency")
            for name in names:
                if not SONAME.fullmatch(name) or name not in staged:
                    raise ValueError(f"{path.name}: unknown native dependency {name}")
                pending.append(staged[name])
            for name, required in versions(path)[1].items():
                if name not in names or name not in staged:
                    raise ValueError(f"{path.name}: unknown version provider {name}")
                missing = required - versions(staged[name])[0]
                if missing:
                    raise ValueError(f"{path.name}: {name} missing {', '.join(sorted(missing))}")
                for value in required:
                    match = re.fullmatch(r"GLIBC_(\d+(?:\.\d+)+)", value)
                    if match and tuple(map(int, match[1].split("."))) > (2, 38):
                        raise ValueError("Native engine requires newer glibc: " + value)
        return len(seen)
