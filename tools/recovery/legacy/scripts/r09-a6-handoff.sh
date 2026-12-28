#!/bin/sh
# Runs inside the existing unprivileged, filtered frontend unit.
set -eu
[ "$#" -eq 1 ]
root=$1
state=${MASQELEC_DATA:?}
runtime=${XDG_RUNTIME_DIR:?}
marker=$runtime/r09-a6-pilot-handoff
rom=$state/roms/nes/masqelec-test.nes
[ ! -e "$marker" ] && [ ! -L "$marker" ]
export MASQELEC_PILOT_HANDOFF=$marker
unset MASQELEC_FRONTEND_PID MASQELEC_PILOT_RESUME
while :; do
    printf 'A6 ES_START %s\n' "$(cut -d' ' -f1 /proc/uptime)"
    "$root/bin/emulationstation" --home "$state" --no-splash --no-startup-game &
    frontend=$!
    wait "$frontend"
    printf 'A6 ES_EXIT %s pid=%s\n' "$(cut -d' ' -f1 /proc/uptime)" "$frontend"
    if [ ! -e "$marker" ] && [ ! -L "$marker" ]; then
        exit 0
    fi
    [ -f "$marker" ] && [ ! -L "$marker" ] && [ ! -s "$marker" ]
    rm -- "$marker"
    printf 'A6 RA_START %s\n' "$(cut -d' ' -f1 /proc/uptime)"
    "$root/runtime/retro-kodi-launch" "$rom"
    printf 'A6 RA_EXIT %s\n' "$(cut -d' ' -f1 /proc/uptime)"
    export MASQELEC_PILOT_RESUME=1
done
