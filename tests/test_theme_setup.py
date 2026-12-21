"""Exercise the actual isolated theme initializer invocation from frontend.sh."""
import os
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest

RUNTIME = Path(__file__).resolve().parents[1] / "addon/runtime"


class ThemeSetup(unittest.TestCase):
    def test_isolated_script_seeds_and_preserves_user_theme(self):
        with tempfile.TemporaryDirectory() as work:
            folder = Path(work).resolve()
            home = folder / "profile"
            home.mkdir(mode=0o700)
            target = home / "themes"
            target.mkdir(mode=0o700)
            source = folder / "bundled"
            source.mkdir()
            for name in ("emuelec-ligero", "emuelec-contraste"):
                theme = source / name
                theme.mkdir()
                (theme / "theme.xml").write_text("<theme/>")
                (theme / "white.png").write_bytes(b"fixture")
            custom = target / "emuelec-ligero"
            custom.mkdir(mode=0o700)
            (custom / "theme.xml").write_text("user theme")
            hostile = folder / "profiles.py"
            hostile.write_text("raise RuntimeError('untrusted path imported')")
            result = subprocess.run(
                [sys.executable, "-IB", str(RUNTIME / "theme_setup.py"), str(source), str(home)],
                cwd=folder, env={**os.environ, "PYTHONPATH": str(folder)},
                capture_output=True, text=True, check=True)
            self.assertEqual(result.stderr, "")
            self.assertEqual((custom / "theme.xml").read_text(), "user theme")
            self.assertEqual((target / "emuelec-contraste" / "theme.xml").read_text(), "<theme/>")
            self.assertEqual((target / "emuelec-contraste" / "white.png").read_bytes(), b"fixture")


if __name__ == "__main__":
    unittest.main()
