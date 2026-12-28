#!/bin/sh
export LC_ALL=C
printf 'BOOT_ID='; cat /proc/sys/kernel/random/boot_id
cat /proc/uptime
grep -E '^(VERSION|COREELEC_ARCH)=' /etc/os-release
systemctl list-units --all --no-pager '*watchdog*' '*update*' '*reboot*'
systemctl list-timers --all --no-pager
systemctl show -p RuntimeWatchdogUSec -p RebootWatchdogUSec
journalctl --list-boots --no-pager
journalctl -k -b --no-pager -n 450 | grep -Ei 'watchdog|ramoops|pstore|restart|reboot|thermal|overheat|shutdown' | tail -n 40
ls -ld /sys/fs/pstore /sys/class/watchdog /run/userdb /etc/passwd /etc/group /storage
ls -la /sys/fs/pstore
for node in /sys/class/watchdog/watchdog*; do
    for name in identity state bootstatus status; do
        p="$node/$name"
        [ ! -r "$p" ] || { printf '%s: ' "$p"; cat "$p"; }
    done
done
for p in /sys/fs/pstore/*; do
    [ -f "$p" ] || continue
    sha256sum "$p"
    grep -Ei 'panic|watchdog|reboot|restart|shutdown|thermal|Oops|BUG:' "$p" | head -n 20
done
for p in /sys/class/thermal/thermal_zone*/temp; do
    [ -r "$p" ] && { printf '%s: ' "$p"; cat "$p"; }
done
for p in /proc/device-tree/chosen/bootreason /proc/device-tree/chosen/boot-reason /sys/class/meson-reboot/reboot_reason; do
    [ -r "$p" ] && { printf '%s: ' "$p"; tr '\000' '\n' < "$p"; }
done
grep -E '^(passwd|group):' /etc/nsswitch.conf
ls -l /usr/lib/libnss_systemd.so* /usr/lib/systemd/systemd-userdbd 2>/dev/null
command -v getent; command -v userdbctl
id masqelec-retro
systemctl show -p ActiveState -p MainPID kodi.service service.tvheadend43.service
awk '$2 ~ /^\/storage\/\.mnt\/cloud\// {print $2,$3}' /proc/mounts
