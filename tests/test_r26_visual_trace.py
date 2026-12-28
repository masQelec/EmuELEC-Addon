"""Small regression for the observational HDMI/OSD probe."""
import importlib.util
from pathlib import Path
import tempfile
import unittest

SPEC = importlib.util.spec_from_file_location(
    "trace_visual_handoff", Path(__file__).resolve().parents[1] / "tools/trace-visual-handoff.py")
TRACE = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(TRACE)


class VisualTrace(unittest.TestCase):
    def test_only_observed_changes_are_reported(self):
        with tempfile.TemporaryDirectory() as work:
            root = Path(work)
            mode = root / "display/mode"
            blank = root / "graphics/fb0/blank"
            mode.parent.mkdir()
            blank.parent.mkdir(parents=True)
            mode.write_text("1080p50hz\n")
            blank.write_text("0\n")
            old = TRACE.sample(root)
            self.assertEqual(old["display/mode"], "1080p50hz")
            self.assertEqual(old["amhdmitx/amhdmitx0/ready"], "(unavailable)")
            self.assertEqual(TRACE.changes(old, TRACE.sample(root)), {})
            blank.write_text("1\n")
            mode.write_text("1080p60hz\n")
            self.assertEqual(TRACE.changes(old, TRACE.sample(root)),
                             {"display/mode": "1080p60hz", "graphics/fb0/blank": "1"})
