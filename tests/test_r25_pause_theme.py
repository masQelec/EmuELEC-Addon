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
