from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch
from controller_profiles import sdl_mappings, optional_mapping, optional_pause_hotkeys
from retroarch_overlay import receipt, verified_bytes
import json
import struct

ROOT = Path(__file__).resolve().parents[1]
GUID = "05009b514c050000cc09000000810000"

def config(hotkey=10, name="Wireless Controller"):
    entries = [(key, "button", idx, 1) for key, idx in
               (("b", 0), ("a", 1), ("x", 2), ("y", 3), ("select", 8),
                ("start", 9), ("hotkeyenable", hotkey))]
    entries += [(key, "hat", 0, value) for key, value in
                (("up", 1), ("right", 2), ("down", 4), ("left", 8))]
    entries += [("leftanalogleft", "axis", 0, -1), ("leftanalogright", "axis", 0, 1)]
    body = "".join(f'<input name="{key}" type="{kind}" id="{idx}" value="{value}"/>'
                   for key, kind, idx, value in entries)
    return f'<inputList><inputConfig type="joystick" deviceGUID="{GUID}" deviceName="{name}">{body}</inputConfig></inputList>'.encode()

class Controller(unittest.TestCase):
    def test_controller_position_and_guid(self):
        line = sdl_mappings(config())
        self.assertTrue(line.startswith(GUID + ",Wireless Controller,"))
        for item in ("guide:b10", "a:b0", "b:b1", "x:b3", "y:b2", "leftx:a0", "dpup:h0.1"):
            self.assertIn(item + ",", line)

    def test_shared_missing_and_injection_do_not_override(self):
        self.assertEqual(sdl_mappings(config(8)), "")
        self.assertEqual(sdl_mappings(config(name="bad,guide:b1")), "")
        self.assertEqual(sdl_mappings(config().replace(b'name="a"', b'name="other"')), "")
        self.assertEqual(sdl_mappings(config().replace(b'</inputList>', config().split(b'<inputList>')[1])), "")

    def test_profile_file_and_no_symlink(self):
        with tempfile.TemporaryDirectory() as work:
            home = Path(work)
            es = home / ".emulationstation"
            es.mkdir()
            file = es / "es_input.cfg"
            file.write_bytes(config())
            self.assertIn("guide:b10", optional_mapping(home))
            self.assertEqual(optional_pause_hotkeys(home), GUID + ":10;")
            file.rename(es / "real")
            file.symlink_to(es / "real")
            self.assertEqual(optional_mapping(home), "")
            self.assertEqual(optional_pause_hotkeys(home), "")

    def test_engine_receipt_wrong_abi_and_stale_patch(self):
        with tempfile.TemporaryDirectory() as work:
            folder = Path(work)
            data = bytearray(64) + b"MASQELEC_UNIVERSAL_MENU_V1"
            data[:7] = b"\x7fELF\x01\x01\x01"
            struct.pack_into("<H", data, 18, 40)
            struct.pack_into("<I", data, 36, 0x400)
            (folder / "retroarch").write_bytes(data)
            result, _ = receipt(folder, "ng")
            (folder / "retroarch-build.json").write_text(json.dumps(result))
            self.assertEqual(verified_bytes(folder, "ng"), data)
            with self.assertRaises(ValueError):
                verified_bytes(folder, "ne")
            result["patch_sha256"] = "0"*64
            (folder / "retroarch-build.json").write_text(json.dumps(result))
            with self.assertRaises(ValueError):
                verified_bytes(folder, "ng")

    def test_patch_preserves_original_menu(self):
        patch_text = (ROOT / "tools/src/retroarch-r23.patch").read_text()
        self.assertIn("intl/msg_hash_es.h", patch_text)
        for name in ("menu_driver.c", "menu_cbs_ok.c", "gfx/drivers/gl2.c"):
            self.assertNotIn(name, patch_text)

        self.assertIn("masqelec_pause.h", patch_text)
        self.assertIn("CMD_EVENT_SAVE_STATE", patch_text)
        self.assertIn("RUNLOOP_STATE_POLLED_AND_SLEEP", patch_text)
        self.assertIn("SDL_JoystickInstanceID", patch_text)
        self.assertNotIn("SDL_GameControllerAddMapping", patch_text)
        self.assertNotIn("retroarch_menu_running_finished(", "\n".join(
            line[1:] for line in patch_text.splitlines() if line.startswith("+")))
