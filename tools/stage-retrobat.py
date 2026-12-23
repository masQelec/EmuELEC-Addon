#!/usr/bin/env python3
"""Stage a reviewed RetroBat plan locally; never write to GamingCloud."""
import argparse
from collections import Counter
import hashlib
from importlib.util import module_from_spec, spec_from_file_location
import json
import os
from pathlib import Path, PurePosixPath
import re
import shutil
import tempfile
import unicodedata
import zipfile

spec = spec_from_file_location("retrobat_plan", Path(__file__).with_name("plan-retrobat.py"))
audit = module_from_spec(spec)
spec.loader.exec_module(audit)
from c13_incremental import LIMIT, validate_metadata, verify_image

BLOCK = 1024**2
MIME = {".png": "image/png", ".jpg": "image/jpeg", ".jpeg": "image/jpeg",
        ".webp": "image/webp"}
TEXT = {"name": "title", "desc": "description", "genre": "genre",
        "developer": "developer", "publisher": "publisher", "region": "region",
        "lang": "language"}


def normalize_fields(raw):
    result = {}
    for key, value in raw.items():
        field = TEXT.get(key)
        if key == "releasedate":
            field = "release_date"
            if isinstance(value, str) and re.fullmatch(r"\d{8}(?:T\d{6})?", value):
                value = f"{value[:4]}-{value[4:6]}-{value[6:8]}"
        elif key == "players":
            field = key
            if isinstance(value, str) and re.fullmatch(r"[1-9][0-9]{0,2}", value):
                value = int(value)
        elif key == "rating":
            field = key
            try:
                value = float(value)
            except (TypeError, ValueError):
                continue
        if not field:
            continue
        try:
            validate_metadata({field: value})
        except (ValueError, TypeError):
            continue
        result[field] = value
    return result


def copy_stream(stream, target, expected):
    target.parent.mkdir(parents=True, exist_ok=True)
    digest = hashlib.sha256()
    remaining = expected
    with target.open("xb") as out:
        while remaining:
            part = stream.read(min(BLOCK, remaining))
            if not part:
                raise ValueError(f"Truncated input: {target.name}")
            out.write(part)
            digest.update(part)
            remaining -= len(part)
        if stream.read(1):
            raise ValueError(f"Input exceeds approved size: {target.name}")
    return digest.hexdigest()


def receipt(path):
    info = path.stat()
    return info.st_dev, info.st_ino, info.st_size, info.st_mtime_ns, info.st_ctime_ns


def check_game(root, row):
    rel = audit.relative_ref(row["source"])
    if (rel is None or len(rel.parts) < 3 or rel.parts[0] != "roms"
            or rel.parts[1] != row["source_platform"]):
        raise ValueError("Invalid source in plan")
    source = audit.safe_file(root, rel)
    if source is None:
        raise ValueError(f"Source missing: {rel}")
    current, reason = audit.inspect_game(source, row["source_platform"])
    if reason or not all(current[k] == row[k] for k in ("target", "member", "bytes")):
        raise ValueError(f"Source changed or not eligible: {rel}")
    return source


def stage_media(base, images, destination):
    descriptors = {}
    for role, value in images.items():
        if role not in audit.MEDIA:
            continue
        ref = audit.relative_ref(value)
        if not ref or ref.suffix.lower() not in MIME:
            continue
        source = audit.safe_file(base, ref)
        if not source or not 0 < source.stat().st_size <= LIMIT:
            continue
        with source.open("rb") as stream:
            data = stream.read(LIMIT + 1)
        mime = MIME[ref.suffix.lower()]
        if not 0 < len(data) <= LIMIT or not verify_image(mime, data):
            continue
        sha = hashlib.sha256(data).hexdigest()
        target = destination / sha
        if not target.exists():
            with os.fdopen(os.open(target, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600), "wb") as stream:
                stream.write(data)
        descriptors[role] = {"type": mime, "bytes": len(data), "sha256": sha}
    return descriptors


