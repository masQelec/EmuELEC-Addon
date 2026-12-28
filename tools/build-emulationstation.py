"""Relink the pinned EmulationStation with the catalog protocol and existing scraper."""

import argparse
import hashlib
import json
from io import BytesIO
from pathlib import Path
import shlex
import shutil
import subprocess
import tarfile

PIN = "3097bf6bcc08e25a24cc1f9067d9e04df801d96f"
PATCH = Path(__file__).resolve().parent / "src/emulationstation.patch"
PLATFORM_PATCH = PATCH.with_name("catalog-platforms.patch")
MEDIA_PATCH = PATCH.with_name("editorial-image.patch")
R21_PATCH = PATCH.with_name("frontend-r21.patch")
R23_PATCH = PATCH.with_name("frontend-r23.patch")
R24_PATCH = PATCH.with_name("frontend-r24-graphics.patch")
R27_PATCH = PATCH.with_name("frontend-r27-visual.patch")
PATCHES = (PATCH, PLATFORM_PATCH, MEDIA_PATCH, R21_PATCH, R23_PATCH, R24_PATCH, R27_PATCH)
SCRAPER_UNITS = ("HttpReq.cpp", "ScreenScraper.cpp", "Scraper.cpp", "ScraperSearchComponent.cpp",
                 "GuiScraperStart.cpp")
UNITS = SCRAPER_UNITS + ("FileData.cpp", "SystemData.cpp", "ViewController.cpp", "ImageIO.cpp",
                          "GuiMenu.cpp", "GuiGameOptions.cpp", "GuiGamelistOptions.cpp", "SystemView.cpp",
                          "Window.cpp", "Splash.cpp", "Renderer.cpp", "Renderer_GLES20.cpp")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("arch", choices=("ng", "ne"))
    parser.add_argument("output", type=Path)
    parser.add_argument("--lab-root", type=Path, required=True, help="existing accredited build inputs")
    args = parser.parse_args()
    lab = args.lab_root.resolve(strict=True)
    pinned = lab / "build/r13-es"
    original = Path((lab / f"build/r04-{args.arch}/source.path").read_text().strip())
    build = original / "build"
    dest = args.output.resolve() / args.arch
    dest.mkdir(parents=True)
    source = dest / "src"
    archive = subprocess.check_output(["git", "-C", str(pinned), "archive", PIN, "es-app/src", "es-core/src"])
    with tarfile.open(fileobj=BytesIO(archive)) as inputs:
        inputs.extractall(source, filter="data")
    for patch in PATCHES:
        subprocess.run(["git", "apply", "--unidiff-zero", "--ignore-space-change", str(patch)],
                       cwd=source, check=True)

    compile_commands = {}
    link = None
    for line in subprocess.check_output(["ninja", "-C", str(build), "-t", "commands"], text=True).splitlines():
        command = shlex.split(line)
        if "-c" in command:
            unit = Path(command[-1]).name
            if unit in UNITS:
                compile_commands[unit] = command
        elif "-o" in command and any(value.endswith("/ViewController.cpp.o") for value in command):
            link = command[2:-2]
    if set(compile_commands) != set(UNITS) or not link:
        raise ValueError("Unexpected EmulationStation build graph")

    replacements = {}
    for unit in UNITS:
        command = iter(compile_commands[unit][:-1])
        cleaned = []
        input_file = source / Path(compile_commands[unit][-1]).relative_to(original)
        output = dest / (unit + ".o")
        for value in command:
            if value in ("-o", "-MT", "-MF"):
                next(command)
            elif value not in ("-MD", "-MMD"):
                if str(original) in value and str(build) not in value and str(original / "external") not in value:
                    value = value.replace(str(original), str(source))
                cleaned.append(value)
        if unit in {"Scraper.cpp", "ScreenScraper.cpp"}:
            # Registration guard only. No provider credential is compiled in.
            cleaned.append('-DSCREENSCRAPER_DEV_LOGIN=""')
        run(cleaned + [str(input_file), "-o", str(output)], build, dest / (unit + ".log"))
        replacements[output.name] = output

    # R15 extends FileData and ViewController with the USB handoff and resume.
    for folder in (lab / "audit/r15" / args.arch, lab / f"audit/r13-c13/objects-{args.arch}"):
        for obj in folder.glob("*.cpp.o"):
            replacements.setdefault(obj.name, obj)
    prior = lab / "audit/r18-exit" / args.arch
    main_object = lab / ("build/r09-a9" if args.arch == "ng" else "audit/r14/ne")
    replacements["main.cpp.o"] = main_object / "main.cpp.o"
    core = dest / "libes-core.a"
    shutil.copyfile(prior / core.name, core)
    compiler = Path(link[0])
    subprocess.run([compiler.with_name(compiler.name.removesuffix("-g++") + "-ar"), "r",
                    core, replacements["HttpReq.cpp.o"], replacements["ImageIO.cpp.o"],
                    replacements["Window.cpp.o"], replacements["Splash.cpp.o"],
                    replacements["Renderer.cpp.o"], replacements["Renderer_GLES20.cpp.o"]], check=True)
    replacements[core.name] = core
    link = [str(replacements.get(Path(value).name, value)) for value in link]
    link[link.index("-o") + 1] = str(dest / "emulationstation")
    run(link, build, dest / "link.log")
    with (dest / "emulationstation").open("rb") as binary:
        digest = hashlib.file_digest(binary, "sha256").hexdigest()
    receipt = {"arch": args.arch, "source": PIN, "sha256": digest,
               "patches": {patch.name: hashlib.sha256(patch.read_bytes()).hexdigest()
                           for patch in PATCHES}}
    (dest / "frontend-build.json").write_text(json.dumps(receipt, sort_keys=True) + "\n")
    print("FRONTEND_SHA256=" + digest)


def run(argv, cwd, evidence):
    with evidence.open("wb") as stream:
        result = subprocess.run(argv, cwd=cwd, stdout=stream, stderr=subprocess.STDOUT)
    if result.returncode:
        raise SystemExit(f"Build failed: {evidence}")
    print(evidence.name, "PASS", flush=True)


if __name__ == "__main__":
    main()

