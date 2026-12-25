"""Fail-closed RC5 direct-content/1 admission; never a source of Cloud authority.

Cloud signs, pins and rechecks the closure. EmuELEC additionally limits each
offered resource to a known Libretro engine and a private read-only mount.
"""
import hashlib
import json
from pathlib import Path, PurePosixPath
import re
import unicodedata

from gaming_v1 import ProtocolError

EXTENSION = "direct-content/1"
ROOT = Path("/storage/emulators")
DIGEST = re.compile(r"[a-f0-9]{64}")
IDENTIFIER = re.compile(r"gc-[a-f0-9]{32}")
MAX_FILES = 32
MAX_TECHNICAL = 32 * 1024 * 1024
MAX_DESCRIPTOR = 256 * 1024
MAX_SIZE = 2 ** 53 - 1

SINGLE = {
    "nes": ("fceumm", {"nes"}),
    "snes": ("snes9x", {"sfc", "smc"}),
    "gb": ("gambatte", {"gb"}), "gbc": ("gambatte", {"gbc"}),
    "gba": ("mgba", {"gba"}),
    "megadrive": ("genesis-plus-gx", {"md", "gen", "smd", "bin"}),
    "genesis": ("genesis-plus-gx", {"md", "gen", "smd", "bin"}),
    "mastersystem": ("genesis-plus-gx", {"sms"}),
    "sms": ("genesis-plus-gx", {"sms"}),
    "gamegear": ("genesis-plus-gx", {"gg"}),
    "psx": ("pcsx", {"chd"}),
    "sega32x": ("picodrive", {"32x", "bin"}),
    "n64": ("mupen64plus-next", {"n64", "z64", "v64"}),
    "nds": ("melonds", {"nds"}),
    "psp": ("ppsspp", {"iso", "cso"}),
    "pcengine": ("mednafen-pce-fast", {"pce"}),
}
CLOSURES = {
    "nes": ("fceumm", {"fds"}),
    "fds": ("fceumm", {"fds"}),
    "famicom": ("fceumm", {"fds"}),
    "dreamcast": ("flycast", {"chd", "gdi"}),
    "segacd": ("genesis-plus-gx", {"cue", "chd"}),
    "megacd": ("genesis-plus-gx", {"cue", "chd"}),
    "psx": ("pcsx", {"cue", "chd", "pbp"}),
    "mame": ("mame2003-plus", {"zip"}),
    "mame2003": ("mame2003-plus", {"zip"}),
    "mame2003plus": ("mame2003-plus", {"zip"}),
    "mame2010": ("mame2010", {"zip"}),
    "arcade": ("fbneo", {"zip"}),
    "fbneo": ("fbneo", {"zip"}),
    "fba": ("fbneo", {"zip"}),
    "neogeo": ("fbneo", {"zip"}),
}
ARCADE_ROMSETS = {
    "mame": frozenset({"fbneo", "mame2003-plus", "mame2010"}),
    "neogeo": frozenset({"fbneo", "mame2010"}),
    "mame2010": frozenset({"mame2010"}),
    "mame2003": frozenset({"mame2003-plus"}),
    "mame2003plus": frozenset({"mame2003-plus"}),
    "arcade": frozenset({"fbneo"}),
    "fbneo": frozenset({"fbneo"}),
    "fba": frozenset({"fbneo"}),
}
ARCADE = {"mame", "mame2003", "mame2003plus", "mame2010",
          "arcade", "fbneo", "fba", "neogeo"}
REQUIRED_BIOS = {"dreamcast", "segacd", "megacd"}
OPTIONAL_CORES = {"mame2003-plus", "mame2010", "picodrive", "melonds",
                  "mupen64plus-next", "flycast", "ppsspp", "mednafen-pce-fast"}
KINDS = {"primary", "parent", "arcade_bios", "chd", "track", "bios"}
ALLOWED_TRACK = {".bin", ".img", ".raw", ".wav", ".aiff", ".aif", ".mp3",
                 ".flac", ".cdt", ".sbi", ".sub"}
CUE_FILE = re.compile(r'(?:"([^"]+)"|(\S+))\s+(?:BINARY|MOTOROLA|AIFF|WAVE|MP3|FLAC)', re.I)
CUE_TEXT = re.compile(r'"([^"]+)"|(\S+)')
CUE_METADATA = {"REM", "TITLE", "PERFORMER", "SONGWRITER", "CATALOG",
                "FLAGS", "ISRC", "TRACK", "INDEX", "PREGAP", "POSTGAP"}
GDI_TRACK = re.compile(r'(\d+)\s+(\d+)\s+([04])\s+(\d+)\s+(?:"([^"]+)"|([^\s"]+))\s+(\d+)')


def valid_hash(value):
    return isinstance(value, str) and DIGEST.fullmatch(value) is not None


