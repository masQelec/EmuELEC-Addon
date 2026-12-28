#!/bin/sh
export LC_ALL=C
systemctl show -p FragmentPath -p DropInPaths -p ExecStart -p MainPID -p ActiveState -p SubState -p ControlGroup kodi.service
systemctl cat kodi.service
for p in /usr/lib/kodi/kodi.sh /usr/bin/kodi.sh; do
    if [ -r "$p" ]; then
        printf '\n%s\n' "$p"
        grep -nE 'kodi\.bin|exec |trap |wait|PID' "$p"
    fi
done
p=$(command -v pgrep)
printf 'pgrep path=%s real=' "$p"; readlink -f "$p"
pgrep --help 2>&1 | head -n 12
p=$(systemctl show -p ControlGroup --value kodi.service)
for base in /sys/fs/cgroup /sys/fs/cgroup/systemd /sys/fs/cgroup/unified; do
    [ -r "$base$p/cgroup.procs" ] || continue
    printf '\n%s\n' "$base$p"
    for pid in $(cat "$base$p/cgroup.procs"); do
        printf '%s comm=' "$pid"; cat "/proc/$pid/comm"
        printf 'exe='; readlink "/proc/$pid/exe"
        printf 'argv0='; tr '\000' '\n' < "/proc/$pid/cmdline" | head -n 1
    done
done
pgrep -x kodi.bin; printf 'pgrep exit=%s\n' "$?"
systemctl --version
cat /proc/cgroups
for p in /proc/1/ns/mnt /proc/1/ns/net /proc/1/ns/user /proc/1/ns/cgroup; do
    printf '%s ' "$p"; readlink "$p"
done
if [ -r /proc/config.gz ]; then
    zcat /proc/config.gz | grep -E '^((# )?CONFIG_(NAMESPACES|NET_NS|USER_NS|PID_NS|CGROUPS|CGROUP_DEVICE|SECCOMP|SECCOMP_FILTER|BPF|BPF_SYSCALL|CGROUP_BPF))(=| is not set)'
fi
systemd-analyze unit-paths
