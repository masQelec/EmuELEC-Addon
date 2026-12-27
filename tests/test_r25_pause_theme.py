"""Exercise the selected ES palette, hostile themes and the real RA renderer."""
from pathlib import Path
import os
import subprocess
import tempfile
import unittest

from pause_theme import (ENV, MAX_XML, selected_palette, contrast, Palette, bgra,
                         tint_panel)
from arcade_progress import centered_frame, panel_frame
from test_independent_pause import header_from_patch


MENU = """<theme><view name="menu">
<menuBackground name="menubg"><color>efefefff</color></menuBackground>
<menuText name="menutext"><color>101010</color><selectorColor>001177</selectorColor>
<selectedColor>ffffff</selectedColor></menuText>
<menuTitle name="menutitle"><color>223344</color></menuTitle>
</view></theme>"""


class ThemeTest(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        base = Path(self.temp.name)
        self.home = base / "home"
        self.home.mkdir(mode=0o700)
        self.profile = self.home / ".emulationstation"
        self.profile.mkdir(mode=0o700)
        self.root = base / "package"
        self.theme = self.root / "bin/themes/example"
        self.theme.mkdir(parents=True, mode=0o755)
        self.write(self.theme / "theme.xml", MENU)
        self.settings("example")

    def write(self, path, value):
        path.write_text(value)
        path.chmod(0o600)

    def settings(self, name, extra=""):
        self.write(self.profile / "es_settings.cfg",
                   f'<config><string name="ThemeSet" value="{name}"/>{extra}</config>')

    def palette(self):
        return selected_palette(self.home, self.root)

    def test_selected_theme_not_forced(self):
        self.assertEqual(self.palette(), Palette(0xefefef, 0x001177, 0x101010, 0xffffff, 0x223344))
        other = self.theme.parent / "another"
        other.mkdir(mode=0o700)
        self.write(other / "theme.xml", MENU.replace("efefefff", "111111ff"))
        self.settings("another")
        p = self.palette()
        self.assertEqual(p.panel, 0x111111)
        self.assertGreaterEqual(contrast(p.text, p.panel), 4.5)
        self.assertGreaterEqual(contrast(p.selected, p.focus), 4.5)

    def test_variant_and_nested_include_reloaded(self):
        self.write(self.theme / "theme.xml", """<theme>
          <include>base.xml</include>
          <include subset="colorset" name="dark">dark.xml</include>
          <include subset="colorset" name="light">light.xml</include>
          <include subset="unknown" name="x">missing.xml</include>
          </theme>""")
        self.write(self.theme / "base.xml", MENU)
        self.write(self.theme / "dark.xml", MENU.replace("efefefff", "111111ff"))
        self.write(self.theme / "light.xml", MENU.replace("efefefff", "ccccccff"))
        self.settings("example", '<string name="ThemeColorSet" value="dark"/>')
        self.assertEqual(self.palette().panel, 0x111111)
        self.settings("example", '<string name="ThemeColorSet" value="light"/>')
        self.assertEqual(self.palette().panel, 0xcccccc)
        self.write(self.theme / "light.xml", MENU.replace("efefefff", "ddddddff"))
        self.assertEqual(self.palette().panel, 0xdddddd)

    def test_unsafe_theme_is_nonfatal(self):
        for xml in ('<theme><include>../../foreign.xml</include></theme>',
                    '<theme><include>/etc/passwd</include></theme>',
                    '<theme><include>theme.xml</include></theme>',
                    '<!DOCTYPE theme [<!ENTITY x "test">]><theme>&x;</theme>',
                    '<theme>' + ' ' * MAX_XML + '</theme>',
                    '<theme><view name="basic"><menuText><color>ffffff</color></menuText></view></theme>'):
            with self.subTest(xml=xml[:100]):
                self.write(self.theme / "theme.xml", xml)
                self.assertIsNone(self.palette())
        self.write(self.theme / "theme.xml", '<theme><include>linked.xml</include></theme>')
        (self.theme / "linked.xml").symlink_to("/etc/passwd")
        self.assertIsNone(self.palette())

    def test_roots_and_permissions(self):
        self.write(self.profile / "emulationstation.ini", "system.themes=/tmp\n")
        self.assertIsNone(self.palette())
        self.write(self.profile / "emulationstation.ini", f"system.themes={self.root}/bin/themes\n")
        self.assertIsNotNone(self.palette())
        (self.theme / "theme.xml").chmod(0o666)
        self.assertIsNone(self.palette())
        self.settings("../example")
        self.assertIsNone(self.palette())

    def test_transition_opaque_and_colorized(self):
        p = self.palette()
        image = b"\x00\x00\x00\xff\xff\xff\xff\xff"
        self.assertEqual(tint_panel(image, p), bgra(p.panel) + bgra(p.text))
        width, height = 16, 16
        panel = panel_frame(b"\0\0\0\xff" * (width * (height//4)), width, height//4, None, p)
        self.assertEqual(centered_frame(panel, width, height, p), bgra(p.panel) * width * height)

    def test_env_encoding(self):
        self.assertEqual(self.palette().encode(), "efefef001177101010ffffff223344")


class RendererTest(unittest.TestCase):
    def test_real_c_renderer_colors_and_invalid_env(self):
        import shutil
        if not shutil.which("cc"):
            self.skipTest("C compiler unavailable")
        with tempfile.TemporaryDirectory() as work:
            root = Path(work)
            (root / "masqelec_pause.h").write_text(header_from_patch())
            (root / "test.c").write_text(r"""
#include <assert.h>
#include "masqelec_pause.h"
static uint8_t atlas[MQ_ATLAS_BYTES];
static uint32_t frame[MQ_WIDTH * MQ_HEIGHT];
int main(int argc, char **argv)
{
    mq_menu menu;
    mq_open(&menu, false, 0);
    mq_step(&menu, 0);
    atlas[MQ_PAUSE * MQ_LABEL_W * MQ_LABEL_H] = 255;
    atlas[MQ_RESUME * MQ_LABEL_W * MQ_LABEL_H] = 255;
    mq_render(&menu, frame, atlas, 0);
    assert(argc == 2);
    if (argv[1][0] == '1') {
        assert(frame[30 * MQ_WIDTH + 112] == 0xffefefefu);
        assert(frame[81 * MQ_WIDTH + 124] == 0xff001177u);
        assert(frame[32 * MQ_WIDTH + 132] == 0xff223344u);
        assert(frame[83 * MQ_WIDTH + 132] == 0xffffffffu);
    } else {
        assert(frame[30 * MQ_WIDTH + 112] == 0xff172332u);
    }
    return 0;
}
""")
            binary = root / "test"
            subprocess.run(["cc", "-std=c99", "-Wall", "-Wextra", "-Werror",
                            str(root / "test.c"), "-o", str(binary)], check=True)
            for value, expected in (("efefef001177101010ffffff223344", "1"),
                                    ("not-a-palette", "0"), ("z"*30, "0")):
                subprocess.run([str(binary), expected], env={**os.environ, ENV: value}, check=True)


class RasterThemeTest(unittest.TestCase):
    setUp = ThemeTest.setUp
    write = ThemeTest.write
    settings = ThemeTest.settings
    def test_theme_raster_and_font(self):
        from contextlib import ExitStack
        from pause_theme import (selected_theme, skin_bytes, prepare_assets, SKIN_ENV,
                                 SKIN_BYTES, SKIN_MAGIC, PANEL_W, PANEL_H, ICON_SIZE,
                                 LABELS, themed_atlas)
        from PIL import Image, ImageFont
        import shutil
        self.write(self.theme / "theme.xml", '<theme><include>layout/menu.xml</include></theme>')
        layout = self.theme / "layout"
        layout.mkdir(mode=0o700)
        self.write(layout / "menu.xml", MENU.replace(
            '<color>efefefff</color>', '<color>efefefff</color><path>../bg.png</path>')
            .replace('<color>101010</color>', '<color>101010</color><fontPath>../font.ttf</fontPath>')
            .replace('</view>', '<menuIcons name="menuicons"><iconQuit>../quit.png</iconQuit></menuIcons></view>'))
        for name, color in (("bg.png", (18, 35, 52, 255)), ("quit.png", (210, 80, 10, 255))):
            path = self.theme / name
            Image.new("RGBA", (16, 16), color).save(path)
            path.chmod(0o600)
        # Pillow resolves this system test font on common Linux CI hosts.
        try:
            font = ImageFont.truetype("DejaVuSans.ttf", 20)
        except OSError:
            font = None
        if font is not None:
            shutil.copyfile(font.path, self.theme / "font.ttf")
            (self.theme / "font.ttf").chmod(0o600)
        theme = selected_theme(self.home, self.root)
        skin = skin_bytes(theme)
        self.assertEqual(len(skin), SKIN_BYTES)
        self.assertEqual(skin[:9], SKIN_MAGIC + b"\x01")
        self.assertEqual(skin[9:13], bytes((18, 35, 52, 255)))
        icon_offset = 9 + PANEL_W * PANEL_H * 4 + 6 * ICON_SIZE**2 * 4
        pixel = icon_offset + (12 * ICON_SIZE + 12) * 4
        self.assertEqual(skin[pixel:pixel+4], bytes((210, 80, 10, 255)))
        original = bytes([1]) * (300 * 32 * len(LABELS))
        atlas = self.home / "atlas.mask"
        atlas.write_bytes(original)
        if font is not None:
            glyphs = themed_atlas(selected_theme(self.home, self.root), original, "en", self.root)
            self.assertNotEqual(glyphs, original)
            self.assertEqual(len(glyphs), len(original))
        with ExitStack() as stack:
            assets = prepare_assets(selected_theme(self.home, self.root), atlas, "en",
                                    self.root, self.home, stack)
            self.assertIn(SKIN_ENV, assets)
            self.assertTrue(Path(assets[SKIN_ENV]).is_file())
            staged = tuple(Path(p) for p in assets.values())
        self.assertTrue(all(not p.exists() for p in staged))

    def test_portable_png_without_pillow(self):
        from io import BytesIO
        from PIL import Image
        from unittest.mock import patch
        from pause_theme import portable_png, selected_theme, skin_bytes
        pixels = [(0, 0, 255, 255), (255, 0, 0, 128),
                  (0, 255, 0, 255), (10, 20, 30, 0)]
        image = Image.new("RGBA", (2, 2))
        image.putdata(pixels)
        source = BytesIO()
        image.save(source, format="PNG")
        raw = source.getvalue()
        self.assertEqual(portable_png(raw, (2, 2), cover=True),
                         b"".join(bytes(px) for px in pixels))
        self.assertIsNone(portable_png(raw[:-1], (2, 2), cover=True))
        self.assertIsNone(portable_png(raw + b"bad", (2, 2), cover=True))
        self.assertIsNone(portable_png(raw[:35] + b"bad" + raw[38:], (2, 2), cover=True))
        self.write(self.theme / "theme.xml", MENU.replace(
            '<color>efefefff</color>', '<color>efefefff</color><path>bg.png</path>'))
        bg = self.theme / "bg.png"
        bg.write_bytes(raw)
        bg.chmod(0o600)
        with patch.dict("sys.modules", {"PIL": None}):
            self.assertIsNotNone(skin_bytes(selected_theme(self.home, self.root)))

    def test_optional_codec_missing_keeps_verified_atlas(self):
        from contextlib import ExitStack
        from unittest.mock import patch
        from pause_theme import selected_theme, prepare_assets
        self.write(self.theme / "theme.xml", MENU.replace(
            '<color>efefefff</color>', '<color>efefefff</color><path>bg.png</path>'))
        atlas = self.home / "atlas.mask"
        atlas.write_bytes(bytes(300 * 32 * 20))
        with ExitStack() as stack, patch("pause_theme.themed_atlas", side_effect=ImportError):
            self.assertEqual(prepare_assets(selected_theme(self.home, self.root), atlas,
                                             "en", self.root, self.home, stack), {})

    def test_invalid_rasters_keep_palette(self):
        from pause_theme import selected_theme, skin_bytes
        self.write(self.theme / "theme.xml", MENU.replace(
            '<color>efefefff</color>', '<color>efefefff</color><path>bad.png</path>'))
        (self.theme / "bad.png").symlink_to("/etc/passwd")
        theme = selected_theme(self.home, self.root)
        self.assertIsNotNone(theme)
        self.assertIsNone(skin_bytes(theme))
        (self.theme / "bad.png").unlink()
        self.write(self.theme / "bad.png", "this is not a PNG")
        self.assertIsNone(skin_bytes(selected_theme(self.home, self.root)))


class RasterRendererTest(unittest.TestCase):
    def test_real_c_skin_and_rejected_payload(self):
        import shutil
        from pause_theme import SKIN_MAGIC, PANEL_W, PANEL_H, ICON_SIZE, LABELS, SKIN_ENV
        if not shutil.which("cc"):
            self.skipTest("C compiler unavailable")
        with tempfile.TemporaryDirectory() as work:
            root = Path(work)
            (root / "masqelec_pause.h").write_text(header_from_patch())
            (root / "test.c").write_text(r"""
#include <assert.h>
#include "masqelec_pause.h"
static uint8_t atlas[MQ_ATLAS_BYTES];
static uint32_t frame[MQ_WIDTH * MQ_HEIGHT];
int main(int argc, char **argv)
{
    mq_menu menu;
    mq_open(&menu, false, 0);
    mq_step(&menu, 0);
    mq_render(&menu, frame, atlas, 0);
    assert(argc == 2);
    if (argv[1][0] == '1') {
        assert(frame[30 * MQ_WIDTH + 112] == 0xff122334u);
        assert(frame[32 * MQ_WIDTH + 132] == 0xff172332u);
        assert(frame[173 * MQ_WIDTH + 490] == 0xffd2500au);
    } else {
        assert(frame[30 * MQ_WIDTH + 112] == 0xff172332u);
    }
    return 0;
}
""")
            binary = root / "test"
            subprocess.run(["cc", "-std=c99", "-Wall", "-Wextra", "-Werror",
                            str(root / "test.c"), "-o", str(binary)], check=True)
            data = (SKIN_MAGIC + b"\x01" + bytes((18, 35, 52, 255)) * (PANEL_W*PANEL_H)
                    + b"".join((bytes((210, 80, 10, 255)) if i == 6 else bytes(4)) * ICON_SIZE**2
                               for i in range(len(LABELS))))
            path = root / "skin"
            for payload, expected in ((data, "1"), (data[:-1], "0"),
                                      (data+b"\0", "0"), (b"BADMAGIC"+data[8:], "0")):
                path.write_bytes(payload)
                env = {**os.environ, SKIN_ENV: str(path)}
                env.pop(ENV, None)
                subprocess.run([str(binary), expected], env=env, check=True)
