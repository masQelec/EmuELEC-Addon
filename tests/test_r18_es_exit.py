"""Directed probes for the R18 native menu and frontend exit boundary."""

import os
from pathlib import Path
import resource
import subprocess
import tempfile
import unittest


REPO = Path(__file__).resolve().parents[1]
ES = Path(os.environ.get("EMUELEC_ES_SOURCE", "/home/ubuntu/GitHub/emuelec-lab/build/r13-es"))
PIN = "3097bf6bcc08e25a24cc1f9067d9e04df801d96f"


def pinned_file(path):
    return subprocess.check_output(["git", "-C", str(ES), "show", f"{PIN}:{path}"], text=True)


class NativeExit(unittest.TestCase):
    def cpp(self, source, *arguments):
        with tempfile.TemporaryDirectory() as tmp:
            executable = Path(tmp) / "probe"
            subprocess.run(
                ["c++", "-std=c++17", "-Wall", "-Wextra", "-x", "c++", "-", "-o", executable],
                input=source, text=True, check=True, capture_output=True,
            )
            return subprocess.run(
                [executable, *arguments], capture_output=True, text=True,
                preexec_fn=lambda: resource.setrlimit(resource.RLIMIT_CORE, (0, 0)),
            )

    def test_pipe_failure_and_normal_output(self):
        path = "es-core/src/utils/Platform.cpp"
        current = pinned_file(path)
        baseline = subprocess.check_output(
            ["git", "-C", ES, "show", f"b8bab00f44b18f3ddc8681a71fc9f8cd5bd0d793:{path}"],
            text=True,
        )
        prefix = """
#include <cstdio>
#include <string>
static bool inject_failure;
static FILE* test_popen(const char* command, const char* mode) {
    return inject_failure ? nullptr : popen(command, mode);
}
#define popen test_popen
"""
        main = """
int main(int argc, char**) {
    inject_failure = argc > 1;
    auto value = getShOutput("printf 'normal\\n'");
    return value == (inject_failure ? "" : "normal") ? 0 : 1;
}
"""
        signature = "std::string getShOutput("
        previous = baseline[baseline.index(signature):].split("/* emuelec >*/", 1)[0]
        changed = current[current.index(signature):].split("/* emuelec >*/", 1)[0]
        self.assertEqual(self.cpp(prefix + previous + main, "fail-pipe").returncode, -11)
        self.assertEqual(self.cpp(prefix + changed + main, "fail-pipe").returncode, 0)
        self.assertEqual(self.cpp(prefix + changed + main).returncode, 0)

    def test_native_quit_waits_for_confirmation(self):
        source = pinned_file("es-app/src/guis/GuiMenu.cpp")
        native = source.split("void GuiMenu::openQuitMenu_static(", 1)[1]
        native = native[native.index("{"):].split("#ifdef WIN32", 1)[0]
        harness = r"""
#include <cassert>
#include <cstdlib>
#include <functional>
#include <string>
#define _(value) value
struct Window {
    std::function<void()> activate, accept;
    std::string action;
    template<class T> void pushGui(T* gui) { delete gui; }
};
namespace Utils::Platform {
    enum class QuitMode { QUIT };
    int quits = 0;
    void quitES(QuitMode) { ++quits; }
}
struct GuiMsgBox {
    GuiMsgBox(Window* window, const char*, const char*, std::function<void()> accept,
              const char*, std::nullptr_t) { window->accept = accept; }
};
struct GuiSettings {
    Window* window;
    GuiSettings(Window* input, const char*) : window(input) {}
    void setCloseButton(const char*) {}
    void addEntry(const char* text, bool, std::function<void()> action, const char*) {
        window->action = text;
        window->activate = action;
    }
};
"""
        main = r"""
    assert(false);
}
int main() {
    setenv("MASQELEC_KODIELEC_MODE", "1", 1);
    Window window;
    exit_menu(&window, false);
    assert(Utils::Platform::quits == 0 && window.accept);
    window.accept();
    assert(Utils::Platform::quits == 1);

    window.accept = {};
    exit_menu(&window, true);
    assert(window.action == "RETURN TO KODI" && window.activate && !window.accept);
    window.activate();
    assert(Utils::Platform::quits == 1 && window.accept);
    window.accept();
    assert(Utils::Platform::quits == 2);
}
"""
        result = self.cpp(harness + "void exit_menu(Window* window, bool quickAccessMenu)" + native + main)
        self.assertEqual(result.returncode, 0, result.stderr)

    def test_launcher_preserves_exit_status(self):
        source = (REPO / "addon/runtime/frontend.sh").read_text()
        body = source.split("    frontend=$!\n", 1)[1].split("    if [ ! -e", 1)[0]
        script = 'set -eu\n(exit "$1") &\nfrontend=$!\n' + body + "printf 'returned normally\\n'\n"
        for code in (0, 11):
            with self.subTest(code=code):
                result = subprocess.run(
                    ["sh", "-c", script, "test", str(code)], capture_output=True, text=True,
                )
                self.assertEqual(result.returncode, code)
                if code:
                    self.assertIn("status=11", result.stderr)
                    self.assertNotIn("returned normally", result.stdout)
                else:
                    self.assertIn("returned normally", result.stdout)
