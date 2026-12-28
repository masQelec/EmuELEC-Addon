"""Directed native control and return-artwork regressions; no graphics hardware."""
import importlib.util
import os
from pathlib import Path
import subprocess
import tempfile
import unittest
from unittest.mock import patch
from zipfile import ZipFile

import package as pkg

ROOT = Path(__file__).resolve().parents[1]
ES = Path(os.environ.get("EMUELEC_ES_SOURCE", "/home/ubuntu/GitHub/emuelec-lab/build/r13-es"))
FILES = ("es-core/src/Settings.cpp", "es-core/src/InputConfig.cpp", "es-core/src/Window.cpp",
         "es-core/src/Splash.cpp", "es-app/src/guis/GuiMenu.cpp", "es-app/src/views/SystemView.cpp")


def pinned_file(name):
    return subprocess.check_output(["git", "-C", str(ES), "show", f"{pkg.FRONTEND_SOURCE}:{name}"])


class R27NativeFix(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.work = tempfile.TemporaryDirectory()
        cls.addClassCleanup(cls.work.cleanup)
        cls.source = Path(cls.work.name)
        for name in FILES:
            target = cls.source / name
            target.parent.mkdir(parents=True, exist_ok=True)
            target.write_bytes(pinned_file(name))
        for name in pkg.FRONTEND_PATCHES:
            subprocess.run(["git", "apply", "--unidiff-zero", "--ignore-space-change",
                            *("--include=" + path for path in FILES),
                            str(ROOT / "tools/src" / name)], cwd=cls.source, check=True)

    def cpp(self, code):
        target = self.source / "probe"
        subprocess.run(["c++", "-std=c++17", "-D_ENABLEEMUELEC", "-Wall", "-Wextra",
                        "-x", "c++", "-", "-o", str(target)],
                       input=code, text=True, capture_output=True, check=True)
        subprocess.run([str(target)], check=True)

    def test_south_default_and_native_override(self):
        settings = (self.source / FILES[0]).read_text()
        current = next(line.strip() for line in settings.splitlines()
                       if 'mBoolMap["InvertButtons"] =' in line)
        inp = (self.source / FILES[1]).read_text()
        buttons = inp[inp.index('static char ABUTTON'):inp.index("std::string InputConfig::getSortDevicePath()")]
        self.cpp(r"""
#include <cassert>
#include <cstdlib>
#include <string>
#include <map>
struct Settings {
    std::map<std::string,bool> mBoolMap;
    static Settings* getInstance() { static Settings s; return &s; }
    bool getBool(const std::string& k) { return mBoolMap.at(k); }
    void defaults() {
""" + current + r"""
    }
};
struct InputConfig {
    static std::string buttonLabel(const std::string&);
    static std::string buttonDisplayName(const std::string&);
    static std::string buttonImage(const std::string&);
    static void AssignActionButtons();
};
""" + buttons + r"""
int main() {
    auto s = Settings::getInstance();
    unsetenv("MASQELEC_KODIELEC_MODE");
    s->defaults();
    InputConfig::AssignActionButtons();
    assert(std::string(BUTTON_OK) == "a");
    setenv("MASQELEC_KODIELEC_MODE", "1", 1);
    s->defaults();
    InputConfig::AssignActionButtons();
    assert(std::string(BUTTON_OK) == "b");
    assert(std::string(BUTTON_BACK) == "a");
    assert(InputConfig::buttonLabel(BUTTON_OK) == "b");
    assert(InputConfig::buttonDisplayName(BUTTON_OK) == "SOUTH");
    assert(InputConfig::buttonImage(BUTTON_OK) == ":/help/buttons_south.svg");
    assert(InputConfig::buttonDisplayName(BUTTON_BACK) == "EAST");
    assert(InputConfig::buttonImage(BUTTON_BACK) == ":/help/buttons_east.svg");
    // Simulate loading an explicitly saved old/alternative ES preference.
    s->mBoolMap["InvertButtons"] = false;
    InputConfig::AssignActionButtons();
    assert(std::string(BUTTON_OK) == "a");
    assert(std::string(BUTTON_BACK) == "b");
}
""")
        view = (self.source / FILES[5]).read_text()
        self.assertIn('HelpPrompt(BUTTON_BACK, _("NAVIGATION BAR")', view)
        self.assertNotIn('HelpPrompt("b", _("NAVIGATION BAR")', view)

    def test_return_artwork_only_and_missing_or_hidden_guard(self):
        source = (self.source / FILES[2]).read_text()
        begin = source[source.index("void Window::beginKodiReturn()"):].split("\n}\n", 1)[0] + "\n}\n"
        self.cpp(r"""
#include <cassert>
#include <cstdlib>
#include <iostream>
#include <memory>
#include <string>
#define LOG(x) std::cerr
static bool returningToKodi = false;
static bool available = true;
struct Settings {
    bool hidden = false;
    static Settings* getInstance() { static Settings s; return &s; }
    bool getBool(const std::string&) { return hidden; }
};
namespace Utils::FileSystem {
    bool exists(const std::string& path) { return available && path == "/approved/fanart.jpg"; }
}
struct Window;
struct Splash {
    Splash(Window*, const std::string& background, bool full) {
        assert(background == "/approved/fanart.jpg" && full);
    }
};
struct Window {
    std::shared_ptr<Splash> mSplash;
    int frames = 0;
    void renderSplashScreen(float alpha, bool swap) {
        assert(alpha == 1.f && swap && returningToKodi && mSplash);
        ++frames;
    }
    void beginKodiReturn();
};
""" + begin + r"""
int main() {
    Window w;
    unsetenv("MASQELEC_RETURN_BACKGROUND");
    w.beginKodiReturn();
    assert(!returningToKodi && !w.frames);
    setenv("MASQELEC_RETURN_BACKGROUND", "/approved/fanart.jpg", 1);
    Settings::getInstance()->hidden = true;
    w.beginKodiReturn();
    assert(!returningToKodi && !w.frames);
    Settings::getInstance()->hidden = false;
    available = false;
    w.beginKodiReturn();
    assert(!returningToKodi && !w.frames);
    available = true;
    w.beginKodiReturn();
    assert(returningToKodi && w.frames == 1);
}
""")
        menu = (self.source / FILES[4]).read_text()
        quit = menu[menu.index("void GuiMenu::openQuitMenu_static("):].split("#ifdef WIN32", 1)[0]
        self.assertIn('_("RETURN TO KODI?")', quit)
        self.assertIn('window->beginKodiReturn();', quit)
        self.assertIn('Utils::Platform::quitES(Utils::Platform::QuitMode::QUIT);', quit)
        self.assertNotIn("MASQELEC_RETURN_LABEL", quit)
        self.assertNotIn("setCustomSplashScreen", quit)
        splash = (self.source / FILES[3]).read_text()
        self.assertIn("returnBackground && image == returnBackground", splash)
        self.assertIn("if (mPercent == -2) return;", splash)
        # Native return changes do not remove the authoritative script message.
        runtime = (ROOT / "addon/runtime/arcade_progress.py").read_text()
        self.assertIn('"return": "Returning to Kodi..."', runtime)
        supervisor = (ROOT / "addon/runtime/supervisor.py").read_text()
        self.assertIn("self.show_splash(returning=True)", supervisor)


class R27FixPackage(unittest.TestCase):
    def test_only_frontend_and_metadata_change(self):
        spec = importlib.util.spec_from_file_location("fix_package", ROOT / "tools/repackage-r27-fix.py")
        module = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(module)
        with tempfile.TemporaryDirectory() as work:
            folder = Path(work)
            base = folder / module.ROOT
            base.mkdir()
            files = {"addon.xml": b'<addon version="1.0.33"/>', "changelog.txt": b"old",
                     "bin/emulationstation": b"old frontend", "resources/startup.png": b"artwork",
                     "cores/core_libretro.so": b"core", "runtime/frontend.sh": b"launcher"}
            records = {}
            for name, data in files.items():
                pkg.install_data(base, records, name, data)
            (base / "bin/emulationstation").chmod(0o755)
            (base / "runtime/frontend.sh").chmod(0o755)
            registry = {"sha256": {name: records[name] for name in
                                   ("bin/emulationstation", "cores/core_libretro.so")}}
            import json
            pkg.install_data(base, records, "engines.json", json.dumps(registry).encode())
            (base / "SHA256SUMS").write_text("".join(f"{h}  {n}\n" for n,h in sorted(records.items())))
            (base / "SHA256SUMS").chmod(0o644)
            pkg.pack(base, records)
            archive = folder / (module.ROOT + "-1.0.33.zip")
            addon = folder / "source"
            addon.mkdir()
            (addon / "addon.xml").write_text('<addon version="1.0.34"/>')
            (addon / "changelog.txt").write_text("new changelog")
            with patch.object(module, "BASE_SHA", pkg.sha(archive)), \
                 patch.object(pkg, "ADDON", addon), \
                 patch.object(pkg, "frontend_bytes", return_value=b"new frontend"):
                module.repackage(archive, folder / "result", folder)
            out = folder / "result" / module.ROOT
            updated = pkg.read_manifest(out)
            pkg.verify_tree(out, updated)
            self.assertEqual(updated.keys(), records.keys())
            for name in ("runtime/frontend.sh", "resources/startup.png", "cores/core_libretro.so"):
                self.assertEqual(updated[name], records[name])
                self.assertEqual((base / name).stat().st_mode, (out / name).stat().st_mode)
            self.assertEqual((out / "bin/emulationstation").read_bytes(), b"new frontend")
            with ZipFile(folder / "result" / (module.ROOT + "-1.0.34.zip")) as result:
                self.assertIsNone(result.testzip())
