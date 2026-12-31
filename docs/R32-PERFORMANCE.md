# R32 — first measured simplification (1.0.48 candidate)
Source baseline: 5faea84e1f39afc759079a5e89533455343e769d (1.0.47).
Scope: EmuELEC only. Not the SquashFS Cloud V2 transport implementation.

## Evidence and limits
MASTER NG report: supervisor 18–38% of one core, peak 84.6%, Galaxy
166–168%, Cloud 1.5%, four cores at 1908 MHz. These are supplied samples,
not a new measurement. No physical target was accessed here.
Code audit: native stable loop made separate systemctl show calls for
game, frontend, Kodi and each observed PVR service per second. It also
constructed the immutable root dictionary by walking every file in the
snapshot, rebuilding Path.parents each time. The display publisher ran
every two seconds even during native/mixed play.

## Changes
- One batched systemd observation for game/normal frontend/PVR/Kodi
  rather than four queries for a game with one observed PVR unit.
  Thread-local, observation-only; missing/unexpected output falls back
  to original individual queries. Fresh checks at transitions, existing
  cgroup proofs, stop, journal, lease and save handling unchanged.
- Root revalidation for explicitly admitted SquashFS is O(path depth)
  rather than O(number of files). Still check topology, descriptor mount,
  readonly flags, alias/submount absence and root identity each interval.
- Full immutable content walk at discovery and again at projection before
  launch. Remove duplicate walks in these same operations while descriptors
  are pinned, and the extra pre-projection walk for immutable content.
  Mutable USB/LOCAL and executable/runtime verification are unchanged.
- Pause display-only USB/storage status publication during existing
  authenticated game phase; resume with fresh inventory. No change to
  actual download barriers or save writes.
- Timings R32 PERF for preflight, USB library, navigation, admission,
  handoff, Kodi stop, prepare, frontend setup (inventory, catalog, native
  admission, media pin, projection, scraper, unit) and restore. Nested
  durations must not be summed twice. R32 native_local_prepare ends at
  handoff, not first frame. CPU times include supervisor worker threads,
  not child processes.

Synthetic timing on host, 2376 resource paths, 5 repeats of 100 calls,
best elapsed per call for root-dictionary selection only: 19.70 ms
before; 0.0093 ms after. Not a device benchmark or complete check.
Six new regression tests pass. Full initial post-change run: 691 tests,
16 skipped, 16 errors and one failure; same error/failure identifiers
as previous baseline 685 tests (environment-dependent). Ubuntu full
regression is required before packaging; no physical success claimed.

## Physical measurement procedure
Before replacing 1.0.47, copy tools/r32-profile.py to /tmp on MASTER NG;
run from SSH while Galaxy is playing an equivalent stable scene:
    /usr/bin/python3 /tmp/r32-profile.py --seconds 60
Repeat three runs for each version, same scene, display mode, source,
controller and storage/cache state. Keep output labels and journal.
Script uses /proc supervisor ticks and separately includes reaped
children (not a complete system-wide CPU accounting). No writes or
service restarts. On version 1.0.48 after an ordinary UI launch:
    journalctl -b --no-pager -u masqelec-retro-supervisor.service -u masqelec-retro-frontend.service | grep -E 'R32 PERF|R27 VISUAL ES_MENU_RENDER|R15 GAME_START|R22 GALAXY_HANDOFF|R15 GAME_FAILED'
Record click-to-menu and selection-to-first-frame independently by video.
Compare cold/warm runs separately, no fabricated percentages for progress.
Test Galaxy LOCAL SquashFS, USB save and disconnect behavior, ordinary
ROMs (LOCAL, USB, CLOUD), mixed lifecycle/return, Kodi, Cloud/TVH uptime,
recordings and mount identities; no automatic catalogue activation.
NE builds remain supported, physical NE unqualified.

## Remaining work / gates
Profiler on device and CPU before/after, import costs, further startup
and transitions measured in real runs, event-driven waiting where
kernel/systemd compatibility is proven, and review of duplicate native
bundle hashes across admissions. Do not remove historical recovery,
PID/cgroup, PVR, Cloud reservation or data trust checks merely on
suspicion. Do not implement the separate Cloud SquashFS IPC contract
until jointly agreed. Production and clients HOLD.
