"""Compile the actual standalone state machine from the checked-in RA patch."""
from pathlib import Path
import tempfile
import hashlib
import json
from types import SimpleNamespace
import shutil
import subprocess
import unittest

from pause_menu_assets import assets, BYTES, LABELS, HEIGHT, WIDTH
from native_i18n import ASSET_LANGUAGES

ROOT = Path(__file__).resolve().parents[1]
PATCH = ROOT / "tools/src/retroarch-r23.patch"


def header_from_patch():
    text = PATCH.read_text().split("diff --git a/masqelec_pause.h b/masqelec_pause.h\n", 1)[1]
    return "\n".join(line[1:] for line in text.split("diff --git ", 1)[0].splitlines()
                     if line.startswith("+") and not line.startswith("+++")) + "\n"


HARNESS = r"""
#include <assert.h>
#include <limits.h>
#include "masqelec_pause.h"
static uint8_t atlas[MQ_ATLAS_BYTES];
static uint32_t frame[MQ_WIDTH * MQ_HEIGHT];
static enum mq_action key(mq_menu *m, unsigned button)
{
    enum mq_action action = mq_step(m, button);
    if (action == MQ_NONE)
        mq_step(m, 0);
    return action;
}
int main(void)
{
    mq_menu m;
    mq_open(&m, true, MQ_GUIDE);
    assert(m.active && m.row == 0 && m.gate && mq_count(&m) == 6);
    assert(mq_step(&m, MQ_GUIDE | MQ_OK) == MQ_NONE);
    assert(mq_step(&m, MQ_GUIDE) == MQ_NONE);
    assert(mq_step(&m, 0) == MQ_NONE && !m.gate);
    assert(key(&m, MQ_DOWN) == MQ_NONE && mq_row_label(&m) == MQ_SLOT);
    assert(key(&m, MQ_RIGHT) == MQ_SLOT_NEXT);
    mq_step(&m, 0);
    assert(key(&m, MQ_LEFT) == MQ_SLOT_PREV);
    mq_step(&m, 0);
    assert(key(&m, MQ_DOWN) == MQ_NONE && mq_row_label(&m) == MQ_SAVE);
    assert(key(&m, MQ_OK) == MQ_NONE && m.confirm && !m.confirm_yes);
    assert(key(&m, MQ_OK) == MQ_NONE && !m.confirm); /* cancel default */
    assert(key(&m, MQ_OK) == MQ_NONE && m.confirm);
    assert(key(&m, MQ_UP) == MQ_NONE && m.confirm_yes);
    assert(key(&m, MQ_OK) == MQ_DO_SAVE);
    for (unsigned i = 0; i < 6; ++i) {
        m.row = i;
        m.confirm = false;
        mq_render(&m, frame, atlas, INT_MIN);
        m.confirm = true;
        mq_render(&m, frame, atlas, INT_MAX);
    }
    mq_open(&m, false, MQ_GUIDE);
    assert(mq_count(&m) == 3 && mq_row_label(&m) == MQ_RESUME);
    mq_step(&m, 0);
    assert(key(&m, MQ_UP) == MQ_NONE && mq_row_label(&m) == MQ_EXIT);
    assert(key(&m, MQ_OK) == MQ_NONE && m.confirm && !m.confirm_yes);
    assert(key(&m, MQ_BACK) == MQ_NONE && !m.confirm);
    assert(key(&m, MQ_OK) == MQ_NONE && m.confirm);
    assert(key(&m, MQ_DOWN) == MQ_NONE && m.confirm_yes);
    assert(key(&m, MQ_OK) == MQ_DO_EXIT);
    mq_open(&m, false, MQ_GUIDE);
    mq_step(&m, 0);
    assert(mq_step(&m, MQ_GUIDE) == MQ_NONE && m.closing);
    assert(mq_step(&m, MQ_GUIDE) == MQ_NONE);
    assert(mq_step(&m, 0) == MQ_CLOSE);
    return 0;
}
"""


