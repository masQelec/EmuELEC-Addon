# R26-N23-E3-A2 — live projected identity (source candidate, HOLD)

Base EmuELEC: b134ba4b3ae4a5c2b851c70bbdbb9eb61b4f8360.
Ubuntu operator evidence for that base: 651 tests run, 635 passed,
16 skipped, zero failures/errors. Candidate version remains 1.0.44:
this is a source milestone, not a distribution or device upgrade.

## Cloud coordination

Reviewed actual G8B 2a3e2d4442a346022c86df3fa04ebdb3e4ebfa4e and latest
G8C fca237c1df91d72c82663ff41f5326749a9a7cfc on
r26-n23-g8c-ipc-candidate, document R26_N23_G8C_IPC.md.
G8C reports 203 tests, 201 passed, 2 skipped (FUSE); Cloud's report,
not a new EmuELEC execution of its suite.

Accept the proposed step 4 as the target wire shape for joint fixtures:
after ordinary extended open and separate stateless native-tree/1 grant,
request explicit native view on the same boot/session:

```json
{"version":"gaming-mixed/1","operation":"view","extensions":["native-tree/1"],"boot":"aaaaaaaa-aaaa-4aaa-8aaa-aaaaaaaaaaaa","session":"bbbbbbbb-bbbb-4bbb-8bbb-bbbbbbbbbbbb"}
```

The consumer must authenticate the same library/generation, exact four
native identity fields, native digest, limits and expiry. Existing ROM
pin/view remains unchanged. Never infer a grant from the metadata row or
automatically upgrade an ordinary pin. No change to E2's seven reservation
operations. This is acceptance of the proposed shape for E3-B joint
testing, not a claim that the consumer implements this new view yet.
The production Cloud handler still blocks; keep both native grants
absent and launch=false/download=false. No API for a new native download is
introduced here. The generic unsigned port draft is not executable or a
signature. Current signed single-port policy stays pinned to SMG.

## Live identity and safety

- A completed ordinary download is only a candidate, not an authority.
  In the existing supervisor storage-status worker, observe admitted USB
  sources, authenticate the durable signed envelope, prove the exact
  installed dependency closure (SHA256) and mount identity. No network
  call or USB write. At most one new proof per observation; it has an
  18-second cooperative deadline. Cache only display fingerprints of the
  source and each member (device, inode, size, mtime, ctime). No whole-ROM
  rescan at completion. A changed or missing source invalidates the hint.
- Publish bounded root-owned XML origin rows through existing storage.xml:
  `system, token, source, status`. No paths, executable, credentials or
  launch grant; source in usb/cloud; status empty or native-hold.
  Existing download phases, held/cancelled/complete semantics and
  bounded freshness remain. The existing per-row trailing icon and
  status-bar provider poll independently on the ES UI thread; status
  publication can be delayed by a local integrity proof.
- On the ES UI thread only, at an idle top-level view, match exact
  catalog/system/token.game and mutate the existing FileData source
  metadata. Do not delete the marker, re-create FileData, rewrite
  gamelist XML, exit ES or invoke the old automatic completion reload.
  Existing view-notification machinery may rebuild a list view of the
  affected system or collection; it restores cursor by path, retaining
  the game object and its personal data. A manual library refresh remains
  available for arbitrary newly added/removed USB games and systems.
- For ordinary proof-backed aliases at prepare/commit, the Cloud marker
  remains the stable UI identity while the verified USB entry is
  suppressed. Use Cloud editorial data with local editorial fallback.
  Preserve the existing USB physical key/namespace. Copy valid prior
  personal fields only into a missing logical record; never delete the
  original or override an existing record. History adopts the existing
  conservative max/last-played merge, not a sum.
- At launch, existing accredited dispatcher/broker checks run after ES
  exits. Refresh current sources and aliases. The selected logical marker
  routes to the exact verified USB token, not a claim made by the UI.
  The existing launch fence and joined writer are required. The narrow
  r29-route-confirm request re-proves that exact pair after the fence;
  failure rejects the launch. The actual USB token is used for engine
  and save access, the logical token for history. No Cloud reservation
  is issued for the local redirect. The existing ordinary local catalog
  scan at renderer boundaries is retained, not run from the UI thread.
- Native fallback uses the same XML row/ES consumer, bound to the exact
  signed native identity and already admitted USB session. It changes to
  Cloud metadata/HOLD if its mount disappears. Native selection and
  playback still go through existing native broker and runtime checks.
  A replug with a different mount identity requires a newly admitted
  native session; no live root rediscovery grants native execution.
