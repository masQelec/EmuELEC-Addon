"""Resolve ELF libraries against a package and an immutable KodiELEC SYSTEM."""
import argparse
from collections import defaultdict, deque
from functools import lru_cache
import os
from pathlib import Path
import re
import subprocess
import sys


def command(*args):
    return subprocess.check_output(args, text=True, stderr=subprocess.DEVNULL,
                                   errors="replace", env={**os.environ, "LC_ALL": "C"})


class Firmware:
    def __init__(self, image, cache, mali):
        self.image = image
        self.cache = cache
        self.cache.mkdir(parents=True, exist_ok=True)
        self.files = {}
        for line in command("unsquashfs", "-ll", str(image), "usr/lib").splitlines():
            match = re.search(r" (squashfs-root/usr/lib/\S+)(?: -> (\S+))?$", line)
            if match:
                self.files[match[1].removeprefix("squashfs-root")] = match[2]
        self.files["/var/lib/libMali.so"] = f"/usr/lib/libMali.{mali}.so"

    def resolve(self, name, directory="/usr/lib"):
        path = os.path.normpath(directory + "/" + name)
        visited = set()
        while path in self.files and path not in visited:
            visited.add(path)
            destination = self.files[path]
            if destination:
                path = os.path.normpath(os.path.join(os.path.dirname(path), destination))
                continue
            relative = path.lstrip("/")
            target = self.cache / relative
            if not target.is_file():
                target.parent.mkdir(parents=True, exist_ok=True)
                payload = subprocess.check_output(["unsquashfs", "-cat", str(self.image), relative])
                target.write_bytes(payload)
            return target
        return None


def identity(path):
    header = command("readelf", "-h", "-l", "-d", "-A", str(path))
    return {
        "class": re.search(r"Class:\s+(\S+)", header)[1],
        "machine": re.search(r"Machine:\s+(\S+)", header)[1],
        "hard_float": "hard-float ABI" in header or (
            "soft-float ABI" not in header and "Tag_ABI_VFP_args: VFP registers" in header),
        "type": re.search(r"Type:\s+(\S+)", header)[1],
        "interpreter": re.findall(r"Requesting program interpreter: ([^]]+)", header),
        "soname": re.findall(r"\(SONAME\).*?\[([^]]+)\]", header),
        "needed": re.findall(r"\(NEEDED\).*?\[([^]]+)\]", header),
        "loader_paths": re.findall(r"\((?:RUNPATH|RPATH)\).*?\[([^]]+)\]", header),
    }


@lru_cache(maxsize=None)
def symbols(path):
    exports = set()
    imports = set()
    for line in command("readelf", "--dyn-syms", "--wide", str(path)).splitlines():
        fields = line.split()
        if len(fields) < 8 or not re.fullmatch(r"\d+:", fields[0]):
            continue
        _, _, _, _, bind, visibility, index, name = fields[:8]
        if index == "UND":
            if bind != "WEAK":
                imports.add(name)
        elif bind in {"GLOBAL", "WEAK", "UNIQUE"} and visibility in {"DEFAULT", "PROTECTED"}:
            exports.add(name.replace("@@", "@"))
            if "@@" in name:
                exports.add(name.split("@", 1)[0])
    return exports, imports


def is_elf(path):
    try:
        with path.open("rb") as stream:
            return stream.read(4) == b"\x7fELF"
    except OSError:
        return False


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("target", choices=("ng", "ne"))
    parser.add_argument("image", type=Path)
    parser.add_argument("cache", type=Path)
    parser.add_argument("root", type=Path)
    parser.add_argument("--mali")
    parser.add_argument("--dlopen", nargs="*", default=[])
    parser.add_argument("--extra", nargs="*", type=Path, default=[])
    args = parser.parse_args()
    ng = args.target == "ng"
    firmware = Firmware(args.image, args.cache, args.mali or ("dvalin" if ng else "gondul"))
    private = {}
    local = set()
    roots = set()
    for folder in (args.root / "lib", args.root / "bin", args.root / "cores"):
        for path in folder.rglob("*"):
            if path.is_file() and is_elf(path):
                real = path.resolve()
                local.add(real)
                roots.add(real)
                if folder.name == "lib" and path.parent == folder:
                    private[path.name] = real
    roots.update(path.resolve() for path in args.extra)
    local.update(roots)
    cache = args.cache.resolve()
    graph = defaultdict(set)
    errors = set()
    for name in args.dlopen:
        path = private.get(name) or firmware.resolve(name)
        if path:
            print(f"dlopen conocido: {name} -> {path}")
            roots.add(path.resolve())
        else:
            errors.add(f"dlopen conocido ausente: {name}")

    def resolve(name, consumer, lookup):
        if consumer.is_relative_to(cache):
            origin = "/" + str(consumer.parent.relative_to(cache))
            for search in lookup:
                for directory in search.split(":"):
                    expanded = directory.replace("${ORIGIN}", origin).replace("$ORIGIN", origin)
                    if expanded.startswith("/usr/lib/"):
                        result = firmware.resolve(name, expanded)
                        if result:
                            return result
        return private.get(name) or firmware.resolve(name)

    todo = deque(sorted(roots))
    visited = set()
    while todo:
        path = todo.popleft()
        if path in visited:
            continue
        visited.add(path)
        fields = identity(path)
        if path in local:
            print(path, fields)
        if (fields["class"], fields["machine"]) != (("ELF32", "ARM") if ng else ("ELF64", "AArch64")):
            errors.add(f"{path}: arquitectura incompatible")
        if ng and not fields["hard_float"]:
            errors.add(f"{path}: ELF ARM sin indicador hard-float")
        if path in local and fields["loader_paths"]:
            errors.add(f"{path}: contiene RPATH/RUNPATH")
        if fields["interpreter"]:
            loader = "/lib/ld-linux-armhf.so.3" if ng else "/lib/ld-linux-aarch64.so.1"
            one = fields["interpreter"] == [loader]
            firmware_alias = path.is_relative_to(cache) and fields["interpreter"] == ["/usr" + loader]
            if not (one or firmware_alias):
                errors.add(f"{path}: intérprete inesperado")
        dependencies = fields["needed"] + [Path(item).name for item in fields["interpreter"]]
        for name in dependencies:
            dependency = resolve(name, path, fields["loader_paths"])
            if dependency:
                dependency = dependency.resolve()
                graph[path].add(dependency)
                todo.append(dependency)
            else:
                errors.add(f"{path}: NEEDED ausente {name}")

    for root in sorted(roots):
        closure = {root}
        todo = deque([root])
        while todo:
            for dependency in graph[todo.popleft()] - closure:
                closure.add(dependency)
                todo.append(dependency)
        exported = set()
        for provider in closure:
            exported.update(symbols(provider)[0])
        missing = {item for consumer in closure for item in symbols(consumer)[1] if item not in exported}
        if missing:
            errors.add(f"{root}: símbolos sin proveedor en su cierre: {', '.join(sorted(missing))}")
        imported = symbols(root)[1]
        versions = sorted({item.split("@", 1)[1] for item in imported if "@GLIBC" in item})
        providers = sorted(str(path.relative_to(cache)) for path in closure if path.is_relative_to(cache))
        print(f"{root.name}: proveedores firmware={providers}; versiones={versions}")
    for error in sorted(errors):
        print(error)
    print(f"{args.target}: {'FAIL' if errors else 'PASS'}; {len(roots)} raíces, {len(visited)} ELF en cierre")
    return int(bool(errors))


if __name__ == "__main__":
    sys.exit(main())
