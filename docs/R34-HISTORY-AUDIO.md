# R34 – 1.0.56 (source candidate)

Base: 1.0.55 / 2e88d932ee6848f55ff19e3990df483d9f88f6ed (owner physical report).
No Cloud, engine, firmware, or session protocol changes.

## Native history
The dispatcher already records successful exits only, using the stable projected
identity. Native ports intentionally use PLATFORM_IGNORE to avoid scraping;
EmulationStation's automatic collections excluded them twice. R34 admits only
the addon's projected ports system and .game entries into automatic collections,
without changing scraper policy. Existing history is not migrated or reset. USB,
LOCAL and CLOUD still share the same logical native identity; cancellation and
failed preparation do not increment its history.

## Audio
In KodiELEC addon mode only, hide CUSTOM MENU SCROLL SOUND and ONLY PLAY
SYSTEM-SPECIFIC MUSIC FOLDER. The stored legacy preferences are not deleted;
they no longer govern the addon. Retain the remaining switches, including
frontend music, volume, track titles, system-specific music, navigation sounds,
video attenuation, and favorites. Default navigation sounds are read directly
from the installed firmware's resource.uisounds.kodi/resources/ directory:
cursor.wav, click.wav, back.wav. No running Kodi or duplicate sound asset is
required; missing files produce silence. Physical availability must be checked.

The bundled nine original Sound-generated instrumentals are edited into three
20-second tracks per musical family (8-bit, 16-bit, 32-bit and later). They are
not original commercial console soundtracks. System names select a family;
a user's existing per-system music folder takes precedence. Favorites are
selectable from existing music and the bundled folder. Normal browsing within
the same family does not force a restart; random selection avoids repetition
where alternatives exist and cannot loop forever on a small playlist.
When system-specific music is disabled the existing user/general playlist
takes precedence, with the bundled collection as fallback.

The Ogg Vorbis assets are committed to this project with exact bytes and SHA256
in addon/resources/retro-music/manifest.json. Total audio payload: 771696 bytes.
They were generated specifically for the project, without sourcing or copying
commercial soundtracks or third-party recordings. No third-party track license
is inferred. Packaging reuses the exact committed files; generation is not a
build dependency. Actual listening and navigation on target are pending.

## Build
The prior 1.0.55 EmulationStation binary is NOT compatible with this source
candidate. Build the pinned source with the complete patch stack using
tools/build-emulationstation.py; the packaging script requires an explicit
FRONTEND_BUILD directory and verifies the current patch receipt, architecture,
binary digest and R34 marker. Historical base ZIP and Iconic ES SHA pins remain.
Use the accredited persistent SDK; only the auxiliary launcher and frontend
are compiled, never Galaxy or firmware.

    cd ~/GitHub/EmuELEC-Addon
    git pull --ff-only origin master
    export PATH=/usr/local/sbin:/usr/local/bin:/usr/sbin:/usr/bin:/sbin:/bin
    unset CC CXX AR RANLIB R18_SECCOMP_PREFIX NATIVE_PRIVATE_LIB NATIVE_LAUNCHER_REUSE
    export FRONTEND_BUILD="$HOME/GitHub/emuelec-artifacts/r34-frontend-$(date +%Y%m%d-%H%M%S)"
    /usr/bin/python3 tools/build-emulationstation.py ng "$FRONTEND_BUILD" --lab-root "$HOME/GitHub/emuelec-lab" --jobs 2
    export OUT="$HOME/GitHub/emuelec-artifacts/r34-1.0.56-$(date +%Y%m%d-%H%M%S)"
    bash tools/prepare-r26-n23-e3-b.sh
    (cd "$OUT/ng" && sha256sum -c script.emuelec.masqelec-1.0.56.zip.sha256)

For NE build the same frontend patch stack with arch ne and supply the
explicit accredited NE_BASE. NE physical qualification remains pending.

## Validation
Directed synthetic tests verify stable identity, USB > LOCAL > CLOUD,
one history row, cancelled/failed preparations, audio file digests and budget,
and patch wiring. Patch context checked against pinned/patched source files.
Test target: play one native port from each available origin; verify one
entry in Recent after each successful return, with favorites and saved games
intact. Cancel preparation: no history increment. Verify the two removed rows,
the remaining audio options, favorites and default navigation audio with Kodi
stopped; browse same/different music families and return from a native game.
No device installation or production publication performed here.

Local regression evidence: 4/4 R34 tests; 39/39 R29 tests; full discovery 752
tests, 16 skipped, 16 errors and one failure. The failing test identifiers
are identical to the pre-R34 snapshot run (748 tests, same errors/failure);
no new failing test identifiers. These are not a full Ubuntu PASS and the
target build is not available in this workspace. The packaging script must
pass the complete Ubuntu regression before creating the candidate.
