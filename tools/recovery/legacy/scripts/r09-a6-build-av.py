"""Compile only the two altered NG source files, using the existing ES build graph."""
from concurrent.futures import ThreadPoolExecutor
import difflib
import json
import os
from pathlib import Path
import shlex
import shutil
import subprocess
import sys

source = Path("build/r04-ng/source.path").read_text().strip()
source = Path(source)
out = Path("build/r09-a9" if "--stability" in sys.argv[1:] else "build/r09-a6/av-build").resolve()
out.mkdir(parents=True, exist_ok=True)
jobs = json.loads(subprocess.check_output(["ninja", "-C", source / "build", "-t", "compdb"]))
patch = []
replacement = {}
env = dict(os.environ, CCACHE_DISABLE="1")


def prepare(relative, transform):
    original = source / relative
    before = original.read_text()
    after = transform(before)
    assert before != after
    patch.extend(difflib.unified_diff(before.splitlines(True), after.splitlines(True),
                                    "a/" + relative, "b/" + relative))
    staged = out / original.name
    staged.write_text(after)
    job = next(item for item in jobs if item["file"] == str(original))
    obj = out / (original.name + ".o")
    args = shlex.split(job["command"])
    args[args.index(str(original))] = str(staged)
    args[1:1] = ["-iquote", str(original.parent)]
    args[args.index("-o") + 1] = str(obj)
    args[args.index("-MF") + 1] = str(obj) + ".d"
    args[args.index("-MT") + 1] = str(obj)
    replacement[job["output"]] = str(obj)
    return args, job["directory"]


def update_fixture(body):
    old = "/roms/nes/masqelec-test.nes"
    assert body.count(old) == 1
    return body.replace(old, "/roms/nes/masqelec-av-test.nes")


def stability_edit(body, relative):
    def insert(text, needle, fragment):
        assert text.count(needle) == 1, needle
        return text.replace(needle, fragment + needle, 1)
    if relative.endswith("FileData.cpp"):
        body = update_fixture(body)
        body = "#include <fcntl.h>\n#include <unistd.h>\n" + body
        return insert(body, "\tstd::string command = getlaunchCommand(options);",
                      (snippets / "handoff.inc").read_text())
    if relative.endswith("Platform.cpp"):
        return update_fixture(body)
    if relative.endswith("ViewController.cpp"):
        body = "#include <iostream>\n" + body
        needle = "void ViewController::goToStart(bool forceImmediate)\n{\n"
        assert body.count(needle) == 1
        return body.replace(needle, needle + (snippets / "resume.inc").read_text())
    body = "#include <cstdlib>\n#include <fstream>\n#include \"views/gamelist/IGameListView.h\"\n" + body
    body = insert(body, "\t\tif (window.isSleeping())", (snippets / "autorun.inc").read_text())
    swap = "\t\tRenderer::swapBuffers();\n\n\t\tLog::flush();"
    assert body.count(swap) == 1
    return body.replace(swap, "\t\tRenderer::swapBuffers();\n" +
                        (snippets / "presented.inc").read_text() + "\t\tLog::flush();")


stability = "--stability" in sys.argv[1:]
snippets = Path("experiments/r09-a9")
sources = ["es-app/src/FileData.cpp", "es-core/src/utils/Platform.cpp"]
if stability:
    sources += ["es-app/src/main.cpp", "es-app/src/views/ViewController.cpp"]
work = [prepare(path, lambda body, path=path: stability_edit(body, path) if stability else update_fixture(body))
        for path in sources]
(out / "av-allowlist.patch").write_text("".join(patch))


def compile_one(job):
    args, cwd = job
    subprocess.run(args, cwd=cwd, env=env, check=True)


with ThreadPoolExecutor(max_workers=2) as pool:
    list(pool.map(compile_one, work))

link = next(job for job in jobs if job["output"] == str(source / "emulationstation"))
args = shlex.split(link["command"])
args = args[2:-2]
assert Path(args[0]).name.endswith("-g++"), args[0]
for original, staged in replacement.items():
    if original in args:
        args[args.index(original)] = staged
        continue
    assert Path(staged).name == "Platform.cpp.o"
    archive = source / "libes-core.a"
    rebuilt = out / archive.name
    shutil.copyfile(archive, rebuilt)
    ar = Path(args[0]).with_name(Path(args[0]).name.removesuffix("-g++") + "-ar")
    subprocess.run([ar, "r", rebuilt, staged], check=True, env=env)
    args[args.index(str(archive))] = str(rebuilt)
args[args.index("-o") + 1] = str(out / "emulationstation")
subprocess.run(args, cwd=link["directory"], env=env, check=True)
