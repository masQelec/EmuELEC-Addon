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

# Localized launch milestones, not estimated percentages.
PHASE_MESSAGES = {
    "DISCOVERING_USB": 31025,
    "CHECKING_LIBRARIES": 31026,
    "CLOUD_PREPARE": 31027,
    "MEDIA_GATE": 31052,
    "STOPPING_KODI": 31028,
    "STARTING_EMULATIONSTATION": 31029,
}
BLOCKED_TEXT = {"playback": 31014, "recording": 31030, "pvr-unknown": 31031}


class Loading:
    """One opaque addon-owned screen while Kodi still owns graphics."""

    def __init__(self, text, root):
        self.text = text
        self.committed = False
        self.kodi_exiting = False
        self.closed = False
        self.cancel_requested = False
        self.handoff_presented = False
        self.handoff_image = str(root / "resources/startup.png")
        owner = self

        class Screen(xbmcgui.WindowDialog):
            def onAction(self, action):
                # Back/previous menu/parent directory. Do not close the
                # window before the supervisor acknowledges cancellation.
                if action.getId() in (9, 10, 92) and not owner.committed:
                    owner.cancel_requested = True

        self.window = Screen()
        width, height = self.window.getWidth(), self.window.getHeight()
        if width <= 0 or height <= 0:
            raise ValueError("Invalid Kodi launch viewport")
        self.background = xbmcgui.ControlImage(
            0, 0, width, height, self.handoff_image, aspectRatio=0)
        self.label = xbmcgui.ControlLabel(
            width // 20, height * 87 // 100, width * 9 // 10, height * 8 // 100,
            self.text(31024), font="font13", textColor="0xFFFFFFFF",
            alignment=6)
        self.window.addControls([self.background, self.label])

    def show(self):
        self.window.show()
        xbmc.log("R26 VISUAL KODI_BACKGROUND mono=%.3f" % time.monotonic(), xbmc.LOGINFO)

    @property
    def cancelled(self):
        return not self.committed and not self.closed and self.cancel_requested

    def phase(self, phase):
        if not self.closed and not self.handoff_presented:
            self.label.setLabel(self.text(PHASE_MESSAGES[phase]))

    def commit(self):
        self.committed = True

    def dismiss_shutdown_notification(self):
        # Best effort: close Kodi's toast only during the approved handoff.
        # Neither the notification settings nor any other add-on are changed.
        xbmc.executebuiltin("Dialog.Close(10107,true)")

    def present_handoff(self):
        """Keep the same screen until Kodi releases the display."""
        self.commit()
        # The same frame has been visible from the first moment.
        # Remove only the supplemental phase label; never reload the image.
        if not self.handoff_presented:
            self.label.setVisible(False)
            self.handoff_presented = True
        self.dismiss_shutdown_notification()
        xbmc.log("R26 VISUAL KODI_HANDOFF mono=%.3f" % time.monotonic(), xbmc.LOGINFO)

    def close(self):
        if not self.closed:
            self.closed = True
            self.window.close()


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
                    if phase in PHASE_MESSAGES:
                        loading.phase(phase)
                    if phase == "STOPPING_KODI":
                        loading.present_handoff()
                        gate.handoff_ready()
                    elif phase == "STARTING_EMULATIONSTATION":
                        loading.commit()
                    elif phase == "MEDIA_GATE" and not loading.committed:
                        decision = "cancel" if loading.cancelled else media_decision(stage.get("pvr_active", True))
                        gate.answer(decision)
                        loading.commit()
                if phase == "STOPPING_KODI" and loading.committed:
                    loading.dismiss_shutdown_notification()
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

    try:
        loading = Loading(text, root)
    except (RuntimeError, ValueError, TypeError, OSError) as error:
        if handle is not None:
            xbmcplugin.endOfDirectory(handle, succeeded=False, cacheToDisc=False)
        xbmc.log("EmuELEC: pantalla de inicio no disponible: " + type(error).__name__, xbmc.LOGERROR)
        dialog.ok("EmuELEC", text(31013))
        return
    try:
        loading.show()
        # Acknowledge the Games plugin after the addon background opens.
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
