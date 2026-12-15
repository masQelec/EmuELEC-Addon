"""Reproduce the FIX4 tree from an accredited R16 or FIX3 candidate."""
import argparse
import hashlib
from pathlib import Path
import shutil
import stat

REPO = Path(__file__).resolve().parents[1]
PINS = {
    "ng": {
        "r16": "13b7c8230e8919cbafc6e71f66fe9de36f7f4e1f8a62a5e7fd4d6faad78e02ea",
        "fix3": "38bcbcd8d2ca81f208172f3e7e22bd86f730b9d2f3c3f78ec356ff699fa67a29",
        "fix4": "093127f49d14f5379b988062510d3798f897944d2e4437e283c9b8c714b878c0",
        "launcher": "b1c8b292e31e69ef831d9f324bd761a46cc8caf2e09d8775a9ef389ea32e187f",
    },
    "ne": {
        "r16": "66a458e4ebd9b7b853b3ff7911399ff1404f20780507a7464a1e608eae35cce9",
        "fix3": "a13e53b43952406df4bcb89b08dfbba7ea03949d359d9489f4571997ca6a9d61",
        "fix4": "100950cdc8a907fd2e5cd6448634b48a8533c167847128e07fc72dbd073420ff",
        "launcher": "96de7da96e85988d45931f3dfdf4f2e0872e0ef04cf20ac342a15c2ba99d6c24",
    },
}
FIX4 = {
    "runtime/r14/profiles.py": "r14/profiles.py",
    "runtime/r15/dispatch.py": "r15/dispatch.py",
}
R16_DELTA = {
    "runtime/seccomp-launch": None,
    "runtime/supervisor.py": "lab/runtime/supervisor.py",
    "runtime/frontend.sh": "r15/frontend.sh",
    "default.py": "r15/kodi_entry.py",
    "runtime/r13/storage.py": "r13/storage.py",
    "runtime/r13/path_trust.py": "r13/path_trust.py",
    "runtime/r13/gaming_v1.py": "r13/gaming_v1.py",
    "runtime/gaming_v1.py": "r13/gaming_v1.py",
}


def sha(path):
    with path.open("rb") as stream:
        return hashlib.file_digest(stream, "sha256").hexdigest()


def read_manifest(base):
    records = {}
    for line in (base / "SHA256SUMS").read_text().splitlines():
        digest, name = line.split("  ", 1)
        member = Path(name)
        if member.is_absolute() or ".." in member.parts or member.as_posix() != name or name in records:
            raise ValueError(f"Untrusted manifest member {name}")
        records[name] = digest
    return records


def verify_tree(base, records):
    paths = {}
    for entry in base.rglob("*"):
        mode = entry.lstat().st_mode
        if stat.S_ISDIR(mode):
            continue
        if not stat.S_ISREG(mode):
            raise ValueError(f"Unexpected file type {entry}")
        paths[entry.relative_to(base).as_posix()] = entry
    if paths.keys() != records.keys() | {"SHA256SUMS"}:
        raise ValueError("Unexpected candidate members")
    for name, digest in records.items():
        if sha(paths[name]) != digest:
            raise ValueError(f"Unexpected candidate checksum {name}")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("arch", choices=tuple(PINS))
    parser.add_argument("base", type=Path, help="directory containing the input SHA256SUMS")
    parser.add_argument("--out", type=Path, help="new directory for the candidate")
    parser.add_argument("--launcher", type=Path, help="verified FIX3 launcher when starting from R16")
    args = parser.parse_args()
    base = args.base.resolve(strict=True)
    pins = PINS[args.arch]
    version = next((name for name in ("r16", "fix3") if sha(base / "SHA256SUMS") == pins[name]), None)
    if version is None:
        parser.error("base manifest does not match R16 or FIX3")
    if version == "r16" and (args.launcher is None or sha(args.launcher) != pins["launcher"]):
        parser.error("R16 input requires the frozen FIX3 launcher for this architecture")
    delta = dict(FIX4)
    if version == "r16":
        delta.update(R16_DELTA)
    files = {name: args.launcher if source is None else REPO / source for name, source in delta.items()}
    manifest = read_manifest(base)
    verify_tree(base, manifest)
    new_records = manifest | {name: sha(path) for name, path in files.items()}
    content = "".join(f"{digest}  {name}\n" for name, digest in sorted(new_records.items())).encode()
    if hashlib.sha256(content).hexdigest() != pins["fix4"]:
        raise ValueError("Inputs do not reproduce the frozen FIX4 manifest")
    if args.out:
        out = args.out.resolve()
        if out.is_relative_to(base):
            parser.error("output must be outside the input tree")
        shutil.copytree(base, out)
        for name, source in files.items():
            dest = out / name
            existed = dest.exists()
            dest.write_bytes(source.read_bytes())
            if not existed:
                dest.chmod(0o644)
        (out / "SHA256SUMS").write_bytes(content)
        verify_tree(out, new_records)
    print(f"{args.arch.upper()}_FIX4={pins['fix4']}")


if __name__ == "__main__":
    main()
