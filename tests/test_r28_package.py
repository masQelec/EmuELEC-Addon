"""Presentation-only R28 packaging using small synthetic, authenticated ZIPs."""
from contextlib import ExitStack
from io import BytesIO
import importlib.util
import json
from pathlib import Path
import stat
import struct
import tempfile
import unittest
from unittest.mock import patch
from zipfile import ZipFile

import package as pkg
import iconic_theme

ROOT = Path(__file__).resolve().parents[1]
spec = importlib.util.spec_from_file_location("r28_package", ROOT / "tools/repackage-r28.py")
r28 = importlib.util.module_from_spec(spec)
spec.loader.exec_module(r28)


def mo(translations):
    pairs = sorted((k.encode(), v.encode()) for k, v in {
        "": "Content-Type: text/plain; charset=UTF-8\n", **translations}.items())
    count = len(pairs)
    offset = 28 + count * 16
    records, payload = [], bytearray()
    for col in (0, 1):
        for pair in pairs:
            raw = pair[col]
            records.extend((len(raw), offset + len(payload)))
            payload.extend(raw + b"\0")
    return (struct.pack("<7I", 0x950412de, 0, count, 28, 28 + count * 8, 0, 0)
            + struct.pack(f"<{count * 4}I", *records) + payload)


SPANISH = {"MAIN MENU": "MENÚ PRINCIPAL", "QUIT": "SALIR",
           "RETURN TO KODI?": "¿VOLVER A KODI?", "EMUELEC SETTINGS": "AJUSTES DE EMUELEC"}


class SpanishSupplement(unittest.TestCase):
    def test_upstream_multiline_msgid_is_not_duplicated(self):
        upstream = b'msgid ""\n"RETURN TO "\n"KODI?"\nmsgstr "existing"\n'
        result = pkg.supplement_spanish_po(upstream)
        self.assertIn(upstream, result)
        self.assertNotIn(b'msgid "RETURN TO KODI?"', result)
        self.assertIn(b'msgid "EMUELEC SETTINGS"', result)


class R28Package(unittest.TestCase):
    def setUp(self):
        self.work = tempfile.TemporaryDirectory()
        self.addCleanup(self.work.cleanup)
        self.folder = Path(self.work.name)
        self.base = self.folder / r28.ROOT
        self.base.mkdir()
        self.records = {}
        self.theme = r28.THEME_PREFIX + "theme.xml"
        for name, data in {
            "addon.xml": b'<addon version="1.0.33"/>', "changelog.txt": b"old",
            "bin/emulationstation": b"old ES", "bin/retroarch": b"original RA",
            "runtime/seccomp-launch": b"original sandbox", "cores/game.so": b"original core",
            self.theme: b"<theme/>", pkg.ES_MO: b"old locale",
            pkg.ES_MESSAGES: b"original libc locale", "runtime/frontend.sh": b"original shell",
        }.items():
            pkg.install_data(self.base, self.records, name, data)
            (self.base / name).chmod(0o644)
        for name in ("bin/emulationstation", "bin/retroarch", "runtime/seccomp-launch", "runtime/frontend.sh"):
            (self.base / name).chmod(0o755)
        self.registry = {"sha256": {name: self.records[name] for name in
                                    ("bin/emulationstation", "bin/retroarch", "cores/game.so")}}
        pkg.install_data(self.base, self.records, "engines.json", json.dumps(self.registry).encode())
        (self.base / "engines.json").chmod(0o644)
        (self.base / "SHA256SUMS").write_text("".join(f"{h}  {n}\n" for n,h in sorted(self.records.items())))
        (self.base / "SHA256SUMS").chmod(0o644)
        pkg.pack(self.base, self.records)
        self.archive = self.folder / (r28.ROOT + "-1.0.33.zip")
        self.addon = self.folder / "src"
        self.addon.mkdir()
        (self.addon / "addon.xml").write_text('<addon version="1.0.35"/>')
        (self.addon / "changelog.txt").write_text("new changelog")
        self.locales = {pkg.ES_MO: mo(SPANISH), pkg.ES_MESSAGES: b"host libc locale",
                        "bin/locale/lang/fr_FR/LC_MESSAGES/emulationstation2.mo": mo({})}
        self.assets = {self.theme: b"<theme><variables/></theme>",
                       r28.THEME_PREFIX + "_inc/logos/es/auto-allgames.webp": b"logo"}
        self.output = self.folder / "result"

    def run_package(self, *, digest=None):
        with ExitStack() as stack:
            for obj, attr, value in ((r28, "BASE_SHA", digest or pkg.sha(self.archive)),
                                     (pkg, "ADDON", self.addon),
                                     (pkg, "frontend_bytes", b"new ES"),
                                     (pkg, "frontend_locales", dict(self.locales)),
                                     (iconic_theme, "assets", list(self.assets.items()))):
                stack.enter_context(patch.object(obj, attr, return_value=value)
                                    if callable(getattr(obj, attr)) else patch.object(obj, attr, value))
            r28.repackage(self.archive, self.output, self.folder, self.folder, self.folder)

    def test_only_presentation_changes(self):
        self.run_package()
        out = self.output / r28.ROOT
        records = pkg.read_manifest(out)
        pkg.verify_tree(out, records)
        self.assertEqual((out / pkg.ES_MESSAGES).read_bytes(), b"original libc locale")
        self.assertEqual((out / pkg.ES_MO).read_bytes(), mo(SPANISH))
        for name in ("bin/retroarch", "runtime/seccomp-launch", "cores/game.so",
                     "runtime/frontend.sh", pkg.ES_MESSAGES):
            self.assertEqual(records[name], self.records[name])
            self.assertEqual(stat.S_IMODE((out / name).stat().st_mode),
                             stat.S_IMODE((self.base / name).stat().st_mode))
        self.assertEqual((out / "bin/emulationstation").read_bytes(), b"new ES")
        expected = self.registry["sha256"].copy()
        expected["bin/emulationstation"] = records["bin/emulationstation"]
        self.assertEqual(json.loads((out / "engines.json").read_bytes())["sha256"], expected)
        for name, data in self.assets.items():
            self.assertEqual((out / name).read_bytes(), data)
        with ZipFile(self.output / (r28.ROOT + "-1.0.35.zip")) as result:
            self.assertIsNone(result.testzip())

    def test_unaccredited_base_refused(self):
        with self.assertRaisesRegex(ValueError, "Unaccredited"):
            self.run_package(digest="0" * 64)
        self.assertFalse(self.output.exists())

    def test_untranslated_return_refused(self):
        self.locales[pkg.ES_MO] = mo({"MAIN MENU": "MENÚ PRINCIPAL", "QUIT": "SALIR"})
        with self.assertRaisesRegex(ValueError, "RETURN TO KODI"):
            self.run_package()
        self.assertFalse(self.output.exists())

    def test_non_presentation_overlay_refused(self):
        self.assets["bin/retroarch"] = b"wrong"
        with self.assertRaisesRegex(ValueError, "presentation assets"):
            self.run_package()
        self.assertFalse(self.output.exists())

    def test_path_escape_refused(self):
        self.assets[r28.THEME_PREFIX + "../../retroarch"] = b"wrong"
        with self.assertRaisesRegex(ValueError, "overlay path"):
            self.run_package()
        self.assertFalse(self.output.exists())
