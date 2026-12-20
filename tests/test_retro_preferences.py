import sys
import unittest
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "addon/runtime"))
from retro_preferences import directives

class PreferencesTests(unittest.TestCase):
    def test_empty_preserves_base(self):
        self.assertEqual(directives({}), "")
    def test_allowed(self):
        self.assertEqual(directives({"audio_volume": -12, "video_smooth": True}),
                         'audio_volume = "-12"\nvideo_smooth = "true"\n')
    def test_reject_unsafe(self):
        for value in ({"audio_driver": "alsa"}, {"audio_volume": True},
                      {"audio_volume": float("nan")}, {"audio_volume": 1},
                      {"video_smooth": "true"}, {"savefile_directory": "/tmp"}):
            with self.assertRaises(ValueError):
                directives(value)
