"""Build R27-B from accredited R26 archives, replacing only the reviewed visual sources and ES."""
import argparse
import json
from pathlib import Path
import stat
import subprocess
from zipfile import ZipFile
from xml.etree import ElementTree as XML

import package as pkg

BASE = {
    "ng": ("bd9107af98ff8a1a8767395c1c75dad4dc6e1fd63681f6ff0c68e388397df4e7",
           "4a5c3e4b35ce0bc662594550466e94f207783bcbc57c83ce7392fb81345b21d3"),
    "ne": ("191428e0d0195ffe1ced4f7d27623bcd07fbc1a262f1ea6e11276669aceb2efc",
           "58a906a6c8c36c64463f50034f355c3393d134da11175a92cba6caef3ef40b7f"),
}
CHANGED = ("addon.xml", "changelog.txt", "default.py",
           "runtime/arcade_progress.py", "runtime/splash_handoff.py",
           "runtime/supervisor.py", "runtime/frontend.sh")
ROOT = "script.emuelec.masqelec"


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("arch", choices=BASE)
    parser.add_argument("archive", type=Path)
    parser.add_argument("output", type=Path, help="new output parent directory")
    parser.add_argument("--frontend-build", required=True, type=Path)
    args = parser.parse_args()
    digest, manifest_digest = BASE[args.arch]
    if pkg.sha(args.archive) != digest:
        raise ValueError("Unaccredited input ZIP")
    repo = pkg.ADDON.parent
    if subprocess.check_output(["git", "-C", str(repo), "status", "--porcelain"]):
        raise ValueError("A clean committed source tree is required")
    if XML.parse(pkg.ADDON / "addon.xml").getroot().get("version") != "1.0.33":
        raise ValueError("Unexpected R27-B source version")
    frontend = pkg.frontend_bytes(args.frontend_build, args.arch)
    if b"MASQELEC_VISUAL_HANDOFF" not in frontend or b"MASQELEC_STARTUP_BACKGROUND" not in frontend:
        raise ValueError("Frontend lacks R27 visual policy")
    for name in CHANGED:
        expected = subprocess.check_output(
            ["git", "-C", str(repo), "show", "HEAD:addon/" + name])
        if (pkg.ADDON / name).read_bytes() != expected:
            raise ValueError("Unexpected source: " + name)
    args.output.mkdir(parents=True, exist_ok=False)
    out = args.output / ROOT
    out.mkdir(mode=0o755)
    with ZipFile(args.archive) as archive:
        seen = set()
        for member in archive.infolist():
            name = Path(member.filename)
            mode = member.external_attr >> 16
            if (name.is_absolute() or ".." in name.parts or
                    name.as_posix() != member.filename or len(name.parts) < 2 or
                    name.parts[0] != ROOT or member.filename in seen or
                    not stat.S_ISREG(mode) or stat.S_IMODE(mode) not in (0o644, 0o755)):
                raise ValueError("Unexpected ZIP member: " + member.filename)
            seen.add(member.filename)
            target = args.output / name
            target.parent.mkdir(parents=True, exist_ok=True)
            with target.open("xb") as stream:
                stream.write(archive.read(member))
            target.chmod(stat.S_IMODE(mode))
    if pkg.sha(out / "SHA256SUMS") != manifest_digest:
        raise ValueError("Unexpected input manifest")
    records = pkg.read_manifest(out)
    pkg.verify_tree(out, records)
    if XML.parse(out / "addon.xml").getroot().get("version") != "1.0.31":
        raise ValueError("Unexpected base version")
    original = records.copy()
    modes = {name: stat.S_IMODE((out / name).stat().st_mode) for name in records}
    registry = json.loads((out / "engines.json").read_bytes())["sha256"]
    if any(records.get(name) != value for name, value in registry.items()):
        raise ValueError("Invalid engine registry")
    allowed = set(CHANGED)
    for name in CHANGED:
        if name not in records or name in registry:
            raise ValueError("Unexpected source overlay: " + name)
        pkg.install_data(out, records, name, (pkg.ADDON / name).read_bytes())
    name = "bin/emulationstation"
    if name not in records:
        raise ValueError("Missing original frontend")
    allowed.add(name)
    pkg.install_data(out, records, name, frontend)
    expected_registry = registry.copy()
    if name in expected_registry:
        expected_registry[name] = records[name]
        document = json.loads((out / "engines.json").read_bytes())
        document["sha256"] = expected_registry
        allowed.add("engines.json")
        pkg.install_data(out, records, "engines.json",
                         (json.dumps(document, sort_keys=True) + "\n").encode())
    for generator in (pkg.startup_assets, pkg.transition_assets, pkg.localized_transition_assets):
        for name, data in generator(out / "resources/fanart.jpg"):
            if name in expected_registry or not name.startswith("resources/"):
                raise ValueError("Unexpected generated asset: " + name)
            allowed.add(name)
            pkg.install_data(out, records, name, data)
    if any(records.get(name) != value for name, value in original.items() if name not in allowed):
        raise ValueError("Unexpected binary or data modification")
    if any(stat.S_IMODE((out / name).stat().st_mode) != mode for name, mode in modes.items()):
        raise ValueError("Unexpected mode modification")
    if any(records.get(name) != value for name, value in expected_registry.items()):
        raise ValueError("Unexpected engine registry modification")
    manifest = "".join(f"{value}  {name}\n" for name, value in sorted(records.items()))
    (out / "SHA256SUMS").write_text(manifest, encoding="ascii")
    pkg.verify_tree(out, records)
    pkg.pack(out, records)
    print("R27_NON_FRONTEND_BINARIES_REUSED=PASS")
    print("UNCHANGED_FILES=" + str(sum(records.get(n) == v for n, v in original.items())))
    print("OUTPUT=" + str(args.output / (ROOT + "-1.0.33.zip")))


if __name__ == "__main__":
    main()
