"""Package R28-FIX NG from the physically tested R28 ZIP and a new pinned frontend."""
import argparse
import gettext
from io import BytesIO
import re
import json
from pathlib import Path
import stat
import subprocess
from zipfile import ZipFile
from xml.etree import ElementTree as XML

import package as pkg
import iconic_theme

BASE_SHA = "588558d64c41304cc5dbf452417d6efb8049f994198719e66340091ce67d6a3a"
ROOT = "script.emuelec.masqelec"
VERSION = "1.0.36"
BASE_VERSION = "1.0.35"
SOURCE_OVERLAY = ("addon.xml", "changelog.txt", "runtime/presentation.py")


THEME_PREFIX = "bin/themes/iconic-es/"
LOCALE_PATTERN = re.compile(r"bin/locale/lang/[a-z]{2,3}(?:_[A-Z]{2})?/LC_MESSAGES/emulationstation2\.mo")


def verify_spanish(data):
    translations = gettext.GNUTranslations(BytesIO(data))
    for label, expected in (("MAIN MENU", "MENÚ PRINCIPAL"),
                            ("QUIT", "SALIR"),
                            ("RETURN TO KODI?", "¿VOLVER A KODI?"),
                            ("EMUELEC SETTINGS", "AJUSTES DE EMUELEC"),
                            ("never", "nunca"), ("always", "siempre"),
                            ("Never", "Nunca"), ("Always", "Siempre"),
                            ("all games", "todos los juegos"),
                            ("favorites", "favoritos"),
                            ("last played", "últimos jugados")):
        if translations.gettext(label) != expected:
            raise ValueError("Missing Spanish translation: " + label)


def repackage(archive_path, output, frontend_build, es_source, theme_zip):

    # The complete accredited ZIP digest also authenticates its internal manifest.
    if pkg.sha(archive_path) != BASE_SHA:
        raise ValueError("Unaccredited R28 NG base ZIP")
    frontend = pkg.frontend_bytes(frontend_build, "ng")
    # Supply the exact pinned original theme and compile the pinned PO catalogues.
    # The private libc locale itself was physically proven in the accredited ZIP.
    locales = pkg.frontend_locales(es_source)
    verify_spanish(locales[pkg.ES_MO])
    locales.pop(pkg.ES_MESSAGES)
    theme = dict(iconic_theme.assets(theme_zip))
    if (THEME_PREFIX + "theme.xml" not in theme or
            any(not LOCALE_PATTERN.fullmatch(name) for name in locales) or
            any(not name.startswith(THEME_PREFIX) for name in theme)):
        raise ValueError("Unexpected presentation assets")
    for name in (*locales, *theme):
        path = Path(name)
        if path.is_absolute() or ".." in path.parts or path.as_posix() != name:
            raise ValueError("Unexpected overlay path: " + name)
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
    if pkg.ES_MESSAGES not in original:
        raise ValueError("Accredited private message locale missing")
    for name, data in (*locales.items(), *theme.items()):
        if name in original_registry or (name in modes and modes[name] != 0o644):
            raise ValueError("Unexpected executable or authenticated engine overlay: " + name)
        allowed.add(name)
        pkg.install_data(out, records, name, data)
        (out / name).chmod(0o644)
    if records.keys() != original.keys() | locales.keys() | theme.keys():
        raise ValueError("Unexpected members added or removed")
    if any(n.startswith(THEME_PREFIX) and n not in theme for n in original):
        raise ValueError("Base theme contains unexpected stale assets")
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
    print("R28_FIX_NON_PRESENTATION_CONTENT_PRESERVED=PASS")
    print("R28_FIX_SPANISH_CATALOG=PASS")
    print("R28_THEME_ASSETS=" + str(len(theme)))
    print("R28_LOCALES=" + str(len(locales)))
    print("UNCHANGED_FILES=" + str(sum(records[n] == value for n, value in original.items())))
    print("OUTPUT=" + str(output / (ROOT + "-" + VERSION + ".zip")))


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("archive", type=Path)
    parser.add_argument("output", type=Path)
    parser.add_argument("--frontend-build", type=Path, required=True,
                        help="NG frontend directory with build receipt")
    parser.add_argument("--es-source", type=Path, required=True)
    parser.add_argument("--iconic-theme", type=Path, required=True)
    args = parser.parse_args()
    repo = pkg.ADDON.parent
    if subprocess.check_output(["git", "-C", str(repo), "status", "--porcelain"]):
        raise ValueError("A clean committed source tree is required")
    if XML.parse(pkg.ADDON / "addon.xml").getroot().get("version") != VERSION:
        raise ValueError("Unexpected R28 source version")
    for name in SOURCE_OVERLAY:
        if (pkg.ADDON / name).read_bytes() != subprocess.check_output(
                ["git", "-C", str(repo), "show", "HEAD:addon/" + name]):
            raise ValueError("Unexpected source: " + name)
    repackage(args.archive, args.output, args.frontend_build, args.es_source, args.iconic_theme)


if __name__ == "__main__":
    main()