class PauseTest(unittest.TestCase):
    def test_atlas_abi_and_locales(self):
        items = dict(assets())
        self.assertEqual(set(items), {
            f"resources/locale/{lang}/pause-menu.mask" for lang in ASSET_LANGUAGES})
        for data in items.values():
            self.assertEqual(len(data), BYTES)
            for i in range(len(LABELS)):
                self.assertTrue(any(data[i*WIDTH*HEIGHT:(i+1)*WIDTH*HEIGHT]))
        self.assertNotEqual(items["resources/locale/es/pause-menu.mask"],
                            items["resources/locale/en/pause-menu.mask"])

    @unittest.skipUnless(shutil.which("cc"), "Native C compiler unavailable")
    def test_real_state_machine_and_renderer(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            (root / "masqelec_pause.h").write_text(header_from_patch())
            (root / "test.c").write_text(HARNESS)
            binary = root / "test"
            subprocess.run(["cc", "-std=c99", "-Wall", "-Wextra", "-Werror",
                            "-fsanitize=undefined", "-fno-sanitize-recover=all",
                            str(root / "test.c"), "-o", str(binary)], check=True)
            subprocess.run([str(binary)], check=True)

    def test_dispatcher_verified_asset_and_dedicated_hotkey(self):
        from dispatcher import retroarch
        from test_r23_controller_menu import config, GUID
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            home = root / "home"
            home.mkdir(mode=0o700)
            workspace = home / "game"
            workspace.mkdir(mode=0o700)
            es = home / ".emulationstation"
            es.mkdir(mode=0o700)
            (es / "es_input.cfg").write_bytes(config())
            settings = es / "es_settings.cfg"
            settings.write_text('<config><string name="ThemeSet" value="example"/></config>')
            settings.chmod(0o600)
            theme = root / "bin/themes/example"
            theme.mkdir(parents=True, mode=0o700)
            theme_xml = theme / "theme.xml"
            theme_xml.write_text(
                '<theme><view name="menu"><menuBackground name="menubg">'
                '<color>112233</color><path>bg.png</path></menuBackground><menuText name="menutext">'
                '<selectorColor>eeeeee</selectorColor><selectedColor>000000</selectedColor>'
                '</menuText></view></theme>')
            theme_xml.chmod(0o600)
            from PIL import Image
            bg = theme / "bg.png"
            Image.new("RGBA", (8, 8), (51, 102, 153, 255)).save(bg)
            bg.chmod(0o600)
            staged = []
            name = "resources/locale/es/pause-menu.mask"
            atlas = root / name
            from package import install_pause_assets, install_data
            manifest = {}
            registry = {"sha256": {}}
            install_pause_assets(root, manifest, registry)
            install_data(root, manifest, "engines.json", json.dumps(registry).encode())
            records = json.loads((root / "engines.json").read_bytes())["sha256"]
            self.assertEqual(set(records), set(dict(assets())))
            for asset, digest in records.items():
                self.assertEqual(digest, manifest[asset])
                self.assertEqual(digest, hashlib.sha256((root / asset).read_bytes()).hexdigest())
            with self.assertRaises(ValueError):
                install_pause_assets(root, manifest, registry)
            def capture(command, **kwargs):
                env = kwargs["env"]
                self.assertEqual(env["MASQELEC_PAUSE_ASSET"], str(atlas))
                self.assertEqual(env["MASQELEC_PAUSE_HOTKEYS"], GUID + ":10;")
                self.assertEqual(env["MASQELEC_PAUSE_PALETTE"], "112233eeeeeeffffff000000ffffff")
                from pause_theme import SKIN_ENV, SKIN_MAGIC, SKIN_BYTES
                staged.append(Path(env[SKIN_ENV]))
                data = staged[-1].read_bytes()
                self.assertEqual(len(data), SKIN_BYTES)
                self.assertEqual(data[:13], SKIN_MAGIC + b"\x01\x33\x66\x99\xff")
                self.assertNotIn("SDL_GAMECONTROLLERCONFIG", env)
                self.assertIn('input_menu_toggle_gamepad_combo = "4"',
                              Path(command[command.index("--appendconfig")+1]).read_text())
                return SimpleNamespace(returncode=0)
            self.assertEqual(retroarch(["retroarch"], None, workspace, home,
                                      {"MASQELEC_PAUSE_ASSET": "/foreign",
                                       "MASQELEC_PAUSE_PALETTE": "foreign",
                                       "MASQELEC_PAUSE_SKIN": "/foreign",
                                       "SDL_GAMECONTROLLERCONFIG": "foreign"},
                                      "snes9x", {}, capture,
                                      asset_root=root, asset_records=records), 0)
            self.assertTrue(staged and all(not p.exists() for p in staged))
            atlas.write_bytes(b"corrupt")
            with self.assertRaises(ValueError):
                retroarch(["retroarch"], None, workspace, home, {}, "snes9x", {}, capture,
                          asset_root=root, asset_records=records)
