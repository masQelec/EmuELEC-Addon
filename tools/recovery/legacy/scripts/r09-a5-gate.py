"""R09-A5 pre-Kodi gate. No command in this program starts emulation or stops Kodi."""
import hashlib
import json
import os
from pathlib import Path
import re
import socket
import sqlite3
import stat
import subprocess
import sys
import time
from urllib.request import build_opener, ProxyHandler, HTTPRedirectHandler
from xml.etree import ElementTree

ADDON = "script.masqelec.retro.prototype"
ROOT = Path("/storage/.kodi/addons") / ADDON
TIMER = "masqelec-retro-boot-recovery.timer"
SUP = "masqelec-retro-supervisor.service"
FRONT = "masqelec-retro-frontend.service"
TVH = "service.tvheadend43.service"
BOOT = Path("/proc/sys/kernel/random/boot_id")
JOURNAL = Path("/storage/.config/masqelec-retro-prototype-supervisor/state.json")
SHA = "f87e55c09f7d52f3f2004d73f4f8532e14e77e989ef10ff5ac09f81e35d8ecbb"
FIELDS = ["LoadState", "ActiveState", "MainPID", "ControlGroup", "UnitFileState"]
results = {}


def call(*args, check=True):
    done = subprocess.run(args, check=False, text=True, capture_output=True, timeout=30)
    if check and done.returncode:
        raise RuntimeError(f"{args[0]} rc={done.returncode}: {done.stderr.strip()}")
    return done.stdout.strip()


def unit(name):
    lines = call("systemctl", "show", *[f"--property={field}" for field in FIELDS], name, check=False)
    return dict(line.split("=", 1) for line in lines.splitlines() if "=" in line)


def report(name, state, detail):
    results[name] = state
    print(state, name, detail, flush=True)


def safe(name, function, on_error="FAIL"):
    try:
        detail = function()
        report(name, "PASS", detail)
    except Exception as error:
        report(name, on_error, str(error))


def safe_idle(snapshot):
    assert BOOT.read_text().strip() == snapshot["boot"], "boot ID cambió"
    for service in ("kodi.service", TVH):
        now = unit(service)
        assert now["ActiveState"] == "active" and now["MainPID"] != "0", service
        assert now["MainPID"] == snapshot[service], f"{service} cambió de PID"
    for service in (SUP, FRONT):
        assert unit(service)["ActiveState"] in {"inactive", "failed"}, service


def trusted():
    manifest = ROOT / "SHA256SUMS"
    assert hashlib.sha256(manifest.read_bytes()).hexdigest() == SHA
    call("sha256sum", "--check", str(manifest)) if Path.cwd() == ROOT else call(
        "sh", "-c", 'cd "$1" && sha256sum -c SHA256SUMS >/dev/null', "manifest", str(ROOT))
    doc = ElementTree.parse(ROOT / "addon.xml").getroot()
    assert doc.attrib["id"] == ADDON and doc.attrib["version"] == "0.0.5"
    assert [node.attrib["point"] for node in doc.findall("extension")] == [
        "xbmc.python.script", "xbmc.addon.metadata"]
    for path in (ROOT / "runtime/supervisor.py", ROOT / "runtime/seccomp-launch"):
        s = path.lstat()
        assert stat.S_ISREG(s.st_mode) and s.st_uid == s.st_gid == 0
        assert stat.S_IMODE(s.st_mode) == 0o755
    return SHA


def canary():
    path = ROOT / "runtime/supervisor.py"
    assert "PASS unidad canario" in call("/usr/bin/python3", "-B", str(path),
                                         "isolation-check", "--authorize-device")
    mount = Path("/var/lib/private/masqelec_retro")
    data = Path("/storage/.masqelec-retro/data")
    info = data.stat()
    assert mount.samefile(data) and info.st_uid > 0 and info.st_gid > 0
    assert stat.S_IMODE(info.st_mode) == 0o700 and data.parent.stat().st_uid == 0
    props = call("systemctl", "show", "-p", "LoadState", "var-lib-private-masqelec_retro.mount")
    assert props == "LoadState=loaded"
    return f"perfil instalado; UID={info.st_uid} GID={info.st_gid} datos 0700"


