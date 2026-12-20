"""Build a Kodi ZIP from the canonical addon and the pinned NG or NE runtime."""
import argparse
from io import BytesIO
import hashlib
import json
from pathlib import Path
import shutil
import stat
import struct
from xml.etree import ElementTree as XML
from zipfile import ZIP_DEFLATED, ZipFile

from PIL import Image, ImageDraw, ImageEnhance, ImageFont

ADDON = Path(__file__).resolve().parents[1] / "addon"
RUNTIME_MANIFEST = {
    "ng": "5360c7b2b92ccff4794d1639f806432939deb279ac69aad51fab01317d3c3baf",
    "ne": "e56368034f22c4ea7c17a3238a70cade641cb36cf6b77541b895a802937ed63f",
}
NG_ONLY = {"runtime/cloud_pilot.py", "runtime/cloud_game.py", "runtime/cloud_navigation.py",
           "runtime/gaming_catalog.py", "runtime/gaming_session.py", "runtime/gaming_mixed.py",
           "runtime/c13_incremental.py"}
# Historical directories in the accredited base are replaced by the canonical flat runtime.
LEGACY_PREFIXES = tuple("runtime/" + part + "/" for part in
                        ("r13", "r14", "r15", "r16", "r20", "r22", "r23", "r24", "native_ports"))
REMOVED = {"runtime/gaming_v1.py", "r15-engines.json",
           "runtime/editorial_queue.py", "runtime/editorial_worker.py"}
FRONTEND_SOURCE = "3097bf6bcc08e25a24cc1f9067d9e04df801d96f"
FRONTEND_PATCHES = ("emulationstation.patch", "catalog-platforms.patch")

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


def install_data(out, records, name, data):
    path = out / name
    path.parent.mkdir(mode=0o755, parents=True, exist_ok=True)
    path.write_bytes(data)
    path.chmod(path.stat().st_mode & ~0o022)
    records[str(name)] = hashlib.sha256(data).hexdigest()


def pack(out, records):
    version = XML.parse(out / "addon.xml").getroot().get("version")
    destination = out.parent / f"{out.name}-{version}.zip"
    files = sorted((*records, "SHA256SUMS"))
    members = [f"{out.name}/{name}" for name in files]
    with ZipFile(destination, "x", ZIP_DEFLATED, compresslevel=5) as archive:
        for name, member in zip(files, members):
            archive.write(out / name, member)
    with ZipFile(destination) as archive:
        if archive.namelist() != members or archive.testzip() is not None:
            raise ValueError("Invalid Kodi ZIP")
        for name, member in zip(files, members):
            with archive.open(member) as file:
                if hashlib.file_digest(file, "sha256").hexdigest() != sha(out / name):
                    raise ValueError(f"ZIP digest mismatch: {member}")
    digest = sha(destination)
    with destination.with_suffix(".zip.sha256").open("x", encoding="ascii") as checksum:
        checksum.write(f"{digest}  {destination.name}\n")
    print(f"ZIP_SHA256={digest}")


