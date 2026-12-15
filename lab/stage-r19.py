"""Stage the R19 Kodi entry and supervisor changes over the R18 exit build."""

import argparse
import hashlib
from pathlib import Path
import runpy
import shutil


helpers = runpy.run_path(str(Path(__file__).with_name("stage-r18-exit.py")))
sha = helpers["sha"]
read_manifest = helpers["read_manifest"]
verify_tree = helpers["verify_tree"]
R18 = helpers["EXPECTED"]
REPO = Path(__file__).resolve().parents[1]
DELTA = {
    "addon.xml": REPO / "r19/addon.xml",
    "default.py": REPO / "r15/kodi_entry.py",
    "runtime/supervisor.py": REPO / "lab/runtime/supervisor.py",
    "runtime/frontend.sh": REPO / "r15/frontend.sh",
    "runtime/r13/storage.py": REPO / "r13/storage.py",
    "runtime/r15/dispatch.py": REPO / "r15/dispatch.py",
}
for path in (REPO / "r13/kodi/resources").rglob("*"):
    if path.is_file():
        DELTA[path.relative_to(REPO / "r13/kodi").as_posix()] = path


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("arch", choices=tuple(R18))
    parser.add_argument("base", type=Path)
    parser.add_argument("--out", type=Path)
    args = parser.parse_args()
    base = args.base.resolve(strict=True)
    if sha(base / "SHA256SUMS") != R18[args.arch]:
        parser.error("base must be the frozen R18 exit candidate")
    manifest = read_manifest(base)
    verify_tree(base, manifest)
    records = manifest | {name: sha(path) for name, path in DELTA.items()}
    content = "".join(f"{digest}  {name}\n" for name, digest in sorted(records.items())).encode()
    if args.out:
        out = args.out.resolve()
        if out.is_relative_to(base):
            parser.error("output must be outside the input tree")
        shutil.copytree(base, out)
        for name, path in DELTA.items():
            dest = out / name
            dest.parent.mkdir(parents=True, exist_ok=True)
            dest.write_bytes(path.read_bytes())
        (out / "SHA256SUMS").write_bytes(content)
        verify_tree(out, records)
    print(f"{args.arch.upper()}_R19={hashlib.sha256(content).hexdigest()}")


if __name__ == "__main__":
    main()
