#!/usr/bin/env python3
"""Prepare C13 batches offline from a producer-exported authenticated mapping.

Never publishes or accesses Cloud private storage. The producer must authenticate
the mapping before export; this tool does not verify a Cloud signature.
"""
import argparse
import hashlib
import json
import os
from pathlib import Path
import sys
import tempfile

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "addon" / "runtime"))
from c13_incremental import (decode, validate_batch, check_media, hex_digest,
                             game_id, LIMIT, MEDIA_LIMIT, read_file, canonical)


def private_write(path, data):
    with os.fdopen(os.open(path, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600), 'wb') as stream:
        stream.write(data)


def prepare(editorial, mapping, output):
    if set(mapping) != {"library", "generation", "games"}:
        raise ValueError("Invalid producer mapping")
    if not hex_digest(mapping["generation"]) or not isinstance(mapping["games"], dict):
        raise ValueError("Invalid producer generation")
    source = decode(read_file(editorial / "index.json"))
    if source.get("schema") != "retrobat-editorial/1":
        raise ValueError("Invalid editorial source")
    rows = {}
    unmatched = []
    for path, row in sorted(source["games"].items()):
        match = mapping["games"].get(path)
        if match is None:
            unmatched.append(path)
            continue
        if set(match) != {"gc_id", "resource_revision"}:
            raise ValueError("Invalid mapping row")
        key = match["gc_id"]
        if not game_id(key) or key in rows or not hex_digest(match["resource_revision"]):
            raise ValueError("Invalid or duplicate mapped identity")
        rows[key] = {"resource_revision": match["resource_revision"], **row}
    if not rows:
        raise ValueError("No matching editorial records")
    if output.exists() or output.is_symlink():
        raise ValueError("Output must be new")
    base = {"schema": 2, "library": mapping["library"],
            "inventory_generation": mapping["generation"]}
    batches = []
    current = {}
    descriptors = {}
    total = 0
    def flush(root):
        if not current:
            return
        raw, expected = validate_batch({**base, "games": current})
        digest = hashlib.sha256(raw).hexdigest()
        folder = root / digest
        folder.mkdir(mode=0o700)
        private_write(folder / "editorial.json", raw)
        media = folder
        for component in ("gaming", "media", "sha256"):
            media = media / component
            media.mkdir(mode=0o700)
        for sha, desc in expected.items():
            data = read_file(editorial / "media" / sha)
            check_media({sha: desc}, {sha: data})
            prefix = media / sha[:2]
            prefix.mkdir(mode=0o700, exist_ok=True)
            private_write(prefix / sha, data)
        batches.append({"sha256": digest, "games": len(current)})
    with tempfile.TemporaryDirectory(prefix=".c13-plan-", dir=output.parent) as temp:
        root = Path(temp) / "batches"
        root.mkdir(mode=0o700)
        for key, row in rows.items():
            _, images = validate_batch({**base, "games": {key: row}})
            extra = sum(d["bytes"] for sha, d in images.items() if sha not in descriptors)
            if current and (total + extra > MEDIA_LIMIT or len(current) >= 500
                            or len(canonical({**base, "games": {**current, key: row}})) > LIMIT):
                flush(root)
                current, descriptors, total = {}, {}, 0
            for sha, desc in images.items():
                if sha in descriptors and descriptors[sha] != desc:
                    raise ValueError("Conflicting image descriptors")
                if sha not in descriptors:
                    total += desc["bytes"]
                    descriptors[sha] = desc
            current[key] = row
        flush(root)
        report = {"generation": mapping["generation"], "matched": len(rows),
                  "unmatched": unmatched, "batches": batches,
                  "published": False}
        private_write(root / "report.json", (json.dumps(report, indent=2) + "\n").encode("utf-8"))
        if output.exists() or output.is_symlink():
            raise ValueError("Output appeared")
        root.rename(output)
    return report


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--editorial", type=Path, required=True)
    parser.add_argument("--mapping", type=Path, required=True)
    parser.add_argument("--output", type=Path, required=True)
    args = parser.parse_args()
    print(json.dumps(prepare(args.editorial, decode(read_file(args.mapping)),
                             args.output), indent=2))


if __name__ == "__main__":
    main()
