#!/usr/bin/env bash
# Disposable offline x86-64 VM. Supply the kernel, dependencies and authorized ROM.
set -euo pipefail
here=$(cd -- "$(dirname -- "$0")" && pwd)
out=${1:?new local evidence directory}
: "${R18_VM_KERNEL:?Readable Linux kernel with built-in virtio and ext4}"
: "${R18_FIXTURE_NES:?Authorized NES test fixture}"
: "${R18_SECCOMP_PREFIX:?Host libseccomp staging prefix}"
: "${R18_LIBSECCOMP:?Host libseccomp.so.2}"
mkdir -m 700 "$out"
python3 -B "$here/rootfs.py" "$out/root"
truncate -s 512M "$out/test.ext4"
find "$out/root" -type d -exec chmod go-w {} +
fakeroot -- sh -ec 'chown -hR 0:0 "$1"; mke2fs -q -F -t ext4 -d "$1" "$2"' sh "$out/root" "$out/test.ext4"
timeout 70s qemu-system-x86_64 -accel kvm -machine q35 -m 768 -smp 2 \
  -nodefaults -display none -serial stdio -monitor none -no-reboot -nic none \
  -kernel "$R18_VM_KERNEL" -drive "file=$out/test.ext4,format=raw,if=virtio" \
  -append 'root=/dev/vda rw init=/usr/lib/systemd/systemd console=ttyS0 quiet systemd.log_target=console systemd.show_status=false' \
  > "$out/guest.log" 2>&1
rg -q 'INTEGRATION_PASS' "$out/guest.log"
rg -q 'GUEST_EXIT=0' "$out/guest.log"
