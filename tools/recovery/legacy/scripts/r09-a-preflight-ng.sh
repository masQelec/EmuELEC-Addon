#!/bin/sh
# Stream to the decoder over SSH. All output is persisted on the operator host.
export LC_ALL=C
section() { printf '\n== %s ==\n' "$1"; }

section 'R09-A1: firmware, kernel y arquitectura'
date -u '+%Y-%m-%dT%H:%M:%SZ'
uname -srm
grep -E '^(NAME|VERSION|VERSION_ID|ID|COREELEC_ARCH|LIBREELEC_ARCH|COREELEC_DEVICE)=' /etc/os-release
command -v getconf >/dev/null && getconf LONG_BIT
for p in /proc/device-tree/model /proc/device-tree/compatible; do
    if [ -r "$p" ]; then tr '\000' '\n' < "$p"; fi
done
id -u

section 'R09-A2: espacio, montajes y herramientas'
df -Pk /storage
awk '$2=="/" || $2=="/storage" || $2=="/flash" || $2=="/var/lib" {print $2,$3,($4 ~ /^ro(,|$)/ ? "ro" : "rw")}' /proc/mounts
readlink -f /var/lib
systemctl --version
for cmd in python3 systemctl systemd-run pgrep; do command -v "$cmd" || printf 'Ausente: %s\n' "$cmd"; done
grep -E 'cgroup' /proc/mounts | awk '{print $2,$3}'
grep -E '^(MemTotal|MemAvailable):' /proc/meminfo
if [ -x /usr/bin/python3 ]; then
    /usr/bin/python3 -B - <<'PY'
import os
for path in ('/usr/bin/python3', '/usr/lib/libEGL.so', '/usr/lib/libGLESv2.so', '/usr/lib/libMali.so'):
    try:
        with open(path, 'rb') as binary:
            header = binary.read(20)
        if header[:4] == b'\x7fELF':
            machine = int.from_bytes(header[18:20], 'little' if header[5] == 1 else 'big')
            print(f'{path} -> {os.path.realpath(path)}: ELF{ {1:32, 2:64}.get(header[4]) } e_machine={machine}')
        else:
            print(f'{path}: sin cabecera ELF')
    except OSError as error:
        print(f'{path}: {error.strerror}')
PY
fi

section 'R09-A2: Kodi, servicios externos y recuperación'
systemctl show -p ActiveState -p SubState -p MainPID -p ControlGroup -p RequiredBy -p BoundBy -p ConsistsOf -p PropagatesStopTo kodi.service
systemctl list-units --all --no-pager '*tvheadend*' '*cloud*' '*masqelec-retro*'
systemctl list-unit-files --no-pager '*tvheadend*' '*cloud*' '*masqelec-retro*'
systemctl list-timers --all --no-pager
for p in /storage/.kodi/addons/service.cloud.masqelec/addon.xml /usr/share/kodi/addons/service.cloud.masqelec/addon.xml; do
    if [ -r "$p" ]; then awk '/^[[:space:]]*<addon[[:space:]]/ {print; exit}' "$p"; fi
done

section 'R09-A2: proveedor Mali y dispositivos'
ls -l /usr/lib/libMali*.so* /usr/lib/libEGL.so* /usr/lib/libGLESv2.so* /var/lib/libMali.so 2>/dev/null
for dev in /dev/mali0 /dev/fb0 /dev/dri/card0 /dev/snd /dev/input; do
    if [ -e "$dev" ]; then ls -ld "$dev"; else printf 'Ausente: %s\n' "$dev"; fi
done
for group in audio video input; do grep "^$group:" /etc/group | cut -d: -f1,3; done

section 'R09-A2: actividad de Tvheadend (GET local, salida agregada)'
if [ -x /usr/bin/python3 ]; then
    /usr/bin/python3 -B - <<'PY'
import json
import time
from urllib.request import build_opener, ProxyHandler, HTTPRedirectHandler

class NoRedirect(HTTPRedirectHandler):
    def redirect_request(self, *args, **kwargs):
        return None

opener = build_opener(ProxyHandler({}), NoRedirect())
for path in ('status/subscriptions', 'dvr/entry/grid_upcoming'):
    try:
        with opener.open('http://127.0.0.1:9981/api/' + path, timeout=4) as response:
            payload = json.load(response)
        entries = payload['entries']
        if not isinstance(entries, list):
            raise ValueError
        total = payload.get('totalCount', payload.get('total', len(entries)))
        if not isinstance(total, int) or total < len(entries):
            raise ValueError
        print(f'{path}: total={total}, visibles={len(entries)}')
        if path.startswith('dvr'):
            now = int(time.time())
            starts = [int(entry['start']) for entry in entries]
            print('DVR activos visibles:', sum(start <= now < int(entry['stop'])
                                               for start, entry in zip(starts, entries)))
            future = [start - now for start in starts if start > now]
            print('Próximo DVR visible (segundos):', min(future) if future else 'ninguno visible')
            if total != len(entries):
                print('DVR: listado parcial; no autoriza la ventana de mantenimiento')
    except (OSError, ValueError, KeyError, TypeError) as error:
        print(f'{path}: DESCONOCIDO ({type(error).__name__})')
