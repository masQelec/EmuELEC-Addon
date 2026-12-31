# R32-FIX4 — persistent presentation (1.0.51)

Base: master d9f23e3ed50cb5534080d752b1bae46a619056fb, R32-FIX3.
Cloud ACK R32-FIX3/FIX4: producer Ubuntu, distribution GitHub Gaming
branch, autonomous authenticated backend, consumers MASTER and CLIENT.
No Cloud source, Gaming Manager, firmware, engine or C++ patch changes.

## Actual scope

* The supervisor retains the last validated navigation response and signed
  native sidecar under its existing private userdata runtime directory
  (r32-navigation). A fresh navigation view remains necessary with the
  existing IPC. A matching sidecar is authenticated locally against the
  exact manifest (including revision); only a miss requests it again.
  The view receipt prevents repeat serialization and persistent writes.
* An offline view is presentation only: no mixed grant, native launch or
  remote resolution follows from the cached catalog. Local/USB admission
  remains unchanged; backend coordination still applies if configured.
* Stable ES XML and opaque markers reside in the existing private StateDirectory
  (.r32-library/catalog), while the per-session system config stays in /run.
  Fingerprint rows after the existing origin and personal-data resolution.
  Unchanged systems skip XML serialization, marker enumeration and writes.
  Changed systems reuse unchanged XML elements; removed rows are removed
  from that system. Entire missing systems are not exported by the system
  config; their derived directories can be reused if they return.
  Receipts are committed last; modifications invalidate them.
* Reconcile personal metadata against the matching baseline, and skip
  unchanged XML. Collections use stable paths and do not rewrite identical
  files. Existing verified aliases, native USB > LOCAL > CLOUD, live origin,
  cursor, history, favorites, USB ownership and internal CLOUD/LOCAL state
  remain the authority. Ordinary USB/cloud dedup uses only existing verified
  aliases; do not infer identity by titles. No new ordinary LOCAL admission.
* Prefer current Cloud editorial pin. When it cannot be obtained, use a
  supervisor-owned bounded 128 MiB artwork cache with stable RO projection.
  Verify received bytes before publishing; do not retransmit already cached
  files. No background image transfer when offline, and existing pause
  barriers apply. Full cache stops new additions until maintenance; this
  is not a second Cloud synchronization service.

## Remaining external dependency

The current gaming-navigation/1 view contract still returns the complete
index. It also must be decoded/validated for live authority; mixed admission,
catalog document composition and current USB discovery remain. No new IPC
operation or schema is assumed. The negotiated generation-only UNCHANGED
and revision delta contract, event source, and fast editorial pin are
needed to achieve zero catalog bytes on warm startup and the 15–25 s goal.
No claim of full background EmuELEC library synchronization yet: cached
projection is refreshed on existing entry/refresh paths. No change to
catalog revision floor. Do not skip trusted runtime or session checks.

## Lab evidence

Synthetic 3490 rows, single system, local test environment:
first 125.8 ms / warm 14.3 ms / one changed row 94.1 ms. The latter
serializes only its affected system's XML; not a physical NG benchmark.
Five new tests cover unchanged and changed rows, edit invalidation,
offline cache, artwork reuse, real synthetic Ed25519 sidecar and revision
mismatch. Existing lab baseline restrictions (unavailable ES checkout /
privileged fixtures) must not be hidden. Ubuntu full regression remains
the packaging gate.

## Build and physical verification

```bash
cd ~/GitHub/EmuELEC-Addon
git pull --ff-only origin master
git log -1 --oneline
export OUT="$HOME/GitHub/emuelec-artifacts/r32-fix4-1.0.51-$(date +%Y%m%d-%H%M%S)"
bash tools/prepare-r26-n23-e3-b.sh
```

Use the pinned historical NG base and existing frontend and SDK; provide
NE_BASE explicitly for NE. The packaging script rebuilds only the auxiliary
launcher as before, not Galaxy nor firmware. No automatic installation.
Compare first entry, warm entry without changes, one verified USB install,
USB disconnect/reconnect, offline entry, ordinary ROM and local SquashFS,
favorites/history/saves, menu/cursor, clean return and service/mount state.

```bash
journalctl -b --no-pager -u masqelec-retro-supervisor.service -u masqelec-retro-frontend.service |
 grep -E 'R32 PERF|R32 FRONTEND|R32 LIBRARY|R32 NATIVE_SIDECAR|R32 NAVIGATION_CACHE|editorial RO|A6 ES_START|R27 VISUAL ES_MENU_RENDER'
```

Expected without effective metadata/origin/availability changes:
R32 LIBRARY updated=0 changed_rows=0; matching signed native sidecar
CACHE_HIT. On disconnect cache is presentation only. Measure total startup,
stable gaming CPU and Kodi stop independently. MASTER NG physical HOLD
until recorded; NE physical, clients and production HOLD.

Final workspace regression: 710 executed, 16 skipped, 16 errors and one
failure with exact same failing test identifiers as the 705-test FIX3
baseline; no new failures. All five new tests passed. This is a source
candidate, not a fully green Ubuntu regression or a physical qualification.
