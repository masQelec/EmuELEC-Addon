"""Repackage the known NG/NE base without regenerating or replacing engines."""
import argparse
import hashlib
import json
from pathlib import Path
import stat
import subprocess
from xml.etree import ElementTree as XML
from zipfile import ZipFile

import package as pkg
import iconic_theme_final

ROOT = "script.emuelec.masqelec"
VERSION = "1.0.57"
BASES = {
    "ng": ("1.0.36", "f2ef98d6670490338bb69c952be3accddd816392379001b091fa10f84399babc"),
    "ne": ("1.0.31", "191428e0d0195ffe1ced4f7d27623bcd07fbc1a262f1ea6e11276669aceb2efc"),
}
THEME_SHA = "1981933f1233fee71a9e3e3bbbf164f5455ef6f9742e2d0e34953126cb97eebb"


def source_files(arch):
    repo = pkg.ADDON.parent
    if subprocess.check_output(["git", "-C", str(repo), "status", "--porcelain"]):
        raise ValueError("A clean committed source tree is required")
    listing = subprocess.check_output(["git", "-C", str(repo), "ls-files", "-s", "-z", "addon/"])
    for row in listing.split(b"\0"):
        if not row:
            continue
        header, filename = row.split(b"\t", 1)
        mode, digest, stage = header.split()
        name = filename.decode().removeprefix("addon/")
        if (mode not in {b"100644", b"100755"} or stage != b"0"
                or Path(name).is_absolute() or ".." in Path(name).parts):
            raise ValueError("Untrusted canonical source")
        if name.startswith("bin/themes/") or name in pkg.REMOVED or (arch == "ne" and name in pkg.NG_ONLY):
            # gaming_v1 is a canonical module, not a legacy runtime copy.
            if name != "runtime/gaming_v1.py":
                continue
        data = (pkg.ADDON / name).read_bytes()
        if data != subprocess.check_output(["git", "-C", str(repo), "show", "HEAD:" + filename.decode()]):
            raise ValueError("Canonical source changed: " + name)
        yield name, data, int(mode, 8) & 0o777


def replace_native_launcher(out, records, registry, arch, path, digest):
    """Update only the auxiliary launcher and its existing authenticated receipt."""
    from native_runtime_overlay import read_checked, static_arm64
    from native_runtime import LAUNCHER, RECEIPT, ENGINE
    if arch != "ng" or not all(n in records for n in (LAUNCHER, RECEIPT, ENGINE)):
        raise ValueError("An accredited packaged NG native runtime is required")
    receipt = json.loads((out / RECEIPT).read_bytes())
    if (receipt.get("schema") != "emuelec-native-runtime/2" or receipt.get("platform") != "ng"
            or any(records.get(n) != h for n,h in receipt["files"].items())
            or not all(n in receipt["files"] for n in (LAUNCHER, ENGINE))):
        raise ValueError("Invalid base native receipt")
    from native_registry import R26_PACKAGED_SHA256
    # Called only after the fixed input ZIP and its full manifest are checked.
    # Require the exact R26-pause engine in that historical base, not merely
    # a receipt whose digest agrees with a newly supplied executable.
    if (records[ENGINE] != R26_PACKAGED_SHA256 or pkg.sha(out / ENGINE) != R26_PACKAGED_SHA256):
        raise ValueError("NATIVE_ENGINE_PROVENANCE_MISMATCH: pinned R28-FIX engine differs from R26 observation")
    print("NATIVE_ENGINE_PROVENANCE=PASS release=R26_PAUSE sha256=" + R26_PACKAGED_SHA256, flush=True)
    data = read_checked(path.absolute(), digest)
    static_arm64(data)
    if not all(marker in data for marker in (b"R26_N23_NATIVE_ATTACH_V1", b"R26_N23_INTERNAL_STATE_V1",
                                             b"SQUASHFS_R01_LOCAL_DATA_V1", b"R33_NATIVE_SQUASHFS_V1")):
        raise ValueError("Launcher lacks native attach, internal-state or SquashFS data gates")
    pkg.install_data(out, records, LAUNCHER, data)
    (out / LAUNCHER).chmod(0o755)
    receipt["files"][LAUNCHER] = records[LAUNCHER]
    pkg.install_data(out, records, RECEIPT, (json.dumps(receipt, sort_keys=True, indent=2) + "\n").encode())
    for name in (LAUNCHER, RECEIPT):
        if name in registry["sha256"]:
            registry["sha256"][name] = records[name]
    return {LAUNCHER, RECEIPT}


