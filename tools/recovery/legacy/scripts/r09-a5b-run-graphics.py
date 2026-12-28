"""R09-A5 supervised transition with production recovery and graphics profile."""
import hashlib
from pathlib import Path
import signal
import subprocess
import sys

ADDON = Path("/storage/.kodi/addons/script.masqelec.retro.prototype")
sys.path.insert(0, str(ADDON / "runtime"))
from supervisor import (FRONTEND, JOURNAL_PATH, LOCK_PATH, SUPERVISOR, SYSTEMD_RUN,
                        Journal, Supervisor, Systemd, interrupted, launch_command,
                        verify_trusted_install)
import activity_gate

stage = Path(__file__).resolve().parent
graphics = stage / "graphics"
probe = graphics / "bin/r03-hardware"
if len(sys.argv) != 4 or sys.argv[1] not in {"launch", "run"} or sys.argv[2] not in {"A", "B", "C"}:
    raise SystemExit("Uso: run.py launch A|B|C BOOT_ID")
action, profile, boot = sys.argv[1:]
library_dir = ADDON / "lib" if profile == "C" else stage / "sdl-original"


class Graphics(Systemd):
    def preflight(self):
        super().preflight()
        assert activity_gate.BOOT.read_text().strip() == boot
        activity_gate.pvr()
        activity_gate.cloud()
        activity_gate.firmware()
        activity_gate.pad()
        activity_gate.thermal()

    def start_frontend(self):
        self.call(SYSTEMD_RUN, f"--unit={FRONTEND}", *self.runtime_options(),
                  f"--property=BindsTo={SUPERVISOR}", f"--property=After={SUPERVISOR}",
                  "--property=RuntimeMaxSec=260s",
                  str(stage / "runtime/graphics-launch"), str(probe), profile, str(library_dir))


if __name__ == "__main__":
    verify_trusted_install(ADDON)
    if action == "run":
        signal.signal(signal.SIGTERM, interrupted)
        signal.signal(signal.SIGINT, interrupted)
        sys.exit(0 if Supervisor(Journal(JOURNAL_PATH, LOCK_PATH),
                                 Graphics(ADDON, manual_clearance=True)).run() else 1)
    if Path("/proc/sys/kernel/random/boot_id").read_text().strip() != boot:
        raise SystemExit("Solicitud física o boot ID inesperados")
    archive = stage / "graphics.tar.gz"
    if hashlib.sha256(archive.read_bytes()).hexdigest() != "30912425a173c69425a44f15077fa1a7d531270b33c8c5c1202aa7adb0a7b30c":
        raise SystemExit("Hash de sonda gráfica incorrecto")
    if profile == "C" and 'version="0.0.6"' not in (ADDON / "addon.xml").read_text():
        raise SystemExit("El perfil C requiere comprobar primero la instalación de 0.0.6")
    subprocess.run(["sha256sum", "-c", "SHA256SUMS"], cwd=stage, check=True)
    subprocess.run(["sha256sum", "-c", "SHA256SUMS"], cwd=graphics, check=True)
    subprocess.run(["sha256sum", "-c", "SHA256SUMS"], cwd=ADDON, check=True)
    paths = [stage, graphics, probe.parent, probe, stage / "runtime",
             stage / "runtime/graphics-launch", library_dir]
    if profile != "C":
        paths.append(library_dir / "libSDL2-2.0.so.0")
    for path in paths:
        info = path.lstat()
        if info.st_uid != 0 or info.st_mode & 0o022 or path.is_symlink():
            raise SystemExit(f"Ruta de sonda insegura: {path}")
    command = launch_command(sys.executable, ADDON / "runtime/supervisor.py")
    subprocess.run([*command[:-5], sys.executable, "-B", __file__, "run", profile, boot], check=True, timeout=16)
