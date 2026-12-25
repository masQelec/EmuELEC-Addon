"""Show a failed handoff once after Kodi has restarted."""

import json
from pathlib import Path
import time

import xbmc
import xbmcaddon
import xbmcgui
import xbmcvfs

STATUS = Path("/storage/.config/masqelec-retro-prototype-supervisor/state.json")


def recovery_notice():
    monitor = xbmc.Monitor()
    until = time.monotonic() + 30
    while time.monotonic() < until:
        try:
            state = json.loads(STATUS.read_bytes())
            launch = state.get("launch_ui")
            if (not launch or state.get("kodi_handoff") is not True
                    or time.time() - state.get("time", 0) > 120):
                return
            if not state["restore_pending"]:
                if state["phase"] != "FAILED":
                    return
                addon = xbmcaddon.Addon()
                profile = Path(xbmcvfs.translatePath(addon.getAddonInfo("profile")))
                profile.mkdir(mode=0o700, parents=True, exist_ok=True)
                seen = profile / "recovery-notice"
                if not seen.exists() or seen.read_text() != launch:
                    seen.write_text(launch)
                    xbmcgui.Dialog().notification("EmuELEC", addon.getLocalizedString(31033))
                return
        except (OSError, KeyError, TypeError, ValueError):
            return
        if monitor.waitForAbort(0.5):
            return


def editorial_maintenance():
    import subprocess
    addon = xbmcaddon.Addon()
    root = Path(xbmcvfs.translatePath(addon.getAddonInfo("path")))
    worker = root / "runtime/editorial_worker.py"
    if not worker.is_file():
        return
    from default import media_decision
    monitor = xbmc.Monitor()
    # No new daemon or provider on CLIENT. Every invocation revalidates MASTER.
    while not monitor.waitForAbort(120):
        if not addon.getSettingBool("editorial_auto") or xbmc.getGlobalIdleTime() < 60:
            continue
        if media_decision(True) != "ready":
            continue
        # The worker opens only the private, authenticated local catalogue.
        try:
            subprocess.run(["/usr/bin/python3", "-B", str(worker)],
                           timeout=150, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, check=False)
        except (OSError, subprocess.SubprocessError):
            pass


if __name__ == "__main__":
    recovery_notice()
    # R21: Cloud owns editorial maintenance; do not start the retired Kodi scraper.

