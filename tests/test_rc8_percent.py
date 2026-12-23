import unittest
from direct_content import path
from gaming_v1 import ProtocolError
from remote_content import remote_path
from gaming_session import bind_property

class PercentPaths(unittest.TestCase):
    def test_literal(self):
        name = "roms/snes/Maerchen Adventure Cotton 100%.sfc"
        self.assertEqual(str(path(name)), name)
        self.assertEqual(str(remote_path("/storage/emulators/" + name, "snes")), "/storage/emulators/" + name)
    def test_encoded(self):
        for name in ("Game%20Name", "%2e%2e", "%2F", "%25"):
            with self.assertRaises(ProtocolError):
                path("roms/snes/" + name + ".sfc")
            with self.assertRaises(ProtocolError):
                remote_path("/storage/emulators/roms/snes/" + name + ".sfc", "snes")
    def test_bind(self):
        self.assertIn("100%%.sfc", bind_property("/storage/emulators/roms/snes/100%.sfc", "/run/game/100%.sfc"))
