"""Start the protected EmuELEC session directly from Kodi Games."""

import base64
import json
from pathlib import Path
import re
import subprocess
import sys
import tempfile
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
        self.kodi_exiting = False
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


def start(root, interpreter, preferences, text, gate, loading):
    try:
        payload = base64.urlsafe_b64encode(json.dumps(preferences, separators=(",", ":")).encode())
        command = [str(interpreter), "-B", str(root / "runtime/supervisor.py"),
                   "launch", "--authorize-device", "--gaming-source", "USB",
                   "--launch-ui", gate.identity, "--source-preferences", payload.decode("ascii")]
        with tempfile.TemporaryFile() as diagnostic, subprocess.Popen(
                command, stdout=diagnostic, stderr=diagnostic) as process:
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
                        loading.activity.setLabel("")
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
                if phase in {"FAILED", "RECOVERY_SETUP_FAILED"} or process.poll() not in (None, 0):
                    # Launch errors before the supervisor unit exists are otherwise lost.
                    diagnostic.seek(0, 2)
                    diagnostic.seek(max(0, diagnostic.tell() - 4096))
                    message = diagnostic.read().decode("utf-8", errors="replace")
                    xbmc.log("EmuELEC: inicio fallido: " + message, xbmc.LOGERROR)
                    if phase == "RECOVERY_SETUP_FAILED":
                        return 31034
                    reason = stage.get("cloud_reason")
                    if isinstance(reason, str) and re.fullmatch(r"[A-Z][A-Z0-9_]{0,63}", reason):
                        message_id = {
                            "ADMISSION_TIMEOUT": 31036, "CONTROLLER_TIMEOUT": 31037,
                            "CRITICAL_WORK": 31038, "ACTIVE_LEASE": 31038,
                        }.get(reason, 31035)
                        return text(message_id).format(reason)
                    return 31013
                elapsed = time.monotonic() - start_time
                if elapsed > 90 and not loading.committed:
                    gate.answer("cancel")
                    return 31013
                if elapsed > 150:
                    return 31013
                if phase not in {"STOPPING_KODI", "STARTING_EMULATIONSTATION"}:
                    loading.animate(int(elapsed * 4))
            loading.kodi_exiting = loading.committed
        return None
    except (OSError, ValueError):
        return 31013


