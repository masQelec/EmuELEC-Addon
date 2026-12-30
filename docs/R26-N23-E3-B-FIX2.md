# R26-N23-E3-B-FIX2 — native grant deadline and projection fencing (1.0.45)

## Physical evidence, 2026-12-30

EmuELEC master 1556f87656ed91594a2f68247de8fc45b1dbf3dd, Ubuntu 671
tests (16 skipped, no errors), NG ZIP
8b67596408bacb8bbf1caf85b7086252bbec0d90db5e0f6cdaba04d96f511b3d and
launcher 164f17f8884dd0280e48b51352e72abff6cfe95af02fa69f1d7e726d938193cc
verified by operator. Cloud 21 remains 9b9244a18e668a1ad97427bbdbdae3cedbe1088f,
2.3.43. MASTER NG rev17 signed view active, 3490 games, floor matches,
native pilot enabled. Galaxy appears but dispatcher NATIVE_CLOUD_HOLD
(status 2). Ordinary mixed pin carries arcade-cache/1 and the rev17
generation but no native_selection/native_digest. No active mixed game
or projection in the supplied after-failure snapshot.

## Audit and correction

In Cloud G10 gaming_native_provider.factory, a native capability request
does much more than the ordinary capability handshake: it tests the pilot,
runtime and role, obtains the signed active view and calls nc.embedded().
gaming_native_navigation.verify_parts authenticates the full index,
resolver, binding, native envelope and inventory. The rev17 index is
4,792,235 bytes and 3490 rows. The EmuELEC Mixed.call ordinary default
was 2 seconds for capabilities; native_mixed.negotiate inherited it.
If verification exceeds it, the grant fails before G8C view and no
native route is published. Synthetic signed fixture with a 3-second
verification deadline reproduces this failure against the original
native_mixed.py and succeeds with FIX2. This establishes a concrete
consumer deadline defect, not measured physical proof of the precise
reason for the original failure; its actual IPC reason was not captured.
An explicit provider BLOCKED must remain HOLD, not be converted to OK.

FIX2 supplies 30 seconds to the separately negotiated native capability
and explicit view only; ordinary ROM capability deadlines unchanged.
Native view adds a pin and is no longer automatically replayed on
uncertain transport reply. Grant/view/admission logs include safe reason
codes. The frontend projects REMOTE_READ only after authenticated identity,
explicit G8C, verified local runtime, live expiry and exact stable token
in the root bridge's authorized token set. Metadata alone is not authority.
Reservation prepare renegotiates; no attach, recovery, download, signature
or process/mount proof is bypassed. No Cloud code change.

Preserve NG native ARM64 and existing NE HOLD, USB > LOCAL > CLOUD,
source-specific saves, ordinary ROMs, download gates, backend, Tvheadend,
and signed revision floor. No new native download, pilot marker, catalogue
publication, client deployment, firmware/engine/FUSE recompilation.

## Validation

Local baseline 669 executed, 16 skipped, 16 errors, 1 failure;
FIX2 672 executed, same skip/error/failure identifiers (restricted lab
and missing pinned frontend/fixture environment). 49 N23 tests PASS;
IPC 13 executed, 8 root-only skipped, other 5 PASS; R29 38 PASS.
Full Ubuntu clean regression and physical execution required. No claim
of a complete local suite PASS or physical FUSE/ARM64 success.

## Ubuntu candidate

Use the existing pinned source/SDK/theme/frontend inputs; no need to
rebuild the engine or auxiliary launcher. From clean master:

    cd ~/GitHub/EmuELEC-Addon
    git pull --ff-only origin master
    export HOST_PYTHON=/usr/bin/python3
    source tools/sdk/env.sh
    sdk_env ng-native
    export NATIVE_LAUNCHER_REUSE="$HOME/GitHub/emuelec-artifacts/r26-n23-e3-b-fix1-20261230-172230/native-galaxy-launch"
    export OUT="$HOME/GitHub/emuelec-artifacts/r26-n23-e3-b-fix2-$(date +%Y%m%d-%H%M%S)"
    bash tools/prepare-r26-n23-e3-b.sh

Script validates the original launcher hash and existing static ABI,
regression, pinned base and frontend and ZIP. NE base remains explicit.
If successful, install the resulting 1.0.45 ZIP manually only on MASTER NG
after normal exit to Kodi and backup. Do not edit the installed source
or lower the revision floor. Re-enter EmuELEC, without the Galaxy USB
copy attached, and capture:

    journalctl -b --no-pager -u masqelec-retro-supervisor.service -u masqelec-retro-frontend.service | grep -E 'NATIVE_|EmuELEC IPC|GAME_(START|FAILED)' | tail -100

    /usr/bin/python3 - <<'PY'
    import json
    from pathlib import Path
    root = Path('/run/masqelec-cloud-quiesce')
    pin = json.loads((root/'mixed-view-v1').read_text())
    print('GENERATION=', pin.get('generation'))
    print('NATIVE_SELECTION_PINNED=', bool(pin.get('native_selection')))
    print('NATIVE_DIGEST_PINNED=', bool(pin.get('native_digest')))
    print('MIXED_GAME_PRESENT=', (root/'mixed-game-v1').exists())
    PY

Expect NATIVE_GRANT=PASS, NATIVE_VIEW=PASS, NATIVE_ADMISSION=PASS before
starting the game. If HOLD, report the exact reason; do not remove the
dispatcher gate, fabricate a pin, or force mounts. On game exit check
reservation/projection retirement, internal saves, normal return to Kodi,
backend/TVH continuity and eight existing RO mounts. USB priority and
USB persistence separately with verified media. Roll back only addon code
and executable from prior backed-up 1.0.44, after a normal clean session
retirement; leave Cloud rev17 and revision floor unchanged. No clients.

PHYSICAL_G11_C=HOLD
PRODUCTION=HOLD