def engine(system, fmt, romset=None, *, content_set=False):
    """Match both platform and format; Cloud admission alone cannot add engines."""
    if system in ARCADE:
        return romset if content_set and fmt == "zip" and romset in ARCADE_ROMSETS.get(system, ()) else None
    if system == "pcengine":
        return "mednafen-pce-fast" if (content_set and fmt == "pce"
                and romset == "mednafen-pce-fast") else None
    row = (CLOSURES.get(system) if content_set else None)
    if row is None or fmt not in row[1]:
        row = SINGLE.get(system)
    if row is None:
        return None
    target, formats = row
    if fmt not in formats:
        return None
    return target if romset is None else None


def encoded_octet(value):
    return re.search(r"%[0-9a-fA-F]{2}", value) is not None


def path(value):
    if (not isinstance(value, str) or not 1 <= len(value) <= 1024
            or encoded_octet(value)
            or any(ord(char) < 32 or ord(char) == 127 or char in "\\:?#" for char in value)):
        raise ProtocolError("Ruta de recurso Cloud inválida")
    pieces = value.split("/")
    if (pieces[0] == "roms" and len(pieces) >= 3 or
            pieces[0] == "bios" and len(pieces) >= 2):
        if all(part not in ("", ".", "..") and not part.startswith(".") for part in pieces):
            return PurePosixPath(value)
    raise ProtocolError("Recurso fuera del almacén autorizado")


def projected_path(lane, system, relative, kind):
    """Use a fixed private filename for a standalone PCE cartridge.

    Systemd 255 may treat escaped spaces as literal mount-target characters.
    Only the PCE primary is renamed; signed paths, revisions, ROMset names,
    arcade dependencies and disc descriptor references remain unchanged.
    Both the root supervisor and the sandbox derive exactly the same target.
    """
    relative = path(relative)
    if system == "pcengine" and kind == "primary":
        if relative.parts[:2] != ("roms", "pcengine") or relative.suffix.lower() != ".pce":
            raise ProtocolError("Proyección PCE no acreditada")
        return lane / "content.pce"
    return lane / relative


def revision(relative, size, mtime_ns):
    return hashlib.sha256((json.dumps([relative, size, mtime_ns], sort_keys=True,
                                      ensure_ascii=False, allow_nan=False,
                                      separators=(",", ":")) + "\n").encode()).hexdigest()


def validate_offer(offer, *, system, fmt, romset, prepared_bytes, content_digest,
                   limits=None):
    if (offer.get("mode") != "DIRECT_CONTENT" or not valid_hash(content_digest)
            or offer.get("content_set") is not True or offer.get("content_digest") != content_digest
            or offer.get("romset") != romset or not isinstance(offer.get("files"), list)):
        raise ProtocolError("El conjunto Cloud cambió después de PREPARE")
    limits = limits or {}
    maximum = limits.get("resources", MAX_FILES)
    technical_max = limits.get("technical_bytes", MAX_TECHNICAL)
    descriptor_max = limits.get("descriptor_bytes", MAX_DESCRIPTOR)
    if (type(maximum) is not int or not 1 <= maximum <= MAX_FILES
            or type(technical_max) is not int or not 1 <= technical_max <= MAX_TECHNICAL
            or type(descriptor_max) is not int or not 1 <= descriptor_max <= MAX_DESCRIPTOR
            or not 1 <= len(offer["files"]) <= maximum):
        raise ProtocolError("Presupuesto del conjunto Cloud inválido")
    selected = engine(system, fmt, romset, content_set=True)
    if selected is None:
        raise ProtocolError("Emulador o ROMset Cloud no acreditado")
    files, seen, technical = [], set(), 0
    for index, item in enumerate(offer["files"]):
        if not isinstance(item, dict) or set(item) != {
                "path", "kind", "bytes", "revision", "sha256", "strategy"}:
            raise ProtocolError("Declaración Cloud incompleta")
        relative = path(item["path"])
        if (str(relative) in seen or item["kind"] not in KINDS
                or (item["kind"] == "primary") != (index == 0)
                or type(item["bytes"]) is not int or not 0 < item["bytes"] <= MAX_SIZE
                or not valid_hash(item["revision"])):
            raise ProtocolError("Recurso Cloud duplicado o inválido")
        seen.add(str(relative))
        suffix = relative.suffix.lower().lstrip(".")
        if item["kind"] == "bios":
            if (relative.parts[0] != "bios" or item["strategy"] != "LOCAL_TECHNICAL"
                    or suffix not in {"bin", "rom", "dat", "bios", "zip", "img",
                                      "nds", "fd", "nes", "fds", "pce", "gg", "sms"}
                    or not valid_hash(item["sha256"])):
                raise ProtocolError("BIOS Cloud no autorizada")
            technical += item["bytes"]
        else:
            if (relative.parts[:2] != ("roms", system) or item["strategy"] != "REMOTE_READ"):
                raise ProtocolError("Dependencia fuera de la plataforma Cloud")
            descriptor = index == 0 and suffix in {"cue", "gdi"}
            if (descriptor and (not valid_hash(item["sha256"])
                                or item["bytes"] > descriptor_max)
                    or not descriptor and item["sha256"] is not None):
                raise ProtocolError("Hash o descriptor Cloud inválido")
        files.append(dict(item))
    primary = files[0]
    primary_path = PurePosixPath(primary["path"])
    if (primary_path.suffix.lower().lstrip(".") != fmt or primary["bytes"] != prepared_bytes
            or offer.get("entrypoint") != primary["path"]
            or offer.get("source") != str(ROOT / primary["path"])
            or technical > technical_max):
        raise ProtocolError("Juego principal Cloud no coincide con la reserva")
    rest = files[1:]
    kinds = {item["kind"] for item in rest}
    if system in ARCADE:
        if kinds - {"parent", "arcade_bios", "chd", "bios"}:
            raise ProtocolError("Dependencia arcade no admitida")
        for item in rest:
            resource = PurePosixPath(item["path"])
            if item["kind"] in {"parent", "arcade_bios"} and (
                    resource.suffix.lower() != ".zip" or resource.parent != primary_path.parent):
                raise ProtocolError("ZIP arcade fuera del ROMset")
            if item["kind"] == "chd" and (
                    resource.suffix.lower() != ".chd" or
                    not resource.is_relative_to(primary_path.parent)):
                raise ProtocolError("CHD fuera de la biblioteca arcade")
    elif kinds - {"track", "bios"}:
        raise ProtocolError("Tipo de dependencia no admitido")
    elif kinds & {"track"} and fmt not in {"cue", "gdi"}:
        raise ProtocolError("Pistas ajenas a un descriptor firmado")
    if system in REQUIRED_BIOS and "bios" not in kinds or (
            system in {"nes", "fds", "famicom"} and fmt == "fds" and "bios" not in kinds):
        raise ProtocolError("Falta firmware obligatorio para el juego Cloud")
    if system not in ARCADE:
        if fmt in {"cue", "gdi"} and "track" not in kinds or (
                fmt not in {"cue", "gdi"} and "track" in kinds):
            raise ProtocolError("Pistas de disco no acreditadas")
        for item in rest:
            if item["kind"] == "track":
                track = PurePosixPath(item["path"])
                if (not track.is_relative_to(primary_path.parent)
                        or track.suffix.lower() not in ALLOWED_TRACK):
                    raise ProtocolError("Pista fuera del disco acreditado")
    return {"files": tuple(files), "engine": selected, "entrypoint": primary["path"],
            "romset": romset, "content_digest": content_digest}


