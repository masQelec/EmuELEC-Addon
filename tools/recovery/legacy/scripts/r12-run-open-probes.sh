#!/usr/bin/env bash
set -euo pipefail
boot=${1:?Indica el boot ID acreditado}
[[ $boot =~ ^[0-9a-f]{8}(-[0-9a-f]{4}){3}-[0-9a-f]{12}$ ]]
cd "$(dirname -- "${BASH_SOURCE[0]}")/.."
sha256sum -c audit/r12/open-probes.sha256
remote=$(cat <<'REMOTE'
set -eu
test "$(cat /proc/sys/kernel/random/boot_id)" = "$1"
for service in kodi.service service.tvheadend43.service bluetooth.service; do
    systemctl is-active "$service"
    systemctl show "$service" -p MainPID
done
for service in masqelec-retro-frontend.service masqelec-retro-supervisor.service; do
    state=$(systemctl show "$service" -p ActiveState --value)
    test "$state" = inactive -o "$state" = failed
done
test "$(stat -c %u /storage/.masqelec-retro/data)" = 64721
stage=$(mktemp -d /storage/.masqelec-r12-XXXXXX)
trap 'cd /; find "$stage" -depth -delete' EXIT
chmod 0755 "$stage"
cat > "$stage/probes.tar"
echo "4476eac051f04e6c8a27d6be3a01e314b5333616d79ae71d9c73ce46eeb06bcf  $stage/probes.tar" |
    sha256sum -c
tar -xf "$stage/probes.tar" -C "$stage"
cd "$stage"
sha256sum -c SHA256SUMS
probe() {
    name=$1
    shift
    systemd-run --wait --pipe --collect --unit="masqelec-r12-$name" \
        --property=DynamicUser=yes --property=User=masqelec-r12 --property=NoNewPrivileges=yes \
        --property=CapabilityBoundingSet= --property=ProtectSystem=strict \
        --property=PrivateDevices=yes --property=DevicePolicy=closed \
        --property=PrivateNetwork=yes --property=ProtectKernelTunables=yes \
        --property=ProtectControlGroups=yes --property=RuntimeMaxSec=15s \
        --property=InaccessiblePaths="-/flash -/storage/.update -/storage/.kodi -/storage/.ssh -/storage/.config -/storage/.mnt -/run/systemd/private -/run/dbus" \
        --setenv=LC_ALL=C --setenv=HOME=/var/empty \
        "$@"
}
probe abi "$stage/bin/abi-static"
probe closure "$stage/lib/ld-linux-aarch64.so.1" --inhibit-cache --library-path "$stage/lib" --list "$stage/bin/hello-dynamic"
probe glibc "$stage/lib/ld-linux-aarch64.so.1" --inhibit-cache --library-path "$stage/lib" "$stage/bin/hello-dynamic"
probe seccomp "$stage/bin/seccomp-probe" --probe
rc=0
probe seccomp-fail "$stage/bin/seccomp-probe" --probe-fail || rc=$?
echo "negative_rc=$rc"
test "$rc" = 125
test "$(cat /proc/sys/kernel/random/boot_id)" = "$1"
for service in kodi.service service.tvheadend43.service bluetooth.service; do
    systemctl is-active "$service"
    systemctl show "$service" -p MainPID
done
awk '$2 ~ /^\/storage\/\.mnt\/cloud\// {print $2,$3}' /proc/mounts
REMOTE
)
printf -v quoted '%s' "${remote//\'/\'\\\'\'}"
ssh -i /home/ubuntu/.ssh/id_rsa -o BatchMode=yes -o IdentitiesOnly=yes \
    -o StrictHostKeyChecking=yes -o ConnectTimeout=5 -T root@192.168.1.102 \
    "/bin/sh -c '$quoted' r12 '$boot'" < build/r12-packages/r12-open-probes-ng-aarch64.tar
