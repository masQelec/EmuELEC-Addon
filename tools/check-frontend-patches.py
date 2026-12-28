#!/usr/bin/env python3
"""Check the complete frontend patch series without touching the source checkout."""
import argparse
import pathlib
import subprocess
import tempfile
import tarfile
import sys
import package as pkg

PIN = "3097bf6bcc08e25a24cc1f9067d9e04df801d96f"
ROOT = pathlib.Path(__file__).resolve().parent

def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("source", type=pathlib.Path)
    args = parser.parse_args()
    with tempfile.TemporaryDirectory(prefix="frontend-patch-check-") as work:
        root = pathlib.Path(work)
        archive = root / "source.tar"
        tree = root / "source"
        tree.mkdir()
        with archive.open("wb") as stream:
            subprocess.run(["git", "-C", str(args.source.resolve()), "archive", PIN],
                           stdout=stream, check=True)
        with tarfile.open(archive) as tar:
            tar.extractall(tree, filter="data")
        for name in pkg.FRONTEND_PATCHES:
            patch = ROOT / "src" / name
            command = ["git", "-C", str(tree), "apply", "--unidiff-zero",
                       "--ignore-space-change"]
            subprocess.run(command + ["--check", str(patch)], check=True)
            subprocess.run(command + [str(patch)], check=True)
            print(f"PATCH_APPLIED={name}", flush=True)
        print("FRONTEND_PATCH_SERIES=PASS")
    return 0

if __name__ == "__main__":
    sys.exit(main())
