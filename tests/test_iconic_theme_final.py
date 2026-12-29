import hashlib
from pathlib import Path
import stat
import tempfile
import unittest
from zipfile import ZipFile, ZipInfo

import iconic_theme_final as final


class FinalIconic(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.archive = Path(self.temp.name) / "theme.zip"
        self.data = {
            "theme.xml": b'\xef\xbb\xbf<theme>\r\n<!-- original -->\r\n</theme>\r\n',
            "_inc/metadata/nes.xml": '<theme><variables><systemDescription>Descripción propia.</systemDescription></variables></theme>'.encode(),
            "_inc/logos/auto-favorites.webp": b"original image bytes",
            "nes/theme.xml": b"<theme/>",
        }

    def write(self, data=None, wrapper="original/"):
        with ZipFile(self.archive, "w") as archive:
            for name, payload in (self.data if data is None else data).items():
                archive.writestr(wrapper + name, payload)
        return hashlib.sha256(self.archive.read_bytes()).hexdigest()

    def test_exact_bytes_and_no_generated_assets(self):
        digest = self.write()
        result = final.assets(self.archive, digest)
        self.assertEqual(result, {final.PREFIX + n: b for n, b in self.data.items()})
        self.assertEqual(final.assets(self.archive, self.write(wrapper="")),
                         result)

    def test_addon_only_removes_system_overlay_not_translation_or_game_overlay(self):
        background = b"""<theme>
    <view name="system">
        <image name="background-art-overlay" extra="true">
            <path>foreground.webp</path>
        </image>
    </view>
    <view name="basic, detailed, grid">
        <image name="background-art-overlay" extra="true"><path>dark.webp</path></image>
    </view>
</theme>"""
        digest = self.write({**self.data, "_inc/ui-components/background.xml": background})
        original = final.assets(self.archive, digest)
        amended = final.addon_assets(self.archive, digest)
        key = final.PREFIX + "_inc/ui-components/background.xml"
        self.assertEqual({k for k in original if original[k] != amended[k]}, {key})
        self.assertNotIn(b"foreground.webp", amended[key])
        self.assertIn(b"dark.webp", amended[key])
        self.assertEqual(original[key], background)

    def test_pin_required_and_legacy_refused(self):
        digest = self.write()
        for pin in (None, "", "0" * 64, final.LEGACY_SHA256):
            with self.subTest(pin=pin), self.assertRaises(ValueError):
                final.assets(self.archive, pin)
        self.assertTrue(final.assets(self.archive, digest.upper()))

    def test_bad_paths_and_multiple_roots(self):
        for name in ("../escape", "/escape", "a//b", "a/./b", "a\\b",
                     "C:drive", "theme.xml/child", "outside\nfile"):
            with self.subTest(name=name), self.assertRaises(ValueError):
                final.assets(self.archive, self.write({**self.data, name: b"bad"}))
        with self.assertRaises(ValueError):
            final.assets(self.archive, self.write({"one/theme.xml": b"<theme/>",
                                                  "two/theme.xml": b"<theme/>"}, ""))

    def test_bad_xml(self):
        with self.assertRaises(ValueError):
            final.assets(self.archive, self.write({**self.data, "bad.xml": b"<theme>"}))

    def test_symlink(self):
        self.write()
        member = ZipInfo("original/link")
        member.create_system = 3
        member.external_attr = (stat.S_IFLNK | 0o777) << 16
        with ZipFile(self.archive, "a") as archive:
            archive.writestr(member, "theme.xml")
        with self.assertRaises(ValueError):
            final.assets(self.archive, hashlib.sha256(self.archive.read_bytes()).hexdigest())

    def test_duplicate(self):
        self.write()
        with self.assertWarns(UserWarning):
            with ZipFile(self.archive, "a") as archive:
                archive.writestr("original/theme.xml", "<theme/>")
        with self.assertRaises(ValueError):
            final.assets(self.archive, hashlib.sha256(self.archive.read_bytes()).hexdigest())

    def test_package_exact_and_stale_rejected(self):
        theme = final.assets(self.archive, self.write())
        output = Path(self.temp.name) / "addon.zip"
        def package(data):
            with ZipFile(output, "w") as archive:
                archive.writestr("script.emuelec.masqelec/bin/retroarch", b"unchanged")
                for name, payload in data.items():
                    archive.writestr("script.emuelec.masqelec/" + name, payload)
        package(theme)
        self.assertEqual(final.verify_package(output, theme), len(theme))
        for bad in ({**theme, final.PREFIX + "old.xml": b"<theme/>"},
                    {**theme, final.PREFIX + "theme.xml": b"<theme/>"},
                    {n: b for n, b in theme.items() if not n.endswith(".webp")}):
            package(bad)
            with self.assertRaises(ValueError):
                final.verify_package(output, theme)


if __name__ == "__main__":
    unittest.main()
