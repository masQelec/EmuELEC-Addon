import unittest
from native_i18n import translator
from pause_menu import entries


class NativeLanguage(unittest.TestCase):
    def test_spanish_and_english(self):
        for language, label in (("es_ES", "Continuar"), ("en_GB", "Resume")):
            self.assertEqual(entries({"resume", "exit"},
                                     translate=translator(language))[0][1], label)

    def test_unknown_language(self):
        self.assertEqual(translator("cy_GB")("Resume"), "Resume")

    def test_invalid_language(self):
        with self.assertRaises(ValueError):
            translator("../es")

    def test_native_catalog_coverage(self):
        from native_i18n import native_catalogs, ASSET_LANGUAGES, asset_language
        from arcade_progress import MESSAGES, SPLASH_MESSAGES, CANCEL_HINT
        from pause_menu import ACTIONS
        all_messages = {label for _, label in ACTIONS} | set(MESSAGES.values()) | set(SPLASH_MESSAGES.values()) | {CANCEL_HINT}
        catalogs = native_catalogs()
        self.assertEqual(set(catalogs) | {"en"}, ASSET_LANGUAGES)
        for language, messages in catalogs.items():
            self.assertTrue(all_messages <= messages.keys(), language)
            self.assertTrue(all(messages.values()))
        self.assertEqual(asset_language("pt_BR"), "pt_BR")
        self.assertEqual(asset_language("pt_PT"), "pt")
        self.assertEqual(asset_language("cy_GB"), "en")
        self.assertEqual(translator("fr_FR")("Resume"), "Reprendre")

    def test_profile_language_reaches_retroarch(self):
        from pathlib import Path
        import tempfile
        from types import SimpleNamespace
        from dispatcher import run_retroarch
        from native_i18n import profile_language, retroarch_language
        with tempfile.TemporaryDirectory() as work:
            home = Path(work)
            es = home / ".emulationstation"
            es.mkdir(mode=0o700)
            ini = es / "emulationstation.ini"
            ini.write_text("config=../prototype.conf\n")
            ini.chmod(0o600)
            conf = home / "prototype.conf"
            conf.write_text("system.language=pt_BR\n")
            conf.chmod(0o600)
            slot = home / "game"
            slot.mkdir(mode=0o700)

            def capture(command, **kw):
                settings = Path(command[command.index("--appendconfig")+1]).read_text()
                self.assertIn('user_language = "7"', settings)
                return SimpleNamespace(returncode=0)

            self.assertEqual(profile_language(home), "pt_BR")
            self.assertEqual(run_retroarch(["retroarch"], None, slot, {}, capture,
                                           home, home, False, home=home), 0)
            for name, value in (("en_GB", 30), ("ca_ES", 29), ("zh_TW", 11), ("zh_CN", 12),
                                ("pt_PT", 8), ("gl_ES", 33), ("cy_GB", 0)):
                self.assertEqual(retroarch_language(name), value)

    def test_localized_assets_decode_and_reject_invalid_sizes(self):
        import tempfile
        from pathlib import Path
        from splash_handoff import read_compressed, read_localized, splash_image
        from arcade_progress import dimensions
        import package
        with tempfile.TemporaryDirectory() as work:
            root = Path(work)
            files = {}
            fanart = package.ADDON / "resources/fanart.jpg"
            for name, data in package.localized_transition_assets(fanart):
                if ("1280x720" in name and ("background" in name or "/fr/" in name or "/en/" in name)):
                    target = root / Path(name).relative_to("resources")
                    target.parent.mkdir(parents=True, exist_ok=True)
                    target.write_bytes(data)
                    files[name] = target
            self.assertTrue(files)
            w, h = dimensions(1280, 720)
            target = root / "arcade-LAUNCHING-1280x720.bgra"
            french = read_localized(target, w*h*4, "fr_FR")
            english = read_localized(target, w*h*4, "cy_GB")
            self.assertNotEqual(french, english)
            neutral = splash_image(root, "handoff", 1280, 720, None)
            localized = splash_image(root, "handoff", 1280, 720, "fr_FR")
            self.assertEqual(len(localized), 1280*720*4)
            self.assertEqual(neutral[:1280*480*4], localized[:1280*480*4])
            self.assertNotEqual(neutral, localized)
            with self.assertRaises(ValueError):
                read_compressed(files["resources/locale/fr/arcade-LAUNCHING-1280x720.bgra.z"], 1)
