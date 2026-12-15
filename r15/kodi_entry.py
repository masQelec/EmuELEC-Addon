"""Kodi entry point for the explicitly authorized prototype session."""
from pathlib import Path
import subprocess

import xbmcaddon
import xbmcgui
import xbmcvfs


def main():
    dialog = xbmcgui.Dialog()
    root = Path(xbmcvfs.translatePath(xbmcaddon.Addon().getAddonInfo("path")))
    interpreter = Path("/usr/bin/python3")
    if not interpreter.is_file():
        dialog.ok("EmuELEC", "El anfitrión no ofrece Python 3 independiente.")
        return
    if not dialog.yesno("EmuELEC experimental",
                        "Kodi se detendrá. Continúa solo si esta prueba física "
                        "está autorizada y has confirmado que PVR y Cloud están inactivos."):
        return
    args = [str(interpreter), str(root / "runtime/supervisor.py"),
            "launch", "--authorize-device", "--confirm-pvr-cloud-idle",
            "--gaming-cloud-addon", "/storage/.kodi/addons/service.cloud.masqelec",
            "--gaming-source", "LOCAL"]
    try:
        # The command returns after systemd accepts the unit. Kodi may exit
        # while the supervisor owns the session.
        subprocess.run(args, check=True, timeout=15, capture_output=True)
    except (OSError, subprocess.SubprocessError) as error:
        dialog.ok("EmuELEC", f"No se pudo solicitar la sesión: {error}")


if __name__ == "__main__":
    main()
