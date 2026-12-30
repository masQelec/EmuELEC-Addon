# R26-N23-E3-A1 — library/source identity candidate, ACK to Cloud G8A (HOLD)

EmuELEC base: `84f808d9e50a3f06239ffcc77dca3d7f9c8b4a3b` (E2, 1.0.44).
Cloud sources reviewed: G7 `61280f29679ec7a6cb4b75537b41a5c7c7877689`
and G8A `3176bc6668a51b4f43fb6d9c8cf2a2c70e2dfa6d`, branch
`r26-n23-g8a-owner-candidate`, documents R26_N23_G7_ACK_EMUELEC.md and
R26_N23_G8A_OWNER.md. No Cloud source, real content, devices, signing keys,
production distributions or firmware changed.

## G8A review and joint decision

Cloud reports G7 real signed activation PASS in a disposable Ubuntu profile:
3490 navigation rows (3489 ordinary + one port), revision 17, generation
`235b7db14b291f3e43e9214faf177cffd5a8e091c1e9693a81c4c8e44b4816c8`.
G8A reports native owner fixtures, but the public IPC still denies
`native-tree/1`. Its candidate prepare is synchronous; it has no complete
process-namespace/per-client attach proof, stalled-read watchdog, cache/DVR
capacity qualification or real NG FUSE test. The internal owner is not a
public capability grant. EmuELEC accepts the direction, not a launch enable.

Retain the E2 seven-operation wire contract, exact identity echo, current
mixed GAME/VIEW journals and historical-recovery/1. No parallel IPC
protocol. Cloud MUST keep `gaming-native-catalog/1` metadata capabilities
`launch=false,download=false`, and the separately negotiated native-tree
and native-tree-download grants absent until each relevant qualification.
A G8 candidate source commit alone is not homologation.

## Implemented stage E3-A1

- With the existing G2 endpoint, independently verify the signed envelope
  against the exact authenticated navigation generation; match deterministic
  gc ID, system=ports, format=native, revision and availability. On unsupported
  legacy endpoints or failed verification, preserve ordinary navigation and
  do not project unsigned native stubs. Unknown authenticated ports are
  metadata-only; never launch or coalesce them based on title.
- Registered native variant has one logical np identity and stable hashed
  ES marker. A verified USB credential wins over local, then signed Cloud.
  A stale/unwritable/disconnected USB credential no longer wins at projection
  or dispatch. Equal-priority ambiguity is rejected, not guessed. The
  supervisor admits one native USB or LOCAL session as before; no bypass of
  existing admission. No real-time USB rescan while ES is running.
- The existing verified local engine/credential and legacy archive token
  remain unchanged. The selection broker recognizes the stable UI token in
  addition to the old token so the R29 launch gate and native bridge agree.
  Editorial data uses existing image roles and Premium origin metadata.
  The private personal overlay and stable history are independent of the
  selected origin; when an accredited legacy USB/local entry is visible,
  existing playcount/date are copied by maximum, not added, and old history
  is not deleted. USB custom collection projection recognizes stable native
  IDs. No unapproved migration of old saves or collections.
- The immutable single-game snapshot operation replace_game rejects stale,
  ambiguous and cross-system changes; the verified ordinary ROM download
  merge uses it. It is the foundation for a UI-thread delta adapter, NOT a
  claim of in-memory mutation of live FileData in EmulationStation.
- Existing native USB/local execution remains unchanged, except stable UI
  token. Dormant CloudNativeSession requires an explicit admitted writable
  external save owner and uses the existing USB archive key, Personal
  load/save CAS, private RAM state, Spanish seed and unsaved-state retention.
  Missing owner/unsaved-state blocks before reserve. No automatic choice of
  another disk, no internal fallback for Cloud. LOCAL legacy saves remain
  separate; no destructive migration. Owner choice/admission with no USB
  content and actual recovery of a failed external save still need joint
  integration with the supervisor before Cloud launch. The C ARM64 launcher
  uses the RAM state gate for USB and Cloud, requires RAM-staged executable,
  and has new R26_N23_EXTERNAL_STATE_V1 marker in addition to the E2 attach
  marker. E2-only launcher cannot enter the new candidate.
- Native rows do not enter the ordinary R29 download token table. Premium
  game options hide DOWNLOAD TO USB for ports; source icon remains intact.
  No native download protocol or production grant changed.
- No changes to Tvheadend, media mounts, historical lifecycle owner,
  hardware profiles, Iconic ES, packaged engine or firmware.

## E3-A2 remaining (do not mark E3-A complete)