PY
else
    printf '%s\n' 'Tvheadend: DESCONOCIDO; falta Python 3 independiente'
fi
printf '%s\n' 'Cloud: presencia y unidades inventariadas; reposo operativo requiere diagnóstico local verificable.'

section 'R09-A2: CPU, temperatura, framebuffer, ALSA y mandos'
awk -F: '/^(processor|model name|Hardware|CPU implementer|CPU architecture|CPU part)[[:space:]]*:/ {print}' /proc/cpuinfo
for p in /sys/devices/system/cpu/cpufreq/policy*; do
    [ -d "$p" ] || continue
    for name in affected_cpus scaling_governor scaling_cur_freq scaling_max_freq; do
        if [ -r "$p/$name" ]; then printf '%s %s: ' "${p##*/}" "$name"; cat "$p/$name"; fi
    done
done
for p in /sys/class/thermal/thermal_zone*; do
    if [ -r "$p/temp" ]; then printf '%s: ' "${p##*/}"; tr '\n' ' ' < "$p/type"; cat "$p/temp"; fi
done
for p in /proc/fb /sys/class/graphics/fb0/virtual_size /sys/class/graphics/fb0/bits_per_pixel /proc/asound/cards /proc/asound/pcm; do
    if [ -r "$p" ]; then printf '\n%s\n' "$p"; cat "$p"; fi
done
if [ -r /proc/bus/input/devices ]; then
    awk '/^[INH]: /' /proc/bus/input/devices
fi
printf '\nCapacidades del kernel (controladores cgroup):\n'
if [ -r /sys/fs/cgroup/cgroup.controllers ]; then cat /sys/fs/cgroup/cgroup.controllers; fi
printf '\nUnidades y directorios de recuperación previstos:\n'
for p in /storage/.config/system.d /usr/lib/systemd/system /storage/.kodi/addons/script.masqelec.retro.prototype /storage/.config/masqelec-retro-prototype-supervisor; do
    if [ -e "$p" ]; then ls -ld "$p"; else printf 'Ausente: %s\n' "$p"; fi
done

section 'R09-A2: dependencias y estado externo'
systemctl show -p ActiveState -p MainPID -p ControlGroup -p Requires -p BindsTo -p PartOf service.aml-vnc.service service.tvheadend43.service
systemd-analyze unit-paths 2>/dev/null
awk '$2=="/var" || $2=="/var/lib" {print $2,$3,$4}' /proc/mounts
grep -E '^(Seccomp|Seccomp_filters):' /proc/1/status
awk '$2 ~ /^\/storage\/\.mnt\/cloud\// {print $2,$3}' /proc/mounts
for c in rclone tvheadend kodi.bin; do
    printf '%s PIDs: ' "$c"
    pgrep -x "$c" | tr '\n' ' '
    printf '\n'
done
if [ -x /usr/bin/python3 ]; then
    /usr/bin/python3 -B - <<'PY'
import os
from pathlib import Path
profile = Path('/storage/.kodi/userdata/addon_data/service.cloud.masqelec')
lock = profile / 'firmware/firmware.lock'
try:
    st = lock.stat()
    key = f'{os.major(st.st_dev):02x}:{os.minor(st.st_dev):02x}:{st.st_ino}'
    held = any(key in line.split() for line in Path('/proc/locks').read_text().splitlines())
    print('Cloud firmware.lock en el kernel:', 'ocupado' if held else 'sin cierre observado')
except FileNotFoundError:
    print('Cloud firmware.lock: no existe')
except OSError as error:
    print('Cloud firmware.lock: DESCONOCIDO', type(error).__name__)
PY
fi
for unit in kodi.service service.tvheadend43.service; do
    pid=$(systemctl show -p MainPID --value "$unit")
    case "$pid" in ''|0|*[!0-9]*) continue ;; esac
    printf '%s MainPID %s: ' "$unit" "$pid"
    cat "/proc/$pid/comm"
    readlink "/proc/$pid/exe"
    group=$(systemctl show -p ControlGroup --value "$unit")
    for base in /sys/fs/cgroup /sys/fs/cgroup/systemd /sys/fs/cgroup/unified; do
        if [ -r "$base$group/cgroup.procs" ]; then
            printf '%s\n' "$base$group/cgroup.procs"
            while read -r child; do
                printf '%s ' "$child"
                cat "/proc/$child/comm" 2>/dev/null || :
            done < "$base$group/cgroup.procs"
        fi
    done
done
printf 'pgrep kodi.bin exit: '
pgrep -x kodi.bin >/dev/null
printf '%s\n' "$?"
