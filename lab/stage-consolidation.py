"""Assemble laboratory NG or NE over the accredited R20 runtime."""
import argparse
import hashlib
from io import BytesIO
from pathlib import Path, PurePosixPath
import re
import runpy
import shutil
import subprocess
import tarfile
from xml.etree import ElementTree as XML
from zipfile import ZIP_DEFLATED, ZipFile
from PIL import Image, ImageDraw, ImageEnhance, ImageFont


helpers = runpy.run_path(str(Path(__file__).with_name("stage-r19.py")))
sha, read_manifest, verify_tree = (helpers[key] for key in ("sha", "read_manifest", "verify_tree"))
REPO = Path(__file__).resolve().parents[1]
R20 = {
    "ng": "aa61c564eabedcf2d39b190d8321429606260de2801d79efb753bb91d4b5fe9d",
    "ne": "74d0f8c395af8a0c16dbd06afcc3a49ad338b76ef8f0495c1318075efad93575",
}
ES = "3097bf6bcc08e25a24cc1f9067d9e04df801d96f"
BASE_OVERLAY = {
    "addon.xml": "r20/addon.xml",
    "changelog.txt": "r20/CHANGELOG.md",
    "default.py": "r20/kodi_entry.py",
    "recovery_notice.py": "r20/recovery_notice.py",
    "resources/icon.png": "r20/branding/icon.png",
    "resources/fanart.jpg": "r20/branding/fanart.jpg",
    "resources/settings.xml": "r20/settings.xml",
    "runtime/r14/library.py": "r14/library.py",
    "runtime/r14/presentation.py": "r14/presentation.py",
    "runtime/r15/dispatch.py": "r15/dispatch.py",
    "runtime/r15/usb_persistence.py": "r15/usb_persistence.py",
    "runtime/r15/usb_gamelist.py": "r15/usb_gamelist.py",
    "runtime/r15/usb_collections.py": "r15/usb_collections.py",
    "runtime/r13/storage.py": "r13/storage.py",
    "runtime/supervisor.py": "lab/runtime/supervisor.py",
    "runtime/frontend.sh": "r15/frontend.sh",
    "runtime/gaming_v1.py": "r13/gaming_v1.py",
    "runtime/scraper_service.py": "r23/scraper_service.py",
    "runtime/r23/launch_gate.py": "r23/launch_gate.py",
    "runtime/r23/recovery_units.py": "r23/recovery_units.py",
    "runtime/r23/splash_handoff.py": "r23/splash_handoff.py",
}
NG_OVERLAY = {
    "runtime/r22/pilot.py": "r22/pilot.py",
    "runtime/r13/gaming_v1.py": "r13/gaming_v1.py",
    "runtime/r13/gaming_mixed.py": "r13/gaming_mixed.py",
    "runtime/r24/catalog.py": "r24/catalog.py",
    "runtime/r24/game.py": "r24/game.py",
    "runtime/r24/session.py": "r24/session.py",
}
RETURN_SPANISH = b'''
msgid "RETURN TO KODI"
msgstr "Volver a Kodi"

msgid "RETURN TO KODI?"
msgstr "\xc2\xbfVolver a Kodi?"
'''


def locale_files(repository):
    packed = subprocess.check_output(["git", "-C", str(repository), "archive", ES, "locale/lang"], timeout=25)
    with tarfile.open(fileobj=BytesIO(packed)) as archive:
        for item in archive:
            if not item.isfile() or not re.fullmatch(
                    r"locale/lang/[a-z]{2,3}(?:_[A-Z]{2})?/LC_MESSAGES/(?:emulationstation2|es-features)\.po",
                    item.name):
                continue
            with archive.extractfile(item) as stream:
                data = stream.read()
            name = PurePosixPath(item.name).relative_to("locale/lang")
            if name.as_posix() == "es_ES/LC_MESSAGES/emulationstation2.po" and b'msgid "RETURN TO KODI"' not in data:
                data = data.rstrip() + b"\n" + RETURN_SPANISH
            yield Path("bin/resources/locale") / name, data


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


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("arch", choices=tuple(R20))
    parser.add_argument("base", type=Path)
    parser.add_argument("es_repository", type=Path)
    parser.add_argument("out", type=Path)
    parser.add_argument("--zip", action="store_true", help="write a local development ZIP")
    parser.add_argument("--es-bin", required=True, type=Path, help="R23 relinked EmulationStation")
    args = parser.parse_args()
    base, out = args.base.resolve(strict=True), args.out.resolve()
    if out.name != "script.emuelec.masqelec" or out.is_relative_to(base):
        parser.error("output must be a new script.emuelec.masqelec directory")
    if sha(base / "SHA256SUMS") != R20[args.arch]:
        parser.error("base must be the frozen R20 candidate for this architecture")
    records = read_manifest(base)
    verify_tree(base, records)
    omitted = {"fixtures", "resources/fanart.png", "bin/compare-libretro"}
    records = {name: digest for name, digest in records.items()
               if name not in omitted and not name.startswith("fixtures/")}
    locales = dict(locale_files(args.es_repository))
    if Path("bin/resources/locale/es_ES/LC_MESSAGES/emulationstation2.po") not in locales:
        parser.error("the pinned EmulationStation Spanish catalogue is unavailable")

    def ignore(path, names):
        return {name for name in names if (Path(path) / name).relative_to(base).as_posix() in omitted}

    shutil.copytree(base, out, ignore=ignore)
    overlay = BASE_OVERLAY | (NG_OVERLAY if args.arch == "ng" else {})
    for name, source in overlay.items():
        install_data(out, records, name, (REPO / source).read_bytes())
    for strings in (REPO / "r13/kodi/resources/language").glob("*/strings.po"):
        install_data(out, records, strings.relative_to(REPO / "r13/kodi"), strings.read_bytes())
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
    frontend = args.es_bin.read_bytes()
    expected_abi = (1, 40) if args.arch == "ng" else (2, 183)
    if frontend[:4] != b"\x7fELF" or (frontend[4], int.from_bytes(frontend[18:20], "little")) != expected_abi:
        parser.error("EmulationStation does not match the candidate ABI")
    install_data(out, records, "bin/emulationstation", frontend)
    for theme in sorted((REPO / "r20/themes").glob("*/theme.xml")):
        install_data(out, records, Path("bin/themes") / theme.parent.name / theme.name, theme.read_bytes())
    for name, data in locales.items():
        install_data(out, records, name, data)
    manifest = "".join(f"{digest}  {name}\n" for name, digest in sorted(records.items())).encode()
    (out / "SHA256SUMS").write_bytes(manifest)
    verify_tree(out, records)
    print(f"{args.arch.upper()}_LAB={hashlib.sha256(manifest).hexdigest()} LOCALES={len(locales)}")
    if args.zip:
        pack(out, records)


if __name__ == "__main__":
    main()
