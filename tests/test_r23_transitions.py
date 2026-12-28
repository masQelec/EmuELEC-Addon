"""R23 transition ordering and native frontend build contract."""
import importlib
from pathlib import Path
import sys
import tempfile
import unittest
from unittest.mock import Mock, patch

from controller_profiles import parse_hotkeys
from launch_gate import LaunchGate
from supervisor import Systemd

ROOT = Path(__file__).resolve().parents[1]


class Handoff(unittest.TestCase):
    def test_gate_requires_independent_ui_ack(self):
        with tempfile.TemporaryDirectory() as work:
            gate = LaunchGate.create(Path(work) / "control")
            gate.answer("ready")
            gate.publish("STOPPING_KODI")
            with self.assertRaises(OSError):
                gate.await_handoff(timeout=0)
            self.assertTrue(gate.handoff_ready())
            self.assertFalse(gate.handoff_ready())
            gate.await_handoff()

    def test_same_background_kept_until_kodi_releases_display(self):
        gui, kodi = Mock(), Mock()
        class Window:
            def __init__(self):
                self.show = Mock()
                self.close = Mock()
                self.addControls = Mock()
            def getWidth(self):
                return 1280
            def getHeight(self):
                return 720
        gui.WindowDialog = Window
        modules = {name: Mock() for name in ("xbmcaddon", "xbmcplugin", "xbmcvfs")}
        with patch.dict(sys.modules, {**modules, "xbmcgui": gui, "xbmc": kodi}):
            entry = importlib.import_module("default")
            self.addCleanup(sys.modules.pop, "default", None)
            loading = entry.Loading(str, Path("/addon"))
        loading.show()
        loading.phase("DISCOVERING_USB")
        loading.present_handoff()
        loading.phase("STARTING_EMULATIONSTATION")
        gui.DialogProgress.assert_not_called()
        gui.ControlImage.assert_called_once_with(0, 0, 1280, 720,
                                                 "/addon/resources/startup.png", aspectRatio=0)
        loading.window.addControls.assert_called_once()
        loading.window.show.assert_called_once()
        loading.window.close.assert_not_called()
        self.assertEqual(gui.ControlLabel.return_value.setLabel.call_args.args[0], "31025")
        gui.ControlImage.return_value.setImage.assert_not_called()
        gui.ControlLabel.return_value.setVisible.assert_called_once_with(False)
        kodi.executebuiltin.assert_called_once_with("Dialog.Close(10107,true)")
        self.assertFalse(loading.cancelled)
        loading.close()
        loading.close()
        loading.window.close.assert_called_once()

    def test_return_frame_precedes_media_release(self):
        with tempfile.TemporaryDirectory() as work:
            platform = Systemd(Path(work), interactive=True)
            platform.unit_status = Mock(return_value=("inactive", "dead"))
            platform.wait_state = Mock()
            platform.call = Mock(return_value=Mock(stdout=""))
            platform.verify_empty_cgroup = Mock()
            platform.kodi_state = Mock(return_value="stopped")
            order = []
            platform.show_splash = Mock(side_effect=lambda **kw: order.append("background"))
            platform.release_media = Mock(side_effect=lambda: order.append("release"))
            platform.stop_frontend()
            self.assertEqual(order, ["background", "release"])
            platform.show_splash.assert_called_once_with(returning=True)

    def test_frontend_patch_is_part_of_validated_build(self):
        diff = (ROOT / "tools/src/frontend-r23.patch").read_text()
        self.assertIn("if (returningToKodi)", diff)
        self.assertIn("renderSplashScreen(1.f, false)", diff)
        self.assertIn("window->beginKodiReturn()", diff)
        import package
        self.assertIn("frontend-r23.patch", package.FRONTEND_PATCHES)
        build = (ROOT / "tools/build-emulationstation.py").read_text()
        self.assertIn('"archive", PIN', build)
        self.assertIn('"--target", "emulationstation"', build)
        self.assertIn("pkg.FRONTEND_PATCHES", build)
        self.assertNotIn("audit/r18-exit", build)


class Controllers(unittest.TestCase):
    def test_per_device_identity_and_shared_button(self):
        guid = "1" * 32
        raw = f"""<inputList>
        <inputConfig type="joystick" deviceGUID="{guid}" deviceName="Pad A">
          <input name="HotKeyEnable" type="button" id="12" value="1"/>
        </inputConfig>
        <inputConfig type="joystick" deviceGUID="{guid}" deviceName="Pad B">
          <input name="hotkey" type="button" id="8" value="1"/>
          <input name="select" type="button" id="8" value="1"/>
        </inputConfig></inputList>""".encode()
        profiles = parse_hotkeys(raw)
        self.assertEqual(profiles[(guid, "Pad A")].button, 12)
        self.assertFalse(profiles[(guid, "Pad A")].shared)
        self.assertTrue(profiles[(guid, "Pad B")].shared)

    def test_disabled_duplicate_and_unsafe_maps(self):
        config = '<inputConfig type="joystick" deviceGUID="' + "a" * 32 + '" deviceName="pad">'
        end = "</inputConfig>"
        button = '<input name="hotkey" type="button" id="3" value="1"/>'
        for body in (config + button + end + config + button + end,
                     config + '<input name="hotkey" type="key" id="0" value="1"/>' + end):
            self.assertEqual(parse_hotkeys(("<inputList>" + body + "</inputList>").encode()), {})
        with self.assertRaises(ValueError):
            parse_hotkeys(b"<!DOCTYPE foo><inputList/>")