def stage(root, plan, output):
    if (plan.get("schema") != "retrobat-plan/1" or Path(plan["source"]) != root
            or not isinstance(plan.get("games"), list) or not plan["games"]):
        raise ValueError("Wrong or empty migration plan")
    output = output.absolute()
    parent = output.parent.resolve(strict=True)
    output = parent / output.name
    if output.exists() or output.is_symlink() or output.is_relative_to(root):
        raise ValueError("Output must be a new local directory outside the source")
    # Refuse staging to FUSE (including the producer cloud mount).
    from path_trust import read_mounts
    matching = [m for m in read_mounts() if output.is_relative_to(m.target)]
    if not matching or max(matching, key=lambda m: len(m.target.parts)).fs not in {
            "ext2", "ext3", "ext4", "xfs", "btrfs", "f2fs", "overlay", "tmpfs"}:
        raise ValueError("Staging requires a local filesystem")
    seen = set()
    required = 0
    for row in plan["games"]:
        key = unicodedata.normalize("NFC", row["target"]).casefold()
        if key in seen or type(row["bytes"]) is not int or not 0 < row["bytes"] <= audit.MAX_ROM:
            raise ValueError("Duplicate or invalid target")
        seen.add(key)
        required += row["bytes"]
    if shutil.disk_usage(parent).free < required + 256 * 1024**2:
        raise ValueError("Insufficient local disk space")
    temp = Path(tempfile.mkdtemp(prefix=".retrobat-stage-", dir=parent))
    try:
        library = temp / "library"
        editorial = temp / "editorial"
        media = editorial / "media"
        editorial.mkdir(mode=0o700)
        media.mkdir(mode=0o700)
        index, files, counters = {}, {}, Counter()
        for row in plan["games"]:
            source = check_game(root, row)
            before = receipt(source)
            target = library / row["target"]
            if row["member"] is None:
                with source.open("rb") as stream:
                    digest = copy_stream(stream, target, row["bytes"])
            else:
                with zipfile.ZipFile(source) as archive, archive.open(row["member"]) as stream:
                    digest = copy_stream(stream, target, row["bytes"])
            if receipt(source) != before:
                raise ValueError(f"Source changed during copy: {source.name}")
            files[row["target"]] = {"bytes": row["bytes"], "sha256": digest}
            descriptors = stage_media(root / "roms" / row["source_platform"], row["images"], media)
            fields = normalize_fields(row["metadata"])
            if fields or descriptors:
                index[row["target"]] = {"metadata": fields, "images": descriptors}
            counters["games"] += 1
            counters["rom_bytes"] += row["bytes"]
            counters["metadata_rows"] += bool(fields)
            counters["image_rows"] += bool(descriptors)
        bios_now = audit.bios_inventory(root)
        for name, old in sorted(plan["bios"].items()):
            # Retain only verified individual BIOS. Group completeness is
            # a separate admission check; staging does not activate a group.
            if old.get("status") != "verified":
                continue
            if bios_now.get(name) != old:
                raise ValueError(f"Verified BIOS changed: {name}")
            rel = PurePosixPath("bios") / name
            source = audit.safe_file(root, rel)
            with source.open("rb") as stream:
                digest = copy_stream(stream, library / rel, old["bytes"])
            if digest != old["sha256"]:
                raise ValueError(f"BIOS digest changed: {name}")
            files[str(rel)] = {"bytes": old["bytes"], "sha256": digest}
            counters["bios"] += 1
        counters["unique_images"] = len(list(media.iterdir()))
        counters["image_bytes"] = sum(p.stat().st_size for p in media.iterdir())
        manifest = {"schema": "retrobat-stage/1", "files": files, "counts": dict(counters)}
        (temp / "manifest.json").write_text(json.dumps(manifest, ensure_ascii=False, indent=2) + "\n")
        (editorial / "index.json").write_text(json.dumps({"schema": "retrobat-editorial/1",
            "games": index}, ensure_ascii=False, indent=2) + "\n")
        (editorial / "index.json").chmod(0o600)
        # A completed staged tree is published locally only after all checks.
        if output.exists() or output.is_symlink():
            raise ValueError("Output appeared while staging")
        temp.rename(output)
        return manifest
    finally:
        if temp.exists():
            shutil.rmtree(temp)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--source", type=Path, required=True)
    parser.add_argument("--plan", type=Path, required=True)
    parser.add_argument("--output", type=Path, required=True)
    args = parser.parse_args()
    root = args.source.resolve(strict=True)
    plan = json.loads(args.plan.read_text())
    manifest = stage(root, plan, args.output)
    print("STAGE=" + str(args.output))
    print("LIBRARY=" + str(args.output / "library"))
    print("EDITORIAL=" + str(args.output / "editorial"))
    print(json.dumps(manifest["counts"], sort_keys=True))
    print("STAGE_COMPLETE=1 CLOUD_UNCHANGED=YES SOURCE_UNCHANGED=YES")


if __name__ == "__main__":
    main()
