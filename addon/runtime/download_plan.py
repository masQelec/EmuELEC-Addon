# SPDX-License-Identifier: GPL-2.0-or-later
"""Normalize a previously authenticated offline resource manifest.

No signature trust is inferred from this data model. The future Cloud adapter
must authenticate the complete manifest and bind it to the selected catalog
revision before constructing a plan. Receipts on USB are not authority.
"""
from dataclasses import asdict, dataclass
import hashlib
import json
from pathlib import PurePosixPath
import re
import unicodedata

from direct_content import CUE_FILE, CUE_METADATA
from storage import IDENTITY

MAX_FILES = 128
MAX_BYTES = 2**53 - 1
MAX_DESCRIPTOR = 65536
RECEIPT = ".masqelec-install-v1.json"
STANDALONE = {
    "nes": {".nes"}, "snes": {".sfc", ".smc"}, "gb": {".gb"},
    "gbc": {".gbc"}, "gba": {".gba"}, "megadrive": {".md", ".gen", ".smd", ".bin"},
    "mastersystem": {".sms"}, "gamegear": {".gg"}, "pcengine": {".pce"},
    "n64": {".n64", ".z64", ".v64"}, "sega32x": {".32x", ".bin"},
    "psx": {".chd", ".pbp"},
}
PSX_DISCS = {".cue", ".chd", ".pbp"}
TRACKS = {".bin", ".img", ".raw", ".wav", ".aiff", ".aif", ".mp3", ".flac"}
WINDOWS_RESERVED = re.compile(r"(?:CON|PRN|AUX|NUL|COM[1-9]|LPT[1-9])(?:\..*)?", re.I)


def digest(value):
    return isinstance(value, str) and re.fullmatch(r"[a-f0-9]{64}", value) is not None


def identity(value):
    return isinstance(value, str) and IDENTITY.fullmatch(value) is not None


def relative_parts(value):
    """Portable, literal paths; reject filesystem aliases before touching USB."""
    if (not isinstance(value, str) or not value or len(value) > 1024
            or unicodedata.normalize("NFC", value) != value
            or any(unicodedata.category(c).startswith("C") or c in '\\:*?"<>|#%' for c in value)):
        raise ValueError("Invalid portable resource path")
    parts = value.split("/")
    if len(parts) > 8 or any(
        not part or part.startswith(".") or part.endswith((".", " "))
        or len(part.encode("utf-8")) > 255 or WINDOWS_RESERVED.fullmatch(part)
        for part in parts
    ):
        raise ValueError("Invalid portable resource component")
    return tuple(parts)


def suffix(path):
    return PurePosixPath(path).suffix.lower()


@dataclass(frozen=True)
class Resource:
    path: str
    size: int
    sha256: str

    def __post_init__(self):
        relative_parts(self.path)
        if type(self.size) is not int or not 0 < self.size <= MAX_BYTES or not digest(self.sha256):
            raise ValueError("Invalid resource integrity")


