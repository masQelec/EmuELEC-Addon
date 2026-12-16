"""Stage the definitive addon over the verified R19 development backup."""

import argparse
import hashlib
from pathlib import Path
import runpy
import shutil

helpers = runpy.run_path(str(Path(__file__).with_name("stage-r19.py")))
sha, read_manifest, verify_tree = (helpers[key] for key in ("sha", "read_manifest", "verify_tree"))
REPO = Path(__file__).resolve().parents[1]
R19 = {
    "ng": "867180c63ef2fbd60c3facffe82504ae7485d4ecaa69a161a5e7c707473326ca",
    "ne": "ae8c8bffec9769a5343666e2cf55175b1dab38b3f4bd0946d6c685a0e2cd821d",
}
DELTA = {
    "addon.xml": "r20/addon.xml",
    "default.py": "r20/kodi_entry.py",
    "resources/settings.xml": "r20/settings.xml",
    "runtime/r20/migration.py": "r20/migration.py",
    "runtime/r13/storage.py": "r13/storage.py",
    "runtime/r14/library.py": "r14/library.py",
    "runtime/r15/dispatch.py": "r15/dispatch.py",
}
for path in (REPO / "r20/recovery").glob("*.service"):
    DELTA[f"recovery/{path.name}"] = path.relative_to(REPO)
for path in (REPO / "r13/kodi/resources/language").glob("*/strings.po"):
    DELTA[path.relative_to(REPO / "r13/kodi").as_posix()] = path.relative_to(REPO)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("arch", choices=tuple(R19))
    parser.add_argument("base", type=Path)
    parser.add_argument("launcher", type=Path)
    parser.add_argument("out", type=Path)
    args = parser.parse_args()
    base = args.base.resolve(strict=True)
    out = args.out.resolve()
    if out.name != "script.emuelec.masqelec" or out.is_relative_to(base):
        parser.error("output must be a new script.emuelec.masqelec directory")
    if sha(base / "SHA256SUMS") != R19[args.arch]:
        parser.error("base must be the frozen R19 candidate")
    records = read_manifest(base)
    verify_tree(base, records)
    delta = {name: REPO / path for name, path in DELTA.items()}
    delta["runtime/seccomp-launch"] = args.launcher.resolve(strict=True)
    abi = {"ng": (1, 40), "ne": (2, 183)}
    with delta["runtime/seccomp-launch"].open("rb") as binary:
        header = binary.read(20)
    if (header[:4] != b"\x7fELF" or len(header) < 20 or header[5] != 1
            or (header[4], int.from_bytes(header[18:20], "little")) != abi[args.arch]):
        parser.error("launcher does not match the candidate ABI")
    records.update({name: sha(path) for name, path in delta.items()})
    content = "".join(f"{digest}  {name}\n" for name, digest in sorted(records.items())).encode()
    shutil.copytree(base, out)
    for name, path in delta.items():
        dest = out / name
        dest.parent.mkdir(parents=True, exist_ok=True)
        executable = name == "runtime/seccomp-launch" or dest.is_file() and bool(dest.stat().st_mode & 0o111)
        dest.write_bytes(path.read_bytes())
        dest.chmod(0o755 if executable else 0o644)
    for dest in out.rglob("*"):
        dest.chmod(dest.stat().st_mode & ~0o022)
    out.chmod(out.stat().st_mode & ~0o022)
    (out / "SHA256SUMS").write_bytes(content)
    (out / "SHA256SUMS").chmod(0o644)
    verify_tree(out, records)
    print(f"{args.arch.upper()}_R20={hashlib.sha256(content).hexdigest()}")


if __name__ == "__main__":
    main()
