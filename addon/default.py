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

# Percentages represent launch milestones, not estimated elapsed time.
PHASE_PROGRESS = {
    "DISCOVERING_USB": (20, 31025),
    "CHECKING_LIBRARIES": (40, 31026),
    "CLOUD_PREPARE": (55, 31027),
    "MEDIA_GATE": (70, 31052),
    "STOPPING_KODI": (90, 31028),
    "STARTING_EMULATIONSTATION": (100, 31029),
}
BLOCKED_TEXT = {"playback": 31014, "recording": 31030, "pvr-unknown": 31031}


class Loading:
    """Use the active Kodi skin until the supervisor takes over the display."""

    def __init__(self, text):
        self.text = text
        self.dialog = xbmcgui.DialogProgress()
        self.committed = False
        self.kodi_exiting = False
        self.handoff = None
        self.progress_closed = False

    def show(self):
        self.dialog.create("EmuELEC", self.text(31024))
        self.dialog.update(5, self.text(31024))

    @property
    def cancelled(self):
        return not self.committed and not self.progress_closed and self.dialog.iscanceled()

    def phase(self, phase):
        percent, message = PHASE_PROGRESS[phase]
        if not self.progress_closed:
            self.dialog.update(percent, self.text(message))

    def commit(self):
        self.committed = True

    def dismiss_shutdown_notification(self):
        # Best effort: close Kodi's toast only during the approved handoff.
        # Neither the notification settings nor any other add-on are changed.
        xbmc.executebuiltin("Dialog.Close(10107,true)")

    def present_handoff(self, root):
        """Keep a full-screen Kodi-owned background until its process exits."""
        self.commit()
        self.dialog.update(100, self.text(31029))
        window = None
        try:
            window = xbmcgui.WindowDialog()
            width, height = window.getWidth(), window.getHeight()
            if width <= 0 or height <= 0:
                raise RuntimeError("Invalid Kodi window dimensions")
            window.addControl(xbmcgui.ControlImage(
                0, 0, width, height, str(root / "resources/fanart.jpg")))
            window.show()
            self.handoff = window
            # Close only after showing the replacement, not before.
            self.dialog.close()
            self.progress_closed = True
        except (RuntimeError, ValueError, OSError) as error:
            if window is not None:
                window.close()
            self.handoff = None
            xbmc.log("EmuELEC: transición Kodi no disponible: " + type(error).__name__, xbmc.LOGWARNING)
            # Best effort: preserve the progress dialog and normal launch.
        self.dismiss_shutdown_notification()

    def close(self):
        if not self.progress_closed:
            self.dialog.close()
        if self.handoff is not None:
            self.handoff.close()
            self.handoff = None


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
                    if phase in PHASE_PROGRESS:
                        loading.phase(phase)
                    if phase == "STOPPING_KODI":
                        loading.present_handoff(root)
                        gate.handoff_ready()
                    elif phase == "STARTING_EMULATIONSTATION":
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
    if sys.argv[1:] == ["review-editorial"]:
        sys.path.insert(0, str(root / "runtime"))
        try:
            from editorial_worker import master_review
            rows = master_review()
            if not rows:
                dialog.notification("EmuELEC", text(31050))
                return
            index = dialog.select(text(31049), [row["title"] for row in rows])
            if index >= 0:
                row = rows[index]
                choice = dialog.select(row["title"], row["candidates"])
                if choice >= 0:
                    master_review((row["game"], row["revision"], choice))
        except (ImportError, OSError, ValueError, RuntimeError, subprocess.SubprocessError):
            dialog.notification("EmuELEC", text(31051))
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
    handle = None
    if sys.argv[0].startswith(f"plugin://{addon.getAddonInfo('id')}/"):
        request = parse_qs(sys.argv[2].lstrip("?"))
        handle = int(sys.argv[1])
        actions = request.get("action", ["start"])
        if actions != ["start"]:
            xbmcplugin.endOfDirectory(handle, succeeded=False, cacheToDisc=False)
            return

    loading = Loading(text)
    loading.show()
    try:
        # Acknowledge the Games plugin after the native progress dialog opens.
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
    from scraper_service import provider_config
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
