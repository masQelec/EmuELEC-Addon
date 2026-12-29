"""Import a manually prepared Iconic theme without modifying any asset."""
import argparse
import hashlib
from pathlib import Path, PurePosixPath
import re
import stat
import xml.etree.ElementTree as ET
from zipfile import ZipFile

PREFIX = "bin/themes/iconic-es/"
THEMES = "bin/themes/"
# The R28 source requires generated translations. Never silently reuse it.
LEGACY_SHA256 = "02dff428ae90ed8829a28722cfb58d20f416a20d2ca5d1f6ed7e6215aa13c84e"
MAX_FILES = 10000
MAX_FILE_BYTES = 64 * 1024 * 1024
MAX_TOTAL_BYTES = 1024 * 1024 * 1024


def theme_members(archive):
    files, directories = {}, set()
    seen = set()
    entries = archive.infolist()
    if len(entries) > MAX_FILES:
        raise ValueError("Too many theme archive members")
    total = 0
    for info in entries:
        name = info.filename.rstrip("/") if info.is_dir() else info.filename
        path = PurePosixPath(name)
        kind = stat.S_IFMT(info.external_attr >> 16)
        if (not name or path.is_absolute() or path.as_posix() != name
                or ".." in path.parts or path == PurePosixPath(".")
                or "\\" in name or ":" in name or any(ord(c) < 32 or ord(c) == 127 for c in name)
                or info.orig_filename != info.filename
                or kind not in (0, stat.S_IFDIR if info.is_dir() else stat.S_IFREG)
                or path in seen or info.flag_bits & 1):
            raise ValueError(f"Unsafe or duplicate theme member: {info.filename!r}")
        seen.add(path)
        if info.is_dir():
            directories.add(path)
            continue
        total += info.file_size
        if info.file_size > MAX_FILE_BYTES or total > MAX_TOTAL_BYTES:
            raise ValueError("Theme archive exceeds size limit")
        files[path] = info
    if any(parent in files for path in seen for parent in path.parents):
        raise ValueError("Theme file/directory collision")
    roots = sorted((p.parent for p in files if p.name == "theme.xml"),
                   key=lambda p: (len(p.parts), str(p)))
    if not roots:
        raise ValueError("Missing theme.xml")
    root = roots[0]
    if any(not p.is_relative_to(root) for p in files):
        raise ValueError("Multiple roots or files outside the theme")
    if any(not p.is_relative_to(root) and not root.is_relative_to(p) for p in directories):
        raise ValueError("Unexpected directory outside theme")
    return root, files


def assets(path, expected_sha256):
    """Return exact bytes, after checking ZIP identity, paths and XML syntax."""
    if not isinstance(expected_sha256, str) or not re.fullmatch(r"[a-fA-F0-9]{64}", expected_sha256):
        raise ValueError("Explicit Iconic ZIP SHA256 required")
    expected_sha256 = expected_sha256.lower()
    if expected_sha256 == LEGACY_SHA256:
        raise ValueError("R28 original theme is not the manually translated archive")
    result = {}
    with Path(path).open("rb") as stream:
        if hashlib.file_digest(stream, "sha256").hexdigest() != expected_sha256:
            raise ValueError("Unexpected final Iconic archive digest")
        stream.seek(0)
        with ZipFile(stream) as archive:
            root, files = theme_members(archive)
            for path, info in sorted(files.items(), key=lambda pair: str(pair[0])):
                data = archive.read(info)
                if path.suffix.lower() == ".xml":
                    try:
                        parsed = ET.fromstring(data)
                        if path == root / "theme.xml" and parsed.tag != "theme":
                            raise ValueError("Invalid root theme.xml")
                    except ET.ParseError as exc:
                        raise ValueError(f"Invalid theme XML: {path}") from exc
                result[PREFIX + path.relative_to(root).as_posix()] = data
    return result


def addon_assets(path, expected_sha256):
    """Import the translated source; apply one addon-only system layer override.

    Both original background and foreground have identical position and size.
    The foreground's separate alpha edge can expose a seam over the carousel.
    Keep the intact background and all assets, omit only the duplicate layer.
    """
    result = assets(path, expected_sha256)
    name = PREFIX + "_inc/ui-components/background.xml"
    raw = result.get(name)
    if raw is None:
        raise ValueError("Missing Iconic background layout")
    start = b'    <view name="system">\n        <image name="background-art-overlay" extra="true">'
    end = b'        </image>\n    </view>'
    if raw.count(start) != 1:
        raise ValueError("Unexpected Iconic foreground layout")
    first = raw.index(start)
    last = raw.index(end, first) + len(end)
    block = raw[first:last]
    parsed = ET.fromstring(block)
    if len(parsed) != 1 or parsed[0].get("name") != "background-art-overlay":
        raise ValueError("Unexpected Iconic foreground elements")
    result[name] = raw[:first] + b"    <!-- Addon: use the intact system background without a duplicate alpha edge. -->" + raw[last:]
    ET.fromstring(result[name])
    return result


def verify_records(records, theme):
    """Reject missing, changed or stale bundled theme assets."""
    expected = {name: hashlib.sha256(data).hexdigest() for name, data in theme.items()}
    actual = {name: digest for name, digest in records.items() if name.startswith(THEMES)}
    if actual != expected:
        raise ValueError("Packaged theme differs from the verified original")
    return len(expected)


def verify_package(package, theme):
    """Read back the final Kodi ZIP without extracting or changing it."""
    prefix = "script.emuelec.masqelec/"
    with ZipFile(package) as archive:
        actual = {}
        for member in archive.infolist():
            if not member.filename.startswith(prefix + THEMES):
                continue
            name = member.filename[len(prefix):]
            if member.is_dir() or name in actual:
                raise ValueError("Unexpected packaged theme member")
            with archive.open(member) as stream:
                actual[name] = hashlib.file_digest(stream, "sha256").hexdigest()
    return verify_records(actual, theme)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("archive", type=Path)
    parser.add_argument("--sha256", required=True)
    parser.add_argument("--package", type=Path)
    parser.add_argument("--addon-layout", action="store_true", help="Verify R29-FIX system overlay correction")
    args = parser.parse_args()
    theme = (addon_assets if args.addon_layout else assets)(args.archive, args.sha256)
    print(f"ICONIC_SOURCE_SHA256={args.sha256.lower()}")
    print(f"ICONIC_ASSETS={len(theme)}")
    print(f"ICONIC_XML_VALIDATED={sum(name.lower().endswith('.xml') for name in theme)}")
    if args.package:
        verify_package(args.package, theme)
        print("ICONIC_ADDON_LAYOUT=PASS" if args.addon_layout else "ICONIC_BYTE_EXACT_PACKAGE=PASS")
    print("ICONIC_FINAL_IMPORT=PASS")


if __name__ == "__main__":
    main()
