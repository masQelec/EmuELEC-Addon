"""Compile only the two altered NG source files, using the existing ES build graph."""
from concurrent.futures import ThreadPoolExecutor
import difflib
import json
import os
from pathlib import Path
import shlex
import subprocess

source = Path("build/r04-ng/source.path").read_text().strip()
source = Path(source)
out = Path("build/r09-a6").resolve()
out.mkdir(parents=True, exist_ok=True)
jobs = json.loads(subprocess.check_output(["ninja", "-C", source / "build", "-t", "compdb"]))
launch = '''	if (std::getenv("MASQELEC_KODIELEC_MODE") && std::getenv("MASQELEC_PILOT_HANDOFF"))
	{
		const char* marker = std::getenv("MASQELEC_PILOT_HANDOFF");
		if (system->getName() != "nes" ||
		    Utils::FileSystem::getFileName(gameToUpdate->getPath()) != "masqelec-test.nes")
			return false;
		int fd = open(marker, O_WRONLY | O_CREAT | O_EXCL | O_NOFOLLOW | O_CLOEXEC, 0600);
		if (fd < 0)
			return false;
		close(fd);
		Utils::Platform::quitES();
		return true;
	}

'''
resume = '''	if (std::getenv("MASQELEC_KODIELEC_MODE") && std::getenv("MASQELEC_PILOT_RESUME"))
	{
		auto system = SystemData::getSystem("nes");
		if (system != nullptr)
		{
			goToGameList(system, true);
			for (auto* game : system->getRootFolder()->getFilesRecursive(GAME))
			{
				if (Utils::FileSystem::getFileName(game->getPath()) == "masqelec-test.nes")
				{
					getGameListView(system)->setCursor(game);
					break;
				}
			}
			return;
		}
	}
'''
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
    args[args.index("-o") + 1] = str(obj)
    args[args.index("-MF") + 1] = str(obj) + ".d"
    args[args.index("-MT") + 1] = str(obj)
    replacement[job["output"]] = str(obj)
    return args, job["directory"]


work = [
    prepare("es-app/src/FileData.cpp", lambda body: body.replace(
        "#include <cstdlib>", "#include <cstdlib>\n#include <fcntl.h>\n#include <unistd.h>", 1
    ).replace("\tstd::string command = getlaunchCommand(options);", launch + "\tstd::string command = getlaunchCommand(options);", 1)),
    prepare("es-app/src/views/ViewController.cpp", lambda body: "#include <cstdlib>\n" + body.replace(
        "void ViewController::goToStart(bool forceImmediate)\n{\n",
        "void ViewController::goToStart(bool forceImmediate)\n{\n" + resume, 1)),
]
(out / "handoff.patch").write_text("".join(patch))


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
    args[args.index(original)] = staged
args[args.index("-o") + 1] = str(out / "emulationstation")
subprocess.run(args, cwd=link["directory"], env=env, check=True)
