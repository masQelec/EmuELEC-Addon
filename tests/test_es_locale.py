"""Verify the bundled Spanish catalogue and glibc message lookup."""
import hashlib
import importlib.util
from pathlib import Path
import struct
import subprocess
import unittest
from unittest.mock import patch

TOOLS = Path(__file__).resolve().parents[1] / "tools"
spec = importlib.util.spec_from_file_location("emuelec_locale_package", TOOLS / "package.py")
package = importlib.util.module_from_spec(spec)
spec.loader.exec_module(package)


def fixture_mo():
    """Small valid GNU MO file, not a replacement for the pinned catalogue."""
    pairs = [(b"", b"Content-Type: text/plain; charset=UTF-8\n"),
             (b"MAIN MENU", "MENÚ PRINCIPAL".encode()),
             (b"QUIT", b"SALIR")]
    count = len(pairs)
    offset = 28 + 16 * count
    records, payload = [], bytearray()
    for col in (0, 1):
        for pair in pairs:
            raw = pair[col]
            records.extend((len(raw), offset + len(payload)))
            payload.extend(raw + b"\0")
    return (struct.pack("<7I", 0x950412de, 0, count, 28, 28 + count * 8, 0, 0)
            + struct.pack(f"<{count * 4}I", *records) + payload)


class SpanishLocale(unittest.TestCase):
    def test_bad_catalogue_rejected_before_compilation(self):
        with patch.object(package.subprocess, "check_output", return_value=b"changed"), \
                patch.object(package.subprocess, "run") as runner:
            with self.assertRaisesRegex(ValueError, "source catalogue"):
                package.spanish_assets(Path("/fixture"))
            runner.assert_not_called()

    def test_artifacts_pass_native_gettext_lookup(self):
        po = b"fixture"
        blob = hashlib.sha1(f"blob {len(po)}\0".encode() + po).hexdigest()
        real_run = subprocess.run

        def run(args, **kw):
            if args[0] == "msgfmt":
                Path(args[2]).write_bytes(fixture_mo())
                return
            return real_run(args, **kw)

        if not Path("/usr/lib/locale/en_US.utf8/LC_MESSAGES/SYS_LC_MESSAGES").is_file():
            self.skipTest("Host unpacked en_US locale needed for native fixture")
        with patch.object(package, "ES_PO_BLOB", blob), \
                patch.object(package.subprocess, "check_output", return_value=po), \
                patch.object(package.subprocess, "run", side_effect=run):
            assets = package.spanish_assets(Path("/fixture"))
        self.assertEqual(set(assets), {package.ES_MO, package.ES_MESSAGES})
        self.assertEqual(assets[package.ES_MO], fixture_mo())
        self.assertTrue(assets[package.ES_MESSAGES])

    def test_additional_catalogs_use_pinned_commit(self):
        from tempfile import TemporaryDirectory
        real_run = subprocess.run
        pin = package.FRONTEND_SOURCE
        french = "locale/lang/fr_FR/LC_MESSAGES/emulationstation2.po"

        def get(args, **kw):
            self.assertIn(pin, " ".join(args))
            if args[3] == "ls-tree":
                return (french + "\0" + package.ES_PO + "\0").encode()
            self.assertEqual(args[-1], f"{pin}:{french}")
            return b"fixture-po"

        def compile(args, **kw):
            Path(args[2]).write_bytes(fixture_mo())

        with patch.object(package, "spanish_assets", return_value={package.ES_MO: fixture_mo()}), \
                patch.object(package.subprocess, "check_output", side_effect=get), \
                patch.object(package.subprocess, "run", side_effect=compile):
            assets = package.frontend_locales(Path("/fixture"))
        self.assertIn("bin/" + french.removesuffix(".po") + ".mo", assets)
