"""Restage the R18 FIX5 delta over a verified FIX4 candidate."""
import argparse
import hashlib
from pathlib import Path
import runpy
import shutil

from_fix4 = runpy.run_path(str(Path(__file__).with_name("stage-fix4.py")))
REPO = from_fix4["REPO"]
PINS = from_fix4["PINS"]
sha = from_fix4["sha"]
read_manifest = from_fix4["read_manifest"]
verify_tree = from_fix4["verify_tree"]
EXPECTED = {
    "ng": "232dfec77f89e48b94a2375049c2d56d7b4a466e7705d8233fa266de339befad",
    "ne": "a5eabd1d57561caf8c3e5995798e0146255657e62a7c4d989a977ba3c3db5534",
}
DELTA = {
    "runtime/supervisor.py": REPO / "lab/runtime/supervisor.py",
    "runtime/r13/storage.py": REPO / "r13/storage.py",
    "runtime/r15/dispatch.py": REPO / "r15/dispatch.py",
}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("arch", choices=tuple(PINS))
    parser.add_argument("base", type=Path)
    parser.add_argument("--out", type=Path)
    args = parser.parse_args()
    base = args.base.resolve(strict=True)
    if sha(base / "SHA256SUMS") != PINS[args.arch]["fix4"]:
        parser.error("base manifest does not match the frozen FIX4 candidate")
    manifest = read_manifest(base)
    verify_tree(base, manifest)
    records = manifest | {name: sha(path) for name, path in DELTA.items()}
    content = "".join(f"{digest}  {name}\n" for name, digest in sorted(records.items())).encode()
    digest = hashlib.sha256(content).hexdigest()
    if digest != EXPECTED[args.arch]:
        raise ValueError("Inputs do not reproduce the frozen FIX5 manifest")
    if args.out:
        out = args.out.resolve()
        if out.is_relative_to(base):
            parser.error("output must be outside the input tree")
        shutil.copytree(base, out)
        for name, source in DELTA.items():
            (out / name).write_bytes(source.read_bytes())
        (out / "SHA256SUMS").write_bytes(content)
        verify_tree(out, records)
    print(f"{args.arch.upper()}_FIX5={digest}")


if __name__ == "__main__":
    main()
