import importlib.util
from pathlib import Path
import sys
import tempfile
import unittest
from unittest.mock import patch

TOOLS = Path(__file__).resolve().parents[1] / "tools"
sys.path.insert(0, str(TOOLS))
spec = importlib.util.spec_from_file_location("prepare_candidate", TOOLS / "prepare-candidate.py")
prepare = importlib.util.module_from_spec(spec)
spec.loader.exec_module(prepare)


class CandidatePreparation(unittest.TestCase):
    def test_selects_exact_runtime_manifest(self):
        with tempfile.TemporaryDirectory() as work:
            lab = Path(work)
            wrong = lab / "audit" / "old"
            right = lab / "build" / "ng"
            for folder in (wrong, right):
                (folder / "bin").mkdir(parents=True)
                (folder / "bin/retroarch").touch()
                (folder / "r15-engines.json").touch()
                (folder / "SHA256SUMS").write_text(folder.name)
            with patch.dict(prepare.package.RUNTIME_MANIFEST,
                            {"ng": prepare.package.sha(right / "SHA256SUMS")}):
                self.assertEqual(prepare.runtime_candidate(lab, "ng"), right)
                with self.assertRaises(FileNotFoundError):
                    prepare.runtime_candidate(lab, "ng", wrong)

    def test_invalid_frontend_is_skipped(self):
        with tempfile.TemporaryDirectory() as work:
            lab = Path(work)
            stale = lab / "audit" / "a"
            current = lab / "audit" / "b"
            for folder in (stale, current):
                folder.mkdir(parents=True)
                (folder / "frontend-build.json").touch()
            def validate(path, arch):
                if path == stale:
                    raise ValueError("Wrong patch")
                return b"candidate"
            with patch.object(prepare.package, "frontend_bytes", side_effect=validate):
                self.assertEqual(prepare.frontend_candidate(lab, "ng"), current)
                with self.assertRaises(ValueError):
                    prepare.frontend_candidate(lab, "ng", stale)
            with patch.object(prepare.package, "frontend_bytes", side_effect=ValueError("old")):
                self.assertIsNone(prepare.frontend_candidate(lab, "ng"))


if __name__ == "__main__":
    unittest.main()
