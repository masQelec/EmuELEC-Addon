"""Kodi Games entry point for the existing native EmuELEC session."""
import base64
import json
from pathlib import Path
import subprocess
import sys
from urllib.parse import parse_qs, urlencode

import xbmc
import xbmcaddon
import xbmcgui
import xbmcplugin
import xbmcvfs


def main():
    dialog = xbmcgui.Dialog()
    addon = xbmcaddon.Addon()
    text = addon.getLocalizedString
    root = Path(xbmcvfs.translatePath(addon.getAddonInfo("path")))
    interpreter = Path("/usr/bin/python3")
    if not interpreter.is_file():
        dialog.ok("EmuELEC", text(31016))
        return
    sys.path.insert(0, str(root / "runtime"))
    from r13.storage import source_preferences

    sources = [name for name, setting in (("LOCAL", "r13_local_enabled"), ("USB", "r13_usb_enabled"))
               if addon.getSettingBool(setting)]
    if addon.getSettingBool("r13_usb_first"):
        sources.reverse()

    if sys.argv[0].startswith(f"plugin://{addon.getAddonInfo('id')}/"):
        handle = int(sys.argv[1])
        request = parse_qs(sys.argv[2][1:] if sys.argv[2].startswith("?") else sys.argv[2])
        if "action" not in request:
            options = [(source, text(31017).format(source)) for source in sources]
            options.append(("settings", text(31018)))
            for action, label in options:
                target = f"{sys.argv[0]}?{urlencode({'action': action})}"
                xbmcplugin.addDirectoryItem(handle, target, xbmcgui.ListItem(label), isFolder=True)
            xbmcplugin.endOfDirectory(handle, cacheToDisc=False)
            return
        xbmcplugin.endOfDirectory(handle, succeeded=False)
        actions = request.get("action", [])
        if len(actions) != 1:
            return
        source = actions[0]
        if source == "settings":
            addon.openSettings()
            return
        if source not in sources:
            return
    else:
        if not sources:
            dialog.ok("EmuELEC", text(31010))
            addon.openSettings()
            return
        selected = dialog.select(text(31011), sources) if len(sources) == 2 else 0
        if selected not in range(len(sources)):
            return
        source = sources[selected]

    try:
        preferences = source_preferences(addon)
        playback = json.loads(xbmc.executeJSONRPC(
            '{"jsonrpc":"2.0","id":1,"method":"Player.GetActivePlayers"}'))
        if not isinstance(playback.get("result"), list) or playback["result"]:
            dialog.ok("EmuELEC", text(31014))
            return
    except (AttributeError, ValueError):
        dialog.ok("EmuELEC", text(31015))
        return

    if not dialog.yesno("EmuELEC", text(31012).format(source)):
        return
    payload = base64.urlsafe_b64encode(json.dumps(preferences, separators=(",", ":")).encode())
    args = [str(interpreter), "-B", str(root / "runtime/supervisor.py"),
            "launch", "--authorize-device", "--confirm-pvr-cloud-idle",
            "--gaming-cloud-addon", "/storage/.kodi/addons/service.cloud.masqelec",
            "--gaming-source", source, "--source-preferences", payload.decode("ascii")]
    try:
        subprocess.run(args, check=True, timeout=15, capture_output=True)
    except (OSError, subprocess.SubprocessError):
        dialog.ok("EmuELEC", text(31013))


if __name__ == "__main__":
    main()
