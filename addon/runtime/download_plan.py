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
from native_registry import CLOUD_PROFILES, GAMES, native_identity

MAX_FILES = 128
MAX_NATIVE_ENTRIES = 10000
MAX_NATIVE_FILE_BYTES = 2**34
EMPTY_SHA256 = hashlib.sha256(b"").hexdigest()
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


def native_canonical(value):
    return json.dumps(value, sort_keys=True, ensure_ascii=False, allow_nan=False,
                      separators=(",", ":")).encode("utf-8")


def native_parts(value):
    """Literal ext4 data path. Dot files are denied except the registered marker.

    This is deliberately separate from portable ROM paths: the native tree
    never provides an executable, only data below adapter-approved roots.
    """
    if (not isinstance(value, str) or not value or len(value.encode("utf-8")) > 1024
            or any(unicodedata.category(c).startswith("C") or c in '\\:*?"<>|' for c in value)):
        raise ValueError("Invalid native path")
    parts = value.split("/")
    if len(parts) > 32 or any(not part or part in {".", ".."}
            or part.endswith((".", " ")) or len(part.encode("utf-8")) > 255
            or (part.startswith(".") and value != "gamedata/.prepared") for part in parts):
        raise ValueError("Invalid native path component")
    return tuple(parts)


@dataclass(frozen=True)
class NativeResource(Resource):
    def __post_init__(self):
        native_parts(self.path)
        if (type(self.size) is not int or not 0 <= self.size <= MAX_NATIVE_FILE_BYTES
                or not digest(self.sha256) or self.size == 0 and self.sha256 != EMPTY_SHA256):
            raise ValueError("Invalid native resource integrity")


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
                or any(type(f) is not Resource for f in self.files)):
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

    @staticmethod
    def parts(value):
        return relative_parts(value)

    @property
    def directories(self):
        return frozenset(parts[:i] for f in self.files for parts in (self.parts(f.path),)
                         for i in range(1, len(parts)))

    @property
    def explicit_directories(self):
        return ()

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


@dataclass(frozen=True)
class NativePlan(Plan):
    """Data-only installation into an adapter-owned port folder.

    The authenticated catalogue binds this plan before use. A Plan/receipt is
    never authority; the existing transport remains disabled for this type.
    """
    port_id: str
    variant: str
    declared_directories: tuple[str, ...]

    def __post_init__(self):
        profile = CLOUD_PROFILES.get(self.port_id) if isinstance(self.port_id, str) else None
        if (profile is None or not identity(self.library) or self.system != "ports"
                or self.variant not in profile.variants or self.game != native_identity(self.port_id, self.variant)
                or not digest(self.revision) or not digest(self.manifest_sha256)
                or self.entrypoint != profile.marker or not isinstance(self.files, tuple)
                or not isinstance(self.declared_directories, tuple)
                or not 1 <= len(self.files) <= MAX_NATIVE_ENTRIES
                or len(self.files) + len(self.declared_directories) > MAX_NATIVE_ENTRIES
                or any(type(f) is not NativeResource for f in self.files)):
            raise ValueError("Invalid native installation plan")
        files = {self.parts(f.path): f for f in self.files}
        dirs = {self.parts(name) for name in self.declared_directories}
        if (len(files) != len(self.files) or len(dirs) != len(self.declared_directories)
                or set(files) & dirs or {p for p in dirs if len(p) == 1} != {(r,) for r in profile.roots}
                or self.parts(self.entrypoint) not in files
                or not 0 < files[self.parts(self.entrypoint)].size <= 64
                or not 0 < sum(f.size for f in self.files) <= MAX_BYTES):
            raise ValueError("Incomplete native data closure")
        seen = set()
        for path in (*files, *dirs):
            folded = tuple(unicodedata.normalize("NFC", part).casefold() for part in path)
            if (folded in seen or path[0] not in profile.roots
                    or (len(path) > 1 and path[:-1] not in dirs)):
                raise ValueError("Colliding or undeclared native path")
            seen.add(folded)
        entries = ([{"path": f.path, "kind": "file", "bytes": f.size, "sha256": f.sha256}
                    for f in self.files]
                   + [{"path": name, "kind": "directory"} for name in self.declared_directories])
        raw = native_canonical(sorted(entries, key=lambda row: row["path"]))
        if len(raw) > 2 * 1024**2 or hashlib.sha256(raw).hexdigest() != self.revision:
            raise ValueError("Native inventory revision mismatch")

    @staticmethod
    def parts(value):
        return native_parts(value)

    @property
    def directories(self):
        return frozenset(self.parts(name) for name in self.declared_directories)

    @property
    def explicit_directories(self):
        return tuple(sorted(self.directories, key=lambda p: (len(p), p)))

    @property
    def directory(self):
        return GAMES[self.port_id].folder

    @property
    def receipt(self):
        return json.dumps({"schema": "emuelec-native-install/1", **asdict(self)}, sort_keys=True,
                          separators=(",", ":"), ensure_ascii=True).encode()

    def closure(self, read_descriptor):
        # The marker is data, never a command. Check the same local adapter
        # policy as native USB discovery before an installation becomes visible.
        raw = read_descriptor(self.entrypoint)
        markers = dict(CLOUD_PROFILES[self.port_id].markers)
        if not isinstance(raw, bytes) or len(raw) > 64 or markers.get(raw.decode("ascii").strip()) != self.variant:
            raise ValueError("Native prepared marker does not match variant")
