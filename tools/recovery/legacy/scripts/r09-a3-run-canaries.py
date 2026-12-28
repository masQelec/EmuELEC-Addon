"""Run project-only canaries. No operation names a real service as a target."""
import os
from pathlib import Path
import subprocess
import sys

from supervisor import Systemd

stage = Path(sys.argv[1])
identity = ["--property=DynamicUser=yes", "--property=User=masqelec-r09a3-runner"]
def run(*args, expected=0):
    proc = subprocess.run(args, text=True, capture_output=True, timeout=30)
    print("+", *args, "\n", proc.stdout, proc.stderr, "exit", proc.returncode, flush=True)
    return proc.returncode == expected

base = ["/usr/bin/systemd-run", "--wait", "--pipe", "--collect",
        *identity,
        "--property=NoNewPrivileges=yes", "--property=CapabilityBoundingSet=",
        "--property=RuntimeMaxSec=15s"]
probe = str(stage / "seccomp-probe-ng/runtime/seccomp-launch")
if "--canary-only" not in sys.argv:
    results = []
    for name, action, code in (("probe", "--probe", 0), ("reject", "--probe-fail", 125),
                               ("naked", "--verify", 125), ("target", "--frontend", 125)):
        results.append(run(*base, f"--unit=masqelec-r09a3-{name}.service", probe, action, expected=code))
    results.append(run(*base, "--unit=masqelec-r09a3-parent.service",
                       "/usr/bin/python3", "-B", str(stage / "parent.py"), probe))
    print("R09-A3-B", "PASS" if all(results) else "FAIL", flush=True)
else:
    results = []
options = [option for option in Systemd.runtime_options()
           if not option.startswith(("--property=User=", "--property=Environment=",
                                     "--property=RuntimeDirectory=", "--property=ReadWritePaths="))]
options += [*identity,
            "--property=RuntimeDirectory=masqelec-r09a3-runtime", "--property=RuntimeMaxSec=15s",
            f"--property=ReadWritePaths={stage}/data /run/masqelec-r09a3-runtime"]
canary = run("/usr/bin/systemd-run", "--wait", "--pipe", "--collect",
             "--unit=masqelec-r09a3-canary.service", *options,
             "/usr/bin/python3", "-B", str(stage / "canary.py"), str(stage),
             os.readlink("/proc/1/ns/mnt"), os.readlink("/proc/1/ns/net"))
print("R09-A3-C", "PASS" if canary else "FAIL", flush=True)
sys.exit(0 if all(results) and canary else 1)
