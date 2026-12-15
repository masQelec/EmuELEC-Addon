#!/bin/sh
set -eu
trap 'rc=$?; echo "GUEST_EXIT=$rc"; systemctl --force poweroff' EXIT
mount --bind /storage /storage
mkdir -p /var/lib/private/masqelec_retro /run/systemd/system
chmod 700 /var/lib/private
mount -o bind,nosuid,nodev,noexec /storage/.masqelec-retro/data /var/lib/private/masqelec_retro
chmod 700 /var/lib/private/masqelec_retro /storage/.masqelec-retro/data/.r15
chmod 600 /storage/.masqelec-retro/data/.r15/sources.json
(umask 077; printf '%s\n' '{"fixture":true}' >/run/r18-usb-snapshot.json)
sources=$(cat /etc/r18-lab-sources)
cat > /run/fix4-session.sh <<'INNER'
#!/bin/sh
set -eu
echo "DYNAMIC_UID=$(id -u) STATE_DIRECTORY=$STATE_DIRECTORY RUNTIME_DIRECTORY=$RUNTIME_DIRECTORY"
ls -ld /var/lib/masqelec_retro /var/lib/private /var/lib/private/masqelec_retro
grep -E ' /storage |masqelec_retro | /var/lib/private ' /proc/self/mountinfo
/storage/.kodi/addons/script.masqelec.retro.prototype/runtime/seccomp-launch --frontend "$1"
echo "FRONTEND_EXIT=$1"
INNER
for source in LOCAL USB; do
credential=
if [ "$source" = USB ]; then
    credential=LoadCredential=usb-system-disks:/run/r18-usb-snapshot.json
fi
cat > "/run/systemd/system/r18-fix4-$source.service" <<INNER
[Unit]
Description=FIX4 $source DynamicUser laboratory
DefaultDependencies=no
[Service]
Type=oneshot
DynamicUser=yes
User=masqelec-retro
StateDirectory=masqelec_retro
StateDirectoryMode=0700
RuntimeDirectory=masqelec-retro-runtime
RuntimeDirectoryMode=0700
PrivateNetwork=yes
PrivateMounts=yes
ProtectSystem=strict
PrivateTmp=yes
ProtectControlGroups=yes
ProtectKernelTunables=yes
NoNewPrivileges=yes
CapabilityBoundingSet=
ReadOnlyPaths=/run
ReadWritePaths=/run/masqelec-retro-runtime
InaccessiblePaths=-/flash -/storage/.update -/storage/.config -/storage/.kodi/userdata -/storage/.masqelec-retro -/run/systemd/private -/run/dbus
Environment=MASQELEC_R15_SOURCE=$source
$credential
ExecStart=/bin/sh /run/fix4-session.sh $source
StandardOutput=tty
StandardError=tty
TTYPath=/dev/ttyS0
INNER
done
systemctl daemon-reload
for source in $sources; do
 systemctl start "r18-fix4-$source.service"
 /usr/bin/python3 -B - "$source" <<'PY'
import sys
from pathlib import Path
package = Path("/storage/.kodi/addons/script.masqelec.retro.prototype")
sys.path.insert(0, str(package / "runtime"))
import supervisor
supervisor.FRONTEND = f"r18-fix4-{sys.argv[1]}.service"
platform = supervisor.Systemd(package)
platform.check_pvr = lambda: None
platform.kodi_state = lambda: "stopped"
platform.wait_frontend()
platform.verify_empty_cgroup("/system.slice/" + supervisor.FRONTEND)
print("SUPERVISOR_RETURN=" + sys.argv[1])
PY
done
expected=1
[ "$sources" != 'LOCAL USB LOCAL' ] || expected=2
test "$(grep -rl R18-FIX4 /var/lib/private/masqelec_retro/personal | wc -l)" -eq "$expected"
echo INTEGRATION_PASS
