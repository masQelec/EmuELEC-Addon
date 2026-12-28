"""Materialize the six unit definitions for offline systemd-analyze verify."""
import shutil
from pathlib import Path

from supervisor import FRONTEND, ISOLATION, RECOVERY, SUPERVISOR, Systemd, launch_command

lab = Path.cwd()
prototype = lab / "runtime/prototype"
out = lab / "build/r09-a2c/units"
out.mkdir(parents=True, exist_ok=True)
for path in (prototype / "recovery").iterdir():
    shutil.copyfile(path, out / path.name)
launcher = lab / "build/r09-a2c-host/runtime/seccomp-launch"
runtime = [arg.removeprefix("--property=") for arg in Systemd.runtime_options()]
dependencies = [option for option in runtime if option.startswith(("Requires=", "After="))]
runtime = [option for option in runtime if option not in dependencies]
unit = "[Unit]\n" + "\n".join(dependencies) + "\n"
(out / FRONTEND).write_text(
    unit + f"BindsTo={SUPERVISOR}\nAfter={SUPERVISOR}\n[Service]\n"
    + "\n".join(runtime) + f"\nExecStart={launcher} --frontend\n")
(out / ISOLATION).write_text(
    unit + "[Service]\n" + "\n".join(runtime)
    + f"\nTimeoutStartSec=15s\nRuntimeMaxSec=15s\nExecStart={launcher} --unit-probe\n")
script = str(prototype / "supervisor.py")
args = launch_command("/usr/bin/python3", script)
options = [arg.removeprefix("--property=") for arg in args if arg.startswith("--property=")]
(out / SUPERVISOR).write_text(
    "[Service]\n" + "\n".join(options) + "\nExecStart=" + " ".join(args[-5:]) + "\n")
(out / RECOVERY).write_text(
    "[Service]\nType=oneshot\nTimeoutStartSec=480s\nRestart=no\n"
    f"ExecStart=/usr/bin/python3 {script} recover --authorize-device\n")