- Preserve external state. Existing native USB archive persists saves
  and shadercache outside the data tree; dormant Cloud native session
  still requires an explicitly admitted external owner. For an ordinary
  completed current-revision download whose verified USB route cannot be
  used, return the Cloud row to the catalog but reject Cloud execution
  with EXTERNAL_STATE_REQUIRED rather than silently create a second
  internal save. Existing ordinary Cloud games with no completed USB
  alias retain their legacy behavior. This is a conservative interim
  restriction: an independent external owner plus shared Cloud save
  staging/recovery must be qualified before the new alias can run from
  Cloud if its USB content is missing. No automatic archive migration.
  Legacy LOCAL native and legacy ordinary Cloud saves are not converted
  or removed in this milestone.

## Boundaries still pending

No full insertion/removal of arbitrary FileData or platform changes while
ES is active. The live path is for an existing exact marker (download
completion or admitted native fallback). Custom collections/favorites
on that marker survive the in-memory change; pre-existing custom USB
collection membership for old ordinary local markers is not migrated
to the new stable logical marker. Original USB collections stay intact.
Offline ordinary manual library remains separately recognized; no
title-based identity or offline signature bypass. New USB copy with
unknown identity is not silently hidden. Ordinary Cloud alias fallback
display is not an assertion of playable Cloud content. Explicit
external owner selection, source-independent external staging of
ordinary Cloud saves, durable legacy collection alias migration,
combined E3-B view/lease/attach/terminal fixtures and native tree IPC
downloads remain outstanding.

## Evidence

Development workspace: patched R29 C++ subset only, not the complete
pinned source/dependency tree, no R04 prefixes or cross SDK. Both A1
and A2 patches dry-run cleanly against the FIX7 subset. No target C++
build, native launcher ELF rebuild, ZIP or physical test here. The
existing A1 ARM64 launcher source is preserved, not Galaxy recompiled.

- 41 N23 directed tests passed (including 6 new E3-A2 tests).
- 154 download tests: 152 passed, 2 skipped in this restricted workspace.
  The existing signed-install test additionally covers live proof,
  cached hint, disconnect/reconnect, byte tamper, launch-fenced
  re-proof and wrong token rejection.
- 37 R29 tests passed.
- Full local suite: 655 tests, 16 skips, 1 failure, 16 errors; identical
  failing test/subtest names to the 649-test A1 local baseline (restricted
  process/Unix socket environment and incomplete executable assets).
  This is not a full regression PASS. Ubuntu A1's 651-test PASS is
  operator evidence; rerun the full suite on Ubuntu for A2.
- Nothing installed or enabled; production and native Cloud remain HOLD.

## Reproduce in Ubuntu

```bash
cd ~/GitHub/EmuELEC-Addon
git pull --ff-only origin master
git log -1 --oneline
export PYTHONPATH="$PWD/addon:$PWD/addon/runtime:$PWD/tools:$PWD/tests"
export PYTHONDONTWRITEBYTECODE=1
set -o pipefail
python3 -m unittest discover -s tests -p 'test_r26_n23*.py'
python3 -m unittest discover -s tests -p 'test_download*.py'
python3 -m unittest discover -s tests -p 'test_r29*.py'
python3 -m unittest discover -s tests 2>&1 | tee /tmp/r26-n23-e3-a2-regression.log
```

Expected full Ubuntu count is 657 if discovery/environment is identical
to A1 (651 + six new test methods); skipped counts may differ with
available kernel/socket capabilities. Require zero failures and errors.

Only after regression PASS, build NG and NE with the pinned ES checkout
and accredited prefixes. The previous missing r04-ng prefix cannot be
replaced with host dependencies. Restore the documented R04/R03 artifacts
first. Do not rebuild Galaxy, firmware or change device mounts.

```bash
LAB="$HOME/GitHub/emuelec-lab"
ES="$LAB/build/r13-es"  # substitute the actual pinned ES checkout if different
OUT="$HOME/GitHub/emuelec-artifacts/r26-n23-e3-a2-$(date +%Y%m%d-%H%M%S)"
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

Repackage with exact preserved base NG 1.0.36, NE 1.0.31 (if available),
Iconic ES ZIP and receipt using tools/prepare-r29.sh or
tools/repackage-r29.py. This presentation repackage retains existing
native binaries; it does not install an E2/A1 updated native launcher.
NE runtime/graphics qualification remains independently HOLD.
The ARM64 auxiliary launcher command remains in E3-A1 ACK; do not
substitute NE Mali libraries or rebuild Galaxy.

## Joint next gate

G8C shape accepted for joint E3-B test fixtures only; then real NG FUSE,
kernel namespace/attach proof, bounded worker cancel, no full prefetch,
DVR/TVheadend coexistence, recovery and local-state owner. Do not publish
revision 17 to old consumers or roll back an activated revision 17 view
with old Cloud code. No device action or capability activation requested.
