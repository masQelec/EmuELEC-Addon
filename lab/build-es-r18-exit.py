"""Relink the frozen R15 inputs with the two changed KodiELEC exit units."""
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
import shlex
import shutil
import subprocess
import sys

lab = Path(__file__).resolve().parents[3]
source = lab / "build/r13-es"
r09 = lab / "build/r09-a9"
arch = sys.argv[1]
if arch not in {"ng", "ne"}:
    raise SystemExit("Architecture must be ng or ne")
old = Path((lab / f"build/r04-{arch}/source.path").read_text().strip())
build = old / "build"
target = Path(sys.argv[2]).resolve() / arch
target.mkdir(parents=True, exist_ok=False)
units = {"GuiMenu.cpp", "Platform.cpp"}
commands = subprocess.check_output(["ninja", "-C", str(build), "-t", "commands"], text=True).splitlines()
jobs = {}
link = None
for line in commands:
    args = shlex.split(line)
    if "-c" not in args:
        if "-o" in args and any(value.endswith("/ViewController.cpp.o") for value in args):
            link = args[2:-2]
        continue
    unit = Path(args[-1]).name
    if unit not in units:
        continue
    clean = []
    pos = 0
    while pos < len(args):
        arg = args[pos]
        pos += 1
        if arg in {"-MT", "-MF", "-o"}:
            pos += 1
            continue
        if arg in {"-MD", "-MMD"}:
            continue
        if str(old) in arg and str(build) not in arg and str(old / "external") not in arg:
            arg = arg.replace(str(old), str(source))
        clean.append(arg)
    jobs[unit] = clean + ["-o", str(target / (unit + ".o"))]
assert jobs.keys() == units and link
def compile_one(item):
    unit, args = item
    result = subprocess.run(args, cwd=build, stdout=subprocess.PIPE, stderr=subprocess.STDOUT)
    (target / (unit + ".log")).write_bytes(result.stdout)
    print(arch, unit, result.returncode, flush=True)
    return result.returncode
with ThreadPoolExecutor(max_workers=2) as pool:
    if any(list(pool.map(compile_one, jobs.items()))):
        sys.exit(1)
r13 = lab / f"audit/r13-c13/objects-{arch}"
replace = {obj.name: obj for obj in r13.glob("*.cpp.o")}
r15 = lab / "audit/r15" / arch
replace.update({obj.name: obj for obj in r15.glob("*.cpp.o")})
replace["GuiMenu.cpp.o"] = target / "GuiMenu.cpp.o"
r14 = lab / "audit/r14" / arch
replace["main.cpp.o"] = (r09 if arch == "ng" else r14) / "main.cpp.o"
archive = target / "libes-core.a"
shutil.copyfile((r09 if arch == "ng" else r14) / archive.name, archive)
compiler = Path(link[0])
subprocess.run([compiler.with_name(compiler.name.removesuffix("-g++") + "-ar"), "r",
                archive, target / "Platform.cpp.o"], check=True)
replace[archive.name] = archive
link = [str(replace.get(Path(value).name, value)) for value in link]
link[link.index("-o") + 1] = str(target / "emulationstation")
report = subprocess.run(link, cwd=build, stdout=subprocess.PIPE, stderr=subprocess.STDOUT)
(target / "link.log").write_bytes(report.stdout)
print(arch, "link", report.returncode)
sys.exit(report.returncode)
