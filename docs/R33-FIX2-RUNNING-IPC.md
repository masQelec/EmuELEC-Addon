# R33-FIX2 — 1.0.55 (2027-01-01)

Base: EmuELEC master ab17816a261da622ebf99db11a8645f2fe8a1854.
The maintainer confirms normal exit works physically with FIX1 (1.0.54).
Cloud R01-O8: ab536fc0eb31edee2d06423eaf406afc12ccf97c (branch 21),
SQUASHFS_R01_O8.md and the explicit Cloud ACK authorizing the reduced
RUNNING polling intervals on MASTER NG. No new IPC fields or operations.

## Consumer policy

Only the existing explicitly admitted native-squashfs/1 candidate uses
adaptive scheduling (Cloud grant fenced to MASTER NG); legacy native-tree,
ordinary ROM and local/USB supervision retain the existing cadence.
PREPARING remains at 1000 ms, handoff and attach unchanged. After the
authenticated attach: 5 s after a valid confirmation while incomplete or
unknown, 10 s only for RUNNING with validated phase COMPLETE, positive
bytes_total and bytes_verified equal to bytes_total. Zero background rate
is not completion. The interval is a delay after processing the previous
response; full measured request-to-request time includes IPC latency and
up to a local observation tick. No preparation or background download is
driven by this polling change.

Keep the local process/barrier/projection check every one second (plus
actual local observation cost), independent of a single outstanding status
read through the same existing serialized control lane. The status worker
does not mutate the reservation, journal or mount. No hidden immediate
transport retry for this read. Busy or lost/uncertain transport reply:
retry same reservation after approximately one second, without granting
a lease extension, no overlapping reads. Invalid response/identity,
integrity or projection denial is fatal; an untrusted endpoint is not a
transient network failure. Valid RUNNING responses renew the confirmed
monotonic lease (at most 120 s). Stop on the earlier of the confirmed
expires_at and 30 s from last valid confirmation if accreditation is
lost. No new reservation, journal removal or manual unmount on timeout.
A detected fatal local guard failure stops the engine instead of waiting
for remote permission; normal local exit immediately stops scheduling
status, drains only an already outstanding bounded read, proves exit,
and follows the existing release/reconcile path. No concurrent release
and status. Preserve FIX1 exact authenticated exit-race handling.

Log: R33 FIX2 RUNNING_STATUS interval_s=5 / 10 / 1 (on interval change)
and lease_unconfirmed on deadline. Existing IPC durations and FIX1 exit
result remain visible.

## Validation

Tests cover exact same reservation on transient retries, invalid identity,
30 s / shorter lease, complete vs partial/paused progress, nonblocking local
checks with a real worker, terminal reply race, and no transport replay.
No modification of Cloud, frontend/engine, saves, R32, firmware or GM.
No NE physical qualification, client rollout or production publication.

Ubuntu (accredited persistent SDK, frontend and base ZIP from prior R33):
```bash
cd ~/GitHub/EmuELEC-Addon
git pull --ff-only origin master
unset NATIVE_LAUNCHER_REUSE
export PATH=/usr/local/sbin:/usr/local/bin:/usr/sbin:/usr/bin:/sbin:/bin
export OUT="$HOME/GitHub/emuelec-artifacts/r33-fix2-1.0.55-$(date +%Y%m%d-%H%M%S)"
bash tools/prepare-r26-n23-e3-b.sh
```
The script gates on the real full Ubuntu suite, verifies historical
engine/theme/frontend and rebuilds only the auxiliary launcher. Verify
the package SHA256, install explicitly on MASTER NG after backing up
the existing addon and using Cloud O8. No cache purge or firmware rebuild.
Compare stable CPU and IPC intervals, both cold and warm Galaxy, voluntary
exit, failure, cancelled preparation, release and preserved multimedia.
Confirm no residual game mapper/loop, and independent internal/USB saves.
