"""Repackage the physically validated NG 1.0.33 with only the R27-FIX frontend."""
import argparse
import json
from pathlib import Path
import stat
import subprocess
from zipfile import ZipFile
from xml.etree import ElementTree as XML

import package as pkg

BASE_SHA = "cfa021a9a2069ad050d0dfa73d31968c10e7e1653abbb3bbafada18314d1736f"
ROOT = "script.emuelec.masqelec"
VERSION = "1.0.34"
BASE_VERSION = "1.0.33"
SOURCE_OVERLAY = ("addon.xml", "changelog.txt")


def repackage(archive_path, output, frontend_build):
    # The complete accredited ZIP digest also authenticates its internal manifest.
    if pkg.sha(archive_path) != BASE_SHA:
        raise ValueError("Unaccredited R27 NG base ZIP")
    frontend = pkg.frontend_bytes(frontend_build, "ng")
    output.mkdir(parents=True, exist_ok=False)
    out = output / ROOT
    out.mkdir(mode=0o755)
    with ZipFile(archive_path) as archive:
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
            target = output / name
            target.parent.mkdir(parents=True, exist_ok=True)
            with target.open("xb") as stream, archive.open(member) as original:
                while data := original.read(1024 * 1024):
                    stream.write(data)
            target.chmod(stat.S_IMODE(mode))
    records = pkg.read_manifest(out)
    pkg.verify_tree(out, records)
    if XML.parse(out / "addon.xml").getroot().get("version") != BASE_VERSION:
        raise ValueError("Unexpected base version")
    original = records.copy()
    modes = {name: stat.S_IMODE((out / name).stat().st_mode) for name in records}
    registry = json.loads((out / "engines.json").read_bytes())
    original_registry = registry["sha256"].copy()
    if any(records.get(name) != value for name, value in original_registry.items()):
        raise ValueError("Invalid engine registry")
    allowed = set(SOURCE_OVERLAY)
    for name in SOURCE_OVERLAY:
        if name not in records or name in original_registry:
            raise ValueError("Unexpected source overlay: " + name)
        pkg.install_data(out, records, name, (pkg.ADDON / name).read_bytes())
    name = "bin/emulationstation"
    if name not in records or modes[name] != 0o755:
        raise ValueError("Missing or non-executable original frontend")
    allowed.add(name)
    pkg.install_data(out, records, name, frontend)
    expected_registry = original_registry.copy()
    if name in expected_registry:
        expected_registry[name] = records[name]
        registry["sha256"] = expected_registry
        allowed.add("engines.json")
        pkg.install_data(out, records, "engines.json",
                         (json.dumps(registry, sort_keys=True) + "\n").encode())
    if records.keys() != original.keys():
        raise ValueError("Unexpected members added or removed")
    if any(records[name] != value for name, value in original.items() if name not in allowed):
        raise ValueError("Unexpected non-frontend content change")
    if any(records.get(name) != value for name, value in expected_registry.items()):
        raise ValueError("Unexpected engine registry modification")
    if any(stat.S_IMODE((out / name).stat().st_mode) != mode for name, mode in modes.items()):
        raise ValueError("Unexpected executable mode change")
    manifest = "".join(f"{value}  {name}\n" for name, value in sorted(records.items()))
    (out / "SHA256SUMS").write_text(manifest, encoding="ascii")
    pkg.verify_tree(out, records)
    if XML.parse(out / "addon.xml").getroot().get("version") != VERSION:
        raise ValueError("Unexpected target version")
    pkg.pack(out, records)
    print("R27_FIX_NON_FRONTEND_CONTENT_PRESERVED=PASS")
    print("UNCHANGED_FILES=" + str(sum(records[n] == value for n, value in original.items())))
    print("OUTPUT=" + str(output / (ROOT + "-" + VERSION + ".zip")))


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("archive", type=Path)
    parser.add_argument("output", type=Path)
    parser.add_argument("--frontend-build", type=Path, required=True)
    args = parser.parse_args()
    repo = pkg.ADDON.parent
    if subprocess.check_output(["git", "-C", str(repo), "status", "--porcelain"]):
        raise ValueError("A clean committed source tree is required")
    if XML.parse(pkg.ADDON / "addon.xml").getroot().get("version") != VERSION:
        raise ValueError("Unexpected R27-FIX source version")
    for name in SOURCE_OVERLAY:
        if (pkg.ADDON / name).read_bytes() != subprocess.check_output(
                ["git", "-C", str(repo), "show", "HEAD:addon/" + name]):
            raise ValueError("Unexpected source: " + name)
    repackage(args.archive, args.output, args.frontend_build)


if __name__ == "__main__":
    main()