def verify_recovery(snapshot):
    assert not JOURNAL.is_symlink()
    if JOURNAL.exists():
        state = json.loads(JOURNAL.read_text())
        assert state["restore_pending"] is False and not state.get("frontend_pending")
    safe_idle(snapshot)
    path = ROOT / "runtime/supervisor.py"
    call("systemd-run", "--wait", "--pipe", "--collect",
         "--unit=masqelec-retro-recovery.service", "--property=Type=oneshot",
         "--property=TimeoutStartSec=20s", "--property=Restart=no",
         "/usr/bin/python3", "-B", str(path), "recover", "--authorize-device")
    safe_idle(snapshot)
    return "unidad independiente de producción ejecutada en reposo; precedentes SIGTERM/SIGKILL en A3-D"


def arm(snapshot):
    safe_idle(snapshot)
    for name in (TIMER, "masqelec-retro-boot-recovery.service"):
        installed = Path("/storage/.config/system.d") / name
        assert installed.read_bytes() == (ROOT / "recovery" / name).read_bytes()
        assert unit(name)["LoadState"] == "loaded"
    assert not JOURNAL.is_symlink()
    if JOURNAL.exists():
        state = json.loads(JOURNAL.read_text())
        assert state["restore_pending"] is False and not state.get("frontend_pending")
    call("systemctl", "enable", "--now", TIMER)
    call("systemctl", "is-enabled", "--quiet", TIMER)
    call("systemctl", "is-active", "--quiet", TIMER)
    safe_idle(snapshot)
    return call("systemctl", "show", "-p", "UnitFileState", "-p", "ActiveState", "-p", "SubState",
                "-p", "NextElapseUSecMonotonic", "-p", "RemainAfterElapse", TIMER).replace("\n", " ")


class NoRedirect(HTTPRedirectHandler):
    def redirect_request(self, *args, **kwargs):
        return None


def pvr():
    opener = build_opener(ProxyHandler({}), NoRedirect())
    measurements = []
    for path in ("status/subscriptions", "dvr/entry/grid_upcoming"):
        with opener.open("http://127.0.0.1:9981/api/" + path, timeout=4) as response:
            payload = json.load(response)
        entries = payload["entries"]
        total = payload.get("totalCount", payload.get("total"))
        assert type(total) is int and total == len(entries), f"lectura incompleta de {path}"
        measurements.append(f"{path}={total}")
        assert not total, f"{path} contiene {total} entradas; sin ventana validada"
    return ", ".join(measurements)


def cloud():
    mounts = [line.split()[1] for line in Path("/proc/mounts").read_text().splitlines()
              if line.split()[2] == "fuse.rclone" and line.split()[1].startswith("/storage/.mnt/cloud/")]
    assert len(mounts) == 2, mounts
    lock = Path("/storage/.kodi/userdata/addon_data/service.cloud.masqelec/firmware/firmware.lock")
    if lock.exists():
        s = lock.stat()
        key = f"{os.major(s.st_dev):02x}:{os.minor(s.st_dev):02x}:{s.st_ino}"
        assert not any(key in line.split() for line in Path("/proc/locks").read_text().splitlines()), "firmware.lock ocupado"
    return f"{sorted(mounts)}; sin cierre de firmware observado"


def firmware():
    staging = Path("/storage/.update")
    assert staging.is_dir() and not staging.is_symlink()
    assert not list(staging.iterdir()), "hay elementos en .update"
    up = unit("update-bl301.service")
    assert up["ActiveState"] in {"inactive", "failed"}, up
    return ".update vacío; update-bl301.service inactivo"


def thermal():
    zones = sorted(Path("/sys/class/thermal").glob("thermal_zone*"))
    assert zones
    details = []
    for zone in zones:
        if not (zone / "temp").is_file():
            continue
        temperature = int((zone / "temp").read_text())
        thresholds = [int(p.read_text()) for p in zone.glob("trip_point_*_temp")]
        assert 0 < temperature < 70000, f"{zone.name} fuera del umbral conservador (70 °C)"
        if thresholds:
            assert temperature < min(x for x in thresholds if x > 0), f"{zone.name} en un umbral térmico"
        details.append(f"{(zone/'type').read_text().strip()}={temperature / 1000:g} °C, trips={thresholds}")
    assert details
    return "; ".join(details)


