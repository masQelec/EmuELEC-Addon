import unittest
from native_i18n import translator
from pause_menu import entries


class NativeLanguage(unittest.TestCase):
    def test_spanish_and_english(self):
        for language, label in (("es_ES", "Continuar"), ("en_GB", "Resume")):
            self.assertEqual(entries({"resume", "exit"},
                                     translate=translator(language))[0][1], label)

    def test_unknown_language(self):
        self.assertEqual(translator("fr_FR")("Resume"), "Resume")

    def test_invalid_language(self):
        with self.assertRaises(ValueError):
            translator("../es")