def frontend_bytes(directory, arch):
    binary = directory / "emulationstation"
    receipt = json.loads((directory / "frontend-build.json").read_bytes())
    patches = {name: sha(Path(__file__).resolve().parent / "src" / name) for name in FRONTEND_PATCHES}
    data = binary.read_bytes()
    if receipt != {"arch": arch, "source": FRONTEND_SOURCE,
                   "sha256": hashlib.sha256(data).hexdigest(), "patches": patches}:
        raise ValueError("Frontend build receipt does not match the catalog patch")
    expected = (1, 40) if arch == "ng" else (2, 183)
    if (len(data) < 64 or data[:4] != b"\x7fELF" or data[5:7] != b"\x01\x01"
            or (data[4], struct.unpack_from("<H", data, 18)[0]) != expected):
        raise ValueError("Frontend has the wrong ABI")
    if arch == "ng" and struct.unpack_from("<I", data, 36)[0] & 0x600 != 0x400:
        raise ValueError("Frontend has the wrong ARM floating point ABI")
    if not all(token in data for token in (b"MASQELEC_CATALOG", b"catalog-systems.cfg", b".game")):
        raise ValueError("Frontend does not contain the new catalog protocol")
    return data


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("arch", choices=tuple(RUNTIME_MANIFEST))
    parser.add_argument("runtime", type=Path, help="directory with the pinned runtime and SHA256SUMS")
    parser.add_argument("output", type=Path, help="new directory named script.emuelec.masqelec")
    parser.add_argument("--frontend-build", required=True, type=Path, help="catalog frontend build directory for this ABI")
    args = parser.parse_args()
    base, out = args.runtime.resolve(strict=True), args.output.resolve()
    identity = XML.parse(ADDON / "addon.xml").getroot()
    if out.name != identity.get("id") or out.is_relative_to(base) or out.is_relative_to(ADDON):
        parser.error("output must be a new addon directory outside the source and pinned runtime")
    if sha(base / "SHA256SUMS") != RUNTIME_MANIFEST[args.arch]:
        parser.error("runtime manifest does not match the selected architecture")
    records = read_manifest(base)
    verify_tree(base, records)
    frontend = frontend_bytes(args.frontend_build.resolve(strict=True), args.arch)
    records = {name: digest for name, digest in records.items()
               if name not in REMOVED and not name.startswith(LEGACY_PREFIXES)
               and not (args.arch == "ne" and name in NG_ONLY)}
    out.mkdir(parents=True, mode=0o755)
    for name in records:
        target = out / name
        target.parent.mkdir(parents=True, exist_ok=True)
        shutil.copy2(base / name, target)
    for source in sorted(ADDON.rglob("*")):
        name = source.relative_to(ADDON).as_posix()
        if not source.is_file() or "__pycache__" in source.parts or source.suffix == ".pyc":
            continue
        if args.arch == "ne" and name in NG_ONLY:
            continue
        install_data(out, records, name, source.read_bytes())
        (out / name).chmod(stat.S_IMODE(source.stat().st_mode) & ~0o022)
    install_data(out, records, "bin/emulationstation", frontend)
    (out / "bin/emulationstation").chmod(0o755)
    # The pinned runtime registry is authenticated before overlaying source.
    # Only canonical configuration files may change its engine hashes.
    registry_name = "engines.json"
    registry = json.loads((base / "r15-engines.json").read_bytes())
    original = read_manifest(base)
    for name, digest in registry["sha256"].items():
        if original.get(name) != digest:
            raise ValueError(f"Invalid pinned engine registry: {name}")
        if records.get(name) != digest:
            if name != "bin/emulationstation" and (name not in {"config/nes.cfg", "config/pcsx.cfg"} or not (ADDON / name).is_file()):
                raise ValueError(f"Unexpected engine overlay: {name}")
            registry["sha256"][name] = records[name]
    install_data(out, records, registry_name,
                 (json.dumps(registry, indent=2, sort_keys=True) + "\n").encode())
    with Image.open(out / "resources/fanart.jpg") as fanart, Image.open(out / "resources/icon.png") as icon:
        for width, height in ((1280, 720), (1920, 1080)):
            scaled = fanart.convert("RGB").resize((width, height), Image.Resampling.LANCZOS)
            dimmed = ImageEnhance.Brightness(scaled).enhance(100 / 255).convert("RGBA")
            size = height // 5
            dimmed.alpha_composite(icon.convert("RGBA").resize((size, size), Image.Resampling.LANCZOS),
                                   ((width - size) // 2, height // 4))
            font = ImageFont.load_default(size=height // 25)
            for name, message in (("handoff", "Iniciando EmulationStation…"), ("return", "Volviendo a Kodi…")):
                frame = dimmed.copy()
                ImageDraw.Draw(frame).text((width // 2, 4 * height // 5), message, font=font,
                                           fill="white", anchor="mm")
                install_data(out, records, f"resources/{name}-{width}x{height}.bgra",
                             frame.tobytes("raw", "BGRA"))
    # Each bundled theme is self-contained when copied into userdata.
    for name in ("emuelec-ligero", "emuelec-contraste"):
        image = BytesIO()
        Image.new("RGBA", (1, 1), (255, 255, 255, 255)).save(image, format="PNG")
        install_data(out, records, f"bin/themes/{name}/white.png", image.getvalue())
    manifest = "".join(f"{digest}  {name}\n" for name, digest in sorted(records.items())).encode()
    (out / "SHA256SUMS").write_bytes(manifest)
    verify_tree(out, records)
    print(f"{args.arch.upper()}_MANIFEST={hashlib.sha256(manifest).hexdigest()}")
    pack(out, records)


if __name__ == "__main__":
    main()
