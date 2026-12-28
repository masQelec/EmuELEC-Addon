"""Stage R16 deltas over the verified R15 candidates without rebuilding binaries."""
import hashlib
import json
from pathlib import Path
import shutil
import stat
import subprocess
import sys

lab = Path(__file__).resolve().parents[1]
output = Path(sys.argv[1]).absolute()
output.mkdir()
r15 = lab / "audit/r15/candidates-1e9335d"
addon = lab / "build/r13-addon"
ports = lab.parent / "masqelec-ports-lab/r00-build"
producer = lab.parent / "masQelec-Ports"
name = "script.masqelec.retro.prototype"


def sha(path):
    with path.open("rb") as stream:
        return hashlib.file_digest(stream, "sha256").hexdigest()


def sums(path):
    return {key: value for value, key in (line.split(maxsplit=1) for line in path.read_text().splitlines())}


trees = {
    "masqelec-2048": ("544373c2cd0ea8e593df0fc43eec164fe0abb54d82a038eb61b9a2a35e6c125d", "0.1.0", "libretro"),
    "chocolate-doom": ("5fbed117ea4ebd7380befb4144aa5daeea2512effafd90cdafabad182245e2a4", "3.1.1", "iwad"),
    "cave-story": ("6d1e470cc417459def95ffcde9823fd6c5f0b052558a2ec8467a31e5b1d51127", "1.0.0-mq2", "libretro-assets"),
}
extra = {"snes9x": "snes9x", "gambatte": "gambatte", "genesis-plus-gx": "genesis_plus_gx",
         "mgba": "mgba", "gpsp": "gpsp", "fbneo": "fbneo"}
for arch in ("ng", "ne"):
    base = r15 / arch / name
    subprocess.run(["sha256sum", "--quiet", "-c", "SHA256SUMS"], cwd=base, check=True)
    root = output / arch / name
    # Fresh tree, leaving the prior R15 candidate and all evidence untouched.
    shutil.copytree(base, root)
    plan_path = root / "r15-engines.json"
    plan = json.loads(plan_path.read_bytes())
    plan["ports"] = {}
    report = []
    def add(src, dst, expected):
        actual = sha(src)
        if actual != expected:
            raise ValueError(f"{src.name}: evidence checksum mismatch")
        path = root / dst
        path.parent.mkdir(parents=True, exist_ok=True)
        shutil.copy2(src, path)
        path.chmod(stat.S_IMODE(path.stat().st_mode) & ~0o022)
        plan["sha256"][dst] = actual
        return dst
    for engine, filename in extra.items():
        area = lab / f"build/r06-{arch}"
        src = area / "cores" / (filename + "_libretro.so")
        manifest = (area / "manifests" / (engine + ".txt")).read_text().splitlines()
        expected, = [line.split()[0] for line in manifest if line.endswith("  " + str(src))]
        add(src, "cores/" + src.name, expected)
        report.append(engine)
    for game, (tree, version, mode) in trees.items():
        source = ports / ("gamingcloud-" + tree)
        pins = sums(source / "SHA256SUMS")
        key = f"GitHub/gaming/ports/{game}/{version}/{arch}.json"
        manifest = source / key
        if sha(manifest) != pins[key]:
            raise ValueError("Unverified producer manifest")
        data = json.loads(manifest.read_bytes())
        if (data["schema_version"], data["id"], data["version"], data["architecture"]) != (1, game, version, arch):
            raise ValueError("Producer identity mismatch")
        items = data["gamingcloud"]
        profile = {"mode": mode}
        libs = []
        for item in items["files"]:
            if item["strategy"] == "REMOTE_READ":
                if game != "chocolate-doom" or not item["path"].endswith("/freedoom2.wad"):
                    raise ValueError("Unexpected remote resource")
                profile["content_sha256"] = item["sha256"]
                continue
            if item["strategy"] != "LOCAL_TECHNICAL":
                raise ValueError("Unknown preparation strategy")
            src = source / "OneDrive" / item["path"]
            dst = f"ports/{game}/" + ("lib/" if ".so." in src.name else "") + src.name
            add(src, dst, item["sha256"])
            if ".so." in src.name:
                libs.append(dst)
            else:
                profile["binary"] = dst
                if mode == "iwad":
                    (root / dst).chmod(0o755)
        for item in items.get("notices", []):
            src = source / "OneDrive" / item["path"]
            add(src, f"ports/{game}/licenses/{src.name}", item["sha256"])
        if mode == "iwad":
            shared = ports / ("gamingcloud-" + trees["masqelec-2048"][0])
            runtimes = items["runtimes"]
            runtime, = runtimes
            path = f"OneDrive/ports/runtimes/{runtime['id']}/{runtime['version']}/{arch}/lib/libSDL2-2.0.so.0"
            libs.append(add(shared / path, f"ports/{game}/lib/libSDL2-2.0.so.0", runtime["sha256"]))
        elif mode == "libretro-assets":
            asset = "manifests/assets/cave-story.json"
            pinned = subprocess.check_output(["git", "-C", str(producer), "show",
                                               "f678ae8564010cf483b5abcaf791de02d314316b:" + asset])
            target = root / f"ports/{game}/assets.json"
            target.write_bytes(pinned)
            target.chmod(0o644)
            plan["sha256"][str(target.relative_to(root))] = hashlib.sha256(pinned).hexdigest()
            profile["assets"] = str(target.relative_to(root))
        profile["libraries"] = libs
        plan["ports"][game] = profile
    if arch == "ne":
        src = lab / "build/r12-paddle/paddle"
        dst = add(src, "ports/paddle/paddle", sums(src.parent / "SHA256SUMS")["paddle"])
        plan["sha256"]["lib/libSDL2-2.0.so.0"] = sha(root / "lib/libSDL2-2.0.so.0")
        plan["ports"]["paddle"] = {"mode": "sdl", "binary": dst, "libraries": ["lib/libSDL2-2.0.so.0"]}
    stage = root / "runtime"
    for src, dst in ((addon / "r14/library.py", stage / "r14/library.py"),
                     (addon / "r15/dispatch.py", stage / "r15/dispatch.py"),
                     (lab / "runtime/native-ports/prepared.py", stage / "native_ports/prepared.py")):
        shutil.copy2(src, dst)
        dst.chmod(0o644)
    (stage / "r16").mkdir(mode=0o755)
    shutil.copy2(addon / "r16/engines.py", stage / "r16")
    (stage / "r16/engines.py").chmod(0o644)
    supervisor = stage / "supervisor.py"
    text = supervisor.read_text()
    guard = '    for relative in paths:'
    if text.count(guard) != 1:
        raise ValueError("Unexpected existing R15 trust check")
    text = text.replace(guard, '    if (root / "runtime/r16").exists():\n'
                                '        paths.extend(("runtime/r16/engines.py", "runtime/native_ports/prepared.py"))\n'
                                + guard)
    supervisor.write_text(text)
    plan_path.write_text(json.dumps(plan, sort_keys=True, indent=2) + "\n")
    plan_path.chmod(0o644)
    (root / "SHA256SUMS").write_text("".join(
        f"{sha(path)}  {path.relative_to(root)}\n" for path in sorted(root.rglob("*"))
        if path.is_file() and path.name != "SHA256SUMS"))
    subprocess.run(["sha256sum", "--quiet", "-c", "SHA256SUMS"], cwd=root, check=True)
    print(arch, "integrity=PASS", "cores=" + ",".join(report), "ports=" + ",".join(plan["ports"]))
