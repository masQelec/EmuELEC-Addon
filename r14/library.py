"""Combine existing local sources with an already verified Cloud frontend view."""
from dataclasses import dataclass
import os
from pathlib import Path
import re
import stat

from r13.storage import IDENTITY
from r16.engines import SYSTEM_FORMATS as SUPPORTED

SYSTEM = re.compile(r"[a-z0-9][a-z0-9_-]{0,31}")


@dataclass(frozen=True)
class Entry:
    key: str
    system: str
    title: str
    source: str
    path: Path
    strategy: str
    available: bool


def file_under(root, path):
    """Check links in every component and keep every dependency on the source."""
    if not path.is_relative_to(root) or ".." in path.parts:
        raise ValueError("Resource outside selected source")
    current = root
    device = root.lstat().st_dev
    for part in path.relative_to(root).parts:
        current /= part
        info = current.lstat()
        if info.st_dev != device or stat.S_ISLNK(info.st_mode):
            raise ValueError("Resource crossed a source boundary")
    if not stat.S_ISREG(current.lstat().st_mode):
        raise ValueError("Resource is not a regular file")
    return current


def references(source, path):
    boundary = source.library if source.library is not None and path.is_relative_to(source.library / "ports") else source.roms
    path = file_under(boundary, path)
    if path.suffix.lower() not in {".cue", ".m3u"}:
        return (path,)
    fd = os.open(path, os.O_RDONLY | os.O_NOFOLLOW)
    with os.fdopen(fd, "rb") as stream:
        raw = stream.read(65537)
    if len(raw) > 65536:
        raise ValueError("Multidisc descriptor exceeds limit")
    if path.suffix.lower() == ".cue":
        names = []
        for line in raw.decode("utf-8-sig").splitlines():
            if not re.match(r"^\s*FILE\b", line, re.I):
                continue
            match = re.fullmatch(r'\s*FILE\s+(?:"([^"]+)"|(\S+))\s+[A-Z0-9]+\s*', line, re.I)
            if not match:
                raise ValueError("Invalid CUE track")
            names.append(match.group(1) or match.group(2))
    else:
        names = [row.strip() for row in raw.decode("utf-8-sig").splitlines()
                 if row.strip() and not row.startswith("#")]
    if not names or len(names) > 128:
        raise ValueError("Incomplete multidisc descriptor")
    members = [path]
    for name in names:
        ref = Path(name)
        if ref.is_absolute() or ".." in ref.parts or any(char in name for char in "\\\\:\0"):
            raise ValueError("Unsafe local disc path")
        item = file_under(source.roms, path.parent / ref)
        if path.suffix.lower() == ".m3u":
            if item.suffix.lower() not in {".cue", ".chd", ".pbp"}:
                raise ValueError("Unsupported local disk format")
            members.extend(references(source, item))
        else:
            members.append(item)
    return tuple(dict.fromkeys(members))


def combine(sources, cloud=None, *, identity_proofs=None, cloud_available=False):
    """Resolve priority only across proven identical games. Browsing never downloads."""
    proofs = identity_proofs or {}
    result = {}
    for source in sources:  # Kodi settings already supply priority order.
        for system, formats in SUPPORTED.items():
            parent = source.system_directory(system)
            try:
                if not stat.S_ISDIR(parent.lstat().st_mode) or parent.lstat().st_dev != source.roms.lstat().st_dev:
                    continue
                names = sorted(parent.iterdir())
            except FileNotFoundError:
                continue
            entries, dependencies = [], set()
            for item in names:
                if item.suffix.lower() not in formats or not IDENTITY.fullmatch(item.stem):
                    continue
                try:
                    members = references(source, item)
                except (OSError, ValueError):
                    continue
                if item.suffix.lower() == ".m3u":
                    dependencies.update(members[1:])
                entries.append(item)
            for item in entries:
                if item in dependencies:
                    continue
                relative = (Path("ports") / item.name).as_posix() if system == "ports" else item.relative_to(source.roms).as_posix()
                proof = proofs.get((source.identity, relative))
                if proof is not None and not IDENTITY.fullmatch(proof):
                    raise ValueError("Untrusted game identity")
                key = f"{system}:{proof}" if proof else f"{source.identity}:{relative}"
                result.setdefault(key, Entry(key, system, item.stem, source.identity, item,
                                            "NATIVE" if system == "ports" else "LOCAL", True))
    if cloud is not None:
        for system, inventory in cloud.systems.items():
            if not SYSTEM.fullmatch(system):
                raise ValueError("Invalid Cloud system")
            for game_id, game in inventory["games"].items():
                if not IDENTITY.fullmatch(game_id):
                    raise ValueError("Invalid Cloud game identity")
                key = f"{cloud.library}:{system}:{game_id}"
                result[key] = Entry(key, system, game["title"], "cloud",
                                    cloud.directory / system / f"{game_id}.cloud",
                                    "CLOUD_RESOURCE_UNVERIFIED", cloud_available)
    return tuple(result.values())
