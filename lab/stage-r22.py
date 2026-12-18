"""Assemble the NG pilot from the verified R20 candidate without rebuilding."""
import argparse
import hashlib
from pathlib import Path
import runpy
import shutil


helpers = runpy.run_path(str(Path(__file__).with_name("stage-r19.py")))
sha, read_manifest, verify_tree = (helpers[key] for key in ("sha", "read_manifest", "verify_tree"))
REPO = Path(__file__).resolve().parents[1]
R20_NG = "aa61c564eabedcf2d39b190d8321429606260de2801d79efb753bb91d4b5fe9d"
FILES = {
    "runtime/supervisor.py": REPO / "lab/runtime/supervisor.py",
    "runtime/frontend.sh": REPO / "r15/frontend.sh",
    "runtime/gaming_v1.py": REPO / "r13/gaming_v1.py",
    "runtime/r22/pilot.py": REPO / "r22/pilot.py",
}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("base", type=Path)
    parser.add_argument("out", type=Path)
    args = parser.parse_args()
    base, out = args.base.resolve(strict=True), args.out.resolve()
    if out.name != "script.emuelec.masqelec" or out.is_relative_to(base):
        parser.error("output must be a new script.emuelec.masqelec directory")
    if sha(base / "SHA256SUMS") != R20_NG:
        parser.error("base must be the frozen R20 NG candidate")
    records = read_manifest(base)
    verify_tree(base, records)
    records.update({name: sha(path) for name, path in FILES.items()})
    manifest = "".join(f"{digest}  {name}\n" for name, digest in sorted(records.items())).encode()
    shutil.copytree(base, out)
    for name, path in FILES.items():
        target = out / name
        target.parent.mkdir(mode=0o755, parents=True, exist_ok=True)
        target.write_bytes(path.read_bytes())
        target.chmod(target.stat().st_mode & ~0o022)
    (out / "SHA256SUMS").write_bytes(manifest)
    verify_tree(out, records)
    print(f"NG_R22={hashlib.sha256(manifest).hexdigest()}")


if __name__ == "__main__":
    main()
