"""R09-A3 fixtures: real systemd lifetime, production journal, fake services only."""
import json
import os
from pathlib import Path
import shlex
import signal
import subprocess
import sys
import time

from supervisor import Journal, Supervisor, interrupted

ROOT = Path(__file__).resolve().parent
PREFIX = "masqelec-r09a3-"
PYTHON = "/usr/bin/python3"


def cmd(*args, check=True):
    return subprocess.run(args, text=True, capture_output=True, timeout=16, check=check)


def unit(test, name):
    assert test in {"term", "kill", "timeout", "oldboot"}
    assert name in {"super", "recover", "media", "front"}
    return PREFIX + test + "-" + name + ".service"


def ctl(action, name, *options, check=True):
    assert name.startswith(PREFIX)
    return cmd("systemctl", action, *options, name, check=check)


def prop(name, key):
    return ctl("show", name, "--value", "-p", key, check=False).stdout.strip()


def active(name):
    return ctl("is-active", name, "--quiet", check=False).returncode == 0


def wait_for(predicate, seconds=12):
    until = time.monotonic() + seconds
    while time.monotonic() < until:
        if predicate():
            return
        time.sleep(0.1)
    raise RuntimeError("timeout esperando estado del fixture")


class Fixture:
    def __init__(self, case):
        self.case = case
        self.media = unit(case, "media")
        self.front = unit(case, "front")

    def preflight(self):
        assert self.kodi_active()

    def kodi_active(self):
        return active(self.media)

    def start_kodi(self):
        cmd("/usr/bin/systemd-run", "--collect", f"--unit={self.media}",
            "--property=RuntimeMaxSec=60s", "/bin/sleep", "59")
        wait_for(self.kodi_active)

    def stop_kodi(self):
        ctl("stop", self.media)
        assert not self.kodi_active()

    def prepare(self):
        pass

    def start_frontend(self):
        path = ROOT / self.case / "descendants"
        cmd("/usr/bin/systemd-run", "--collect", f"--unit={self.front}",
            "--property=KillMode=control-group", "--property=TimeoutStopSec=1s",
            "--property=RuntimeMaxSec=35s",
            f"--property=BindsTo={unit(self.case, 'super')}",
            f"--property=After={unit(self.case, 'super')}",
            PYTHON, "-B", __file__, "tree", self.case)
        wait_for(path.is_file)

    def wait_frontend(self):
        signal.pause()

    def stop_frontend(self):
        if active(self.front):
            ctl("stop", self.front)
        wait_for(lambda: not active(self.front))

    def cleanup(self):
        pass


def tree(case):
    child = os.fork()
    if child == 0:
        signal.signal(signal.SIGTERM, signal.SIG_IGN)
        grandchild = os.fork()
        if grandchild == 0:
            while True:
                signal.pause()
        path = ROOT / case / "descendants"
        path.write_text(f"{os.getppid()} {os.getpid()} {grandchild}\n")
        while True:
            signal.pause()
    while True:
        signal.pause()


def journal(case, boot_id=None):
    return Journal(ROOT / case / "persistent", ROOT / case / "locks", boot_id)


def worker(case, role):
    signal.signal(signal.SIGTERM, interrupted)
    p = Fixture(case)
    j = journal(case)
    (ROOT / case / (role + "-cgroup")).write_text(Path("/proc/self/cgroup").read_text())
    owner = Supervisor(j, p)
    result = owner.run() if role == "super" else owner.recover()
    if role == "recover":
        state = json.loads((j.path / "state.json").read_text())
        (ROOT / case / "recovery-result").write_text(json.dumps(state))
        return 0 if not state["restore_pending"] else 1
    return 0 if result else 1


