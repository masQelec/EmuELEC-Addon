# R20 — EmuELEC 1.0.16 / Cloud RC18 development consumer

Base consumer: `7c9c91d69aa2922383de59ed0964a2971439de12`.
Contract: Cloud R20-E / EmuELEC R20-F. Initial physical target: MASTER NG.
R19 historical-recovery/1 is not changed on the wire.

## Admission

- Try exact extensions [direct-content/1, arcade-cache/1], exact limits and
  fixed cache root; if an older provider does not recognize them, renegotiate
  direct-content/1 separately before OPEN. A transient BUSY does not downgrade.
- OPEN/VIEW must echo both negotiated extensions. The editorial digest,
  resource strategies, signed romset and original paths remain unchanged.
- For arcade ZIP closures, require a cache_digest from PREPARED and verify
  the canonical ordered backing declarations at OFFERED. All eligible ZIPs
  (primary, parent, arcade_bios) must be backed; only the declared objects
  can be backed. Technical BIOS, CHD, other platforms keep RC17 paths.
- The root supervisor opens through TrustedTree and an anchored directory
  descriptor, verifies root ownership, private directory modes, 0444 file,
  source mount ID, size, SHA256 and local device/inode/timestamps. Hashing is
  sequential, bounded in memory and done before the attachment timer.
- Bind individual pinned file descriptors RO to the existing session lane.
  The isolated worker checks source identity against its own RO mount;
  its bind mount ID need not equal the source mount ID. It does not expose
  the cache directory, copy ZIPs, or weaken sandbox settings.
- Cache storage and eviction are exclusively Cloud responsibilities.

## Async lifecycle and UI

PREPARE is one reservation, STATUS every second, 900 s total consumer
budget (normal per-operation IPC deadlines retained). The provider is
responsible for detecting the 120 s transfer stall without treating a
legitimate verification as a stalled transfer. The consumer waits up to
120 s for terminal cancellation before deferring to reconciliation.
BUSY retries use the same reservation; uncertain mutations are followed
by STATUS, not a new reservation. FAILED requires full identity and reason.
CANCELLED preserves the authenticated minimal RC17 terminal shape; if
identities are included they must match. A cached journal does not retire
on RESERVATION_UNKNOWN, and the existing recovery service retries when
the cached reservation remains unresolved. Do not downgrade Cloud while
a cache-backed reservation is pending.

The existing frontend bridge shows bounded progress panels on supported
Amlogic FB0 layouts, with a byte progress bar when the total is known.
Escape or Select (Linux BTN_SELECT) requests cancel during preparation.
The handoff and launch phase messages are acknowledged after the frontend
closes its framebuffer descriptor. No new service, socket endpoint,
frontend binary, graphics permission or persistent state is introduced
beyond the cached-reservation journal flag. Supported remote/gamepad
mapping and actual rendered display require physical verification.

Monotonic logs: SELECTION_REQUEST (after ES exits, before the launch
bridge), RESERVATION, PREPARED, HANDOFF, ENGINE_LAUNCH (before the
RetroArch wrapper). None establishes the first effective game frame.
Record selection-to-first-game-frame externally during homologation.

## Validation gates

- R20 unit regression includes negotiation and legacy fallback, tampered
  declarations and digest, missing parents, unexpected CHD/BIOS backing,
  progress and identity validation, cancellation, uncertain PREPARE,
  terminal failure, timeout, fail-closed reconciliation, source hash and
  readonly bind proofs (mocked mount topology, real local test-file I/O).
- R19 12/12 must continue to pass.
- A full regression on the Ubuntu laboratory and the RC18 real provider
  are mandatory before installation or client release. The restricted
  development environment lacks root, UNIX socket privileges and pinned
  lab ES fixtures; compare its full-suite results with the unmodified
  1.0.15 baseline instead of claiming a clean laboratory run.
- Cloud must confirm terminal retirement for rejected/uncertain async
  reservations, including those that fail before useful work starts; a
  consumer cannot treat UNKNOWN as proof that no cache pins remain.
- Check the 64 KiB control response envelope and 64 KiB worker credential
  on the largest declared closures; an oversized response is rejected.
- Execute R18 T01–T08 plus 3countb cold/warm, cancellation, cache integrity,
  ENOSPC, restart and historical recovery, LOCAL/USB and service/mount identity.
- No new core, ROM, BIOS, catalog content, remote service, branch or
  physical deployment is part of this source candidate.
