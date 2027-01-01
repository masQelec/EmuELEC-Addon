#!/bin/sh
set -eu
root=$(CDPATH= cd -- "$(dirname -- "$0")/.." && pwd)
# The NG kernel exposes NoNewPrivs through prctl, even when /proc omits it.
"$root/runtime/seccomp-launch" --verify >/dev/null
state=${MASQELEC_DATA:?Falta el directorio persistente del frontend}
runtime=${RUNTIME_DIRECTORY:?Falta el directorio temporal de la unidad}
[ "$#" -eq 1 ] || exit 2
mode=$1
case "$mode" in
    LOCAL|USB)
        credentials=/run/credentials/masqelec-retro-frontend.service
        if [ "${MASQELEC_R15_SOURCE:-}" != "$mode" ] ||
           { [ ! -f "$state/.r15/sources.json" ] && [ ! -f "$credentials/source-preferences" ]; }; then
            printf '%s\n' 'No se pudo verificar la fuente admitida o el perfil del dispatcher' >&2
            exit 2
        fi
        ;;
    --diagnostic) [ -z "${MASQELEC_R15_SOURCE+x}" ] || exit 2 ;;
    *) exit 2 ;;
esac
case "$state" in /*) ;; *) exit 2 ;; esac
export HOME="$state" XDG_CONFIG_HOME="$state/.config" XDG_DATA_HOME="$state/.local/share"
export XDG_RUNTIME_DIR="$runtime" XDG_CACHE_HOME="$runtime/cache"
mkdir -p "$XDG_CONFIG_HOME" "$XDG_DATA_HOME" "$XDG_CACHE_HOME" "$state/bios"
export MASQELEC_KODIELEC_MODE=1 MASQELEC_FRONTEND_PID=$$
# R29: the filtered launcher intentionally discards the parent's environment.
# Read only the supervisor-issued path; the XML is refreshed atomically by root.
# Do not cache XML in the immutable credential and never accept arbitrary paths.
unset MASQELEC_STORAGE_VIEW
storage_credential=/run/credentials/masqelec-retro-frontend.service/storage-view
if [ -r "$storage_credential" ] && IFS= read -r storage_view < "$storage_credential"; then
    case "$storage_view" in
        /run/masqelec-storage-view-????????/storage.xml)
            storage_id=${storage_view#/run/masqelec-storage-view-}
            storage_id=${storage_id%/storage.xml}
            case "$storage_id" in
                *[!a-z0-9_]*) ;;
                *)
                    if [ -f "$storage_view" ] && [ -r "$storage_view" ]; then
                        export MASQELEC_STORAGE_VIEW="$storage_view"
                    fi
                    ;;
            esac
            ;;
    esac
fi
if [ -n "${MASQELEC_STORAGE_VIEW:-}" ]; then
    printf '%s\n' 'R29 STORAGE_VIEW=VISIBLE'
else
    printf '%s\n' 'R29 STORAGE_VIEW=UNAVAILABLE'
fi
unset storage_credential storage_view storage_id
export MASQELEC_RETURN_BACKGROUND="$root/resources/fanart.jpg"
export SDL_KODIELEC_UDEV_SCAN_ONLY=1 SDL_JOYSTICK_DISABLE_UDEV=1
export SDL_HIDAPI_JOYSTICK_DISABLE_UDEV=1 SDL_JOYSTICK_HIDAPI=0
if [ "$mode" = --diagnostic ] && [ -f /run/credentials/masqelec-retro-game.service/mixed-game ]; then
    exec /usr/bin/python3 -IB "$root/runtime/cloud_game.py"
fi
if [ "$mode" = --diagnostic ] &&
   { [ -f /run/credentials/masqelec-retro-frontend.service/r22-selection ] ||
     [ -s /run/masqelec-r22/advance-wars-2.gba ]; }; then
    exec /usr/bin/python3 -IB "$root/runtime/cloud_pilot.py"
fi
export MASQELEC_LAUNCHER="$root/runtime/retro-kodi-launch"
export LD_LIBRARY_PATH="$root/lib"
export MASQELEC_RETRO_MUSIC="$root/resources/retro-music"
export VLC_PLUGIN_PATH="$root/lib/vlc/plugins"
export PATH="$root/runtime:/usr/bin:/bin"
mkdir -p "$state/.emulationstation" "$state/saves" "$state/states" \
    "$state/themes" "$state/screenshots" "$state/logs" "$state/music"
/usr/bin/python3 -IB "$root/runtime/theme_setup.py" "$root/bin/themes" "$state"
# Initialize the native profile for production as well as diagnostics.
# Existing preferences are never overwritten here.
if [ ! -e "$state/.emulationstation/emulationstation.ini" ] &&
   [ ! -L "$state/.emulationstation/emulationstation.ini" ]; then
    (set -C; cat > "$state/.emulationstation/emulationstation.ini" <<'INI'
root=..
config=../prototype.conf
log=../logs
saves=../states
screenshots=../screenshots
themes=../themes
music=../music
system.music=../music
INI
    )
fi
if [ ! -e "$state/prototype.conf" ]; then
    (set -C; cat > "$state/prototype.conf" <<'CONFIG'
kodi.enabled=0
audio.bgmusic=0
global.netplay=0
global.retroachievements=0
extra_quit_menu.enabled=0
CONFIG
    )
fi
unset MASQELEC_PILOT_PROGRESS
if [ "$mode" = --diagnostic ]; then
    mkdir -p "$state/roms/nes"
    rom="$state/roms/nes/masqelec-av-test.nes"
    fixture="$root/fixtures/masqelec-test.nes"
    if [ ! -e "$rom" ] && [ ! -L "$rom" ]; then
        (set -C; cat "$fixture" > "$rom")
    fi
    [ -f "$rom" ] && [ ! -L "$rom" ] || exit 2
    actual=$(sha256sum -- "$rom")
    expected=$(sha256sum -- "$fixture")
    [ "${actual%% *}" = "${expected%% *}" ] || exit 2
    export MASQELEC_PILOT_PROGRESS="$runtime/r09-a9-progress"
    printf '0\n' > "$MASQELEC_PILOT_PROGRESS"
fi
if [ "$mode" = --diagnostic ] && [ ! -e "$state/.r14/profile.json" ]; then
cat > "$state/.emulationstation/es_systems.cfg" <<'XML'
<systemList>
  <system>
    <name>nes</name>
    <fullname>Nintendo Entertainment System</fullname>
    <path>~/roms/nes</path>
    <extension>.nes</extension>
    <command>retro-kodi-launch %ROM%</command>
    <platform>nes</platform>
    <theme>nes</theme>
  </system>
</systemList>
XML
cat > "$state/.emulationstation/emulationstation.ini" <<'INI'
root=..
config=../prototype.conf
log=../logs
saves=../states
screenshots=../screenshots
themes=../themes
music=../music
system.music=../music
INI
elif [ -e "$state/.r14/profile.json" ]; then
    [ -f "$state/.emulationstation/es_systems.cfg" ]
    export MASQELEC_R14_PROFILE="$state/.r14/profile.json"
fi
run_es() {
    # These are process-local: the dispatcher/game never inherits them.
    unset MASQELEC_VISUAL_HANDOFF MASQELEC_STARTUP_BACKGROUND
    if [ -n "$splash" ]; then
        export MASQELEC_VISUAL_HANDOFF=initial MASQELEC_STARTUP_BACKGROUND="$splash"
    elif [ -n "${MASQELEC_CATALOG_RESUME:-}" ]; then
        export MASQELEC_VISUAL_HANDOFF=resume
    fi
    frontend_labels=$(/usr/bin/python3 -IB "$root/runtime/native_i18n.py" frontend)
    IFS='|' read -r frontend_language MASQELEC_PREPARE_LABEL MASQELEC_RETURN_LABEL \
        MASQELEC_VIDEO_GROUP MASQELEC_VIDEO_AUTO MASQELEC_VIDEO_AUTO_FULL \
        MASQELEC_VIDEO_INHERIT MASQELEC_VIDEO_FULL MASQELEC_VIDEO_CORE MASQELEC_VIDEO_VSYNC \
        MASQELEC_VIDEO_RENDERER MASQELEC_VIDEO_VULKAN <<EOF
$frontend_labels
EOF
    export MASQELEC_PREPARE_LABEL MASQELEC_RETURN_LABEL
    export MASQELEC_VIDEO_GROUP MASQELEC_VIDEO_AUTO MASQELEC_VIDEO_AUTO_FULL MASQELEC_VIDEO_INHERIT
    export MASQELEC_VIDEO_FULL MASQELEC_VIDEO_CORE MASQELEC_VIDEO_VSYNC MASQELEC_VIDEO_RENDERER MASQELEC_VIDEO_VULKAN
    unset MASQELEC_VULKAN_EXPERIMENT
    if [ "$(cat "$root/platform.txt")" = Amlogic-ne.aarch64 ] &&
       [ -x "$root/vulkan-runtime/retroarch-vulkan" ] &&
       [ -f "$root/vulkan-runtime/receipt.json" ]; then
        export MASQELEC_VULKAN_EXPERIMENT=1
    fi
    # The pinned native ES initializes gettext from ./locale/lang. Keep all
    # locale changes in this child only and preserve the user's language choice.
    if [ -r "$root/bin/locale/lang/es_ES/LC_MESSAGES/emulationstation2.mo" ] &&
       [ -r "$root/bin/locale/runtime/en_US.utf8/LC_MESSAGES/SYS_LC_MESSAGES" ]; then
        LANGUAGE=$frontend_language
        unset LC_ALL
        export LANGUAGE LANG=C.UTF-8 LC_MESSAGES=en_US.UTF-8
        export LOCPATH="$root/bin/locale/runtime"
        cd "$root/bin"
    fi
    if [ "$mode" = USB ] && [ -r "$credentials/scraper-token" ]; then
        IFS= read -r MASQELEC_SCRAPER_TOKEN < "$credentials/scraper-token"
        export MASQELEC_SCRAPER_TOKEN
    fi
    if [ -n "${MASQELEC_R14_PROFILE:-}" ]; then
        exec /usr/bin/python3 -IB "$root/runtime/profiles.py" "$root/bin/emulationstation" "$@"
    else
        exec "$root/bin/emulationstation" "$@"
    fi
}
marker=$runtime/r09-a6-pilot-handoff
[ ! -e "$marker" ] && [ ! -L "$marker" ] || exit 2
export MASQELEC_PILOT_HANDOFF=$marker
refresh_marker=$runtime/r29-catalog-refresh
[ ! -e "$refresh_marker" ] && [ ! -L "$refresh_marker" ] || exit 2
export MASQELEC_R29_REFRESH=$refresh_marker
export MASQELEC_R29_GENERATION=$runtime/r29-catalog-generation
unset MASQELEC_FRONTEND_PID MASQELEC_PILOT_RESUME
unset MASQELEC_CATALOG MASQELEC_CATALOG_RESUME
if [ "$mode" != --diagnostic ]; then
    export MASQELEC_CATALOG="$(readlink -f "$state")/.r32-library/catalog"
    dispatch="$root/runtime/dispatcher.py"
    /usr/bin/python3 -IB "$root/runtime/arcade_progress.py" STARTING || :
    printf 'R32 FRONTEND phase=dispatcher_prepare_begin monotonic=%s\n' "$(cut -d' ' -f1 /proc/uptime)"
    /usr/bin/python3 -IB "$dispatch" prepare
    printf 'R32 FRONTEND phase=dispatcher_prepare_end monotonic=%s\n' "$(cut -d' ' -f1 /proc/uptime)"
fi
splash=
if { [ "$mode" = USB ] || [ "$mode" = LOCAL ]; } && [ -f "$root/resources/startup.png" ]; then
    splash="$root/resources/startup.png"
fi
while :; do
    printf 'A6 ES_START %s\n' "$(cut -d' ' -f1 /proc/uptime)"
    if [ -n "$splash" ]; then
        run_es --home "$state" --no-startup-game --gamelist-only &
        splash=
    elif [ -n "${MASQELEC_CATALOG:-}" ]; then
        run_es --home "$state" --no-splash --no-startup-game --gamelist-only &
    else
        run_es --home "$state" --no-splash --no-startup-game &
    fi
    frontend=$!
    if wait "$frontend"; then
        :
    else
        status=$?
        printf 'A6 ES_FAILED pid=%s status=%s\n' "$frontend" "$status" >&2
        exit "$status"
    fi
    printf 'A6 ES_EXIT %s pid=%s\n' "$(cut -d' ' -f1 /proc/uptime)" "$frontend"
    refresh_requested=0
    if [ -n "${refresh_marker:-}" ] && { [ -e "$refresh_marker" ] || [ -L "$refresh_marker" ]; }; then
        [ "$mode" = USB ] && [ -f "$refresh_marker" ] && [ ! -L "$refresh_marker" ] &&
            [ ! -e "$marker" ] && [ ! -L "$marker" ] || exit 2
        refresh_token=$(head -c 65 "$refresh_marker")
        case "$refresh_token" in
            '') refresh_token=refresh ;;
            *[!0-9a-f]*) exit 2 ;;
            *) [ "${#refresh_token}" = 64 ] || exit 2 ;;
        esac
        rm -- "$refresh_marker"
        refresh_requested=1
    fi
    if [ "${mode:-}" = USB ] || [ "${mode:-}" = LOCAL ]; then
        # The ES renderer has exited and no game/Kodi renderer is active.
        # Show the next phase BEFORE the potentially slow USB commit.
        if [ "$refresh_requested" = 1 ]; then
            :
        elif [ -f "$marker" ] && [ ! -L "$marker" ]; then
            /usr/bin/python3 -IB "$root/runtime/arcade_progress.py" PREPARING_GAME || :
        elif [ ! -e "$marker" ] && [ ! -L "$marker" ]; then
            /usr/bin/python3 -IB "$root/runtime/arcade_progress.py" RETURNING || :
        fi
    fi
    if [ "${mode:-}" = USB ] || [ "${mode:-}" = LOCAL ]; then
        if /usr/bin/python3 -IB "$dispatch" commit; then
            :
        else
            status=$?
            printf 'R15 USB_COMMIT_FAILED status=%s\n' "$status"
            exit "$status"
        fi
    fi
    if [ "$refresh_requested" = 1 ]; then
        /usr/bin/python3 -IB "$dispatch" prepare
        export MASQELEC_VISUAL_HANDOFF=resume
        # A nonempty sentinel selects the existing no-splash path; it is not a game.
        if [ -f "$runtime/r29-focus-aliases" ]; then
            replacement=$(awk -v token="$refresh_token" '$1 == token {print $2; exit}' "$runtime/r29-focus-aliases")
            case "$replacement" in
                ''|*[!0-9a-f]*) ;;
                *) [ "${#replacement}" = 64 ] && refresh_token=$replacement ;;
            esac
        fi
        export MASQELEC_CATALOG_RESUME="$refresh_token"
        splash=''
        continue
    fi
    if [ ! -e "$marker" ] && [ ! -L "$marker" ]; then
        exit 0
    fi
    [ -f "$marker" ] && [ ! -L "$marker" ] || exit 2
    if [ -s "$marker" ]; then
        [ -n "${MASQELEC_CATALOG:-}" ]
        saved=$(head -c 65 "$marker")
        printf 'R15 GAME_START %s\n' "$(cut -d' ' -f1 /proc/uptime)"
        if /usr/bin/python3 -IB "$dispatch" run "$marker"; then
            printf 'R15 GAME_EXIT status=0\n'
        else
            status=$?
            printf 'R15 GAME_FAILED status=%s\n' "$status"
            # Resume the catalog only after the dispatcher consumed the request.
            if [ -e "$marker" ] || [ -L "$marker" ]; then
                exit "$status"
            fi
        fi
        export MASQELEC_CATALOG_RESUME="$saved"
        unset MASQELEC_PILOT_RESUME
        /usr/bin/python3 -IB "$dispatch" prepare
        # The catalog token restores the cursor. Do not replay cold startup.
        # Leave the existing return status visible until ES presents its menu.
        splash=''
        continue
    fi
    if [ "$mode" != --diagnostic ]; then
        printf '%s\n' 'Handoff del catálogo sin selección válida' >&2
        exit 2
    fi
    rm -- "$marker"
    printf 'A6 RA_START %s\n' "$(cut -d' ' -f1 /proc/uptime)"
    "$root/runtime/retro-kodi-launch" "$rom"
    printf 'A6 RA_EXIT %s\n' "$(cut -d' ' -f1 /proc/uptime)"
    export MASQELEC_PILOT_RESUME=1
done

