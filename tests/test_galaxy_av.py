"""Private audio policy and non-destructive USB language defaults."""
import os
from pathlib import Path
import stat
import tempfile
import unittest
from unittest.mock import Mock

import native_session as native


class GalaxyAudio(unittest.TestCase):
    def setUp(self):
        area = tempfile.TemporaryDirectory()
        self.addCleanup(area.cleanup)
        self.root = Path(area.name)
        self.asound = self.root / "asound"
        (self.asound / "card0").mkdir(parents=True)
        self.lane = self.root / "lane"
        self.lane.mkdir()

    def hardware(self, card="AMLAUGESOUND",
                 pcm="00-01: TDM-B-T9015-audio-hifi : playback 1\n"):
        (self.asound / "card0/id").write_text(card + "\n")
        (self.asound / "pcm").write_text(pcm)

    def test_exact_hdmi_private_profile(self):
        self.hardware()
        self.assertTrue(native.galaxy_audio_profile(self.lane, self.asound))
        profile = self.lane / "galaxy-alsa.conf"
        self.assertEqual(profile.read_text(), native.GALAXY_ALSA_PROFILE)
        self.assertEqual(stat.S_IMODE(profile.stat().st_mode), 0o444)
        for setting in ('type plug', 'rate_converter "linear"', 'type hw', 'card "AMLAUGESOUND"',
                        'device 1', 'rate 48000', 'format S24_LE', 'channels 2'):
            self.assertIn(setting, profile.read_text())
        self.assertNotIn("@hooks", profile.read_text())
        self.assertNotIn("/storage", profile.read_text())
        self.assertEqual(list(self.lane.iterdir()), [profile])

    def test_unknown_or_missing_hardware_does_not_override_firmware(self):
        self.assertFalse(native.galaxy_audio_profile(self.lane, self.asound))
        for card, pcm in (
            ("other", "00-01: TDM-B-T9015 : playback 1"),
            ("AMLAUGESOUND", "00-02: TDM-B-T9015 : playback 1"),
            ("AMLAUGESOUND", "00-01: other : playback 1"),
            ("AMLAUGESOUND", "00-01: TDM-B-T9015 : capture 1"),
        ):
            with self.subTest(card=card, pcm=pcm):
                self.hardware(card, pcm)
                self.assertFalse(native.galaxy_audio_profile(self.lane, self.asound))
        self.assertEqual(list(self.lane.iterdir()), [])


class GalaxyLanguage(unittest.TestCase):
    def setUp(self):
        area = tempfile.TemporaryDirectory()
        self.addCleanup(area.cleanup)
        self.root = Path(area.name)
        self.saves = self.root / "saves"
        self.saves.mkdir()
        self.settings = self.saves / "settings.txt"
        self.options = self.saves / "options.txt"

    def test_new_and_idempotent(self):
        native.seed_galaxy_language(self.saves)
        self.assertEqual(self.settings.read_bytes(), b"language=1\n")
        native.seed_galaxy_language(self.saves)
        self.assertEqual(self.settings.read_bytes(), b"language=1\n")
        self.assertFalse(self.options.exists())

    def test_preserve_other_settings_and_explicit_language(self):
        original = b"# language=0\r\nstar_bit_reach=1\r\npointer_speed=3"
        self.settings.write_bytes(original)
        self.options.write_bytes(b"# language=1\n#display=auto\nlanguage=1\n")
        native.seed_galaxy_language(self.saves)
        self.assertEqual(self.settings.read_bytes(), original + b"\nlanguage=1\n")
        self.assertEqual(self.options.read_bytes(), b"# language=1\n#display=auto\n")
        for value in (0, 1, 2, 5):
            selected = original + (b"\nlanguage=%d\n" % value)
            self.settings.write_bytes(selected)
            native.seed_galaxy_language(self.saves)
            self.assertEqual(self.settings.read_bytes(), selected)

    def test_link_and_large_settings(self):
        target = self.root / "other"
        target.write_bytes(b"untouched")
        self.settings.symlink_to(target)
        with self.assertRaises(OSError):
            native.seed_galaxy_language(self.saves)
        self.assertEqual(target.read_bytes(), b"untouched")
        self.settings.unlink()
        self.settings.write_bytes(b"x" * (native.OPTIONS_LIMIT + 1))
        native.seed_galaxy_language(self.saves)
        self.assertEqual(self.settings.stat().st_size, native.OPTIONS_LIMIT + 1)

    def test_legacy_options_link_rejected(self):
        target = self.root / "other"
        target.write_bytes(b"language=1\n")
        self.options.symlink_to(target)
        with self.assertRaises(OSError):
            native.seed_galaxy_language(self.saves)
        self.assertEqual(target.read_bytes(), b"language=1\n")

    def test_usb_restore_seed_preserves_state(self):
        lane = self.root / "lane"
        lane.mkdir()
        personal = Mock()

        def restored(state, **kwargs):
            (state / "saves").mkdir()
            (state / "saves/GameData.bin").write_bytes(b"save")
            (state / "saves/options.txt").write_bytes(b"display=auto\nlanguage=1\n")
            (state / "shadercache").mkdir()
            (state / "shadercache/cache").write_bytes(b"shader")

        personal.load.side_effect = restored
        state = native.prepare_usb_state(lane, personal, (os.getuid(), os.getgid()))
        self.assertEqual((state / "saves/options.txt").read_bytes(), b"display=auto\n")
        self.assertEqual((state / "saves/settings.txt").read_bytes(), b"language=1\n")
        self.assertEqual((state / "saves/GameData.bin").read_bytes(), b"save")
        self.assertEqual((state / "shadercache/cache").read_bytes(), b"shader")
        self.assertEqual(stat.S_IMODE((state / "saves/settings.txt").stat().st_mode), 0o600)
