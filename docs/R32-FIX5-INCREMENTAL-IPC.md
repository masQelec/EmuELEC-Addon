# R32-FIX5 — EmuELEC 1.0.52 / Cloud R32 ACK

Source base: EmuELEC master 734338cb227d3c1c10e48fc288808f3b4b88050e.
Audited Cloud source: service.cloud.masqelec 21
fa1d539d6112825e34b0a064cd1e519a84eeccf8 (2.3.43),
lib/gaming_ipc.py and lib/gaming_navigation.py. Do not infer this
capability from the version string; older 2.3.43 installations coexist.

## Effective consumer contract

The existing root Unix socket and transport/1 capabilities negotiate both
status and changes on gaming-navigation/1. Status uses CONTROL, changes
and conditional view BULK; existing deadlines and reconnect rules remain.
Recheck capabilities before dispatch after reconnection; old Cloud uses
unconditional view. No new transport, daemon, database or polling worker.

* Read the last private view and its inode/manifest receipt. A matching v2
  receipt skips canonical rehash and repeated row validation. The view is
  still decoded locally. A missing/stale/legacy receipt requires one full
  validation before reuse. Network data never uses the committed shortcut.
* status (no generation argument) returns the authenticated local manifest,
  editorial revision, native presence and native resource revision. If the
  full manifest matches, reuse the existing index without a bulk request,
  serialization or view rewrite. No image or sidecar transfer is required
  for an unchanged valid cache.
* changes(generation) returns upserts and removals, or UNCHANGED or
  SNAPSHOT_REQUIRED. Apply to a copy of the previous index; reject malformed
  removals, collisions, conflicting revisions and digest/size mismatch.
  Canonical UTF-8 JSON with sorted keys, compact separators, no NaN and
  trailing newline must match SHA256 and bytes of the exact status target.
* If the delta is invalid or unavailable as a transition, request one
  conditional view. UNCHANGED for identical index bytes at a newer revision
  still commits the new manifest and invalidates the old sidecar binding.
  A concurrent generation change, unavailable/BLOCKED reply or invalid full
  view keeps the last valid view for offline display. No rollback of an
  authenticated cached revision or same-revision conflict.
* Atomic replacement of view.json is the commit point; receipt comes last.
  Interrupted writes cannot confer accreditation on the wrong inode.
  Cloud continues to own the authoritative revision floor and signatures.
* Native metadata is reused only for the exact full navigation manifest
  and resource revision. Existing signed local sidecar authentication is
  retained (no new signature scheme or launch permission); a cached sidecar
  is not fetched again when valid. Mismatch remains HOLD.
* Status and changes do not observe network/storage. UNVERIFIED is an
  unknown observation, not readiness. Fresh matching mixed pin provides
  storage observation; its existing prepare/attach/release guards and
  authorization remain in force. Offline cache cannot grant execution.

The established persistent_library projection reuses unchanged per-game
XML nodes and does not rewrite unaffected systems. It still composes and
compares effective rows on entry, because USB/LOCAL origins, user metadata
and session permissions can change independently of Cloud generation.
Cloud tombstones remove only the Cloud row. Existing verified aliases,
USB > LOCAL > CLOUD, favorite/history and save ownership paths are
unchanged. No cached Cloud content is reclassified as LOCAL. The existing
editorial pin/session lifecycle and cached-image fallback are retained.

This is local IPC synchronization, not a blocking GitHub or OneDrive
download. Cold/missed-transition recovery can still require a local full
snapshot and I/O. There is no in-game polling of navigation. Background
remote publication/synchronization remains Cloud's responsibility.

## SquashFS V3

ACK_EMUELEC_SQUASHFS_V3=ACCEPTED (architecture only).
Reuse native_registry, native_session, existing native launch/runtime,
LOCAL SquashFS R01 read-only mount checks, admission, download barriers,
supervisor journal and existing frontend preparation UI as appropriate.
No hypothetical reservation/progress/profile/cancellation fields are
introduced. Cloud R01-G/H/I/J must provide the exact capability, wire
schemas, state machine, lifecycle, and recovery evidence before integration.
Centralized profiles, no device learning; no changes to Cloud/Gaming Manager,
firmware, engines, or Tvheadend. NG/NE source compatibility preserved,
physical NE unqualified.

## Lab validation

Publisher source only; Ubuntu full regression and real hardware remain
mandatory before qualifying the package. 16 new synthetic tests cover
warm status/no rehash or write, delta, recovery, conflict/rollback,
interrupted receipt, offline, cold start, legacy/reconnect, mixed storage,
native revision and control/bulk routing. Full regression result recorded
in STATUS.md; inherited fixture failures are not suppressed.

## Ubuntu and MASTER NG

```bash
cd ~/GitHub/EmuELEC-Addon
git pull --ff-only origin master
git log -1 --oneline
export OUT="$HOME/GitHub/emuelec-artifacts/r32-fix5-1.0.52-$(date +%Y%m%d-%H%M%S)"
bash tools/prepare-r26-n23-e3-b.sh
```

Recipe uses pinned historical base, frontend/theme and accredited SDK.
Only the auxiliary launcher is rebuilt as in R01; not Galaxy or firmware.
NE packaging remains explicit NE_BASE. No automatic installation or
distribution. Ensure Cloud candidate fa1d539d or compatible later commit
is installed on MASTER before testing incremental IPC.

```bash
journalctl -b --no-pager -u masqelec-retro-supervisor.service -u masqelec-retro-frontend.service |
  grep -E 'R32 NAVIGATION|R32 PERF|R32 NATIVE_SIDECAR|R32 LIBRARY|gaming-navigation/1/(status|changes|view)|R27 VISUAL ES_MENU_RENDER'
```

1. First entry or missing cache: SNAPSHOT, or DELTA for existing earlier
   generation. Second entry without changes: UNCHANGED, no changes/view
   bulk request, native CACHE_HIT if applicable.
2. Controlled new catalog revision: DELTA, only affected systems written;
   old transition: SNAPSHOT. With failed IPC: OFFLINE, no cached launch
   permission; LOCAL/USB playable. Do not change the live catalogue simply
   to force a test; coordinate a signed update with Cloud.
3. USB connect/disconnect and a verified installed game: identity, origin,
   favorites, history and saves retained. Check ROM, LOCAL SquashFS and
   clean exit. Record startup and stable game CPU, preserve TVH/backend
   and media mounts. Compare against R32-FIX4 on identical workload.
4. Production, client deployment, NE physical and SquashFS V3 IPC HOLD.
