#!/usr/bin/env python3
"""Verify the signed R22 selection and the NG candidate in an isolated profile."""
import argparse
import hashlib
import json
from pathlib import Path
import subprocess
import sys
from tempfile import TemporaryDirectory
from types import SimpleNamespace

from lib.gaming_catalog import Contract, LocalCatalog, MANIFEST
from lib.gaming_catalog_runtime import schema_validator
from lib.gaming_github import CONTENT_PATH

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from dispatcher import catalog_entries, key_for, projection, select
from cloud_pilot import (BLOCKED, ENGINE_FILES, GAME, GENERATION, KEY_ID, LIBRARY, PLATFORM, PUBLIC_KEY,
                       RESOURCE, REVISION, ROM, SYSTEM, engine_files)


class PinnedPublication:
    def __init__(self, repository):
        self.command = ["git", "-C", str(repository), "cat-file"]

    def read(self, path, limit):
        if not CONTENT_PATH.fullmatch(path):
            raise ValueError("Object outside the Cloud catalogue")
        object_name = f"{REVISION}:{path}"
        size = int(subprocess.check_output([*self.command, "-s", object_name], timeout=10))
        if not 0 < size <= limit:
            raise ValueError("Invalid catalogue object size")
        raw = subprocess.check_output([*self.command, "blob", object_name], timeout=10)
        if path == MANIFEST and hashlib.sha256(raw).hexdigest() != GENERATION:
            raise ValueError("Unexpected pilot generation")
        return raw


def verify_catalogue(catalogue, scratch):
    game, resources = catalogue.verified_game(SYSTEM, GAME, expected_generation=GENERATION)
    if game["launch"] != {"primary": RESOURCE, "bios": []}:
        raise ValueError("Unexpected pilot launch requirements")
    descriptor = resources[RESOURCE]
    if any(descriptor[key] != value for key, value in ROM.items()):
        raise ValueError("Unexpected pilot resource")
    # Keep only the signed pilot selection and exercise the real dispatcher guard.
    view = SimpleNamespace(library=LIBRARY, directory=scratch,
                           systems={SYSTEM: {"games": {GAME: game}}})
    entries = catalog_entries((), {}, c13_view=view)
    entry, = entries
    workspace = scratch / "profile"
    workspace.mkdir(mode=0o700)
    projection(entries, workspace, workspace)
    try:
        select(entries, key_for(entry))
    except ValueError as error:
        if str(error) != BLOCKED:
            raise
    else:
        raise ValueError("Dispatcher admitted the unauthorised Cloud resource")
    return key_for(entry)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("repository", type=Path, help="Git repository containing the signed Cloud pilot")
    parser.add_argument("runtime", type=Path, help="existing R20 NG laboratory candidate")
    args = parser.parse_args()
    engine_files(args.runtime.resolve())
    with TemporaryDirectory(prefix="emuelec-r22-") as work:
        scratch = Path(work)
        contract = Contract(LIBRARY, {KEY_ID: PUBLIC_KEY}, schema_validator())
        catalogue = LocalCatalog(scratch, contract)
        catalogue.sync(PinnedPublication(args.repository))
        marker = verify_catalogue(catalogue, scratch)
    print(json.dumps({"commit": REVISION, "generation": GENERATION, "system": SYSTEM, "game": GAME,
                      "key_sha256": hashlib.sha256(PUBLIC_KEY).hexdigest(), "resource": RESOURCE,
                      "descriptor": ROM, "engine": "mgba", "marker": marker, "admission": BLOCKED,
                      "platform": PLATFORM, "sha256": ENGINE_FILES}, sort_keys=True))


if __name__ == "__main__":
    main()
