#!/bin/sh
set -eu
d=/storage/.masqelec-r09a3-4f3d9d97
journalctl -b --no-pager -u 'masqelec-r09a3-*-super.service' -u 'masqelec-r09a3-*-recover.service' -n 100
for case in term kill timeout oldboot; do
    echo "CASE=$case"
    cat "$d/$case/recovery-result"
    printf '\n'
    if [ -f "$d/$case/descendants" ]; then
        for pid in $(cat "$d/$case/descendants"); do
            if [ -e "/proc/$pid" ]; then
                echo "PID reused or alive: $pid"
                exit 1
            fi
        done
    fi
done
if systemctl list-units --all --no-legend 'masqelec-r09a3-*' | grep -q 'masqelec-r09a3-'; then
    echo "Remain temporary units"
    exit 1
fi
if awk -v d="$d" '$2==d || index($2,d"/")==1 { found=1 } END { exit !found }' /proc/mounts; then
    echo "Unexpected mount in fixture"
    exit 1
fi
test -d "$d"
test ! -L "$d"
rm -rf -- "$d"
test ! -e "$d"
test ! -e /run/masqelec-r09a3-runtime
echo 'PASS temporary stage and runtime removed'
