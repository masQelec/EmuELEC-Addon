"""Resolve a prepared local port using the existing R12 marker and ABI registry."""
from dataclasses import dataclass
import hashlib
import json
import os
from pathlib import Path

from native_registry import entry_id
from library import file_under


@dataclass(frozen=True)
class Prepared:
    executable: Path | None
    core: Path | None
    content: Path | None
    libraries: tuple[Path, ...]


def digest(path):
    with path.open("rb") as stream:
        return hashlib.file_digest(stream, "sha256").hexdigest()


def resolve(marker, source, profiles, verify):
    game = entry_id(marker, source / "ports", profiles)
    profile = profiles[game]
    mode = profile["mode"]
    if mode not in {"sdl", "iwad", "libretro", "libretro-assets"}:
        raise ValueError("Unsupported prepared port profile")
    content = None
    if mode == "iwad":
        path = source / "ports" / game / "freedoom2.wad"
        content = file_under(source, path)
        if digest(content) != profile["content_sha256"]:
            raise ValueError("IWAD integrity mismatch")
    if mode == "libretro-assets":
        manifest = verify(profile["assets"])
        data = json.loads(manifest.read_bytes())
        if data.get("schema_version") != 1 or data.get("id") != game or data.get("asset_policy") != "user-supplied-local-only":
            raise ValueError("Invalid producer asset profile")
        base = source / "ports" / game
        if not data["files"] or "Doukutsu.exe" not in data["files"]:
            raise ValueError("Incomplete producer asset profile")
        for name, checksum in data["files"].items():
            resource = file_under(source, base / name)
            if not resource.is_relative_to(base) or digest(resource) != checksum:
                raise ValueError("User-supplied native assets differ from the producer profile")
        content = base / "Doukutsu.exe"  # Loaded as data by NXEngine.
    libraries = tuple(dict.fromkeys(verify(path, executable=True).parent for path in profile.get("libraries", ())))
    binary = verify(profile["binary"], executable=True)
    if mode.startswith("libretro"):
        return Prepared(None, binary, content, libraries)
    if not os.access(binary, os.X_OK):
        raise ValueError("Prepared port binary is not executable")
    return Prepared(binary, None, content, libraries)
