"""Seed native EmulationStation settings without replacing user choices."""
from pathlib import Path
import re
import sys
from xml.etree import ElementTree as XML

if __name__ == "__main__":
    sys.path.insert(0, str(Path(__file__).absolute().parent))

from editorial import durable_replace
from profiles import directory, private_file, state_directory


THEME = "emuelec-ligero"


def read_optional(path, home):
    try:
        return private_file(path, home).read_bytes()
    except FileNotFoundError:
        return b""


def selected_language(home):
    """Use the native configuration, never the Kodi or firmware locale."""
    target = home / "prototype.conf"
    language = "es_ES"
    for row in read_optional(target, home).decode("utf-8").splitlines():
        if row.startswith("system.language="):
            value = row.partition("=")[2].strip()
            if re.fullmatch(r"[a-z]{2,3}(?:_[A-Z]{2})?", value):
                language = value
    return "es_ES" if language == "es" else language


def defaults(home, root):
    themes = root / "bin/themes"
    theme = "iconic-es" if (themes / "iconic-es/theme.xml").is_file() else THEME
    if not (themes / theme / "theme.xml").is_file():
        return
    profile = home / ".emulationstation"
    profile.mkdir(mode=0o700, exist_ok=True)
    directory(profile, home)
    settings = profile / "es_settings.cfg"
    data = read_optional(settings, home)
    try:
        parser = XML.XMLParser(target=XML.TreeBuilder(insert_comments=True))
        tree = XML.fromstring(data, parser=parser) if data else XML.Element("config")
    except XML.ParseError:
        tree = None
    valid_settings = tree is not None and tree.tag == "config"
    stored = {node.get("name"): node.get("value") for node in tree.findall("string")} if valid_settings else {}
    language = stored.get("Language") or "es_ES"
    if not re.fullmatch(r"[a-z]{2,3}(?:_[A-Z]{2})?", language):
        language = "es_ES"

    ini = profile / "emulationstation.ini"
    raw = read_optional(ini, home)
    paths = {}
    for line in raw.decode("utf-8").splitlines():
        if line.startswith(("#", ";")) or "=" not in line:
            continue
        key, value = line.split("=", 1)
        paths[key] = value
    # All native users (ES, localization and RetroArch) use this one file.
    # Seed historically used emuelec.conf only when no canonical file exists;
    # if both exist, keep all current canonical values and copy missing keys.
    target = home / "prototype.conf"
    config = read_optional(target, home)
    legacy = read_optional(home / "emuelec.conf", home) if paths.get("config") != "../prototype.conf" else b""
    canonical_keys = {line.partition(b"=")[0] for line in config.splitlines()
                      if b"=" in line and not line.startswith((b"#", b";"))}
    missing = []
    for line in legacy.splitlines():
        key, sep, value = line.partition(b"=")
        if sep and key and not key.startswith((b"#", b";")) and key not in canonical_keys:
            missing.append(line)
    new_config = config
    if missing:
        new_config = new_config.rstrip(b"\n") + b"\n" + b"\n".join(missing) + b"\n"
    if not any(row.startswith(b"system.language=") and row.partition(b"=")[2]
               for row in new_config.splitlines()):
        new_config = new_config.rstrip(b"\n") + b"\nsystem.language=" + language.encode() + b"\n"
    if new_config != config:
        durable_replace(target, new_config)

    overrides = []
    if paths.get("config") != "../prototype.conf":
        # Remove stale INI config destinations, preserving all other lines.
        raw = b"\n".join(row for row in raw.splitlines() if not row.startswith(b"config="))
        overrides.append("config=../prototype.conf")
    if not paths.get("system.themes"):
        overrides.append(f"system.themes={themes}")
    if overrides:
        durable_replace(ini, raw.rstrip(b"\n") + b"\n" + "\n".join(overrides).encode() + b"\n")
    if valid_settings and not stored.get("ThemeSet"):
        node = next((node for node in tree.findall("string") if node.get("name") == "ThemeSet"), None)
        if node is None:
            node = XML.SubElement(tree, "string", name="ThemeSet")
        node.set("value", theme)
        durable_replace(settings, XML.tostring(tree, encoding="utf-8"))

if __name__ == "__main__":
    try:
        print(selected_language(state_directory(sys.argv[1])))
    except (OSError, ValueError):
        print("EmuELEC: idioma nativo no verificable; usando español", file=sys.stderr)
        print("es_ES")
