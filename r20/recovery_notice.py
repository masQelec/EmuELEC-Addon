"""Show a failed handoff once after Kodi has restarted."""

import json
from pathlib import Path
import time

import xbmc
import xbmcaddon
import xbmcgui
import xbmcvfs

STATUS = Path("/storage/.config/masqelec-retro-prototype-supervisor/state.json")


def main():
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


if __name__ == "__main__":
    main()
