"""Start the input-only diagnostic in the installed production isolation profile."""
from pathlib import Path
import subprocess
import sys

addon = Path("/storage/.kodi/addons/script.masqelec.retro.prototype")
sys.path.insert(0, str(addon / "runtime"))
from supervisor import FRONTEND, SUPERVISOR, Systemd, verify_trusted_install

stage = Path(sys.argv[1])
platform = Systemd(addon)
if any(platform.unit_status(name)[0] not in {"inactive", "failed"} for name in (FRONTEND, SUPERVISOR)):
    raise SystemExit("Sesión activa; sonda de entrada cancelada")
verify_trusted_install(addon)
platform.check_isolation()
argv = ["/usr/bin/systemd-run", "--wait", "--pipe", "--collect",
        "--unit=masqelec-retro-input-probe.service", *platform.runtime_options(),
        "--property=RuntimeMaxSec=55s", "--property=TimeoutStartSec=10s",
        str(stage / "runtime/input-probe"), "/dev/input/event10"]
sys.exit(subprocess.run(argv, timeout=60).returncode)