@dataclass(frozen=True)
class Plan:
    library: str
    game: str
    revision: str
    manifest_sha256: str
    system: str
    entrypoint: str
    files: tuple[Resource, ...]

    def __post_init__(self):
        if (not identity(self.library) or not identity(self.game)
                or not digest(self.revision) or not digest(self.manifest_sha256)
                or not isinstance(self.system, str) or self.system not in STANDALONE
                or not isinstance(self.files, tuple) or not 1 <= len(self.files) <= MAX_FILES
                or any(not isinstance(f, Resource) for f in self.files)):
            raise ValueError("Invalid or unsupported offline installation plan")
        entry = relative_parts(self.entrypoint)
        if any(part.lower() in {"images", "media", "videos", "downloaded_images"} for part in entry[:-1]):
            raise ValueError("Entrypoint is hidden by the manual library scanner")
        paths = {f.path for f in self.files}
        if self.entrypoint not in paths or len(paths) != len(self.files):
            raise ValueError("Missing or repeated entrypoint")
        # Reject case-insensitive collisions, including directory names and
        # directory/file prefix aliases, even on a case-sensitive filesystem.
        nodes = {}
        for file in self.files:
            parts = relative_parts(file.path)
            for i in range(1, len(parts)+1):
                prefix = parts[:i]
                key = tuple(p.casefold() for p in prefix)
                node = (prefix, i == len(parts))
                if key in nodes and (nodes[key] != node or node[1]):
                    raise ValueError("Colliding portable resource paths")
                nodes[key] = node
        if sum(f.size for f in self.files) > MAX_BYTES:
            raise ValueError("Installation exceeds size bound")
        kind = suffix(self.entrypoint)
        if kind in STANDALONE[self.system]:
            if len(self.files) != 1:
                raise ValueError("Standalone content cannot include extra resources")
        elif self.system == "psx" and kind in {".cue", ".m3u"}:
            if any(suffix(f.path) not in PSX_DISCS | TRACKS | {".m3u"}
                   for f in self.files):
                raise ValueError("Unsupported disc resource")
            if any(suffix(f.path) in {".cue", ".m3u"} and f.size > MAX_DESCRIPTOR
                   for f in self.files):
                raise ValueError("Oversized disc descriptor")
        else:
            raise ValueError("Unsupported offline entrypoint")

    @property
    def directory(self):
        # Stable across revisions, transfer IDs and mount paths. Updates never
        # silently replace the existing installation.
        raw = json.dumps([self.library, self.system, self.game], separators=(",", ":")).encode()
        return "gc-" + hashlib.sha256(raw).hexdigest()

    @property
    def receipt(self):
        return json.dumps({"schema": 1, **asdict(self)}, sort_keys=True,
                          separators=(",", ":"), ensure_ascii=True).encode()

    def closure(self, read_descriptor):
        """Validate PSX CUE/M3U closure against the exact authenticated files."""
        declared = {file.path for file in self.files}
        if suffix(self.entrypoint) not in {".cue", ".m3u"}:
            return

        def lines(name):
            raw = read_descriptor(name)
            if not isinstance(raw, bytes) or len(raw) > MAX_DESCRIPTOR:
                raise ValueError("Invalid disc descriptor size")
            text = raw.decode("utf-8-sig").replace("\r\n", "\n")
            if any(c not in "\n\t" and unicodedata.category(c).startswith("C") for c in text):
                raise ValueError("Invalid disc descriptor text")
            return text.splitlines()

        def resolve(base, name):
            relative_parts(name)
            result = str(PurePosixPath(base).parent / name)
            relative_parts(result)
            if result not in declared:
                raise ValueError("Undeclared disc dependency")
            return result

        def disc(name):
            result = {name}
            if suffix(name) != ".cue":
                return result
            for line in lines(name):
                fields = line.strip().split(maxsplit=1)
                if not fields or fields[0].upper() in CUE_METADATA:
                    continue
                match = CUE_FILE.fullmatch(fields[1]) if len(fields) == 2 and fields[0].upper() == "FILE" else None
                if match is None:
                    raise ValueError("Unsupported CUE directive")
                target = resolve(name, match[1] or match[2])
                if suffix(target) not in TRACKS:
                    raise ValueError("Invalid CUE track")
                result.add(target)
            if len(result) == 1:
                raise ValueError("CUE has no tracks")
            return result

        if suffix(self.entrypoint) == ".m3u":
            found = {self.entrypoint}
            count = 0
            for line in lines(self.entrypoint):
                value = line.strip()
                if not value or line.startswith("#"):
                    continue
                target = resolve(self.entrypoint, value)
                if suffix(target) not in PSX_DISCS or target in found:
                    raise ValueError("Invalid or duplicate M3U member")
                count += 1
                found.update(disc(target))
            if not count:
                raise ValueError("Empty playlist")
        else:
            found = disc(self.entrypoint)
        if found != declared:
            raise ValueError("Unreferenced or missing disc dependencies")