def squashfs_panels():
    """Only R33 presentation additions; do not rebuild unrelated assets."""
    import zlib
    from arcade_progress import MESSAGES, CANCEL_HINT, dimensions
    from native_i18n import ASSET_LANGUAGES, translator
    for width, height in ((1280, 720), (1920, 1080)):
        w, h = dimensions(width, height)
        for language in sorted(ASSET_LANGUAGES):
            translate = translator(language)
            for phase in ("USB_REQUIRED", "SQUASHFS_PREPARING", "EXECUTION_FAILED", "RECOVERY_FAILED"):
                panel = pkg.Image.new("RGBA", (w, h), (0, 0, 0, 255))
                draw = pkg.ImageDraw.Draw(panel)
                font = pkg.ImageFont.load_default(size=h // 7)
                label = translate(MESSAGES[phase])
                if draw.textlength(label, font=font) > w * 9 // 10:
                    raise ValueError("R33 panel text too long")
                draw.text((w // 2, h // 2), label, font=font, fill="white", anchor="mm")
                if phase == "SQUASHFS_PREPARING":
                    draw.text((w // 2, h * 9 // 10), translate(CANCEL_HINT),
                              font=pkg.ImageFont.load_default(size=h // 12), fill="#aaaaaa", anchor="mm")
                name = f"arcade-{phase}-{width}x{height}.bgra"
                raw = panel.tobytes("raw", "BGRA")
                if language == "es":
                    yield "resources/" + name, raw
                else:
                    yield f"resources/locale/{language}/{name}.z", zlib.compress(raw, 6)


def repackage(base, output, arch, frontend_build, es_source, theme_zip, *, native_launcher=None, native_launcher_sha256=None):
    if (native_launcher is None) != (native_launcher_sha256 is None) or (native_launcher is not None and arch != "ng"):
        raise ValueError("NG launcher and SHA256 must be supplied together")
    version, digest = BASES[arch]
    if pkg.sha(base) != digest:
        raise ValueError("Base ZIP does not match preserved build evidence")
    frontend = pkg.frontend_bytes(frontend_build, arch)
    if not all(token in frontend for token in (b"r29-enqueue", b"r29-hold", b"MASQELEC_R29_GENERATION", b"DOWNLOAD PILOT NOT ENABLED", b"masqelec-menu/", b"KodiELEC Gaming", b"MASQELEC_RETRO_MUSIC", b"masqelec.backgroundSong")):
        raise ValueError("Frontend lacks R29/R34 controls")
    locales = pkg.frontend_locales(es_source)
    locales.pop(pkg.ES_MESSAGES)  # retain target's working private libc locale
    theme = iconic_theme_final.addon_assets(theme_zip, THEME_SHA)
    output.mkdir(parents=True, exist_ok=False)
    out = output / ROOT
    out.mkdir(mode=0o755)
    with ZipFile(base) as archive:
        seen = set()
        for member in archive.infolist():
            name = Path(member.filename)
            mode = member.external_attr >> 16
            if (name.is_absolute() or ".." in name.parts or name.as_posix() != member.filename
                    or len(name.parts) < 2 or name.parts[0] != ROOT or member.filename in seen
                    or not stat.S_ISREG(mode) or stat.S_IMODE(mode) not in {0o644, 0o755}):
                raise ValueError("Unexpected base ZIP member: " + member.filename)
            seen.add(member.filename)
            target = output / name
            target.parent.mkdir(parents=True, exist_ok=True)
            with target.open("xb") as stream, archive.open(member) as original:
                while data := original.read(1024 * 1024):
                    stream.write(data)
            target.chmod(stat.S_IMODE(mode))
    records = pkg.read_manifest(out)
    pkg.verify_tree(out, records)
    if (XML.parse(out / "addon.xml").getroot().get("version") != version
            or (out / "platform.txt").read_text().strip() != {"ng": "Amlogic-ng.arm", "ne": "Amlogic-ne.aarch64"}[arch]):
        raise ValueError("Wrong base version or platform")
    original = records.copy()
    original_modes = {name: stat.S_IMODE((out / name).stat().st_mode) for name in records}
    registry = json.loads((out / "engines.json").read_bytes())
    original_engines = registry["sha256"].copy()
    if any(records.get(name) != h for name, h in original_engines.items()):
        raise ValueError("Base engine registry mismatch")
    if pkg.ES_MESSAGES not in records:
        raise ValueError("Base private message locale missing")
    changed = {"bin/emulationstation", "engines.json"}
    for name in tuple(records):
        if name.startswith("bin/themes/") or (arch == "ne" and name in pkg.NG_ONLY):
            if name in original_engines:
                raise ValueError("Cannot remove authenticated engine")
            (out / name).unlink()
            del records[name]
            changed.add(name)
    for name, data, mode in source_files(arch):
        if name in original_engines:
            if records[name] != hashlib.sha256(data).hexdigest():
                raise ValueError("Canonical source would alter an authenticated engine: " + name)
            continue
        if name in {"engines.json", "SHA256SUMS", "platform.txt"}:
            raise ValueError("Reserved source path")
        if name in records and (out / name).read_bytes().startswith(b"\x7fELF"):
            raise ValueError("Cannot overlay existing executable: " + name)
        pkg.install_data(out, records, name, data)
        (out / name).chmod(original_modes.get(name, mode))
        changed.add(name)
    pkg.install_data(out, records, "bin/emulationstation", frontend)
    (out / "bin/emulationstation").chmod(0o755)
    if "bin/emulationstation" in original_engines:
        registry["sha256"]["bin/emulationstation"] = records["bin/emulationstation"]
    if native_launcher is not None:
        changed.update(replace_native_launcher(out, records, registry, arch, native_launcher, native_launcher_sha256))
        for name, data in squashfs_panels():
            pkg.install_data(out, records, name, data)
            (out / name).chmod(0o644)
            changed.add(name)
    pkg.install_data(out, records, "engines.json", (json.dumps(registry, sort_keys=True) + "\n").encode())
    for name, data in (*locales.items(), *theme.items()):
        if name in original_engines:
            raise ValueError("Presentation collides with engine")
        pkg.install_data(out, records, name, data)
        (out / name).chmod(0o644)
        changed.add(name)
    if any(records.get(name) != h for name, h in original.items() if name not in changed):
        raise ValueError("Unrelated base content changed")
    if any(records.get(name) != h for name, h in registry["sha256"].items()):
        raise ValueError("Final engine registry mismatch")
    if native_launcher is not None:
        from native_runtime import ENGINE
        from native_registry import R26_PACKAGED_SHA256
        if original.get(ENGINE) != R26_PACKAGED_SHA256 or records.get(ENGINE) != original[ENGINE]:
            raise ValueError("Native engine changed during repack")
    if XML.parse(out / "addon.xml").getroot().get("version") != VERSION:
        raise ValueError("Wrong candidate version")
    iconic_theme_final.verify_records(records, theme)
    (out / "SHA256SUMS").write_text("".join(f"{h}  {n}\n" for n,h in sorted(records.items())), encoding="ascii")
    pkg.verify_tree(out, records)
    pkg.pack(out, records)
    iconic_theme_final.verify_package(output / f"{ROOT}-{VERSION}.zip", theme)
    print(f"R29_{arch.upper()}_CANDIDATE=PASS")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("arch", choices=BASES)
    parser.add_argument("base", type=Path)
    parser.add_argument("output", type=Path)
    parser.add_argument("--frontend-build", required=True, type=Path)
    parser.add_argument("--es-source", required=True, type=Path)
    parser.add_argument("--iconic-theme", required=True, type=Path)
    parser.add_argument("--native-launcher", type=Path)
    parser.add_argument("--native-launcher-sha256")
    args = parser.parse_args()
    repackage(args.base, args.output, args.arch, args.frontend_build, args.es_source, args.iconic_theme,
              native_launcher=args.native_launcher, native_launcher_sha256=args.native_launcher_sha256)


if __name__ == "__main__":
    main()