def verify_descriptor(primary, files, raw):
    """Check CUE/GDI references again at the actual bound game-file view."""
    if len(raw) > MAX_DESCRIPTOR:
        raise ValueError("Descriptor de disco excede el límite")
    text = raw.decode("utf-8-sig").replace("\r\n", "\n")
    if any(c not in "\t\n" and unicodedata.category(c) in ("Cc", "Cf", "Zl", "Zp")
           for c in text):
        raise ValueError("Descriptor de disco contiene caracteres prohibidos")
    suffix = PurePosixPath(primary).suffix.lower()
    lines = [line.strip() for line in text.split("\n") if line.strip()]
    names = []
    if suffix == ".cue":
        for line in lines:
            fields = line.split(maxsplit=1)
            directive = fields[0].upper()
            if directive in CUE_METADATA:
                continue
            pattern = {"FILE": CUE_FILE, "CDTEXTFILE": CUE_TEXT}.get(directive)
            match = pattern.fullmatch(fields[1]) if pattern is not None and len(fields) == 2 else None
            if match is None:
                raise ValueError("Directiva CUE no admitida")
            names.append(match[1] or match[2])
    elif suffix == ".gdi":
        if (not lines or not re.fullmatch(r"[0-9]{1,6}", lines[0])
                or int(lines[0]) != len(lines) - 1):
            raise ValueError("Número de pistas GDI inválido")
        for index, line in enumerate(lines[1:], 1):
            match = GDI_TRACK.fullmatch(line)
            if match is None or match[1] != str(index):
                raise ValueError("Orden de pistas GDI inválido")
            names.append(match[5] or match[6])
    else:
        raise ValueError("Descriptor de disco no admitido")
    base = PurePosixPath(primary).parent
    resolved = []
    for name in names:
        if any(part in ("", "..") for part in name.split("/")):
            raise ValueError("Ruta de pista de disco inválida")
        relative = str(base / name)
        if str(path(relative)) != relative:
            raise ValueError("Ruta de pista fuera de la biblioteca")
        resolved.append(relative)
    declared = tuple(item["path"] for item in files if item["kind"] == "track"
                     and PurePosixPath(item["path"]).suffix.lower() not in {".sbi", ".sub"})
    if not resolved or tuple(dict.fromkeys(resolved)) != declared:
        raise ValueError("Las pistas no coinciden con la declaración Cloud")
