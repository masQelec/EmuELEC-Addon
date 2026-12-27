#!/usr/bin/env python3
"""Recompile only the native pause adapter and replay the audited private link.

Does not reconfigure or edit the old prepared source tree, objects, archive or
engine. Refuses an unknown build graph or an ambiguous saved linker command.
"""
import argparse
import json
from pathlib import Path
import shlex
import shutil
import subprocess


def final_link(path):
    for line in path.read_text().replace("\\\n", "").splitlines():
        try:
            args = shlex.split(line)
        except ValueError:
            continue
        if not args or "clang++" not in Path(args[0]).name or "-o" not in args:
            continue
        if Path(args[args.index("-o")+1]).name != "galaxy-final.aarch64":
            continue
        if not any(Path(a).name == "libpetari_native_home_menu.a" for a in args):
            continue
        return args
    return None


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("pristine", type=Path)
    parser.add_argument("build", type=Path)
    parser.add_argument("output", type=Path)
    parser.add_argument("--link-script", type=Path)
    args = parser.parse_args()
    build = args.build.resolve(strict=True)
    out = args.output.resolve()
    out.mkdir()
    scripts = [args.link_script] if args.link_script else sorted(
        p for p in build.parent.iterdir() if p.is_file() and
        p.suffix in {".sh", ".txt"} and p.stat().st_size < 1024*1024)
    links = []
    for path in scripts:
        try:
            command = final_link(path)
        except (OSError, UnicodeError):
            continue
        if command is not None and command not in links:
            links.append(command)
    if len(links) != 1:
        raise ValueError("Expected one saved private final link command. Supply --link-script.")
    link = links[0]
    entries = json.loads((build/"compile_commands.json").read_text())
    matches = [e for e in entries if Path(e["file"]).name == "native_home_menu.cpp"]
    if len(matches) != 1:
        raise ValueError("Unexpected native pause compile graph")
    entry = matches[0]
    command = entry.get("arguments") or shlex.split(entry["command"])
    source = out/"native_home_menu.cpp"
    subprocess.run(["python3", str(Path(__file__).with_name("prepare-galaxy-pause.py")),
                    str(args.pristine.resolve(strict=True)), str(source)], check=True)
    obj = out/"native_home_menu.cpp.o"
    command[command.index("-o")+1] = str(obj)
    command[command.index("-c")+1] = str(source)
    command.extend(["-iquote",str(Path(entry["file"]).parent)])
    subprocess.run(command, cwd=entry["directory"], check=True)
    archive = out/"libpetari_native_home_menu.a"
    original = build/archive.name
    shutil.copyfile(original, archive)
    members = subprocess.check_output(["ar","t",archive],text=True).splitlines()
    if members.count(obj.name) != 1:
        raise ValueError("Unexpected native pause archive")
    subprocess.run(["ar","r",archive,obj],check=True)
    binary = out/"galaxy-final.aarch64"
    link = [str(archive) if Path(value).name == archive.name else value for value in link]
    link[link.index("-o")+1] = str(binary)
    (out/"link.txt").write_text(shlex.join(link)+"\n")
    subprocess.run(link,cwd=build,check=True)
    binary.chmod(0o755)
    with (out/"elf-audit.txt").open("w") as log:
        subprocess.run(["readelf","-W","-h","-l","-d","-V",binary],stdout=log,check=True)
    subprocess.run(["sha256sum",binary],check=True)
    print("R26_GALAXY_BINARY="+str(binary))


if __name__ == "__main__":
    main()
