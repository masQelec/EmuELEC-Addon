#!/usr/bin/env python3
"""Read-only local R22 inventory; never copy, publish or execute port content."""
import argparse
import hashlib
import json
import os
from pathlib import Path
import stat

SCHEMA = "emuelec-native-inventory-draft/1"
DIR = os.O_RDONLY | os.O_DIRECTORY | os.O_NOFOLLOW
FILE = os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK
JSON_LIMIT = 16 * 1024 * 1024


def revision(info):
    return (info.st_dev, info.st_ino, info.st_mode, info.st_size,
            info.st_mtime_ns, info.st_ctime_ns)


def open_root(path):
    path = Path(path).absolute()
    fd = os.open("/", DIR)
    try:
        for part in path.parts[1:]:
            if part == "..":
                raise ValueError("Noncanonical inventory root")
            child = os.open(part, DIR, dir_fd=fd)
            os.close(fd)
            fd = child
        return fd
    except BaseException:
        os.close(fd)
        raise


def walk(fd, relative, device, *, hashes=False, records=None):
    """Report logical bytes, not block allocation. Reject symlinks and special files."""
    if records is None:
        records = []
    before = os.fstat(fd)
    if before.st_dev != device:
        raise ValueError(f"Unexpected filesystem: {relative}")
    for name in sorted(os.listdir(fd)):
        name.encode("utf-8", "strict")
        if any(ord(c) < 32 or ord(c) == 127 for c in name) or "\\" in name:
            raise ValueError(f"Unsupported filename in {relative}")
        path = relative / name
        info = os.stat(name, dir_fd=fd, follow_symlinks=False)
        if info.st_dev != device:
            raise ValueError(f"Cross-device content: {path}")
        if stat.S_ISDIR(info.st_mode):
            nested = os.open(name, DIR, dir_fd=fd)
            try:
                if revision(os.fstat(nested)) != revision(info):
                    raise ValueError(f"Directory changed: {path}")
                records.append({"path": path.as_posix(), "kind": "directory"})
                walk(nested, path, device, hashes=hashes, records=records)
            finally:
                os.close(nested)
        elif stat.S_ISREG(info.st_mode):
            item = {"path": path.as_posix(), "kind": "file", "bytes": info.st_size}
            if hashes:
                file_fd = os.open(name, FILE, dir_fd=fd)
                with os.fdopen(file_fd, "rb") as stream:
                    if revision(os.fstat(stream.fileno())) != revision(info):
                        raise ValueError(f"File changed: {path}")
                    item["sha256"] = hashlib.file_digest(stream, "sha256").hexdigest()
                    if revision(os.fstat(stream.fileno())) != revision(info):
                        raise ValueError(f"File changed while hashing: {path}")
            if revision(os.stat(name, dir_fd=fd, follow_symlinks=False)) != revision(info):
                raise ValueError(f"Entry changed: {path}")
            records.append(item)
        else:
            raise ValueError(f"Link or special resource: {path}")
    if revision(os.fstat(fd)) != revision(before):
        raise ValueError(f"Tree changed during inventory: {relative}")
    return records


def tree(base, name, *, hashes=False):
    fd = open_root(base / name)
    try:
        records = [{"path": name, "kind": "directory"}]
        walk(fd, Path(name), os.fstat(fd).st_dev, hashes=hashes, records=records)
    finally:
        os.close(fd)
    files = [r for r in records if r["kind"] == "file"]
    return {"path": name, "bytes": sum(r["bytes"] for r in files),
            "files": len(files), "directories": len(records) - len(files)}, records


def metadata(base, relative):
    path = Path(relative)
    parent = open_root(base / path.parent)
    try:
        fd = os.open(path.name, FILE, dir_fd=parent)
        with os.fdopen(fd, "rb") as stream:
            before = os.fstat(stream.fileno())
            if not stat.S_ISREG(before.st_mode) or before.st_size > JSON_LIMIT:
                raise ValueError(f"Invalid metadata: {relative}")
            raw = stream.read(JSON_LIMIT + 1)
            if len(raw) != before.st_size or revision(os.fstat(stream.fileno())) != revision(before):
                raise ValueError(f"Metadata changed: {relative}")
            return raw
    finally:
        os.close(parent)


