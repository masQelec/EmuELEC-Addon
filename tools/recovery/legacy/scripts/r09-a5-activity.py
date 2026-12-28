"""Supplemental read-only observations, without printing client or recording data."""
import json
from pathlib import Path
import time
from urllib.request import build_opener, ProxyHandler, HTTPRedirectHandler


class NoRedirect(HTTPRedirectHandler):
    def redirect_request(self, *args, **kwargs):
        return None


opener = build_opener(ProxyHandler({}), NoRedirect())
for path in ("status/subscriptions", "dvr/entry/grid_upcoming"):
    try:
        with opener.open("http://127.0.0.1:9981/api/" + path, timeout=4) as response:
            payload = json.load(response)
        entries = payload["entries"]
        total = payload.get("totalCount", payload.get("total"))
        if type(total) is not int or total != len(entries):
            print(path, "BLOCKED: respuesta parcial o inválida")
            continue
        print(path, "total", total)
        if path.startswith("dvr"):
            now = int(time.time())
            active = sum(int(e["start"]) <= now < int(e["stop"]) for e in entries)
            future = [int(e["start"]) - now for e in entries if int(e["start"]) > now]
            print("DVR activos visibles", active, "próximo DVR segundos", min(future, default=None))
    except (OSError, ValueError, TypeError, KeyError) as error:
        print(path, "BLOCKED:", type(error).__name__)
path = Path("/storage/.kodi/userdata/addon_data/service.cloud.masqelec/firmware/state/transaction.json")
try:
    if path.is_symlink():
        raise ValueError
    stage = json.loads(path.read_text())["phase"]
    terminal = {"COMPLETED", "BLOCKED", "FAILED", "CANCELLED"}
    active = {"VERIFIED", "HANDOFF_INTENT", "STAGED", "REBOOT_PENDING", "POST_BOOT_VERIFY"}
    if stage not in terminal | active:
        raise ValueError
    print("Cloud transacción firmware", stage, "sin pendiente observado" if stage in terminal else "BLOCKED")
except FileNotFoundError:
    print("Cloud transacción firmware: sin journal activo observado")
except (OSError, ValueError, TypeError, KeyError) as error:
    print("Cloud transacción firmware BLOCKED:", type(error).__name__)