def storage():
    fs = os.statvfs("/storage")
    available = fs.f_bavail * fs.f_frsize
    assert available >= 192 * 1024**2
    return f"{available / 1024**3:.2f} GiB disponibles"


def pad():
    physical = []
    observed = []
    for node in sorted(Path("/sys/class/input").glob("js*")):
        dev = node / "device"
        kind = (dev / "id/bustype").read_text().strip()
        name = (dev / "name").read_text().strip()
        observed.append(f"{node.name} {kind} {name}")
        if kind in {"0003", "0005"} and not any(word in name.lower() for word in ("vnc", "virtual")):
            physical.append(observed[-1])
    assert physical, f"sin gamepad físico detectado; vistos: {observed or 'ninguno'}"
    return "; ".join(physical)


def addon_state():
    dbs = list(Path("/storage/.kodi/userdata/Database").glob("Addons*.db"))
    database = max(dbs, key=lambda p: int(re.search(r"(\d+)$", p.stem)[1]))
    with sqlite3.connect(database.as_uri() + "?mode=ro", uri=True) as db:
        return db.execute("SELECT enabled FROM installed WHERE addonID=?", (ADDON,)).fetchone()[0]


def kodi_rpc(method, parameters):
    payload = json.dumps({"jsonrpc": "2.0", "id": 1, "method": method, "params": parameters}).encode()
    with socket.create_connection(("127.0.0.1", 9090), timeout=3) as sock:
        sock.sendall(payload)
        data = b""
        while len(data) < 65536:
            chunk = sock.recv(4096)
            if not chunk:
                break
            data += chunk
            try:
                reply = json.loads(data)
            except ValueError:
                continue
            assert reply.get("id") == 1 and "result" in reply, reply.get("error")
            return reply["result"]
    raise RuntimeError("Respuesta JSON-RPC incompleta")


def enable(snapshot):
    safe_idle(snapshot)
    before = addon_state()
    if before == 0:
        details = kodi_rpc("Addons.GetAddonDetails", {"addonid": ADDON, "properties": ["enabled"]})
        assert details["addon"]["enabled"] is False
        assert kodi_rpc("Addons.SetAddonEnabled", {"addonid": ADDON, "enabled": True}) == "OK"
    for _ in range(8):
        if addon_state() == 1:
            safe_idle(snapshot)
            return f"enabled={before}→1; supervisor y frontend inactivos"
        time.sleep(0.25)
    raise RuntimeError("Kodi no confirmó enabled=1")


def main():
    snapshot = {"boot": BOOT.read_text().strip(), "kodi.service": unit("kodi.service")["MainPID"],
                TVH: unit(TVH)["MainPID"]}
    print("BASELINE", json.dumps(snapshot), flush=True)
    if len(sys.argv) != 2 or snapshot["boot"] != sys.argv[1]:
        report("boot ID", "BLOCKED", "el NG cambió de arranque respecto a la línea base de Ubuntu")
        return 2
    safe("reposo inicial", lambda: safe_idle(snapshot))
    safe("integridad 0.0.5", trusted)
    if results["integridad 0.0.5"] == "PASS" and results["reposo inicial"] == "PASS":
        safe("canario e identidad", canary)
        safe("recuperación independiente", lambda: verify_recovery(snapshot))
        if results["recuperación independiente"] == "PASS":
            safe("temporizador armado", lambda: arm(snapshot))
        safe("habilitación sin lanzamiento", lambda: enable(snapshot), "BLOCKED")
    safe("Tvheadend grabaciones y clientes", pvr, "BLOCKED")
    safe("Cloud observaciones", cloud, "BLOCKED")
    safe("firmware pendiente local", firmware, "BLOCKED")
    safe("espacio", storage)
    safe("temperatura", thermal, "BLOCKED")
    safe("mando físico o alternativa", pad, "BLOCKED")
    safe("continuidad final", lambda: safe_idle(snapshot))
    report("ventana manual PVR/Cloud", "BLOCKED", "pendiente confirmación explícita de esta ventana")
    print("RESULTS", json.dumps(results, ensure_ascii=False), flush=True)
    return 0 if all(value == "PASS" for value in results.values()) else 2


if __name__ == "__main__":
    sys.exit(main())
