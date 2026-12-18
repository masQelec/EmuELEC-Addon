"""Start the protected EmuELEC session directly from Kodi Games."""

import base64
import json
from pathlib import Path
import subprocess
import sys
import time
from urllib.parse import parse_qs

import xbmc
import xbmcaddon
import xbmcgui
import xbmcplugin
import xbmcvfs

PHASE_TEXT = {
    "DISCOVERING_USB": 31025,
    "CHECKING_LIBRARIES": 31026,
    "CLOUD_PREPARE": 31027,
    "STOPPING_KODI": 31028,
    "STARTING_EMULATIONSTATION": 31029,
}
BLOCKED_TEXT = {"playback": 31014, "recording": 31030, "pvr-unknown": 31031}


class Loading(xbmcgui.WindowDialog):
    def __init__(self, resources, text):
        super().__init__()
        self.cancelled = False
        self.committed = False
        width, height = self.getWidth(), self.getHeight()
        icon = height // 5
        self.label = xbmcgui.ControlLabel(width // 12, 3 * height // 4, 5 * width // 6,
                                          height // 12, text(31024), font="font14", alignment=2)
        self.activity = xbmcgui.ControlLabel(width // 12, 5 * height // 6, 5 * width // 6,
                                             height // 14, "", font="font14", alignment=2)
        self.hint = xbmcgui.ControlLabel(width // 12, 11 * height // 12, 5 * width // 6,
                                         height // 14, text(31032), font="font12", alignment=2)
        self.addControls([
            xbmcgui.ControlImage(0, 0, width, height, str(resources / "fanart.jpg"), colorDiffuse="0xFF646464"),
            xbmcgui.ControlImage((width - icon) // 2, height // 4, icon, icon, str(resources / "icon.png")),
            self.label, self.activity, self.hint,
        ])

    def onAction(self, action):
        if not self.committed and action.getId() in {9, 10, 13, 92}:
            self.cancelled = True

    def phase(self, message):
        self.label.setLabel(message)

    def animate(self, tick):
        self.activity.setLabel(("●  ·  ·", "·  ●  ·", "·  ·  ●")[tick % 3])

    def commit(self):
        self.committed = True
        self.hint.setLabel("")


def rpc(method, **params):
    response = json.loads(xbmc.executeJSONRPC(json.dumps({
        "jsonrpc": "2.0", "id": 1, "method": method, "params": params,
    })))
    return response.get("result")


def media_decision(pvr_active):
    try:
        players = rpc("Player.GetActivePlayers")
        if not isinstance(players, list):
            return "pvr-unknown"
        if players:
            return "playback"
        pvr = rpc("PVR.GetProperties", properties=["available", "recording", "scanning"])
        if not isinstance(pvr, dict):
            return "pvr-unknown" if pvr_active else "ready"
        if pvr.get("recording") is True:
            return "recording"
        if pvr.get("available") is True or pvr_active:
            if (pvr.get("available") is not True or pvr.get("recording") is not False
                    or pvr.get("scanning") is not False):
                return "pvr-unknown"
        return "ready"
    except (ValueError, TypeError, AttributeError):
        return "pvr-unknown"


def start(root, interpreter, preferences, text, gate):
    loading = Loading(root / "resources", text)
    loading.show()
    try:
        payload = base64.urlsafe_b64encode(json.dumps(preferences, separators=(",", ":")).encode())
        command = [str(interpreter), "-B", str(root / "runtime/supervisor.py"),
                   "launch", "--authorize-device", "--gaming-source", "USB",
                   "--launch-ui", gate.identity, "--source-preferences", payload.decode("ascii")]
        with subprocess.Popen(command, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL) as process:
            monitor = xbmc.Monitor()
            start_time = time.monotonic()
            previous = ""
            while not monitor.waitForAbort(0.15):
                stage = gate.stage()
                phase = stage.get("phase", "")
                if loading.cancelled and not loading.committed:
                    gate.answer("cancel")
                if phase != previous:
                    previous = phase
                    if phase in PHASE_TEXT:
                        loading.phase(text(PHASE_TEXT[phase]))
                    if phase in {"STOPPING_KODI", "STARTING_EMULATIONSTATION"}:
                        loading.commit()
                    elif phase == "MEDIA_GATE" and not loading.committed:
                        decision = "cancel" if loading.cancelled else media_decision(stage.get("pvr_active", True))
                        gate.answer(decision)
                        loading.commit()
                if phase == "CANCELLED":
                    return None
                if phase == "BLOCKED":
                    return BLOCKED_TEXT.get(stage.get("reason"), 31013)
                if phase == "EMPTY_USB":
                    return 31021
                if phase == "RECOVERY_SETUP_FAILED":
                    return 31034
                if phase == "FAILED" or process.poll() not in (None, 0):
                    return 31013
                elapsed = time.monotonic() - start_time
                if elapsed > 90 and not loading.committed:
                    gate.answer("cancel")
                    return 31013
                if elapsed > 150:
                    return 31013
                loading.animate(int(elapsed * 4))
        return None
    finally:
        loading.close()


def main():
    dialog = xbmcgui.Dialog()
    addon = xbmcaddon.Addon()
    text = addon.getLocalizedString
    root = Path(xbmcvfs.translatePath(addon.getAddonInfo("path")))
    interpreter = Path("/usr/bin/python3")
    if not interpreter.is_file():
        dialog.ok("EmuELEC", text(31016))
        return
    if sys.argv[0].startswith(f"plugin://{addon.getAddonInfo('id')}/"):
        request = parse_qs(sys.argv[2].lstrip("?"))
        actions = request.get("action", ["start"])
        xbmcplugin.endOfDirectory(int(sys.argv[1]), succeeded=actions == ["start"], cacheToDisc=False)
        if actions != ["start"]:
            return

    sys.path.insert(0, str(root / "runtime"))
    from r13.storage import validate_source_preferences
    from r20.migration import migrate_userdata
    from r23.launch_gate import LaunchGate

    try:
        if migrate_userdata(Path(xbmcvfs.translatePath("special://profile/addon_data"))):
            addon = xbmcaddon.Addon()
            text = addon.getLocalizedString
    except (OSError, ValueError):
        dialog.ok("EmuELEC", text(31022))
        return

    try:
        preferences = validate_source_preferences({
            "local_root": "/storage/roms", "usb_uuids": [],
            "usb_rom_root": addon.getSettingString("r13_usb_rom_root") or "roms",
            "common_layout": True,
        })
        initial = media_decision(False)
        result = (start(root, interpreter, preferences, text, LaunchGate.create())
                  if initial == "ready" else BLOCKED_TEXT[initial])
    except (OSError, ValueError):
        result = 31015
    if result:
        dialog.ok("EmuELEC", text(result))


if __name__ == "__main__":
    main()
