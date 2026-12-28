"""R21: native video preference precedence and safe transition presentation."""
from array import array
import os
from pathlib import Path
import tempfile
import unittest
from unittest.mock import Mock, patch
from xml.etree import ElementTree

from arcade_progress import Display, dimensions, panel_targets, centered_frame
from retro_preferences import native_values, launch_directives
from splash_handoff import BGRA, Fixed, GET_VARIABLE, GET_FIXED, UNBLANK, viewport
from dispatcher import run_retroarch

ROOT = Path(__file__).resolve().parents[1]
TOKEN = "a" * 64
OTHER = "b" * 64


class VideoSettings(unittest.TestCase):
    def test_exact_native_scope_and_inheritance(self):
        with tempfile.TemporaryDirectory() as tmp:
            home = Path(tmp)
            conf = home / "prototype.conf"
            conf.write_text(f'''global.ratio=4/3
global.vsync=0
global.smooth=1
gba.ratio=core
gba.smooth=auto
gba["{TOKEN}.game"].ratio=full
gba["{TOKEN}.game"].vsync=1
gba["{TOKEN}.game"].smooth=invalid
gba["{OTHER}.game"].ratio=16/9
nes.ratio=16/9
gba["{TOKEN}.game"].savefile_directory=/tmp
''')
            conf.chmod(0o600)
            before = conf.read_bytes()
            self.assertEqual(native_values(home, "gba", TOKEN),
                             {"ratio": "full", "vsync": "1", "smooth": "1"})
            self.assertEqual(native_values(home, "gba", OTHER),
                             {"ratio": "16/9", "vsync": "0", "smooth": "1"})
            self.assertEqual(native_values(home, "nes", TOKEN),
                             {"ratio": "16/9", "vsync": "0", "smooth": "1"})
            self.assertEqual(conf.read_bytes(), before)

    def test_native_config_does_not_follow_links_or_arbitrary_keys(self):
        with tempfile.TemporaryDirectory() as tmp:
            home = Path(tmp)
            self.assertEqual(native_values(home, "gba", TOKEN), {})
            (home / "elsewhere").write_text("global.ratio=core")
            (home / "prototype.conf").symlink_to(home / "elsewhere")
            with self.assertRaises(OSError):
                native_values(home, "gba", TOKEN)
            for system, token in (("../gba", TOKEN), ("gba", "x"), ("gba", TOKEN + '"]')):
                with self.assertRaises(ValueError):
                    native_values(home, system, token)

    def test_native_config_rejects_group_writable_file(self):
        with tempfile.TemporaryDirectory() as tmp:
            home = Path(tmp)
            conf = home / "prototype.conf"
            conf.write_text("global.ratio=4/3\n")
            conf.chmod(0o664)
            with self.assertRaisesRegex(ValueError, "Unsafe native video preferences"):
                native_values(home, "gba", TOKEN)
            conf.chmod(0o644)
            self.assertEqual(native_values(home, "gba", TOKEN), {"ratio": "4/3"})

    def test_defaults_and_legacy_preferences(self):
        defaults = launch_directives({}, {})
        self.assertIn('video_force_aspect = "false"', defaults)
        self.assertIn('video_fullscreen = "true"', defaults)
        self.assertIn('video_vsync = "true"', defaults)
        self.assertIn('video_scale_integer = "false"', defaults)
        self.assertIn('video_smooth = "false"', defaults)
        self.assertIn('aspect_ratio_index = "24"', defaults)
        before = launch_directives({"audio_volume": -12, "video_scale_integer": True,
                                    "video_smooth": True}, {})
        self.assertIn('audio_volume = "-12"', before)
        self.assertIn('video_scale_integer = "true"', before)
        self.assertIn('video_force_aspect = "true"', before)
        override = launch_directives({"video_smooth": True, "video_scale_integer": True},
                                     {"ratio": "4/3", "smooth": "0", "integerscale": "0", "vsync": "0"})
        for value in ('aspect_ratio_index = "0"', 'video_smooth = "false"',
                      'video_vsync = "false"', 'video_scale_integer = "false"'):
            self.assertIn(value, override)
        self.assertIn('aspect_ratio_index = "22"', launch_directives({}, {"ratio": "core"}))
        self.assertIn('aspect_ratio_index = "1"', launch_directives({}, {"ratio": "16/9"}))
        with self.assertRaises(ValueError):
            launch_directives({}, {"ratio": 'full"\ninput_driver="foo'})

    def test_launch_config_preserves_save_paths(self):
        with tempfile.TemporaryDirectory() as tmp:
            home = Path(tmp)
            workspace = home / "game"
            workspace.mkdir(mode=0o700)
            bios = workspace / "bios"
            bios.mkdir(mode=0o700)
            (home / "prototype.conf").write_text(f'global.ratio=full\ngba["{TOKEN}.game"].ratio=4/3\n')
            (home / "prototype.conf").chmod(0o600)
            def run(command, **_kwargs):
                extra = Path(command[command.index("--appendconfig") + 1]).read_text()
                self.assertIn('aspect_ratio_index = "0"', extra)
                self.assertIn(f'savefile_directory = "{workspace}"', extra)
                self.assertIn('config_save_on_exit = "false"', extra)
                self.assertEqual(command[command.index("--save") + 1], str(workspace / "game.srm"))
                return Mock(returncode=0)
            self.assertEqual(run_retroarch(["retroarch"], workspace / "title.gba", workspace,
                                          {}, run, bios, home, False, home=home,
                                          video_selection=("gba", TOKEN)), 0)