def describe(root, *, hashes=False):
    smg = root / "smg"
    mkw = root / "mkwiita-nextos"
    marker = metadata(smg, "gamedata/.prepared").decode("ascii").strip()
    if marker not in {"RMGE01 revision 0, setup 1", "RMGP01 revision 0, setup 1"}:
        raise ValueError("Galaxy revision not supported")
    galaxy = {"port_id": "super-mario-galaxy", "variant_id": marker.split()[0],
              "prepared_revision": marker, "trees": [],
              "excluded": ["gamefiles", "saves", "shadercache", "galaxy.aarch64",
                           "galaxy-setup", "galaxy-prepare", "licenses"],
              "existing_manifest": {"path": "galaxy-gamedata.sha1",
                                    "sha256": hashlib.sha256(metadata(smg, "galaxy-gamedata.sha1")).hexdigest(),
                                    "algorithm": "SHA1", "content_verified": False}}
    galaxy_records = []
    for name in ("gamedata", "embedded"):
        summary, rows = tree(smg, name, hashes=hashes)
        galaxy["trees"].append(summary)
        galaxy_records.extend(rows)
    nextos = {"port_id": "mkwiita-nextos", "trees": [],
              "excluded": ["gamedata", "runtime", "defaults", "work", "runs",
                           "NEXTOSSETTINGS.txt", ".nxcaps"],
              "prepared_metadata": [], "release_metadata_candidates": []}
    plan = metadata(mkw, "nxrun.plan")
    nextos["plan"] = {"path": "nxrun.plan", "sha256": hashlib.sha256(plan).hexdigest(),
                      "prepare_root": "data", "prepare_input": "gamedata"}
    if (b"\nprepare-root=data\n" not in plan or b"\nprepare-input=gamedata\n" not in plan
            or b"\nport-id=mkwiita-nextos\n" not in plan):
        raise ValueError("NextOS preparation roots differ from audited plan")
    summary, nextos_records = tree(mkw, "data", hashes=hashes)
    nextos["trees"].append(summary)
    # List .nxrelease evidence, never assume that the full release folder is game data.
    _, release = tree(mkw, ".nxrelease")
    nextos["release_metadata_candidates"] = [r for r in release if r["kind"] == "file"]
    candidates = [r for r in nextos_records + release if r["kind"] == "file"
                  and r["bytes"] <= JSON_LIMIT
                  and (Path(r["path"]).suffix.lower() == ".json" or
                       "prepared" in Path(r["path"]).name.lower())]
    for row in candidates:
        try:
            raw = metadata(mkw, row["path"])
            value = json.loads(raw)
        except (UnicodeError, json.JSONDecodeError):
            continue
        if not isinstance(value, dict) or value.get("schema") != "nxrun-prepared/1":
            continue
        outputs = value.get("outputs")
        origin = value.get("origin")
        nextos["prepared_metadata"].append({
            "path": row["path"], "sha256": hashlib.sha256(raw).hexdigest(),
            "schema": value["schema"], "contract": value.get("contract"),
            "plan_prepare_sha256": value.get("plan_prepare_sha256"),
            "chain_sha256": value.get("chain_sha256"),
            "outputs_entries": len(outputs) if isinstance(outputs, (list, dict)) else None,
            "origin": {k: origin[k] for k in ("route", "schema", "source_sha256", "recipe_sha256",
                       "execution_context", "on_device_extraction_proven") if k in origin}
                      if isinstance(origin, dict) else None,
        })
    # Integrity statements are limited to what this invocation actually proved.
    result = {"schema": SCHEMA, "hashes_calculated": hashes,
              "signature": None, "publication_authorized": False,
              "galaxy": galaxy, "nextos": nextos}
    if hashes:
        for desc, records in ((galaxy, galaxy_records), (nextos, nextos_records)):
            desc["entries"] = sorted(records, key=lambda row: row["path"])
            encoded = json.dumps(desc["entries"], ensure_ascii=False, sort_keys=True,
                                 separators=(",", ":")).encode("utf-8")
            desc["entries_sha256"] = hashlib.sha256(encoded).hexdigest()
    return result


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--ports", type=Path, required=True)
    parser.add_argument("--hash", action="store_true", help="hash only prepared content trees; optional")
    parser.add_argument("--output", type=Path, help="new report path outside the source; otherwise stdout")
    args = parser.parse_args()
    root = args.ports.absolute()
    if args.output and args.output.resolve().is_relative_to(root.resolve()):
        parser.error("Report must remain outside original content")
    result = describe(root, hashes=args.hash)
    text = json.dumps(result, indent=2, ensure_ascii=False, sort_keys=True) + "\n"
    if args.output:
        # Never overwrite previously acquired evidence.
        with args.output.open("x", encoding="utf-8") as file:
            file.write(text)
            file.flush()
            os.fsync(file.fileno())
    else:
        print(text, end="")


if __name__ == "__main__":
    main()
