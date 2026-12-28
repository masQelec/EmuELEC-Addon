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
probe = stage / "bin/r03-hardware"
boot = "8973fa59-c620-4f82-ad8d-6ddfe94e048a"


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
                  str(stage / "runtime/graphics-launch"), str(probe))


if __name__ == "__main__":
    verify_trusted_install(ADDON)
    if sys.argv[1:] == ["run"]:
        signal.signal(signal.SIGTERM, interrupted)
        signal.signal(signal.SIGINT, interrupted)
        sys.exit(0 if Supervisor(Journal(JOURNAL_PATH, LOCK_PATH),
                                 Graphics(ADDON, manual_clearance=True)).run() else 1)
    if sys.argv[1:] != ["launch"] or Path("/proc/sys/kernel/random/boot_id").read_text().strip() != boot:
        raise SystemExit("Solicitud física o boot ID inesperados")
    archive = stage / "graphics.tar.gz"
    if hashlib.sha256(archive.read_bytes()).hexdigest() != "30912425a173c69425a44f15077fa1a7d531270b33c8c5c1202aa7adb0a7b30c":
        raise SystemExit("Hash de sonda gráfica incorrecto")
    for path in (stage, probe, stage / "runtime/graphics-launch"):
        info = path.lstat()
        if info.st_uid != 0 or info.st_mode & 0o022 or path.is_symlink():
            raise SystemExit(f"Ruta de sonda insegura: {path}")
    command = launch_command(sys.executable, ADDON / "runtime/supervisor.py")
    subprocess.run([*command[:-5], sys.executable, "-B", __file__, "run"], check=True, timeout=16)