class Transition(unittest.TestCase):
    def test_all_transition_labels_are_ascii(self):
        from arcade_progress import MESSAGES, SPLASH_MESSAGES, CANCEL_HINT
        for message in (*MESSAGES.values(), *SPLASH_MESSAGES.values(), CANCEL_HINT):
            self.assertTrue(message.isascii(), message)
            self.assertTrue(message.strip())

    def test_exact_double_buffer_and_single_visible_page(self):
        width, height = 1920, 1080
        stride = width * 4
        variable = array("I", [width, height, width, height * 2, 0, height, 32, 0] + BGRA + [0] * 20)
        fixed = Fixed(smem_len=stride * height * 2, line_length=stride, visual=2)
        layout = viewport(variable, fixed)
        a, b = panel_targets(variable, fixed, layout)
        w, h = dimensions(width, height)
        self.assertEqual(w * 4, stride)
        self.assertEqual(a[:2], (width, height))
        self.assertEqual(b[2] - a[2], stride * height)
        for page, target in enumerate((a, b)):
            self.assertGreaterEqual(target[2], page * stride * height)
            self.assertLessEqual(target[2] + (height - 1) * stride + width * 4,
                                 (page + 1) * stride * height)
        variable[3] = 3 * height
        self.assertEqual(len(tuple(panel_targets(variable, fixed, layout))), 1)

    def test_only_viewports_written_and_fd_closed_before_launch(self):
        import stat
        w, h = 1280, 720
        stride = w * 4
        var = array("I", [w, h, w, h * 2, 0, 0, 32, 0] + BGRA + [0] * 20)
        fixed = Fixed(id=b"OSD FB", smem_len=stride * h * 2, line_length=stride, visual=2)
        operations = []
        def ioctl(_fd, op, arg):
            if op == GET_VARIABLE:
                arg[:] = var
            elif op == GET_FIXED:
                arg[:] = bytes(fixed)
            else:
                operations.append(op)
        pw, ph = dimensions(w, h)
        with patch("arcade_progress.os.open", return_value=42), \
             patch("arcade_progress.os.fstat", return_value=Mock(st_mode=stat.S_IFCHR, st_rdev=os.makedev(29, 0))), \
             patch("arcade_progress.os.close", side_effect=lambda fd: operations.append(("close", fd))), \
             patch("arcade_progress.fcntl.ioctl", side_effect=ioctl), \
             patch("arcade_progress.write_frame", side_effect=lambda fd, image, layout:
                   operations.append((len(image), layout))), patch.object(Path, "open") as opener:
            opener.return_value.__enter__.return_value.read.return_value = b"\0" * (pw * ph * 4)
            display = Display(Path("/assets"))
            display.show("LAUNCHING", None)
            self.assertEqual(len(operations), 4)
            self.assertEqual(operations[-2:], [UNBLANK, ("close", 42)])
            self.assertEqual(operations[0][0], w * h * 4)
            self.assertEqual(operations[1][1][2] - operations[0][1][2], stride * h)
            display.show("LAUNCHING", None)
            self.assertEqual(len(operations), 4)

    def test_centered_strip_opaque_black_outside_and_exact_viewport(self):
        width, height = 1280, 720
        pw, ph = dimensions(width, height)
        strip = b"\xff\xff\xff\xff" * (pw * ph)
        frame = centered_frame(strip, width, height)
        start = ((height - ph) // 2) * width * 4
        self.assertEqual(len(frame), width * height * 4)
        self.assertEqual(frame[:start], b"\0\0\0\xff" * (start // 4))
        self.assertEqual(frame[start:start + len(strip)], strip)
        self.assertEqual(frame[start + len(strip):], b"\0\0\0\xff" * ((len(frame) - start - len(strip)) // 4))
        with self.assertRaises(ValueError):
            centered_frame(strip[:-1], width, height)

    def test_packaged_art_and_black_centered_transition(self):
        from PIL import Image, ImageChops
        from importlib.util import spec_from_file_location, module_from_spec
        spec = spec_from_file_location("r21_package_art", ROOT / "tools/package.py")
        package = module_from_spec(spec)
        spec.loader.exec_module(package)
        from arcade_progress import MESSAGES, dimensions
        fanart = ROOT / "addon/resources/fanart.jpg"
        seen = set()
        for name, data in package.transition_assets(fanart):
            seen.add(name)
            size = name.rsplit("-", 1)[1].removesuffix(".bgra")
            width, height = map(int, size.split("x"))
            if "/arcade-" not in name:
                actual = Image.frombytes("RGBA", (width, height), data, "raw", "BGRA")
                with Image.open(fanart) as original:
                    expected = original.convert("RGB").resize(
                        (width, height), Image.Resampling.LANCZOS)
                # No central icon or other composited graphic in the artwork.
                upper = (0, 0, width, height * 2 // 3)
                self.assertIsNone(ImageChops.difference(actual.convert("RGB").crop(upper),
                                                       expected.crop(upper)).getbbox())
                continue
            w, h = dimensions(width, height)
            self.assertEqual(len(data), w * h * 4)
            image = Image.frombytes("RGBA", (w, h), data, "raw", "BGRA")
            self.assertEqual(image.getpixel((0, 0)), (0, 0, 0, 255))
            if "RESTORING_CATALOG" in name:
                bounds = image.convert("RGB").getbbox()
                self.assertIsNotNone(bounds)
                self.assertLess(abs((bounds[0] + bounds[2]) / 2 - w / 2), 3)
                self.assertLess(abs((bounds[1] + bounds[3]) / 2 - h / 2), 6)
        self.assertEqual(len(seen), 2 * len(MESSAGES) + 4)

    def test_catalog_resume_never_rearms_cold_splash(self):
        script = (ROOT / "addon/runtime/frontend.sh").read_text()
        start = script.index('export MASQELEC_CATALOG_RESUME="$saved"')
        prepare = script.index('"$dispatch" prepare', start)
        self.assertIn("splash=''", script[prepare:])
        self.assertNotIn('splash="$root/resources/startup.png"', script[prepare:])
        self.assertIn('--no-splash --no-startup-game --gamelist-only', script)
        self.assertIn('MASQELEC_VISUAL_HANDOFF=resume', script)

    def test_return_and_preparation_precede_usb_commit(self):
        script = (ROOT / "addon/runtime/frontend.sh").read_text()
        start = script.index("A6 ES_EXIT")
        commit = script.index('"$dispatch" commit', start)
        self.assertLess(script.index("PREPARING_GAME", start), commit)
        self.assertLess(script.index("RETURNING", start), commit)

    def test_kodi_settings_only_retains_usb_root(self):
        root = ElementTree.parse(ROOT / "addon/resources/settings.xml")
        self.assertEqual({row.get("id") for row in root.findall(".//setting")}, {"r13_usb_rom_root"})

    def test_ne_has_progress_consumer_without_cloud(self):
        from importlib.util import spec_from_file_location, module_from_spec
        spec = spec_from_file_location("r21_package", ROOT / "tools/package.py")
        package = module_from_spec(spec)
        spec.loader.exec_module(package)
        self.assertNotIn("runtime/arcade_progress.py", package.NG_ONLY)
        self.assertIn("runtime/arcade_cache.py", package.NG_ONLY)
        self.assertIn("frontend-r21.patch", package.FRONTEND_PATCHES)


class NativeMenuContract(unittest.TestCase):
    def test_native_video_choices_save_only_explicit_changes(self):
        # Compile the exact added C++ helper with a minimal GUI/SystemConf
        # model. The real ARM binary must still be rebuilt with the pinned SDK.
        import shutil
        import subprocess
        compiler = shutil.which("c++")
        if compiler is None:
            self.skipTest("C++ compiler unavailable")
        diff = (ROOT / "tools/src/frontend-r21.patch").read_text()
        added = "\n".join(line[1:] for line in diff.splitlines()
                          if line.startswith("+") and not line.startswith("+++"))
        helper = "static void addMasqelecVideoSettings" + added.split(
            "static void addMasqelecVideoSettings", 1)[1].split("\n}", 1)[0] + "\n}"
        harness = r'''
#include <cassert>
#include <functional>
#include <map>
#include <memory>
#include <string>
#include <utility>
#include <vector>
#define _(s) s
struct Window {};
struct SystemConf {
    std::map<std::string,std::string> values;
    int writes = 0;
    static SystemConf* getInstance() { static SystemConf self; return &self; }
    std::string get(const std::string& k) { return values[k]; }
    void set(const std::string& k, const std::string& v) { values[k] = v; ++writes; }
};
template<class T> struct OptionListComponent {
    std::vector<T> choices;
    T selected;
    OptionListComponent(Window*, const std::string&, bool) {}
    void add(const std::string&, const T& v, bool s) {
        choices.push_back(v); if (s) selected = v;
    }
    void selectFirstItem() { selected = choices.at(0); }
    T getSelected() { return selected; }
};
struct GuiSettings {
    std::vector<std::shared_ptr<OptionListComponent<std::string>>> choices;
    std::vector<std::function<void()>> saves;
    void addGroup(const std::string&) {}
    void addWithLabel(const std::string&, std::shared_ptr<OptionListComponent<std::string>> c) {
        choices.push_back(c);
    }
    void addSaveFunc(std::function<void()> f) { saves.push_back(f); }
    void save() { for (auto& f : saves) f(); }
};
'''
        main = r'''
int main() {
    Window window; GuiSettings menu;
    auto conf = SystemConf::getInstance();
    addMasqelecVideoSettings(&window, &menu, "global");
    assert(menu.choices.size() == 4 && menu.choices[0]->selected == "auto");
    menu.save();
    assert(conf->writes == 0);
    menu.choices[0]->selected = "4/3"; menu.save();
    assert(conf->values["global.ratio"] == "4/3");
    menu.choices[0]->selected = "auto"; menu.save();
    assert(conf->values["global.ratio"] == "auto" && conf->writes == 2);
    menu.save();
    assert(conf->writes == 2);
    GuiSettings specific;
    addMasqelecVideoSettings(&window, &specific, "gba[\"abc.game\"]");
    specific.choices[3]->selected = "0"; specific.save();
    assert(conf->values["gba[\"abc.game\"].vsync"] == "0");
}
'''
        with tempfile.TemporaryDirectory() as tmp:
            executable = Path(tmp) / "probe"
            subprocess.run([compiler, "-std=c++14", "-Wall", "-Wextra", "-x", "c++", "-",
                            "-o", str(executable)], input=harness + helper + main, text=True, check=True)
            subprocess.run([str(executable)], check=True)


class BindPathRegression(unittest.TestCase):
    def test_spaces_use_systemd_escape_not_literal_quotes(self):
        from gaming_session import bind_property
        self.assertEqual(bind_property("/proc/42/fd/10", "/run/game/Legendary Axe II.pce"),
                         r"--property=BindReadOnlyPaths=/proc/42/fd/10:/run/game/Legendary\x20Axe\x20II.pce:norbind")