def exercise(case):
    root = ROOT / case
    root.mkdir()
    p = Fixture(case)
    p.start_kodi()
    s = unit(case, "super")
    r = unit(case, "recover")
    hook = shlex.join(["/usr/bin/systemd-run", "--no-block", "--collect", f"--unit={r}",
                       "--property=Type=oneshot", "--property=TimeoutStartSec=12s",
                       "--property=Restart=no", PYTHON, "-B", __file__, "recover", case])
    try:
        cmd("/usr/bin/systemd-run", "--collect", f"--unit={s}",
            "--property=Type=exec", "--property=Restart=no", "--property=KillMode=control-group",
            "--property=TimeoutStopSec=4s", f"--property=ExecStopPost={hook}",
            f"--property=RuntimeMaxSec={'4s' if case == 'timeout' else '30s'}",
            PYTHON, "-B", __file__, "super", case)
        wait_for(lambda: (root / "descendants").is_file() and not p.kodi_active())
        descendants = [int(x) for x in (root / "descendants").read_text().split()]
        assert len(descendants) == 3 and all(Path(f"/proc/{pid}").exists() for pid in descendants)
        front_group = prop(p.front, "ControlGroup")
        super_group = prop(s, "ControlGroup")
        assert front_group.endswith("/" + p.front) and super_group.endswith("/" + s)
        if case in {"term", "kill"}:
            ctl("kill", s, "--kill-whom=main", f"--signal=SIG{case.upper()}")
        wait_for(lambda: (root / "recovery-result").is_file() and p.kodi_active())
        wait_for(lambda: not any(Path(f"/proc/{pid}").exists() for pid in descendants), 8)
        state = json.loads((root / "recovery-result").read_text())
        assert not state["restore_pending"] and not state["frontend_pending"]
        primary = (root / "super-cgroup").read_text()
        recovery = (root / "recover-cgroup").read_text()
        assert primary != recovery and s in primary and r in recovery
        old_pid = prop(p.media, "MainPID")
        assert old_pid.isdecimal() and int(old_pid)
        time.sleep(0.4)
        assert prop(p.media, "MainPID") == old_pid and not active(s) and not active(r)
        transitions = (root / "persistent/transitions.jsonl").read_text().splitlines()
        assert sum(json.loads(line)["phase"] == "STARTING_KODI" for line in transitions) == 1
        print(f"PASS {case}: fixture cgroups separados {super_group} {front_group} {r}, descendientes {descendants} eliminados, fase {state['phase']}, arranque único", flush=True)
    finally:
        for name in (s, r, p.front, p.media):
            if active(name):
                ctl("stop", name, check=False)


def oldboot():
    case = "oldboot"
    (ROOT / case).mkdir()
    stale = journal(case, "fixture-prior-boot")
    stale.write("RUNNING", restore_pending=True, frontend_pending=True)
    (stale.path / ".state-incomplete").write_text("{")
    p = Fixture(case)
    try:
        cmd("/usr/bin/systemd-run", "--wait", "--pipe", "--collect",
            f"--unit={unit(case, 'recover')}", "--property=Type=oneshot",
            "--property=TimeoutStartSec=12s", PYTHON, "-B", __file__, "recover", case)
        state = json.loads((stale.path / "state.json").read_text())
        assert state["previous_boot_id"] == "fixture-prior-boot"
        assert not state["restore_pending"] and p.kodi_active() and not active(p.front)
        assert not (stale.path / ".state-incomplete").exists()
        print("PASS oldboot: estado persistente reconciliado, temporal truncado descartado, solo medio ficticio", flush=True)
    finally:
        if p.kodi_active():
            ctl("stop", p.media, check=False)


if __name__ == "__main__":
    if len(sys.argv) == 3:
        if sys.argv[1] == "tree":
            tree(sys.argv[2])
        sys.exit(worker(sys.argv[2], sys.argv[1]))
    failed = False
    for case in ("term", "kill", "timeout", "oldboot"):
        try:
            oldboot() if case == "oldboot" else exercise(case)
        except Exception as error:
            failed = True
            print(f"FAIL {case}: {error!r}", flush=True)
    sys.exit(1 if failed else 0)
