"""Repackage the accredited R26 release without rebuilding native binaries."""
import argparse
import hashlib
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
SOURCE = "f0b27e8c2c2dee4e22707ebeee02abef50fc853b"
CHANGED = ("addon.xml", "changelog.txt", "default.py",
           "runtime/arcade_progress.py", "runtime/splash_handoff.py",
           "runtime/supervisor.py")
ROOT = "script.emuelec.masqelec"


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("arch", choices=BASE)
    parser.add_argument("archive", type=Path)
    parser.add_argument("output", type=Path, help="new output parent directory")
    args = parser.parse_args()
    digest, manifest_digest = BASE[args.arch]
    if pkg.sha(args.archive) != digest:
        raise ValueError("Unaccredited input ZIP")
    repo = pkg.ADDON.parent
    for name in CHANGED:
        expected = subprocess.check_output(
            ["git", "-C", str(repo), "show", SOURCE + ":addon/" + name])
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
    for generator in (pkg.transition_assets, pkg.localized_transition_assets):
        for name, data in generator(out / "resources/fanart.jpg"):
            if name in registry or not name.startswith("resources/"):
                raise ValueError("Unexpected generated asset: " + name)
            allowed.add(name)
            pkg.install_data(out, records, name, data)
    if any(records.get(name) != value for name, value in original.items() if name not in allowed):
        raise ValueError("Unexpected binary or data modification")
    if any(stat.S_IMODE((out / name).stat().st_mode) != mode for name, mode in modes.items()):
        raise ValueError("Unexpected mode modification")
    if any(records.get(name) != value for name, value in registry.items()):
        raise ValueError("Engine registry changed")
    manifest = "".join(f"{value}  {name}\n" for name, value in sorted(records.items()))
    (out / "SHA256SUMS").write_text(manifest, encoding="ascii")
    pkg.verify_tree(out, records)
    pkg.pack(out, records)
    print("R26_BINARIES_REUSED=PASS")
    print("UNCHANGED_FILES=" + str(sum(records.get(n) == v for n, v in original.items())))
    print("OUTPUT=" + str(args.output / (ROOT + "-1.0.32.zip")))


if __name__ == "__main__":
    main()
