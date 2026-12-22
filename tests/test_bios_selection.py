"""Source-scoped BIOS selection; fixtures contain no real firmware."""
import hashlib
from pathlib import Path
import tempfile
from types import SimpleNamespace
import unittest
from unittest.mock import patch

from dispatcher import BIOS_GROUPS, BIOS_RULES, retroarch, select_bios, select_bios_files


class BiosSelectionTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.root = Path(self.temp.name)
        self.home = self.root / "profile"
        self.home.mkdir(mode=0o700)
        self.library = self.root / "usb" / "emulators"
        (self.library / "bios").mkdir(parents=True)
        self.data = b"synthetic BIOS" * 100
        self.name = "gba_bios.bin"
        rules = {self.name: (len(self.data), hashlib.md5(self.data).hexdigest())}
        guard = patch.dict(BIOS_RULES, {"mgba": rules, "gpsp": rules})
        guard.start()
        self.addCleanup(guard.stop)

    def test_auto_usb_and_verified_temporary_copy(self):
        source = self.library / "bios" / self.name
        source.write_bytes(self.data)
        self.assertEqual(select_bios("mgba", {}, self.library), (self.name, self.data))
        old = self.home / "bios"
        old.mkdir()
        (old / self.name).write_bytes(b"old")
        staged = []
        def run(command, **_):
            settings = Path(command[command.index("--appendconfig") + 1]).read_text()
            self.assertIn('user_language = "3"', settings)
            path = Path(settings.split('system_directory = "')[1].split('"')[0])
            self.assertEqual((path / self.name).read_bytes(), self.data)
            self.assertEqual(Path(command[command.index("--save") + 1]), self.home / "game.srm")
            staged.append(path)
            return SimpleNamespace(returncode=0)
        self.assertEqual(retroarch(["retroarch"], None, self.home, self.home, {}, "mgba", {}, run,
                                   library=self.library), 0)
        self.assertFalse(staged[0].exists())
        self.assertEqual((old / self.name).read_bytes(), b"old")
        self.assertEqual(source.read_bytes(), self.data)

    def test_missing_optional_and_required_no_fallback(self):
        (self.home / "bios").mkdir()
        (self.home / "bios" / self.name).write_bytes(self.data)
        self.assertIsNone(select_bios("mgba", {}, self.library))
        with self.assertRaisesRegex(ValueError, "Falta una BIOS"):
            select_bios("gpsp", {}, self.library)
        self.assertIsNone(select_bios("mgba", {}, None))
        self.assertEqual(select_bios("mgba", {}, self.home), (self.name, self.data))

    def test_corrupt_and_wrong_explicit_digest(self):
        path = self.library / "bios" / self.name
        path.write_bytes(b"x" * len(self.data))
        with self.assertRaisesRegex(ValueError, "BIOS no válida"):
            select_bios("mgba", {}, self.library)
        path.write_bytes(self.data)
        with self.assertRaisesRegex(ValueError, "BIOS no válida"):
            select_bios("mgba", {"bios": self.name, "bios_sha256": "0"*64}, self.library)
        profile = {"bios": self.name, "bios_sha256": hashlib.sha256(self.data).hexdigest()}
        self.assertEqual(select_bios("mgba", profile, self.library), (self.name, self.data))

    def test_reject_links_and_traversal(self):
        outside = self.root / self.name
        outside.write_bytes(self.data)
        (self.library / "bios" / self.name).symlink_to(outside)
        with self.assertRaises(OSError):
            select_bios("mgba", {}, self.library)
        with self.assertRaises(ValueError):
            select_bios("mgba", {"bios": "../" + self.name, "bios_sha256": "0"*64}, self.library)

    def test_nested_flycast_bios_and_symlink_rejection(self):
        name = "dc/dc_boot.bin"
        rules = {name: (len(self.data), hashlib.md5(self.data).hexdigest())}
        with patch.dict(BIOS_RULES, {"flycast": rules}):
            folder = self.library / "bios/dc"
            folder.mkdir()
            (folder / "dc_boot.bin").write_bytes(self.data)
            self.assertEqual(select_bios("flycast", {}, self.library), (name, self.data))
            def run(command, **_):
                settings = Path(command[command.index("--appendconfig") + 1]).read_text()
                path = Path(settings.split('system_directory = "')[1].split('"')[0])
                self.assertEqual((path / name).read_bytes(), self.data)
                return SimpleNamespace(returncode=0)
            self.assertEqual(retroarch(["retroarch"], None, self.home, self.home, {},
                                       "flycast", {}, run, library=self.library), 0)
            folder.rename(folder.with_name("outside"))
            folder.symlink_to(folder.with_name("outside"), target_is_directory=True)
            with self.assertRaises(OSError):
                select_bios("flycast", {}, self.library)
            self.assertIsNone(select_bios("flycast", {}, None))

    def test_group_all_or_none_and_staging(self):
        names = ("bios7.bin", "bios9.bin", "firmware.bin")
        group = {name: (len(self.data), hashlib.md5(self.data).hexdigest()) for name in names}
        with patch.dict(BIOS_GROUPS, {"melonds": group}):
            self.assertEqual(select_bios_files("melonds", {}, self.library), ())
            self.assertEqual(select_bios_files("melonds", {}, None), ())
            (self.library / "bios" / names[0]).write_bytes(self.data)
            with self.assertRaisesRegex(ValueError, "incompleto"):
                select_bios_files("melonds", {}, self.library)
            for name in names[1:]:
                (self.library / "bios" / name).write_bytes(self.data)
            def run(command, **_):
                settings = Path(command[command.index("--appendconfig") + 1]).read_text()
                path = Path(settings.split('system_directory = "')[1].split('"')[0])
                self.assertEqual({p.name for p in path.iterdir()}, set(names))
                for name in names:
                    self.assertEqual((path / name).read_bytes(), self.data)
                return SimpleNamespace(returncode=0)
            self.assertEqual(retroarch(["retroarch"], None, self.home, self.home, {},
                                       "melonds", {}, run, library=self.library), 0)
            (self.library / "bios" / names[1]).write_bytes(b"x" * len(self.data))
            with self.assertRaisesRegex(ValueError, "BIOS no válida"):
                select_bios_files("melonds", {}, self.library)

    def test_fds_requires_bios_but_nes_does_not(self):
        name = "disksys.rom"
        rules = {name: (len(self.data), hashlib.md5(self.data).hexdigest())}
        with patch.dict(BIOS_RULES, {"fceumm": rules}):
            def run(command, **_):
                settings = Path(command[command.index("--appendconfig") + 1]).read_text()
                path = Path(settings.split('system_directory = "')[1].split('"')[0])
                self.assertEqual((path / name).exists(), command[-1].endswith(".fds"))
                return SimpleNamespace(returncode=0)
            for ext in (".nes", ".fds"):
                (self.library / ("game" + ext)).touch()
            def launch(ext):
                return retroarch(["retroarch"], self.library / ("game" + ext),
                                 self.home, self.home, {}, "fceumm", {}, run, library=self.library)
            with self.assertRaisesRegex(ValueError, "disksys.rom"):
                launch(".fds")
            self.assertEqual(launch(".nes"), 0)
            (self.library / "bios" / name).write_bytes(self.data)
            self.assertEqual(launch(".fds"), 0)
            self.assertEqual(launch(".nes"), 0)

    def test_segacd_group_is_content_scoped(self):
        from engines import SYSTEM_FORMATS, REMOTE_SINGLE_FORMATS
        self.assertEqual(SYSTEM_FORMATS["segacd"], {".cue", ".chd"})
        self.assertNotIn(".chd", SYSTEM_FORMATS["megadrive"])
        self.assertNotIn("segacd", REMOTE_SINGLE_FORMATS)
        names = tuple(BIOS_GROUPS["segacd"])
        group = {name: (len(self.data), hashlib.md5(self.data).hexdigest()) for name in names}
        with patch.dict(BIOS_GROUPS, {"segacd": group}):
            def run(command, **_):
                settings = Path(command[command.index("--appendconfig") + 1]).read_text()
                path = Path(settings.split('system_directory = "')[1].split('"')[0])
                self.assertEqual({p.name for p in path.iterdir()},
                                 set(names) if command[-1].endswith(".chd") else set())
                return SimpleNamespace(returncode=0)
            def launch(ext):
                content = self.library / ("game" + ext)
                content.touch()
                return retroarch(["retroarch"], content, self.home, self.home, {},
                                 "genesis-plus-gx", {}, run, library=self.library)
            self.assertEqual(launch(".md"), 0)
            with self.assertRaisesRegex(ValueError, "Mega CD"):
                launch(".chd")
            for name in names:
                (self.library / "bios" / name).write_bytes(self.data)
            self.assertEqual(launch(".chd"), 0)
            self.assertEqual(launch(".md"), 0)
