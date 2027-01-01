# R34-FIX1 — 1.0.57

Base: R34 1.0.56, 450508774f950b5c033dee7d53b353213a012c07.
The owner confirmed navigation sounds and background music on MASTER NG, but
automatic changes on system navigation and musical loop cuts were undesirable.

## Playback policy

In KodiELEC addon mode, system navigation never changes a playing background
track. Default: Pixel Sunrise. Audio settings offer BACKGROUND SONG
(CANCIÓN DE FONDO). The selected path is stored in the existing ES settings
using masqelec.backgroundSong. A missing selection falls back to the factory
track, or another available track if the default is missing. All nine bundled
tracks and existing user music remain selectable. Favorites and the favorites
selector remain; favorites-only constrains automatic selection. Explicitly
selecting a non-favorite clears that filter. Explicit next-song actions select
and persist the next track, rather than automatically changing at EOF.
The legacy system-specific music switches are hidden in addon mode because
they cannot coexist with uninterrupted fixed-track playback. Non-addon ES
retains its legacy playlist behavior.

SDL2_mixer is asked to repeat indefinitely (-1) without an EOF callback,
reloading, external player, or recurring fade-in from the frontend. A fade-in
is used only when starting/changing the song. Audio is released during gameplay
as before; the same selected song is restarted after returning to the frontend,
not necessarily at the former playback position. Kodi default navigation
sounds, music volume and video attenuation are unchanged.

## Loop mastering

The nine existing original R34 assets were edited, not replaced with music
from commercial games. Each Ogg uses a matched musical region, 280 ms
raised-cosine overlap and a boundary rotated into contiguous audio rather than
a fade to silence. Files are committed; no audio processing is required for
packaging. Manifest schema 2 records original SHA256, mastered SHA256, sample
count, seam statistics and edit parameters. Total: 825565 bytes (<1 MiB).
Decoded PCM checks verify the wrap step below each track's 99th-percentile
ordinary sample-change level and non-silent adjacent 50 ms windows. These
metrics do not prove subjective musical continuity on the target audio driver.
Listening through several repetitions on MASTER NG is mandatory. Arbitrary
user-supplied songs may still have inherent intro/outro gaps; no automatic
destructive modification of user music is performed.

tools/prepare-retro-loop.py is an optional offline authoring helper for already
authorized audio (ffmpeg, numpy, scipy). Its output is a new file, never
overwriting the input. No new runtime dependencies.

## Build and regression

Use the persistent SDK and accredited recovered frontend dependencies. The
owner located the latter in emuelec-rebuild-r27.JOgRK7, not the now-missing
emuelec-lab/build/r04-ng directory. A current frontend receipt is mandatory.
The new build and package directories MUST be separate. No Galaxy, Cloud,
firmware or Gaming Manager rebuild/change.

    cd ~/GitHub/EmuELEC-Addon
    git pull --ff-only origin master
    export G="$HOME/GitHub"
    export PATH=/usr/bin:/bin:/usr/sbin:/sbin
    unset CC CXX AR RANLIB R18_SECCOMP_PREFIX NATIVE_PRIVATE_LIB NATIVE_LAUNCHER_REUSE
    export SDK_ROOT="$G/EmuELEC-SDK"
    export ES_SOURCE="$G/emuelec-lab/build/r13-es"
    export FRONTEND_BUILD="$G/emuelec-artifacts/r34-fix1-frontend-$(date +%Y%m%d-%H%M%S)"
    /usr/bin/python3 tools/build-emulationstation.py ng "$FRONTEND_BUILD" \
      --lab-root "$G/emuelec-rebuild-r27.JOgRK7" --es-source "$ES_SOURCE" \
      --kodi-root "$G/KodiELEC" --jobs 2
    export OUT="$G/emuelec-artifacts/r34-fix1-1.0.57-$(date +%Y%m%d-%H%M%S)"
    bash tools/prepare-r26-n23-e3-b.sh
    (cd "$OUT/ng" && sha256sum -c script.emuelec.masqelec-1.0.57.zip.sha256)

If the pinned ES source has moved, set ES_SOURCE to its real repository;
the build checks the pinned commit. NE uses the same patch stack (arch ne)
and explicit accredited NE_BASE, with physical qualification pending.
No production deployment.

Local tests compile extracted actual C++ selection/navigation methods with
mock settings, file system and mixer, decode all nine Oggs if ffmpeg is
available, verify patch receipt, and retain R34 history and audio integrity
tests. No ARM target build or listening test was executed here.

Physical acceptance: launch with no explicit choice, listen across at least
three repeats; browse consoles and game lists while observing no song change
or restart; select another song, leave settings, navigate, play and return
from a ROM/port; restart addon, verify same choice and no duplicate history.
Check favorite selection and nav sounds, video attenuation, audio disable/
enable, Cloud and TVH. Test all bundled seams. MASTER NG only; NE and
production HOLD.

Local evidence: 8/8 R34 and FIX1 tests, 39/39 R29 tests. Full discovery:
756 tests, 16 skipped, 16 errors and one failure; identical failing test
identifiers to the prior partial workspace baseline (752 tests).
This is not a full Ubuntu regression PASS; packaging requires the real
complete checkout and successful Ubuntu tests.
