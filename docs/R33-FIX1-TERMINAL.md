# R33-FIX1 (1.0.54) — Cloud R01-O7 terminal handling

Base EmuELEC f9426d794ee3c2ebf60f8a14fe5225ae1d587af2.
Cloud read-only reference eda98d00aa35a25c84cbcb2e5b3b0b6952c35c1c
(`gaming_native_protocol.py`, `gaming_native_runtime.py`) and R01-N
contract bb38062ab3ee50c81da562ccefdc924aac890cd1.

## Evidence and scope

Reported physical MASTER NG: full-cache Galaxy fluid, successful motor
exit at 03:17:56, release at 03:17:58, navigation-return at 03:18:07;
incorrect preparation message. Status RTT 400–1051 ms with ~1.7 s
observed cadence. The exact rejected status in that physical run was
not captured. Code confirms a race: provider probes systemd before
checking RUNNING, and can emit BLOCKED/GAME_INSTANCE_UNVERIFIED or
GAME_EXIT_UNVERIFIED if the engine exits during the request. Prior
consumer converted every such exception after attach into FAILED.

## Consumer changes

- Preserve exact existing extension, identity, transport and lease.
  Only the two authenticated denial reasons above may trigger a fresh
  local terminal observation; a live engine or wrong identity remains
  an error. If systemd is deactivating with MainPID=0, allow at most
  one second for the existing waiter to finish and recheck. Confirm
  cgroup empty and pinned projection unchanged; no success for faults
  involving integrity, authorization, lease, transport or other errors.
- SquashFS uses the existing systemd-run command with --wait in a
  supervised client process. The worker attach PID/cgroup/graphics
  gate is unchanged. Read the actual command's terminal exit status
  after local exit proof and before requesting stop; this avoids
  relying on Result from a potentially unloaded transient unit.
  Reap the client and recheck exit before release. If its result or
  cleanup cannot be confirmed, keep the journal and escalate to the
  existing supervisor recovery. No new daemon or service.
- Distinct preparation, execution and recovery error panels; no
  preparation error on a verified successful exit. Cancellation and
  USB_REQUIRED remain distinct. Do not retry an uncertain release as
  a generic cancellation. Normal return requires exact terminal
  receipt and mount absence before clearing the native journal.
- Remote status verifies the Cloud response and lease; local mount
 /descriptor revalidation remains separate, including bounded BUSY.
  Local game/PVR/Kodi/frontend checks and disconnect guard remain.
  IPC remains synchronous and bounded; no additional polling thread,
  no reduction in frequency, no increase in timeout. R33 preparation
  at 1000 ms, RUNNING delay 1 s after each response, as before; real
  period includes RTT. Future independent remote cadence (e.g. 5 s
  progressive / 10 s fully cached) requires explicit Cloud ACK and
  validation of maximum renewal interval, fault detection, BUSY and
  lost connection semantics. R01-N states 1 s; do not assume lease
  length alone authorizes a different interval.
- LOCAL/USB, NG/NE ABI, motors, data roots, R32, favourites/history,
  catalogue/priority, saves, multimedia and Tvheadend unchanged.
  No Cloud or firmware changes.

## Ubuntu build (source candidate only)

With the accredited existing SDK, base and frontend paths:
```bash
cd ~/GitHub/EmuELEC-Addon
git pull --ff-only origin master
git log -1 --oneline
unset NATIVE_LAUNCHER_REUSE
OUT="$HOME/GitHub/emuelec-artifacts/r33-fix1-1.0.54-$(date +%Y%m%d-%H%M%S)" \
  bash tools/prepare-r26-n23-e3-b.sh
```
The script verifies pinned inputs, host interpreter, full regression,
launcher's ABI and engine provenance, then emits candidate ZIP and
SHA256. No publishing/installing on devices. Rebuild auxiliary
launcher only (not the Galaxy engine, ES or firmware).

## Joint physical acceptance after package

1. MASTER NG only: warm-cache Galaxy, enter gameplay and voluntarily
   quit at least three times, including during status. Expect
   NATIVE_EXIT=SUCCESS, release, navigation-return, no error panel.
   STATUS_EXIT_RACE appears only if the exact denial is observed.
2. Repeat a cold/progressive launch and cancel during preparation;
   compare real progress and exit states. Don't change Cloud cache
   manually or remove mappings during gameplay.
3. Confirm no game-specific LOOP/DM/SquashFS or mixed reservation
   remains after valid release; retain cache, saves and revision floor.
4. Check internal saves after re-launch; repeat USB/LOCAL ordinary
   launches and return Kodi, verify TVH and backend/multimedia remain.
   Compare local supervisor CPU and status RTT vs R33; expect no
   guaranteed reduction of remote traffic in this fix.
5. Error/uncertain teardown retains journal and uses existing
   recovery, not manual deletion. NE physical, clients, production HOLD.
