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
    from r13.storage import observed_block_devices, observed_mounts, resolve_usb, source_preferences

    from r20.migration import migrate_userdata

    try:
        # A previous installation keeps all runtime data and settings for rollback.
        if migrate_userdata(Path(xbmcvfs.translatePath("special://profile/addon_data"))):
            addon = xbmcaddon.Addon()
            text = addon.getLocalizedString
    except (OSError, ValueError):
        dialog.ok("EmuELEC", text(31022))
        return

    if sys.argv[0].startswith(f"plugin://{addon.getAddonInfo('id')}/"):
        handle = int(sys.argv[1])
        request = parse_qs(sys.argv[2].lstrip("?"))
        if "action" not in request:
            art = {kind: str(root / "resources" / filename)
                   for kind, filename in (("icon", "icon.png"), ("fanart", "fanart.jpg"))
                   if (root / "resources" / filename).is_file()}
            for action, label in (("start", text(31020)), ("settings", text(31018))):
                target = f"{sys.argv[0]}?{urlencode({'action': action})}"
                item = xbmcgui.ListItem(label)
                if art:
                    item.setArt(art)
                xbmcplugin.addDirectoryItem(handle, target, item, isFolder=True)
            xbmcplugin.endOfDirectory(handle, cacheToDisc=False)
            return
        xbmcplugin.endOfDirectory(handle, succeeded=False)
        actions = request.get("action", [])
        if actions == ["settings"]:
            addon.openSettings()
            return
        if actions != ["start"]:
            return

    if not addon.getSettingBool("r13_usb_enabled"):
        dialog.ok("EmuELEC", text(31021))
        return
    source = "USB"
    try:
        preferences = {**source_preferences(addon), "common_layout": True}
        mounts = observed_mounts()
        if not resolve_usb(observed_block_devices(mounts=mounts), mounts, enabled=True,
                           selectors=tuple({"uuid": uuid} for uuid in preferences["usb_uuids"]),
                           folder=preferences["usb_rom_root"], common_layout=True):
            dialog.ok("EmuELEC", text(31021))
            return
        playback = json.loads(xbmc.executeJSONRPC(
            '{"jsonrpc":"2.0","id":1,"method":"Player.GetActivePlayers"}'))
        if not isinstance(playback.get("result"), list) or playback["result"]:
            dialog.ok("EmuELEC", text(31014))
            return
    except (AttributeError, OSError, ValueError):
        dialog.ok("EmuELEC", text(31015))
        return

    if not dialog.yesno("EmuELEC", text(31023)):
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
