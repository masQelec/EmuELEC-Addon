#!/bin/sh
set -eu
export LC_ALL=C
printf 'UTC='; date -u '+%Y-%m-%dT%H:%M:%SZ'
uname -srm
grep -E '^(VERSION|VERSION_ID|COREELEC_ARCH)=' /etc/os-release
systemctl --version | head -n 2
df -Pk /storage
printf 'BOOT_ID='; cat /proc/sys/kernel/random/boot_id
for u in kodi.service service.tvheadend43.service; do
    printf '\nUNIT=%s\n' "$u"
    systemctl show -p ActiveState -p SubState -p MainPID -p ControlGroup "$u"
    systemctl is-active --quiet "$u"
done
awk '$2 ~ /^\/storage\/\.mnt\/cloud\// || $3 ~ /^cgroup/ || $2 == "/flash" {print $2,$3,$4}' /proc/mounts
awk '/^[[:space:]]*<addon[[:space:]]/ {print; exit}' /storage/.kodi/addons/service.cloud.masqelec/addon.xml 2>/dev/null || :
systemctl list-units --all --no-pager 'masqelec-r09a3-*'
for file in /etc/os-release /usr/lib/systemd/system/kodi.service /usr/lib/kodi/kodi.sh /storage/.config/system.d/kodi.service.d/*.conf; do
    if [ -f "$file" ]; then sha256sum "$file"; fi
done
/usr/bin/python3 -B - <<'PY'
import os
from pathlib import Path
import json
from urllib.request import build_opener, ProxyHandler, HTTPRedirectHandler
class NoRedirect(HTTPRedirectHandler):
    def redirect_request(self, *args, **kwargs):
        return None
opener = build_opener(ProxyHandler({}), NoRedirect())
for path in ('status/subscriptions', 'dvr/entry/grid_upcoming'):
    try:
        with opener.open('http://127.0.0.1:9981/api/' + path, timeout=4) as response:
            payload = json.load(response)
        print(path, 'total:', payload.get('totalCount', payload.get('total', 'desconocido')),
              'visibles:', len(payload['entries']))
    except (OSError, ValueError, KeyError) as error:
        print(path, 'DESCONOCIDO', type(error).__name__)
try:
    st = Path('/storage/.kodi/userdata/addon_data/service.cloud.masqelec/firmware/firmware.lock').stat()
    key = f'{os.major(st.st_dev):02x}:{os.minor(st.st_dev):02x}:{st.st_ino}'
    held = any(key in line.split() for line in Path('/proc/locks').read_text().splitlines())
    print('Cloud firmware.lock:', 'ocupado' if held else 'sin cierre observado')
except FileNotFoundError:
    print('Cloud firmware.lock: no existe')
PY
