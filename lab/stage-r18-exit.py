"""Reproduce the exit candidate from FIX5 and the relinked ES binary."""

import argparse
import hashlib
from pathlib import Path
import runpy
import shutil


helpers = runpy.run_path(str(Path(__file__).with_name("stage-fix5.py")))
sha = helpers["sha"]
read_manifest = helpers["read_manifest"]
verify_tree = helpers["verify_tree"]
FIX5 = helpers["EXPECTED"]
FRONTEND = helpers["REPO"] / "r15/frontend.sh"
EXPECTED = {
    "ng": "cd2aff6ccec752769a0514f35e6c5ebcb48c20270213c0fb16934edea53a92ca",
    "ne": "7ddac61f29d0cf844941cf28865d811142c04cfe58c1e08758d33780aa6471c4",
}



def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("arch", choices=tuple(FIX5))
    parser.add_argument("base", type=Path)
    parser.add_argument("es", type=Path)
    parser.add_argument("--out", type=Path)
    args = parser.parse_args()
    base = args.base.resolve(strict=True)
    if sha(base / "SHA256SUMS") != FIX5[args.arch]:
        parser.error("base must be the frozen FIX5 candidate")
    manifest = read_manifest(base)
    verify_tree(base, manifest)
    delta = {"bin/emulationstation": args.es.resolve(strict=True), "runtime/frontend.sh": FRONTEND}
    records = manifest | {name: sha(path) for name, path in delta.items()}
    content = "".join(f"{digest}  {name}\n" for name, digest in sorted(records.items())).encode()
    digest = hashlib.sha256(content).hexdigest()
    if digest != EXPECTED[args.arch]:
        parser.error("inputs do not reproduce the frozen exit candidate")
    if args.out:
        out = args.out.resolve()
        if out.is_relative_to(base):
            parser.error("output must be outside the input tree")
        shutil.copytree(base, out)
        for name, path in delta.items():
            (out / name).write_bytes(path.read_bytes())
        (out / "SHA256SUMS").write_bytes(content)
        verify_tree(out, records)
    print(f"{args.arch.upper()}_ES={records['bin/emulationstation']}")
    print(f"{args.arch.upper()}_MANIFEST={digest}")


if __name__ == "__main__":
    main()
