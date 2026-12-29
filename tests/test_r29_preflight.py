"""Read-only FIX1 diagnostic: code identity cannot authorize a download."""
from contextlib import redirect_stdout
import importlib.util
import io
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch

spec = importlib.util.spec_from_file_location("preflight", Path(__file__).resolve().parents[1] /
                                             "tools/r29-download-preflight.py")
preflight = importlib.util.module_from_spec(spec)
spec.loader.exec_module(preflight)


class Preflight(unittest.TestCase):
    def test_exact_installed_source_distinct_from_absent_provider(self):
        with patch.object(preflight, "installed_blob", side_effect=lambda p: preflight.FIX1[p.stem]):
            with redirect_stdout(io.StringIO()) as out:
                self.assertTrue(preflight.installed_fix1())
            self.assertIn("CLOUD_FIX1_CODE=PASS", out.getvalue())
        with patch.object(preflight, "installed_blob", return_value="ABSENT"):
            with redirect_stdout(io.StringIO()) as out:
                self.assertFalse(preflight.installed_fix1())
            self.assertIn("CLOUD_FIX1_CODE=NOT_EXACT", out.getvalue())

    def test_missing_state_does_not_create_any_files(self):
        with TemporaryDirectory() as work:
            folder = Path(work)
            self.assertEqual(preflight.installed_blob(folder / "runtime.py"), "ABSENT")
            self.assertEqual(preflight.marker(folder / "pilot-enable", b"test"), "ABSENT")
            self.assertEqual(preflight.candidate_manifests(folder / "manifests"), 0)
            self.assertEqual(list(folder.iterdir()), [])
