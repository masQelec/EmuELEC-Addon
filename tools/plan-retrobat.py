#!/usr/bin/env python3
"""Read-only RetroBat migration plan. Does not extract, copy or publish files."""
import argparse
from collections import Counter, defaultdict
import hashlib
import json
from pathlib import Path, PurePosixPath
import os
import sys
import unicodedata
import xml.etree.ElementTree as ET
import zipfile

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "addon/runtime"))
from direct_content import SINGLE
from dispatcher import BIOS_RULES, BIOS_GROUPS

CART = {"gamegear", "gb", "gba", "gbc", "mastersystem", "megadrive", "n64",
        "nes", "snes", "sega32x"}
ARCADE = {"mame", "neogeo", "fbneo", "arcade", "mame2010"}
META = ("name", "desc", "genre", "developer", "publisher", "releasedate",
        "players", "rating", "region", "lang")
MEDIA = {"cover": "image", "logo": "marquee", "screenshot": "thumbnail"}
IMAGE = {".png", ".jpg", ".jpeg", ".webp"}
EXCLUDED = {".url", ".txt", ".dat", ".xml", ".bat", ".ini", ".cfg"} | IMAGE
MAX_ROM = 512 * 1024**2
MAX_XML = 32 * 1024**2


def relative_ref(value):
    # RetroBat emits both slash styles. Never follow absolute references.
    s = value.strip().replace("\\", "/")
    if s.startswith("./"):
        s = s[2:]
    parts = s.split("/")
    if not s or any(x in ("", ".", "..") or ":" in x for x in parts):
        return None
    if any(ord(c) < 32 for c in s):
        return None
    return PurePosixPath(s)


def safe_file(base, relative):
    p = base
    for part in relative.parts:
        p = p / part
        if p.is_symlink():
            return None
    return p if p.is_file() else None


def target_system(system, suffix):
    if system == "gamegear" and suffix == "sms":
        return "mastersystem"
    if system == "megadrive" and suffix == "32x":
        return "sega32x"
    if suffix in SINGLE.get(system, (None, ()))[1]:
        return system
    return None


def inspect_game(path, system):
    suffix = path.suffix.lower()
    member = None
    size = path.stat().st_size
    if system in ARCADE:
        return None, "arcade_romset_pending" if suffix == ".zip" else "unsupported"
    if system not in CART:
        return None, "platform_or_format_pending"
    if suffix == ".zip":
        try:
            with zipfile.ZipFile(path) as archive:
                files = [i for i in archive.infolist() if not i.is_dir()]
                options = [(i, target_system(system, Path(i.filename).suffix.lower()[1:]))
                           for i in files]
                options = [(i, s) for i, s in options if s]
                if len(options) != 1:
                    return None, "zip_no_unique_supported_rom"
                if any(i.filename.lower().endswith((".ips", ".bps", ".ups", ".xdelta"))
                       for i in files):
                    return None, "patch_requires_review"
                i, target = options[0]
                if (relative_ref(i.filename) is None or i.flag_bits & 1
                        or i.file_size <= 0 or i.file_size > MAX_ROM
                        or ((i.external_attr >> 16) & 0o170000) == 0o120000
                        or sum(j.filename == i.filename for j in files) != 1):
                    return None, "zip_unsafe_member"
                member, size = i.filename, i.file_size
                ext = Path(member).suffix.lower()
        except (OSError, ValueError, zipfile.BadZipFile):
            return None, "zip_invalid"
    else:
        ext = suffix
        target = target_system(system, ext[1:])
        if not target:
            return None, "unsupported"
        if not 0 < size <= MAX_ROM:
            return None, "rom_size_invalid"
    # Preserve the curated source filename, not the internal archive filename.
    name = path.stem + ext
    if (relative_ref(name) is None or name.endswith((" ", "."))
            or any(c in name for c in '<>:"/\\|?*')):
        return None, "destination_name_invalid"
    return {"target": "roms/" + target + "/" + name,
            "member": member, "bytes": size}, None


