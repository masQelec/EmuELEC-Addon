"""Private provider admission, renderer scopes and process isolation."""
import hashlib
import json
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

from dispatcher import graphics_launch
from native_i18n import video_labels, VIDEO_LABELS, ASSET_LANGUAGES
from retro_preferences import native_values, launch_directives
from vulkan_runtime import (ENGINE, ICD, RECEIPT, LIBRARIES, MANIFEST, COMMIT,
                            SCHEMA, NE, NG, encoded, validate, environment_for)


class GraphicsRuntime(unittest.TestCase):
    def fixture(self, root, platform, engine):
        root.mkdir(exist_ok=True)
        members = {ICD: encoded(MANIFEST), **{name: b"mock elf" for name in LIBRARIES}}
        if engine:
            members[ENGINE] = b"mock engine"
        digests = {name: hashlib.sha256(data).hexdigest() for name, data in members.items()}
        digests.update(LIBRARIES)
        members[RECEIPT] = encoded({"schema": SCHEMA, "platform": platform, "abi": "aarch64",
            "commit": COMMIT, "mode": "experimental-khr-display" if engine else "provider-only",
            "files": dict(digests)})
        digests[RECEIPT] = hashlib.sha256(members[RECEIPT]).hexdigest()
        for name, data in members.items():
            path = root / name
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_bytes(data)
            path.chmod(0o755 if name == ENGINE else 0o644)
        return digests

    def test_receipt_cross_abi_and_missing_assets(self):
        def artifact(root, records, name, abi=None):
            if name in LIBRARIES or name == ENGINE:
                self.assertEqual(abi, (2, 183))
            return root / name
        with tempfile.TemporaryDirectory() as work:
            root = Path(work)
            records = self.fixture(root / "ng", NG, False)
            self.assertFalse(validate(root / "ng", records, NG, artifact))
            records = self.fixture(root / "ne", NE, True)
            self.assertTrue(validate(root / "ne", records, NE, artifact))
            with self.assertRaisesRegex(ValueError, "Cross-ABI"):
                validate(root / "ne", records, NG, artifact)
            corrupted = {name: digest for name, digest in records.items() if name != ICD}
            with self.assertRaisesRegex(ValueError, "Incomplete"):
                validate(root / "ne", corrupted, NE, artifact)
            with self.assertRaisesRegex(ValueError, "Unregistered"):
                validate(root / "ne", {}, NE, artifact)

    def test_renderer_selection_and_no_leakage(self):
        env = {"VK_DRIVER_FILES": "/foreign.json", "VK_LAYER_PATH": "/foreign",
               "PANVK_DEBUG": "foreign", "LD_PRELOAD": "/foreign.so",
               "KODIELEC_FBDEV_MALI_LIBRARY": "/foreign.so",
               "MASQELEC_PAUSE_HOTKEYS": "controller:10;", "LD_LIBRARY_PATH": "/gles"}
        with tempfile.TemporaryDirectory() as work:
            root = Path(work)
            (root / "platform.txt").write_text(NE)
            command = ["ordinary", "-L", "snes"]
            args = (command, env, "vulkan", "snes9x", ("snes", "token"), root, {}, root / "mask")
            with patch("vulkan_runtime.validate", return_value=True), \
                 patch("vulkan_runtime.physical_display", return_value=True), \
                 patch("vulkan_runtime.firmware_mali", return_value=Path("/usr/lib/libMali.so")):
                new, child, mode = graphics_launch(*args)
                self.assertEqual(mode, "vulkan")
                self.assertEqual(new[0], str(root / ENGINE))
                self.assertEqual(command[0], "ordinary")
                self.assertEqual(child["VK_DRIVER_FILES"], str(root / ICD))
                self.assertEqual(child["VK_ICD_FILENAMES"], str(root / ICD))
                self.assertNotIn("VK_LAYER_PATH", child)
                self.assertNotIn("LD_PRELOAD", child)
                self.assertEqual(child["LD_LIBRARY_PATH"], f"{root}/vulkan-runtime/lib:{root}/lib")
                with self.assertRaisesRegex(ValueError, "no disponible"):
                    graphics_launch(*args[:-1], None)
                with patch("vulkan_runtime.physical_display", return_value=False):
                    with self.assertRaisesRegex(ValueError, "no disponible"):
                        graphics_launch(*args)
                with patch("vulkan_runtime.firmware_mali", return_value=None):
                    with self.assertRaisesRegex(ValueError, "no disponible"):
                        graphics_launch(*args)
                with patch("vulkan_runtime.validate", return_value=False):
                    with self.assertRaisesRegex(ValueError, "no disponible"):
                        graphics_launch(*args)
                (root / "platform.txt").write_text(NG)
                with patch("vulkan_runtime.validate", return_value=False):
                    with self.assertRaisesRegex(ValueError, "no disponible"):
                        graphics_launch(*args)
            self.assertEqual(graphics_launch(command, env, "auto", "snes9x", None, None, None, None)[2], "gles")
            self.assertEqual(graphics_launch(command, env, "gles", "snes9x", None, None, None, None)[2], "gles")
            with self.assertRaisesRegex(ValueError, "no disponible"):
                graphics_launch(command, env, "vulkan", "snes9x", None, None, None, None)
            self.assertNotIn("VK_DRIVER_FILES", environment_for(env))

    def test_preferences_inheritance_and_no_arbitrary_config(self):
        with tempfile.TemporaryDirectory() as work:
            home = Path(work)
            token = "1" * 64
            file = home / "prototype.conf"
            file.write_text('global.renderer=vulkan\nsnes.renderer=gles\n'
                            f'snes["{token}.game"].renderer=auto\n')
            file.chmod(0o664)
            with self.assertRaisesRegex(ValueError, "Unsafe native video preferences"):
                native_values(home, "snes", token)
            file.chmod(0o600)
            self.assertEqual(native_values(home, "snes", token)["renderer"], "auto")
            self.assertEqual(native_values(home, "snes", "2" * 64)["renderer"], "gles")
            self.assertEqual(native_values(home, "nes", token)["renderer"], "vulkan")
            self.assertNotIn("video_driver", launch_directives({}, {"renderer": "vulkan"}))

    def test_overlay_build_gate(self):
        from vulkan_overlay import verified_files
        with self.assertRaisesRegex(ValueError, "NE"):
            verified_files(Path("/provider"), Path("/engine"), "ng", Path("/gles"))
        fake = {"files": {Path(name).name: {"sha256": "0"*64} for name in LIBRARIES}}
        with patch("vulkan_overlay.verified_build_provider", return_value=fake):
            with self.assertRaisesRegex(ValueError, "clean VK32"):
                verified_files(Path("/provider"), None, "ne", Path("/gles"))

    def test_localized_video_options(self):
        for language in ASSET_LANGUAGES:
            self.assertEqual(len(video_labels(language).split("|")), len(VIDEO_LABELS))
        self.assertIn("Motor gráfico", video_labels("es_ES"))
        self.assertIn("Moteur graphique", video_labels("fr_FR"))
        self.assertIn("Graphics backend", video_labels("en_GB"))