def main():
    dialog = xbmcgui.Dialog()
    addon = xbmcaddon.Addon()
    text = addon.getLocalizedString
    root = Path(xbmcvfs.translatePath(addon.getAddonInfo("path")))
    interpreter = Path("/usr/bin/python3")
    if not interpreter.is_file():
        dialog.ok("EmuELEC", text(31016))
        return
    if sys.argv[1:] == ["configure-scraper"]:
        sys.path.insert(0, str(root / "runtime"))
        from userdata_migration import migrate_userdata
        try:
            migrate_userdata(Path(xbmcvfs.translatePath("special://profile/addon_data")))
        except (OSError, ValueError):
            dialog.ok("EmuELEC", text(31022))
            return
        configure_scraper(dialog, text)
        return
    if sys.argv[1:] == ["refresh-editorial-queue"]:
        sys.path.insert(0, str(root / "runtime"))
        if not (root / "runtime/editorial_queue.py").is_file():
            dialog.ok("EmuELEC", text(31048))
            return
        try:
            from editorial_queue import refresh_master
            counts = refresh_master()
        except (OSError, ValueError, RuntimeError, subprocess.SubprocessError):
            dialog.ok("EmuELEC", text(31048))
            return
        dialog.ok("EmuELEC", text(31049).format(**counts))
        return
    if sys.argv[1:] == ["run-editorial-step"]:
        sys.path.insert(0, str(root / "runtime"))
        if not (root / "runtime/editorial_worker.py").is_file():
            dialog.ok("EmuELEC", text(31048))
            return
        try:
            from editorial_worker import run_master
            result = run_master(root)
        except (OSError, ValueError, RuntimeError, subprocess.SubprocessError):
            dialog.ok("EmuELEC", text(31048))
            return
        if result["status"] == "EMPTY":
            dialog.ok("EmuELEC", text(31051))
        else:
            dialog.ok("EmuELEC", text(31052).format(result["title"], result["status"],
                      "\n".join(result["candidates"])))
        return
    if sys.argv[1:] == ["review-editorial-results"]:
        sys.path.insert(0, str(root / "runtime"))
        if not (root / "runtime/editorial_worker.py").is_file():
            dialog.ok("EmuELEC", text(31048))
            return
        try:
            from editorial_worker import master_review
            rows = master_review()
            if not rows:
                dialog.ok("EmuELEC", text(31054))
                return
            choice = dialog.select(text(31055), [row["title"] for row in rows])
            if choice < 0:
                return
            row = rows[choice]
            index = dialog.select(row["title"], row["candidates"])
            if index < 0:
                return
            selected = master_review((row["game"], row["revision"], index))
            dialog.ok("EmuELEC", text(31056).format(selected))
        except (OSError, ValueError, RuntimeError, subprocess.SubprocessError):
            dialog.ok("EmuELEC", text(31048))
        return
    handle = None
    if sys.argv[0].startswith(f"plugin://{addon.getAddonInfo('id')}/"):
        request = parse_qs(sys.argv[2].lstrip("?"))
        handle = int(sys.argv[1])
        actions = request.get("action", ["start"])
        if actions != ["start"]:
            xbmcplugin.endOfDirectory(handle, succeeded=False, cacheToDisc=False)
            return

    loading = Loading(root / "resources", text)
    loading.show()
    try:
        # Acknowledge the Games plugin only after the branded window covers Kodi's view.
        if handle is not None:
            xbmcplugin.endOfDirectory(handle, cacheToDisc=False)
        sys.path.insert(0, str(root / "runtime"))
        result = prepare(root, interpreter, addon, loading)
    finally:
        if not loading.kodi_exiting:
            loading.close()
    if result:
        dialog.ok("EmuELEC", text(result) if isinstance(result, int) else result)


def configure_scraper(dialog, text):
    from gaming_v1 import master_authorized
    from scraper_service import provider_config
    cloud = Path("/storage/.kodi/addons/service.cloud.masqelec")
    if not master_authorized(cloud):
        dialog.ok("EmuELEC", text(31040))
        return
    if not dialog.yesno("ScreenScraper", text(31041)):
        return
    values = {}
    for key, label in (("devid", 31042), ("devpassword", 31043),
                       ("ssid", 31044), ("sspassword", 31045)):
        value = dialog.input(text(label), type=xbmcgui.INPUT_ALPHANUM,
                             option=xbmcgui.ALPHANUM_HIDE_INPUT)
        if not value:
            return
        values[key] = value
    try:
        raw = json.dumps(values).encode("utf-8")
        provider_config(raw)
        if not master_authorized(cloud):
            raise PermissionError("MASTER role unavailable")
        from scraper_credentials import save
        save(raw)
    except (OSError, ValueError):
        dialog.ok("EmuELEC", text(31046))
        return
    dialog.ok("EmuELEC", text(31047))


def prepare(root, interpreter, addon, loading):
    from storage import validate_source_preferences
    from userdata_migration import migrate_userdata
    from launch_gate import LaunchGate

    try:
        if migrate_userdata(Path(xbmcvfs.translatePath("special://profile/addon_data"))):
            addon = xbmcaddon.Addon()
    except (OSError, ValueError):
        return 31022
    try:
        preferences = validate_source_preferences({
            "local_root": "/storage/roms", "usb_uuids": [],
            "usb_rom_root": addon.getSettingString("r13_usb_rom_root") or "roms",
            "common_layout": True,
        })
    except (OSError, ValueError):
        return 31015
    initial = media_decision(False)
    if initial != "ready":
        return BLOCKED_TEXT[initial]
    try:
        gate = LaunchGate.create()
    except (OSError, ValueError):
        return 31013
    return start(root, interpreter, preferences, addon.getLocalizedString, gate, loading)


if __name__ == "__main__":
    main()