def metadata(base):
    result = defaultdict(list)
    p = base / "gamelist.xml"
    if not p.is_file() or p.is_symlink() or p.stat().st_size > MAX_XML:
        return result, 0
    tree = ET.parse(p)
    games = tree.getroot().findall("game")
    for game in games:
        ref = relative_ref(game.findtext("path", ""))
        if ref is None:
            continue
        row = {tag: game.findtext(tag).strip() for tag in META
               if game.findtext(tag, "").strip()}
        images = {}
        for role, tag in MEDIA.items():
            value = relative_ref(game.findtext(tag, ""))
            if value and value.suffix.lower() in IMAGE and safe_file(base, value):
                images[role] = value.as_posix()
        result[ref.as_posix()].append({"metadata": row, "images": images})
    return result, len(games)


def bios_inventory(root):
    rules = {name: pair for group in (*BIOS_RULES.values(), *BIOS_GROUPS.values())
             for name, pair in group.items()}
    result = {}
    base = root / "bios"
    if not base.is_dir() or base.is_symlink():
        return result
    for name, (size, md5) in sorted(rules.items()):
        path = safe_file(base, PurePosixPath(name))
        if path is None:
            result[name] = {"status": "missing"}
            continue
        if path.stat().st_size != size:
            result[name] = {"status": "size_mismatch"}
            continue
        data = path.read_bytes()
        valid = hashlib.md5(data, usedforsecurity=False).hexdigest() == md5
        result[name] = {"status": "verified" if valid else "hash_mismatch",
                        "bytes": len(data), "sha256": hashlib.sha256(data).hexdigest()}
    return result


def game_files(base):
    for directory, dirs, files in os.walk(base, followlinks=False):
        folder = Path(directory)
        dirs[:] = sorted(d for d in dirs if not (folder / d).is_symlink()
                         and not d.startswith("."))
        for name in sorted(files):
            path = folder / name
            if (not name.startswith(".") and not path.is_symlink()
                    and path.is_file() and path.suffix.lower() not in EXCLUDED):
                yield path


def plan(root):
    result = {"schema": "retrobat-plan/1", "source": str(root), "games": [],
              "held": [], "systems": {}, "bios": bios_inventory(root)}
    candidates = defaultdict(list)
    roms = root / "roms"
    if not roms.is_dir() or roms.is_symlink():
        raise ValueError("Missing or linked roms directory")
    for base in sorted(roms.iterdir()):
        if not base.is_dir() or base.is_symlink():
            continue
        rows, total = metadata(base)
        stats = Counter(gamelist_rows=total)
        result["systems"][base.name] = stats
        # Nested games are also inventoried; media and other files never
        # become launchable unless their suffix matches the approved formats.
        for path in game_files(base):
            entry, reason = inspect_game(path, base.name)
            source = path.relative_to(root).as_posix()
            if reason:
                result["held"].append({"source": source, "reason": reason})
                stats[reason] += 1
                continue
            rows_for = rows.get(path.relative_to(base).as_posix(), [])
            entry.update(source=source, source_platform=base.name)
            if rows_for and all(row == rows_for[0] for row in rows_for):
                entry.update(rows_for[0])
            else:
                entry.update(metadata={}, images={})
                if rows_for:
                    stats["conflicting_metadata"] += 1
            key = unicodedata.normalize("NFC", entry["target"]).casefold()
            candidates[key].append(entry)
    for entries in candidates.values():
        for entry in entries:
            stats = result["systems"][entry["source_platform"]]
            if len(entries) != 1:
                result["held"].append({"source": entry["source"], "reason": "destination_collision"})
                stats["destination_collision"] += 1
                continue
            result["games"].append(entry)
            stats["ready"] += 1
            stats["bytes"] += entry["bytes"]
            stats["matched_metadata"] += bool(entry["metadata"])
            stats["matched_images"] += bool(entry["images"])
    return result


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("source", type=Path)
    parser.add_argument("--report", type=Path, required=True,
                        help="New local JSON plan; refuses to overwrite an existing report")
    args = parser.parse_args()
    root = args.source.resolve(strict=True)
    data = plan(root)
    with args.report.open("x", encoding="utf-8") as stream:
        json.dump(data, stream, ensure_ascii=False, indent=2)
        stream.write("\n")
    for system, stats in data["systems"].items():
        print(system, json.dumps(stats, ensure_ascii=False, sort_keys=True))
    for name, item in data["bios"].items():
        print("BIOS", name, item["status"])
    print("READY", len(data["games"]), "HELD", len(data["held"]))
    print("PLAN", args.report)
    print("SOURCE_UNCHANGED=YES CLOUD_UNCHANGED=YES")


if __name__ == "__main__":
    main()