The existing R29 completion detection still exits ES, commits personal data
then refreshes the projection. A live single-game update must replace the
affected FileData / collection/index references on the UI thread, preserve
focus, account for ordinary aliases and native same-ID origin changes, and use
a host-proved bounded delta with generation/ack/replay and no concurrent
scraper, game or session transition. The existing diagnostic full refresh
remains until that path has compiled and passed end-to-end tests. No live
USB hotplug listener, arbitrary ES metadata rewrite or parallel manager is
introduced here. The next development step is this adapter, independently of
Cloud G8. Do not remove the renderer-safe boundary as a shortcut.

The Cloud runtime next needs asynchronous PREPARING/cancel, negotiated native
view pin and lease, attach proof of exact process namespace plus invocation
and mount IDs, bounded cache outside DVR, watchdog/worker-loss tests and
historical replay. Run combined synthetic fixtures before physical NG FUSE;
NE graphics remain separately unqualified. Native downloads wait for agreed
signed range/block map and existing download owner integration. No production.

## Development-environment evidence

35 N23 tests PASS (signed synthetic Ed25519 catalogue, admission, identity,
state owner and snapshots). 154 download tests: 152 PASS, 2 skipped; 37 R29
checks PASS. Whole local discovery: 649 tests, 16 skipped, 16 errors and
one failed USB persistence assertion, the exact same error/failure test names
as E2 local baseline (637 tests). Missing full pinned ES source at the Ubuntu
path, restricted sockets and trust/USB fixtures remain local limitations.
This is not a full regression PASS: run complete suite on Ubuntu. The new
C++ patch dry-applies on the existing R29-FIX7 patched source subset; no
full C++/cross ELF build is claimed.

## Ubuntu reproduction (source candidate, no install)

From the clean committed checkout, after pulling master:

```bash
cd ~/GitHub/EmuELEC-Addon
git pull --ff-only origin master
git log -1 --oneline
export PYTHONPATH="$PWD/addon:$PWD/addon/runtime:$PWD/tools:$PWD/tests"
export PYTHONDONTWRITEBYTECODE=1
python3 -m unittest discover -s tests -p 'test_r26_n23*.py'
python3 -m unittest discover -s tests -p 'test_download*.py'
python3 -m unittest discover -s tests -p 'test_r29*.py'
python3 -m unittest discover -s tests
```

Build both frontends only with the verified existing R04 and R03 prefixes,
CoreELEC cross SDKs and pinned ES revision/archive. The user's previous
R29 build reported missing lab/build/r04-ng; do not silently substitute
host libraries. Restore the documented accredited lab prerequisites first.

```bash
LAB="$HOME/GitHub/emuelec-lab"
ES="$LAB/build/r13-es"  # set to the actual verified pinned ES checkout
OUT="$HOME/GitHub/emuelec-artifacts/r26-n23-e3-a1-$(date +%Y%m%d-%H%M%S)"
for arch in ng ne; do
  test -d "$LAB/build/r04-$arch/prefix" || exit 1
  test -d "$LAB/build/r03-$arch/prefix" || exit 1
  test -d "$LAB/build/r04-$arch/vlc-portable-root/usr" || exit 1
done
mkdir -p "$OUT"
for arch in ng ne; do
  python3 tools/build-emulationstation.py "$arch" "$OUT/frontend" \
    --lab-root "$LAB" --es-source "$ES" --jobs 4 || exit 1
done
```

Repackage only with the accredited R29 base NG 1.0.36, NE 1.0.31 and exact
Iconic ES ZIP using tools/repackage-r29.py or tools/prepare-r29.sh (which
checks the hashes and runs tests). If NE base is missing, NE packaging stays
pending. That presentation repackage preserves existing native ELF binaries;
it does NOT install the updated native launcher or authorize a Cloud pilot.
The existing ARM64 launcher build uses the accredited R12 compiler,
ARM64 libseccomp and private glibc prefix:

```bash
# Set these to the actual previously verified, absolute SDK paths first:
: "${CC:?}" "${R18_SECCOMP_PREFIX:?}" "${NATIVE_PRIVATE_LIB:?}"
test "$("$CC" -dumpmachine | cut -d- -f1)" = aarch64 || exit 1
tools/build-native-launcher.sh "$OUT/native-galaxy-launch"
readelf -W -h -l "$OUT/native-galaxy-launch"
sha256sum "$OUT/native-galaxy-launch"
```

This builds the auxiliary ARM64 launcher, not Galaxy or firmware. The current
private Mali R12 overlay remains NG-only; do not install it in NE. The
launcher source is ARM64 but no NG/NE ELF build or physical validation was
done in this development environment.

## ACK

G7 signed metadata and G8A internal owner direction accepted. E3-A1 consumer
library stage is ready for source review and combined fixtures; E3-A2 live
frontend delta/admission remains outstanding. All launch/download grants and
production stay HOLD. Do not publish revision 17 to old consumers or roll back
an activated revision 17 view with old Cloud code. No device action requested.
