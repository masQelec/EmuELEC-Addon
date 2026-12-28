"""Private profile round-trip, translations, and R28-FIX package boundary."""
from contextlib import ExitStack
import importlib.util
import json
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

import iconic_theme
import package as pkg
from presentation import defaults, selected_language
import test_r28_package as fixture
from test_r28_package import mo, SPANISH

ROOT = Path(__file__).resolve().parents[1]
spec = importlib.util.spec_from_file_location("r28_fix_package", ROOT / "tools/repackage-r28-fix.py")
fix = importlib.util.module_from_spec(spec)
spec.loader.exec_module(fix)


class Persistence(unittest.TestCase):
    def test_native_config_migration_and_reentry(self):
        with tempfile.TemporaryDirectory() as work:
            root = Path(work)
            home = root / "data"
            home.mkdir(mode=0o700)
            profile = home / ".emulationstation"
            profile.mkdir(mode=0o700)
            theme = root / "bin/themes/iconic-es"
            theme.mkdir(parents=True)
            (theme / "theme.xml").touch()
            ini = profile / "emulationstation.ini"
            old = home / "emuelec.conf"
            canonical = home / "prototype.conf"
            settings = profile / "es_settings.cfg"
            for path, data in (
                (ini, "config=../emuelec.conf\nlog=../logs\n"),
                (old, "system.language=fr_FR\nglobal.smooth=1\nglobal.ratio=16/9\n"),
                (canonical, "global.ratio=4/3\n"),
                (settings, '<config><string name="ThemeSet" value="custom"/><bool name="ShowHelpPrompts" value="false"/></config>'),
            ):
                path.write_text(data)
                path.chmod(0o600)
            original = settings.read_bytes()
            historic = old.read_bytes()
            defaults(home, root)
            self.assertIn("config=../prototype.conf", ini.read_text())
            self.assertIn("log=../logs", ini.read_text())
            self.assertEqual(selected_language(home), "fr_FR")
            self.assertIn("global.ratio=4/3", canonical.read_text())
            self.assertIn("global.smooth=1", canonical.read_text())
            self.assertEqual(settings.read_bytes(), original)
            # Later user changes, including removing an override, survive restart.
            changed = "system.language=es_ES\nglobal.ratio=core\n"
            canonical.write_text(changed)
            defaults(home, root)
            self.assertEqual(canonical.read_text(), changed)
            self.assertEqual(selected_language(home), "es_ES")
            self.assertEqual(old.read_bytes(), historic)
            self.assertEqual(settings.read_bytes(), original)

    def test_native_guard_does_not_change_firmware_or_sandbox(self):
        p = (ROOT / "tools/src/frontend-r28-persistence.patch").read_text()
        self.assertIn('mSystemConfFilePath = getHomePath() + "/prototype.conf"', p)
        self.assertIn("settings->close()", p)
        self.assertIn("std::rename(tmp.c_str(), path.c_str())", p)
        self.assertIn("mCamera.translation() = -mCurrentView->getPosition()", p)
        self.assertIn("mCamOffset = mExtrasCamOffset", p)
        self.assertNotIn("/storage/.config", p)

    def test_spanish_theme_metadata_fallback_preserves_existing_localization(self):
        name = "_inc/metadata/nes.xml"
        src = b'<theme><variables><systemDescription>English description</systemDescription></variables></theme>'
        translated = iconic_theme.localize(name, src)
        self.assertIn(b"English description", translated)
        self.assertIn(b'lang="es"><systemDescription>Consulta y juega a', translated)
        existing = b'<theme><variables lang="es"><systemDescription>Ya traducido</systemDescription></variables></theme>'
        self.assertEqual(iconic_theme.localize(name, existing), existing)

    def test_spanish_theme_option_labels(self):
        data = pkg.supplement_spanish_po(b'msgid "never"\nmsgstr "nunca"\n')
        self.assertIn(b'msgid "Never"\nmsgstr "Nunca"', data)
        self.assertIn(b'msgid "Always"\nmsgstr "Siempre"', data)


class FixPackage(unittest.TestCase):
    def test_accredited_version_overlay_preserves_every_engine(self):
        # Reuse the old synthetic fixture builder, not its historical packager.
        fixture.R28Package.setUp(self)
        self.archive.unlink()
        self.archive.with_suffix(".zip.sha256").unlink()
        pkg.install_data(self.base, self.records, "addon.xml", b'<addon version="1.0.35"/>')
        pkg.install_data(self.base, self.records, "runtime/presentation.py", b"old preferences")
        (self.base / "SHA256SUMS").write_text("".join(f"{h}  {n}\n" for n,h in sorted(self.records.items())))
        pkg.pack(self.base, self.records)
        self.archive = self.folder / (fix.ROOT + "-1.0.35.zip")
        (self.addon / "addon.xml").write_text('<addon version="1.0.36"/>')
        (self.addon / "runtime").mkdir()
        (self.addon / "runtime/presentation.py").write_text("new preferences")
        self.locales[pkg.ES_MO] = mo({**SPANISH, "never":"nunca", "always":"siempre",
                                     "Never":"Nunca", "Always":"Siempre",
                                     "all games":"todos los juegos", "favorites":"favoritos",
                                     "last played":"últimos jugados"})
        with ExitStack() as stack:
            for obj, attr, value in ((fix, "BASE_SHA", pkg.sha(self.archive)),
                                      (pkg, "ADDON", self.addon),
                                      (pkg, "frontend_bytes", b"new ES"),
                                      (pkg, "frontend_locales", dict(self.locales)),
                                      (iconic_theme, "assets", list(self.assets.items()))):
                stack.enter_context(patch.object(obj, attr, return_value=value)
                                    if callable(getattr(obj, attr)) else patch.object(obj, attr, value))
            fix.repackage(self.archive, self.output, self.folder, self.folder, self.folder)
        out = self.output / fix.ROOT
        records = pkg.read_manifest(out)
        pkg.verify_tree(out, records)
        self.assertEqual((out / "runtime/presentation.py").read_text(), "new preferences")
        for name in ("bin/retroarch", "cores/game.so", "runtime/seccomp-launch", "runtime/frontend.sh"):
            self.assertEqual(records[name], self.records[name])
        registry = json.loads((out / "engines.json").read_bytes())["sha256"]
        self.assertEqual(registry["bin/retroarch"], self.registry["sha256"]["bin/retroarch"])
