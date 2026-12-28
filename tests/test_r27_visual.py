"""R27 cold/return visual ownership checks without opening any real graphics device."""
import io
from pathlib import Path
import subprocess
import tempfile
import unittest

from PIL import Image, ImageChops
import package
from splash_handoff import splash_image

ROOT = Path(__file__).resolve().parents[1]


class R27Visual(unittest.TestCase):
    def test_committed_png_and_osd_are_same_composition(self):
        with tempfile.TemporaryDirectory() as work:
            folder = Path(work)
            art = folder / "fanart.jpg"
            Image.new("RGB", (1920, 1080), (53, 12, 100)).save(art)
            assets = dict(package.startup_assets(art))
            self.assertEqual(len(assets), 3)
            native = Image.open(io.BytesIO(assets["resources/startup.png"]))
            for size in ((1280, 720), (1920, 1080)):
                w, h = size
                name = f"startup-{w}x{h}.bgra"
                expected = native.resize(size, Image.Resampling.LANCZOS).convert("RGBA")
                original = assets["resources/" + name]
                self.assertEqual(original, expected.tobytes("raw", "BGRA"))
                (folder / name).write_bytes(original)
                for language in (None, "es_ES", "en_US", "fr_FR"):
                    self.assertEqual(splash_image(folder, "startup", w, h, language), original)
            # This must not be an empty/titleless frame.
            self.assertIsNotNone(ImageChops.difference(native.convert("RGB"),
                                  Image.new("RGB", native.size, native.getpixel((0, 0)))).getbbox())

    def test_wrapper_game_and_resume_no_cold_splash(self):
        script = (ROOT / "addon/runtime/frontend.sh").read_text()
        # Run the actual production loop with a stub ES and dispatcher.
        loop = script[script.index("splash=\nif "):]
        setup = """
set -eu
root="$1"
state="$root/state"
runtime="$root/run"
mode=LOCAL
marker="$runtime/request"
dispatch="$root/dispatch.py"
export MASQELEC_CATALOG="$runtime/catalog"
export marker
run_es() {
    printf 'ES splash=%s resume=%s argv=%s\\n' "$splash" "${MASQELEC_CATALOG_RESUME:-}" "$*"
    if [ -z "${MASQELEC_CATALOG_RESUME:-}" ]; then
        printf '%064d\\n' 0 > "$marker"
    fi
}
"""
        with tempfile.TemporaryDirectory() as work:
            folder = Path(work)
            for name in ("run", "state", "resources", "runtime"):
                (folder / name).mkdir()
            (folder / "resources/startup.png").touch()
            (folder / "runtime/arcade_progress.py").write_text("pass\n")
            (folder / "dispatch.py").write_text(
                "import sys, pathlib\n"
                "if sys.argv[1] == 'run': pathlib.Path(sys.argv[2]).unlink()\n")
            result = subprocess.run(["sh", "-c", setup + loop, "--", work], capture_output=True,
                                    text=True, timeout=5, check=True)
            lines = [line for line in result.stdout.splitlines() if line.startswith("ES splash=")]
            self.assertEqual(len(lines), 2)
            self.assertIn("resources/startup.png", lines[0])
            self.assertNotIn("--no-splash", lines[0])
            self.assertIn("splash= resume=" + "0" * 64, lines[1])
            self.assertIn("--no-splash", lines[1])
            self.assertNotIn("startup.png", lines[1])

    def test_native_scope_and_build_receipt(self):
        patch = (ROOT / "tools/src/frontend-r27-visual.patch").read_text()
        self.assertIn("quietCatalogResume()", patch)
        self.assertIn('if (!deferInitialSwap) swapBuffers();', patch)
        self.assertIn('if (!defer) swapBuffers();', patch)
        self.assertIn('mFadeOpacity = 0;', patch)
        self.assertIn("frontend-r27-visual.patch", package.FRONTEND_PATCHES)
        build = (ROOT / "tools/build-emulationstation.py").read_text()
        self.assertIn('"archive", PIN', build)
        self.assertIn('"--target", "emulationstation"', build)
        self.assertIn("pkg.FRONTEND_PATCHES", build)
        self.assertNotIn("audit/r18-exit", build)
