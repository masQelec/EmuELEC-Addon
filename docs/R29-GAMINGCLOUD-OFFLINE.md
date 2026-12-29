# R29 — GamingCloud Offline
Status: approved product requirements; technical contract proposed, pending Cloud ACK and implementation. R28 physical validation remains the preceding gate.

## UX
Remove the GamingCloud suffix from display names only; preserve stable IDs and original metadata. Render a trailing cloud icon for remote-only entries independently of theme. Contextual Download action and footer hint only when remote content is installable. Resolve controller mapping without changing existing confirm/cancel preferences. Show progress, cancellation, destination and errors. On successful verified installation offer Play now or Return to catalog. Background completion is non-disruptive. Incrementally update the affected entry, preserving selection, metadata, favorites and statistics. No duplicate entries, frontend restart or full catalog scan. Local verified USB copy preferred; fallback to remote if USB absent and Cloud available; unavailable otherwise. Remove offline copy action must preserve saves.

## Ownership and transport
EmuELEC owns USB selection, local installation, engine selection, frontend, saves and offline launch. Cloud owns signed catalog, manifests, content integrity, remote availability and transport. Audit existing gaming/1 IPC before proposing extensions. Proposed transfer operations: capabilities, start, status, cancel, reconcile; exact schema pending reciprocal ACK. Use opaque transfer IDs and stable game ID plus content revision. No arbitrary client-supplied host paths in IPC. Do not write to Cloud RO mounts, modify Cloud repository here or require PortMaster on clients. Preserve existing IPC and recovery semantics. Ports install resources, not remote executables.

## USB installation
Detect persistent UUID and mount identity, writable supported filesystem, free space and filesystem size limits. Exclude multimedia mounts and internal/system partitions. Explicit selection if multiple eligible USBs. Revalidate identity before writes and commit. Stage on destination filesystem, verify signed manifest and every required resource (including parent ROMs, multidisc and port assets), then atomically publish a receipt and catalog entry. Reject traversal, symlinks escaping root, unsafe file types and collisions. Interrupted transfer never becomes playable. Cancellation and reboot recovery must be idempotent and confined to owned staging. No formatting. Offline catalog and launch must not require Cloud or internet. Handle USB removal/reconnection and concurrent launches safely.

## Saves
Stable game identity plus engine/format compatibility namespace, independent of source path. Remote and internal games use internal primary; USB games use USB primary with internal backup. Before launch inspect both available copies and synchronize last valid revision to execution destination. After clean exit reconcile and back up to other available location. Never infer ordering from mtime alone: use common ancestor hashes and revision metadata; divergent changes preserve both and require explicit choice. Atomic writes where supported, backup before replacement, no destructive sync on unplug or crash. Do not synchronize incompatible savestates across engines/builds. Handle normal saves, memory cards, savestates and native port save layouts separately. Do not copy arbitrary runtime config or secrets. No cloud save uploads. USB portable across compatible devices. Offline removal never deletes saves.

## Acceptance gates
NG ARM32 and NE ARM64 independently; existing private runtimes unchanged. Test remote-only icon and contextual action, absent/read-only/full/multiple USB, path attacks, disconnect during transfer and commit, cancel/reboot recovery, hash mismatch, multidisc/parent dependencies, port assets, offline boot and launch, catalog deduplication and selection preservation, removal/reconnection, save migration both directions, conflicting revisions, incompatible states and interrupted writes. Preserve Cloud, Tvheadend, Kodi return and existing physical R27 behavior. Reproducible packages and full regression; physical MASTER NG and NE evidence separately. No PASS without evidence.

## Multi-device storage management
Provide a localized storage management screen listing internal storage and all detected external devices/partitions, including USB hubs with arbitrary device count. Show label, persistent UUID, filesystem, capacity, used and available bytes, eligibility and reason when ineligible. Distinguish multimedia/system mounts; never offer them as installation targets. Deduplicate bind mounts and aliases of the same filesystem. Use existing USB detection and mount identity; no dependency on lsblk. Refresh on device changes and installation/removal, with bounded polling fallback. Do not block frontend navigation on storage queries.

Download destination chooser lists every eligible USB, required peak staging/installation bytes and projected free space, disabling insufficient or incompatible destinations. Optional preferred USB by UUID, never silently substitute another device. Check filesystem file-size limits (including FAT32), permissions, actual available bytes, internal save/cache headroom, and destination reserve. Account for concurrent reservations per filesystem under lock; recheck before transfer, during writes and before commit. Unknown size must not be presented as guaranteed fit. Handle ENOSPC, EIO and unplug without publishing partial installations or deleting existing games/saves. Release reservations on cancel/failure/recovery. Internal storage is monitored but not offered as a download destination by default. Reserve thresholds are implementation policy pending measurement, not fixed here.

Additional acceptance: hub with 3+ devices, multiple partitions, duplicate labels, bind aliases, read-only and multimedia exclusions, preferred USB absent, concurrent reservations, insufficient internal save space, FAT32 oversized file, ENOSPC mid-transfer, unplug/replug with changed mount path, capacity refresh without frontend restart. Test NG and NE independently.

## Unified USB installation contract (approved 28 December 2026)
Downloaded games must use the same USB library layout, discovery, engine dispatch and portable save lifecycle as manually installed games. The verified download receipt adds provenance and integrity, not a separate execution backend. Publish only complete installations into the normal library; staging must remain outside discovery. Never overwrite an existing manual installation silently. Deduplicate remote and USB entries only with proven content identity, preserving personal metadata and saves. The receipt must be portable across compatible devices and must not depend on the original mount path. Offline launch must not require Cloud IPC. Removal of downloaded content must preserve saves and unrelated manually installed files. Apply the portable save reconciliation policy to both manual and downloaded games.

## Background queue and resource priority (approved 28 December 2026)

Downloads run independently of frontend navigation, with one active worker
and a bounded persistent queue. They may also continue while Kodi is in
use if the resource arbiter explicitly admits them. Initial conservative
policy for both NG and NE: pause all download I/O before any game or
graphics/session transition; also pause on lost connectivity, missing or
unverified destination, or Cloud/Tvheadend resource pressure. Unknown
activity is not idle. A later measured policy may admit throttled USB
downloads during light local games; no rate is claimed safe yet.

The Downloads view will expose pending/active/paused/recovering/terminal
states, durable byte counts, destination UUID, manual pause/resume and
cancel. Only the trusted worker may acknowledge verified installer state.
A requested pause is not a stopped worker: establish a transition fence
before requesting quiescence, prevent further START dispatch until the
game/transition ends, and require a verified I/O stop before handoff.
Do not block frontend navigation on network calls. Cancellation cleanup
is deferred until safe and must never delete a published game or saves.

The R29 queue model (download_queue.py) journals each transition before
dispatch, rejects stale local epochs, reserves one active slot through
uncertain operations, and requires reconciliation before resuming after
restart. The descriptor-bound journal helper (download_journal.py) uses a
private, already trusted userdata directory, exclusive owner lock, bounded
strict JSON and atomic fsync/rename. Neither installs a daemon nor writes
to USB. The persistent owner must acquire the trusted directory, rebuild
reservations and reconcile workers/staging before accepting new work.
For scheduling, ready_ids represents tasks whose destination is freshly
admitted for the relevant operation; START additionally requires a verified
manifest, capacity reservation and descriptor-based write authorization.
Cleanup must not require free space or network access when not needed.
No substitute USB and no automatic mutation replay after disconnect.

Cloud IPC audit: existing gaming/1 and gaming-mixed/1 are session/admission
protocols; gaming-navigation/1 is catalog/editorial; optional
gaming-media-ro/1 is pin/release. None exposes a persistent offline
transfer queue with pause/resume, verified progress and reconnect
reconciliation. Do not overload existing gaming session cancellation or
hold the session control channel for file copying. Exact transfer
capabilities, acknowledgements, bandwidth arbitration and permission
boundary need reciprocal Cloud ACK. UI and live transport are not wired.

Review evidence: 35 focused Python tests passed for destination inventory,
space reservations, queue policy, pause acknowledgement, restart, stale
events, owner locking, journal integrity and cancellation. Synthetic tests
only; no deployment, NE/NG build or physical qualification.

## Verified USB staging and atomic publication — review implementation

The normalized install plan requires a previously authenticated manifest
bound to library ID, game ID, resource revision and manifest hash. Each
literal resource must have a positive size and SHA-256. A plan/receipt is
not itself a signature or a source of authority. Reject portable path
aliases, traversal, reserved names, symlinks, hardlinks, extra files and
unverified dependencies. No remote executables. Initial admitted content:
self-contained cartridges for the explicitly listed platforms, PSX CHD/PBP
and verified CUE/M3U closures (all referenced tracks/discs must match the
manifest). Arcade sets, external BIOS, native ports, GDI and other content
types need a separate closure/placement review; do not silently admit them.

The stage is a unique hidden directory at the root of the admitted USB.
The installer derives the target from the existing ROM preferences and
canonical/alias platform rules; an empty USB uses the common
emulators/roms layout by default. Stream bounded resources with a hash and
exact size check, fsync each completed file and independently rehash the
whole tree before publication. Incomplete files can be discarded/retried
only while the original owner still holds the verified stage; disconnect
leaves hidden staging. The owner must record stage identity, implement
recovery/cleanup and coordinate exclusive writes, mounts and reservations.
This worker does not autonomously resume a transfer across restart.

Publish the whole game directory into the ordinary USB system directory
with Linux renameat2(RENAME_NOREPLACE). No check-then-replace fallback.
The directory key is stable across resource revisions and USB mounts;
manual files and prior published directories are never overwritten.
A receipt accompanies the complete tree. Reconciliation against a known
authenticated plan checks the exact receipt and independently hashes all
resources; a receipt alone cannot establish Cloud identity. Actual
offline verification of a signed manifest and catalog deduplication
remain pending. No new game-specific runtime or save layout is introduced.

The reservation ledger now checks remaining peak bytes and original
mount/path/filesystem, not the original full peak twice after staging.
A changed mount requires reconciliation. Free-space calculations are
advisory; the owner must still protect system/multimedia disks, hold
descriptor-bound authorization, prevent concurrent foreign writes, honor
the pause fence and handle ENOSPC/EIO. No worker/daemon or privilege grant
has been activated. Atomic rename, directory fsync and permission
behavior must be verified on each target filesystem (including FAT32,
exFAT and NTFS) and on both NG and NE. Unsupported operations fail closed.

Review evidence: 57 focused tests passed on temporary directories, using
the existing manual catalog scanner to confirm a GBA installation and a
PSX two-disc playlist appear as ordinary USB entries. Includes invalid
paths, case collisions, hash/size mismatch, protected existing targets,
links, incomplete closures, interruption, simulated ENOSPC and uncertain
post-rename fsync, receipt verification, reserve contention and changed
mount identity. No physical game launch or real Cloud transfer tested.

## Final manually translated Iconic theme

R29 packaging uses `iconic_theme_final.py` instead of the R28 generator.
The theme archive is an explicit build input with its independently
recorded SHA256. The known R28 archive is rejected in this path.
No XML rewrite, generic descriptions, logo generation or asset overlay
on top of the old theme is performed. XML syntax and safe ZIP paths are
validated without modifying the source bytes. The entire previous bundled
theme tree is excluded, and the final ZIP is verified against the exact
new asset set. The destination remains `bin/themes/iconic-es/` for both
architectures. User themes/configuration are not changed.

Before compiling, verify the approved complete theme archive:

```bash
T="$HOME/Downloads/EmuELEC-Themes/iconic-es.zip"
# First ensure this is the final manually corrected full archive.
sha256sum "$T"
python3 tools/iconic_theme_final.py "$T" --sha256 APPROVED_SHA256
```

Pass `--iconic-theme "$T" --iconic-theme-sha256 APPROVED_SHA256` to
`prepare-candidate.py` or `package.py`. The candidate receipt records the
input hash. To independently check a built ZIP, use the same verifier
with `--package /path/to/candidate.zip`.

Historical R25/R26 full builds must use their respective pinned source
commits (their scripts use the old theme archive). The R28 repackagers
and legacy `iconic_theme.py` are retained unchanged for reproducing
already produced versions; they are not the R29 packaging path.

The approved final archive was verified in Ubuntu on 28 December 2026:
SHA256 `1981933f1233fee71a9e3e3bbbf164f5455ef6f9742e2d0e34953126cb97eebb`,
1044 assets, 233 validated XMLs, `ICONIC_FINAL_IMPORT=PASS`.
A full R29 candidate and physical validation remain pending.
Synthetic tests validate literal preservation and rejection of stale,
changed, missing and malformed assets.


## Iconic ES editorial projection (29 December 2026)

Keep the existing Cloud semantic roles, signed catalog and editorial
transport unchanged. The audited translated Iconic archive uses the
following native fields:

| Cloud role | ES field | Iconic view |
| --- | --- | --- |
| cover | thumbnail | boxart/mix and grid |
| screenshot | image | image/mix |
| logo | marquee | marquee/mix (arcade marquee may fill this role) |

Detailed and grid game information uses `md_image`, `md_thumbnail` and
`md_marquee` in `_inc/ui-components/game-info-details.xml`. The basic
view uses the platform logo, not game artwork. A missing semantic
resource is left absent, not synthesized or duplicated into a different
field. Recommended producer sizes (longest edge): cover 600 px,
screenshot fit within 640 x 480, logo fit within 600 x 240; preserve aspect
ratio, use transparency for logos, and do not upscale. These are size
optimizations, not format or protocol limits. JPEG/PNG/WebP are admitted
by existing navigation validation. Descriptions, title, developer,
publisher, genre, date, players and rating use the existing metadata
fields. No video, PDF, fanart, extra artwork types or new cache/mount
is requested from Cloud for this theme.

The consumer now maps both the persistent navigation view (including
the existing read-only media bind and its legacy IPC fallback) and
the older mixed view consistently. Canonical semantic keys win over
older aliases irrespective of JSON order. The legacy ES aliases
`image`, `thumbnail` and `marquee` keep their literal field meanings.
Legacy mixed optional fields remain accepted for compatibility.
No change to digest-based filenames, hash/size checking, admission,
local USB gamelists, standalone native-port artwork, or theme assets.
The existing native-port artwork behavior is outside this Cloud
correction; do not silently migrate previously scraped USB XML.

Six focused tests cover the pinned media path, legacy cache download,
final gamelist XML, mixed integrity checking, missing fields, alias
priority and unchanged manual USB artwork. A directed suite of 94 tests
also passed (navigation, C13, editorial worker, media RO, native
editorial and R29 download modules). Review-host broad regression:
480 tests, 13 skipped, 16 errors and one failure; the same named failures
were reproduced on the unchanged 474-test baseline due to unavailable
pinned ES sources, root ownership and Unix socket restrictions. No new
failure observed; the actual Ubuntu clean regression remains required.

Cloud transfer recheck: at `feature/gamingcloud-integration` commit
`b1007044169920a1864684bbbffdf21b84436a79`, the persistent IPC OPS table
still exposes transport/1, gaming/1, gaming-mixed/1,
gaming-navigation/1 and gaming-media-ro/1. No offline transfer operation
is advertised by that implementation. The transfer worker must remain
inactive until an authenticated and explicitly negotiated transport/
manifest contract is available. The approved offline UX scope is
unchanged.

### R29-A: Cloud indicator and destination model

Cloud catalog titles remain the original editorial titles. Admission and
offline diagnostics now travel in the separate `status` field. The
temporary XML projection adds internal `masqelecSource` and
`masqelecStatus` only for Cloud entries. Local USB XML cannot supply
these markers; standalone mode does not display them. The pinned native
frontend formats the existing Font Awesome cloud glyph (U+F0C2) at the
end of the game label, including collection entries, only in KodiELEC
mode and inside the projected catalog. Status remains visible when a
game is unavailable. Neither the launch token nor the save identity is
changed. A textless grid cannot display a text-label glyph; physical
checks of Iconic lists, tile labels and font rendering remain required.

The new read-only destination model projects all admitted USB volumes,
free/used/total space, reservation amounts and eligibility without
exposing mount paths or offering internal-memory installation. Unknown
size, missing transport, ambiguous UUIDs, read-only media, insufficient
USB/internal space and filesystem limits remain fail-closed. It accepts
only an owner-supplied inventory and size/reservation inputs; the
result is advisory, never a write lease or manifest authentication.
No download button is advertised yet, and no new service, mount,
write permission or network operation is introduced here.

The new frontend patch is part of the pinned patch series and build
receipt. Rebuild NG and NE before packaging; an existing R28 frontend
cannot be reused for this change. A later R29 controller must connect
the destination and queue models to the contextual action, persistent
owner and negotiated Cloud transfer. Installation and saves are not
yet wired into the live catalog refresh.

Review-host checks: 77 directed tests (one skipped), including nine
new tests; the new patch applies to its exact pinned upstream files.
Broad regression: 489 tests, 13 skipped, 16 errors and one failure;
the unchanged review-host failure names match the 480-test editorial
baseline. Full Ubuntu regression, full patch series, cross-compilation
and physical validation remain outstanding.

### R29-B1: live read-only storage screen

The production USB session now publishes a bounded, atomic XML storage
snapshot from a thread owned by the existing host supervisor. The
initial document is explicitly unavailable; observations are refreshed
every ten seconds without delaying frontend startup. The status shows
internal and all compatible mounted USB capacities (including devices
without a ROM directory) under the existing protected-disk policy.
The sandbox receives only a root-owned read-only file path, not new
filesystem access, credentials, mounts, or a USB write lease. The
snapshot contains volume IDs, filesystem, used/total/available bytes
and read-only state, not mount paths. Unknown/failed observation
invalidates the previous result. The frontend rejects data older than
30 seconds and rereads the snapshot whenever the screen is opened.

The pinned ES patch adds **Storage and downloads** to the main menu
and Cloud-game contextual menu, with Spanish translations. Each
volume has a capacity summary and a detail dialog; internal downloads
remain disabled. The contextual screen is informational until Cloud
negotiates an authenticated offline transfer. No real Download action,
queue mutation, or installation is advertised by this patch. No
additional service or synchronous device discovery runs in ES.
The existing queue, reservation and installer models are unchanged.

Checks: 72 directed tests passed, including six new status tests.
The native patch applies after the preceding patches affecting
GuiMenu.cpp and GuiGameOptions.cpp at the pinned source revision.
Review-host regression: 495 tests, 13 skipped, 16 errors and one
failure, exactly the same named failures as the preceding 489-test
baseline. Full Ubuntu regression, full native patch series, NG/NE
cross-compilation and physical validation remain pending.

### R29-B2: single-owner download controller and game handoff fence

The trusted controller now owns the private queue journal for its entire
lifetime. Startup requires an adapter to independently reconcile orphan
workers, durable plans, staging and reservations before admission or
mutating dispatch. A normalized Plan is not authentication: admission requires
the adapter to verify the exact plan, destination and job reservation.
Transfer IDs are generated by the host. The controller does not create
a service, mount, socket, transport or worker.

A host handoff token fences scheduling before PAUSE can be submitted.
Submission and fence acquisition are serialized, and queue mutations
are journaled before submission. A pause request is not a pause ACK;
game handoff requires verified quiescence. The fence survives stale
idle observations and remains held throughout gameplay, until the
trusted host confirms the actual lifecycle is finished in an idle mode.
No new START or cleanup is sent during the fence or unreconciled
startup. Adapter submission and verification callbacks under the scheduling
lock must be bounded and non-reentrant; transfer I/O remains outside
the lock. Lost or uncertain submission/ACK moves the job
to recovery; reconciliation is a read-only query, never a replay of
an uncertain write. Late epochs and unverified ACKs are rejected.
A journal failure blocks further dispatch and handoff.

A read-only queue projection reports bytes, phases, hold/cancel state,
and handoff/worker status without exposing local paths or credentials.
This is a future UI integration boundary, not a live queue screen.
The actual trusted adapter still needs authenticated plan persistence,
reservation reconstruction, authenticated worker acknowledgements,
bounded timeout handling, and safe host lifecycle integration. The
existing live supervisor and UI remain unchanged; without negotiated
Cloud support they must not open an active queue or advertise Download.
Rechecked Cloud branch feature/gamingcloud-integration at
b1007044169920a1864684bbbffdf21b84436a79: unchanged from the audited
IPC implementation, no offline transfer contract available.

Checks: 75 directed download tests passed, including eight controller
tests covering the exclusive journal owner, restart, dispatch ordering,
pause ACK barrier, stale epochs, uncertain commands, cancellation,
unknown activity, missing USB, hold and failed journal write.
Review-host regression: 503 tests, 13 skipped, 16 errors and one failure;
the named failures exactly match the unchanged 495-test B1 baseline.
Real Ubuntu regression, NG/NE build and physical checks remain required.

### R29-B5: durable block recovery primitives (not enabled)

The private queue owner can optionally open a recovery store under the same
exclusive flock. Per-transfer records contain the normalized plan (including
its manifest hash), USB UUID, original reservation intent, exact staging
directory identity/layout and per-resource inode, committed offset and prefix
SHA-256. A changed plan, revision, USB or reservation intent is rejected.
The record is **not** a signed envelope or a renewed USB lease. The future
adapter must authenticate the manifest and independently re-admit the device.

A single block writer accepts sequential blocks up to 1 MiB. It synchronizes
the USB file before atomically synchronizing the private record. Only then
does it return the next offset. On reopen it hashes the committed prefix
once, rejects corruption/identity changes, and truncates an unacknowledged
tail only inside the recorded file. The final block must match the full
resource SHA-256. The independent exact-tree/descriptor verification and
atomic no-replace publication remain mandatory. If interrupted after a
complete receipt but before rename, recovery can retry publication after
verifying the receipt and full tree; after rename the existing published
verification is still required.

A lost journal write poisons the current handle. The next owner reads durable
state again, not a speculative offset. Files or stage directories created
just before a failed initial identity commit may remain hidden and are not
adopted or deleted automatically. A partial/corrupt receipt fails closed.
Stored progress is not proof of recovered free-space credit until all
prefixes and the device are revalidated. Recovery of reservation intent into
the live ledger, signed envelope persistence, reconciliation of queue versus
resource checkpoints, orphan cleanup, transport, supervisor lifecycle, and
physical effective pause are still outstanding. No production download
action is enabled. No changes to either architecture's binaries.

Review-host checks: 85 directed download tests passed (10 new recovery
tests). Full suite: 513 tests, 13 skipped, 16 errors and one failure;
the named failures exactly match the unchanged 503-test B2 baseline
on this host. Ubuntu regression and physical NG/NE checks still pending.

### R29-B6A: recovered reservations and nonblocking recovery inspection

`Reservations.restore` rebuilds the remaining-space ledger directly from
a private recovery handle. Before admitting the new lease it reopens the
recorded hidden stage using the verified USB descriptor and checks every
recorded resource inode, size and SHA-256 prefix in bounded reads. It neither
creates a stage nor truncates an unacknowledged tail during inspection.
Queued records without staging receive zero byte credit. Only independently
verified committed bytes reduce the original peak requirement; full file-size
limits (including FAT32), original headroom and internal capacity remain in
effect. A subsequent fresh inventory must match the admitted UUID/mount/root/
filesystem and have enough space considering other reservations. Device
generation and protected-media exclusions remain the owner's responsibility;
this is an advisory ledger, not a filesystem allocation guarantee.

The controller can now construct the future transport adapter using the same
locked private recovery store (no second owner). Recovery verification can
run outside the scheduling lock with dispatch fenced until it completes.
A changed queue snapshot invalidates that verification. The host must join
its worker/inspections before closing the owner. No production supervisor
factory is installed yet.

Cloud reference check: the ACK cites branch `rc10-editorial-transaction`
and commit `55db8f3fcb6ee5cc69e34d478a5583a401c2d0ca`; both were unavailable
through the repository connector on this review. The visible
`feature/gamingcloud-integration` head remains
`b1007044169920a1864684bbbffdf21b84436a79`. Do not infer the final protocol
from the ACK or enable it against the earlier backend. The existing IPC has
a 64 KiB CONTROL response limit: the proposed block read must use a negotiated
bounded BULK response, not the existing control lane. Wire fields, encoding,
timeouts, authenticated manifest envelope, effective pause/reconcile and
completion semantics remain bilateral integration work. Queue lifecycle,
catalog refresh and download controls are not activated by B6A.

Review-host checks: 91 directed download tests passed (six new tests).
Full suite: 519 tests, 13 skipped, 16 errors and one failure; the named
failures exactly match the unchanged B5 baseline. Physical NG/NE validation
and a clean Ubuntu build remain pending.

### R29-B6B: local worker, publication reconciliation and catalog delta

The bounded local worker reads at most 1 MiB at once from an injected
authenticated-resource reader. It checks the write lease and cooperative
stop before and after each read; the durable offset only advances after
the existing checkpoint commit. The single worker slot does not expose
a result until the worker has exited and joined. Its LOCAL_STOPPED and
LOCAL_PUBLISHED outcomes are local evidence only, not Cloud pause or
completion acknowledgements.

Recovery can recognize a completed atomic rename after a lost response:
the original directory identity, exact receipt, resource sizes and all
SHA-256 hashes must match; the worker re-establishes the directory fsync
barrier. It never adopts a different installed directory or downloads an
already verified publication. Cancellation records a durable cleanup
intent and removes only known staged files/directories by recorded identity,
rejecting unexpected content; interrupted cleanup is retryable. Published
content is never removed by this cleanup path.

The catalog adapter verifies the installed content via ordinary USB
admission and checks its dependency closure against the installation plan.
It generates the existing manual USB game identity, preserving the save
namespace. The local delta can suppress a cloud row only when an independently
authenticated exact resource revision is supplied; without that evidence it
retains the remote row. It does not write personal saves, alter favorites or
mutate a running EmulationStation instance. Live refresh and selection
handoff remain to be wired. Existing privileged runtime verification includes
the download module family before any future import.

Review-host checks: 102 directed download tests passed; the full regression
ran 530 tests (13 skipped, 16 errors, one failure), with exactly the same named
failures as B6A on this host. No physical deployment, cross build or live
Cloud transfer was performed.

Production remains disabled pending the actual R30 Cloud source and bilateral
wire contract, signed manifest/revision binding, transport adapter and live
supervisor/frontend wiring. A joined local worker alone cannot prove effective
Cloud I/O pause. No additional services or mounts were created.

### R29-B7: consumer for the published R30-C protocol

Audited Cloud `rc10-editorial-transaction` commit
`e230e5ee68243e8260095d2b58f925977f2a42f4`, tree
`dedb7795834144067ec6c164a162565807b6632b`. The client negotiates the
optional `gaming-download/1` extension on the existing root-authorized
socket. Manifest pages use the bulk connection but the 64 KiB response
bound; reads have a dedicated 2 MiB encoded response bound. Control is
independent. No automatic replay of read or mutation on IPC loss.
The pilot requires explicit authorization and MASTER role; no production
activation, new socket, mount, service, or client rollout.

The client verifies canonical envelope bytes, exact page sequence and hash,
the Ed25519 domain signature using the existing navigation key SHA-256 pin,
the selected catalog identity/revision and format, and each aligned range
against the signed SHA-256. The admitted destination subset is deliberately
narrow: supported ordinary cartridge formats and PSX CUE/track closures
within the same system directory. GDI, arcade parent/BIOS/CHD closures,
cross-directory BIOS, native ports and playlists are not silently flattened
or accepted. No claim of complete platform coverage.

The private queue owner persists the original authenticated envelope (up
to 8 MiB), exact request ID, intent and opaque provider ID. Reopen
authenticates again and never replaces an existing envelope. The existing
queue job ID is the idempotent request ID; a lost start response is
reconciled by replaying only that same ID. A PAUSED remote transfer retains
the single provider slot; later jobs cannot bypass it. The Task connects
this binding to the existing block worker and recovery store, with independent
Cloud source stop proof and joined local worker, followed by verified prefix
or atomic publication evidence. Complete is sent only after local verification.
No evidence is returned on uncertain I/O or missing proof.

**Bilateral admission blocker (not a protocol-format defect):**
Cloud `gaming_download_runtime.normal` requires `not q.closed(root)`;
its source obtains `q.operation(..., worker="gaming_download", fresh=True)`,
which also rejects closed admission. Cloud `quiesce.closed` treats
session-v1 mode != NORMAL as closed. EmuELEC `Supervisor.admit` confirms
gaming before starting the frontend, and Cloud `gaming.handle_request`
writes GAMING until release. Consequently even an idle EmulationStation
catalog cannot download under the published pilot. The correct fix is an
explicit session-bound catalog download admission, mutually fenced with
actual USB/native/Cloud game launch and historical recovery, not bypassing
quiesce or releasing the confirmed session early. Request coordinated
Cloud change and exact contract, preserving all other worker restrictions.
The frontend host/USB broker live wiring and shared save conflict policy
remain gated on this correction; no production feature is enabled.

Tests: 112 directed download tests passed, including signed range, lost start
and local worker+wire fixture pause/resume and publication. One additional
bilateral test is opt-in against the exact clean Cloud repository
(`CLOUD_R30_SOURCE`), and has not run on this host. It exercises the real
provider core using synthetic source data, not physical rclone/systemd.
No NG/NE binary rebuild or physical qualification.

### R29-B8: independent catalog and personal-data preparation

Cloud ACK R29-B7/R30-C-FIX1 confirms that admission must change in all
three locations: normal(), credentials() and quiesce.operation(). This
commit does not alter GAMING, introduce alternate IPC, or activate downloads.

The existing manual USB key remains the launch, collection and portable
archive identity. An installation delta can now regenerate the affected
system's XML and cursor alias at a renderer-stopped boundary, using the
existing projection writer. It first requires a successful personal-data
commit and a fresh snapshot with unchanged identities. Other systems' XML
and baseline are not rewritten. Session ownership must exclude ES restart
until the refresh completes. This is a callable host primitive, not a live
ES refresh or a new download action; the actual supervisor event wiring,
collections refresh and frontend restart/reload are still pending FIX1.

The shared save identity is proven only on demand: authenticate the original
Cloud envelope again, bind the selected admitted local source and mount,
compare exact resource closure and hash all its bytes with a bounded buffer.
A manually renamed single ROM can match if its format and content match.
No display name, path resemblance, unsigned receipt or full-library hashing
is used. The existing per-origin save keys are preserved, not re-keyed.

SRAM selection: the selected origin's existing save wins. If missing, an
unambiguous matching-engine SRAM from the proven linked origin can seed a
private workspace by atomic no-replace publication. Differing candidates
are reported as conflict; timestamps are not authority. Legacy content.srm
and game.srm are recognized, never overwritten by the seeder. Savestates,
configuration, screenshots, native saves and unknown save/core formats are
not migrated automatically. The future host must establish engine
compatibility (including relevant core/config compatibility), obtain the
snapshots through the existing USB broker/private workspace, and commit
only to the selected origin. No automatic cross-origin saving is wired.
LOCAL generic ROMs are still not exposed by dispatcher.sources in current
production; a proof helper for admitted local sources does not change that.

Tests: 118 directed download tests pass, one opt-in real-provider test
skipped. No physical validation and no ZIP produced; NG and NE builds still
require the live integration and their respective build inputs, including
the missing accredited NE base for the repackage path.

### R29-B9: consume the exact R30-C-FIX1 navigation contract

Cloud reference: `60506b5a65f77398626e064c70a1f155e97d8b9e`,
tree `67db42769bbaa45133f0c1985111085aca245ecc`,
`rc10-editorial-transaction`. Contract: DOWNLOAD_V1.md and the provider's
navigation/runtime/transport implementation. The optional
`navigation-admission/1` extension is negotiated without changing legacy
gaming-download/1 or other protocols. All new mutations use the control lane
and are not automatically replayed on an ambiguous transport failure.

The trusted-owner Admission coordinator binds each ticket to the confirmed
boot/session and checks the active transfer ID, epoch and state against its
persisted manifest binding. Before a launch it fences local scheduling,
signals the writer, dispatches launch-pause(false), waits for the joined
writer and queue checkpoint, then dispatches launch-pause(true). A fresh
status must confirm LAUNCH_READY, source quiescence and the same ticket
before a one-shot launch claim. A return requires independently confirmed
game exit and frontend recovery (and the host must retire mixed resources
first). A lost return acknowledgement may be recovered using status only
after an attempted return; unsolicited or stale tokens cannot open the
local fence. Recovery reconciles at the catalog, never replays launch.
No implicit resume RPC on return. Exit retains the fence until a new
owner reconciles.

Host integration is not yet complete: supervisor must own one controller,
serialize every launch/return/exit (LOCAL/USB/Cloud/native), prevent an
in-flight START from creating a writer after the fence, provide real
unit/renderer lifecycle evidence and schedule explicit resume only after
return. The frontend action, USB broker, live catalog delta and save
selection are not activated by this change. The pilot stays disabled.

Review-host tests: 128 directed cases, 127 passed, one real-provider
integration test skipped. The latter now accepts an exact clean Cloud FIX1
checkout and exercises its navigation provider with synthetic content.
557 broad cases: 16 errors, one failure, 15 skips (same named failures and
errors as the previous baseline; one new root-only IPC test skipped).
The full regression and actual bilateral provider run in Ubuntu remain
pending. No physical test, deployment, NG/NE package or production activation.

### R29-B10: join the local owner, reservation, wire and writer

The trusted host now has a single `open_owner` context. It opens the
existing exclusive journal and owns the controller, FIX1 admission, one
worker slot per queued task (only one dispatch allowed by the persistent
queue), verified manifests and destination descriptors. The local scheduler
is serialized with launch/return and publishes progress only after the
resource checkpoint is durable. A stopped or interrupted transfer is not
acknowledged merely because a stop was requested.

The destination must remain within the caller's admitted USB library;
it is rechecked against the current UUID, mount identity, filesystem and
pinned directory descriptor. Layout preferences are bound durably before
dispatch. Trial reserve policy is 16 MiB USB headroom, 16 MiB internal
headroom plus manifest size and 1 MiB peak publication overhead; these
are conservative implementation defaults, not measured firmware limits.
The implementation currently probes live inventory through its supplied
observer; callers must assess the probe cost on actual hardware. The
private metadata for a refused enqueue may remain on disk; no game bytes
or staging tree are created for it.

A joined local writer and independently checked Cloud state are both
required before a launch claim. The owner supports cancel, hold,
observation, restart reconciliation and a completion inspection that
derives the ordinary USB catalog entry after revalidating the published
tree. Shutdown joins local I/O before releasing ownership and requests
remote pause best-effort; it is not a successful launch authorization or
a substitute for the explicit exit barrier. Uncertain remote state stays
journalled for recovery.

Evidence in the review environment: 137 directed cases (136 passed,
one exact Cloud provider checkout test skipped). Nine new owner tests
use ephemeral Ed25519 keys, synthetic content and real filesystem I/O.
They cover local publication, ordinary USB entry inspection, pause with
a blocked read, progress after a full block, resume at the durable
offset, queued restart, paused restart, cancellation before start,
space rejection, unadmitted destination and changed destination layout.
The opt-in FIX1 provider test now exercises the owner against the real
provider, rather than only the isolated Task. Broad suite: 566 cases,
one failure, 16 errors, 15 skips; failure/error names unchanged from
the B9 baseline in this environment.

**Activation remains blocked.** The supervisor trust list includes the
new host module, but no production caller constructs it. The dispatcher
launch path, root broker, authenticated frontend readiness/return,
contextual Download controls, queue view and live catalogue refresh
still need to be joined; the SRAM selection primitive is not yet a live
save-routing policy. Do not light up an apparently working menu until
these paths are wired. Reconnect after USB removal, real transport
quiescence, performance, and portable offline launch need physical
qualification. Neither an NG nor NE candidate was produced here; the
accredited NE base remains missing. Do not activate production or roll
out to CLIENT devices.

Ubuntu exact FIX1 source test (from EmuELEC-Addon, with a clean checkout
of Cloud at 60506b5a65f77398626e064c70a1f155e97d8b9e):

    CLOUD_R30_SOURCE="$HOME/GitHub/cloud-backend" \
      PYTHONPATH=addon:addon/runtime:tools:tests \
      python3 -m unittest discover -s tests -p 'test_download*.py' -v

No new service, mount, incompatible IPC or provider changes.

### R29-B11: supervisor and dispatcher admission boundary

Ubuntu user evidence for B10: `Ran 568 tests`, `OK (skipped=15)`,
`R29_BILATERAL_REGRESSION=PASS`. This is a source-level validation,
not a physical transport test.

The existing supervisor can now construct exactly one trusted download
owner after confirmed USB gaming admission, through an explicit
root-owned MASTER pilot marker. No marker is installed by packaging
or created by this change; no CLIENT activation. A legacy session
without that marker behaves as before. If deliberately armed, missing
FIX1, a missing navigation snapshot or a missing verified pause is
fail-closed rather than silently reverting to an unfenced game.

The existing USB persistence socket is the only local action channel:
the secret and peer process/cgroup are checked. The dispatcher requests
a launch barrier before any USB, Cloud or native selection is executed.
The mixed/native game bridge also checks that the same dispatcher PID
and Linux starttime and selected token own an unused claim. Local USB
launches follow the same dispatcher gate. A pending launch cannot be
taken over by another peer. The actual catalogue return is checked
using the live executable in the frontend cgroup, the R27 menu-render
journal marker for that PID/starttime, and the absence of the separate
game unit and unresolved mixed reservation. No download polling is
performed during an admitted game. A game claim is cleared only at
verified renderer return. The USB broker thread joins before the
owner is closed. No new Cloud IPC, service or mount.

The authenticated broker has gated enqueue/hold/cancel operations;
its inputs are catalog tokens and USB UUIDs, never destination paths.
The existing read-only storage XML can now include the owner job
progress without credentials, Cloud transport identifiers or paths.
The currently shipped native storage dialog remains read-only:
**no download action is advertised or enabled by the release**.
The remaining work is native controls, live library capability
refresh (including newly created USB layouts and GBA ROM admission),
catalogue presentation/focus refresh and actual save routing.
These are prerequisites to arming the pilot on MASTER and to any
candidate being called complete. The marker must remain absent
until these are tested. Renderer evidence and process identity
checks still need verification on actual NG/NE systemd/proc/journal.

Review-environment evidence: 145 directed cases, 143 passed,
two skipped (Cloud checkout and AF_UNIX unavailable); broad regression
574 cases with the same 16 error and one failure names as B10,
16 skipped. New tests include the direct broker request, same-peer
claim, rejection of foreign peers, pending-claim ownership, renderer
PID reuse, legacy broker and private-free progress projection. An
actual Unix socket roundtrip test is present and must run on Ubuntu.
No physical deployment, new version or NG/NE package.

### R29-B12 — native controls and renderer-safe library refresh (1.0.37 candidate)

The explicit MASTER pilot now has native actions via the existing authenticated
USB broker, with no new service, socket or Cloud contract: select a USB,
enqueue a trusted catalog token, inspect progress, pause/resume and cancel.
The snapshot is read-only and selection is advisory until the owner validates
the authenticated manifest, UUID, mount identity and reservation. A short
bounded UI request can report an uncertain response; the queue remains the
authority. No background transport is activated by packaging.

The host rebuilds the broker's admitted USB/GBA mapping at dispatcher prepare
after checking the real process/renderer boundary. An already connected USB
that received its first ordinary ROM directory becomes visible at the next
projection. The native idle catalog checks a completion generation, defers
while a menu or launch is active, and requests a controlled renderer restart.
The wrapper commits user data first, projects the ordinary library and resumes
without replaying the cold splash, restoring the selected catalog token when
possible. An explicit refresh is also offered. The root owner remains the
only authorized downloader; the marker merely requests a catalog reload.
The legacy NE path does not import NG-only Cloud runtime modules just to check
whether the optional marker exists.

The ordinary USB save namespace is preserved and no existing save is
overwritten. **Cross-origin SRAM fallback/alias routing is not yet attached to
both production launch paths**; the tested identity and fallback helpers must
not be advertised as integrated. The catalog currently preserves USB and Cloud
rows as separate origins, rather than deleting an unproven remote alias.
Ports and formats outside the authenticated offline plan are not admitted.
Live progress is a bounded snapshot refreshed when the menu is reopened;
the native request itself may wait up to the socket timeout. Native C++ was
patch-context checked, not cross-compiled here. No physical device was changed.

Review environment: 148 download tests (146 passed, 2 skipped); full 579
cases, 1 failure, 16 errors and 16 skipped, identical failure/error names to
the prior B11 baseline (missing pinned sources and restricted AF_UNIX among
the causes). Two synthetic package tests passed. Real Ubuntu regression and
ARM build remain the release gate.

`tools/prepare-r29.sh` builds both pinned frontends, validates the exact
manually translated Iconic ZIP, and repackages the preserved NG 1.0.36 base
without rebuilding unrelated native engines. It accepts the independently
hashed original NE 1.0.31 ZIP only if recovered. The repackager refuses
unknown bases and changes to authenticated engines, and verifies the final
theme bytes. No ZIP has been generated from real inputs in the review
environment. The pilot marker must remain absent until the remaining
integration and physical validation are complete; no MASTER or CLIENT
production enablement.

### R29 — pilot SRAM wiring

The existing broker now supplies a bounded, authenticated alias proof only
to the dispatcher holding the current launch claim, after the download
writer has joined. A completed job is merely an index: its durable signed
manifest, current pinned catalogue revision, admitted USB mount and actual
ROM bytes must agree. Both launch paths may seed missing SRAM from the
other origin; the selected origin remains authoritative and receives its
own normal saves. Existing SRAM is never replaced by the fallback.
Conflicting alternatives or an unknown GBA USB core disable the fallback.
No savestates, configurations or remaps are implicitly transferred.

The initial scope is one-file cartridge ROMs from completed R29 downloads,
up to 64 MiB, for NES/SNES/GB/GBC/GBA (mGBA)/MD/SMS/GG. USB GBA fallback to
Cloud requires the same-engine SRAM digest recorded after a successful USB
game. Arbitrary manual copies, other machines without the private download
journal, legacy GBA provenance, disc memory cards and native ports are not
covered by automatic fallback. Historical Cloud SRAM lacks a per-save
content revision receipt. The current proof establishes the present game
identity, not the creation revision of an older save. No synchronization
or conflict resolution between two existing saves is performed; catalogue
rows still represent separate origins. These limitations are intentional
for this candidate. Physical tests of the SRAM filenames, launch timing
and USB persistence on MASTER remain mandatory. No change to Cloud IPC,
no production enablement, no NE package without its accredited base.

### R29-FIX — presentation and download access (1.0.38 candidate)

- The 1.0.37 physical report confirmed Iconic but no download option. Previously
  the context action required the storage snapshot environment variable.
  The action now depends on the projected Cloud game/token, independently of
  snapshot availability. Storage information is read-only in LOCAL/CLOUD as
  well as USB; write actions still require USB admission, the authenticated
  broker, explicit MASTER pilot, and Cloud navigation-admission/1.
- Hold the game's select/accept button for download management. Matching
  pending jobs expose pause/resume and cancel (with confirmation); multiple
  jobs are disambiguated in the selected-game manager. The manager selects
  only jobs whose token is derived from the current signed library and
  platform. No name-based association and no destination paths in IPC.
- SHARE (the logical select button) opens storage/downloads on the system
  screen in addon mode; standalone retains its old quit shortcut. START
  retains the regular menu and Kodi return. The footer activity icon blinks
  for active transfers; queued/paused transfers use a static indicator.
- Source icons precede the visual name for Cloud, USB (including native USB)
  and local entries. The text-list component reserves a separate fixed
  trailing column; marquee text is clipped before this column. The canonical
  title, sort, search and launch token are unchanged. Snapshot polling is
  cached and expires; does not drive transfer authorization.
- Hide splash media, netplay, deletion/hiding of projected game files,
  multidisc creation and pad-to-keyboard scripting in addon mode. Cloud
  metadata and scraper controls are not exposed in the individual game
  menu; retain favorites, collections, launch, local editorial actions
  and supported advanced options. Uninstall is not implemented here.
- The translated Iconic archive is preserved. Its system foreground and
  background already use identical position/size; remove only the optional
  duplicate system foreground layer in the packaged layout to avoid the
  alpha edge. All images, metadata, translations and game-view overlay
  are unchanged. Visual confirmation is required; the foreground pop
  effect is intentionally sacrificed rather than guessing an offset.
- Candidate build uses the same archived NG 1.0.36 base and final Iconic SHA,
  rebuilding both frontends. NE package remains conditional on its original
  validated base. tools/prepare-r29.sh remains the reproducible entrypoint.

Physical gate: MASTER NG, test Share, long-press context, location icons,
fixed status column on long names, active/paused/no-download indicator,
all translated menus, return and both RetroArch/Galaxy. Then coordinate
the already-defined guarded MASTER pilot with Cloud; confirm real transfer,
pause before game, resume, USB publication, offline and SRAM fallback.
No production enablement, automatic pilot marker or CLIENT rollout.

### R29-FIX3: private recent play history and download readiness

The catalog handoff now records successful game completion in the existing
persistent userdata profile independently of the ephemeral ES gamelist
and USB write permission. The native recent collection receives playcount
and lastplayed from the stable catalog-key overlay. Existing USB/Cloud
metadata is retained; no inferred aliases between copies, no write to
Cloud, no change to saves or download admission. The history is not a
recovery of previously discarded plays.

MASTER preflight (1.0.39): Cloud and EmuELEC markers ABSENT, zero candidate
manifests, DOWNLOAD_PROTOCOL=NO, NAVIGATION_ADMISSION=NO, MANIFEST_KEY=PASS.
These facts require Cloud RC19 installation/identity verification, explicit
pilot and a signed manifest, not a bypass of the consumer. The new
`CLOUD_FIX1_CODE` diagnostic compares the installed critical provider and
admission files to commit `60506b5a65f77398626e064c70a1f155e97d8b9e`.
It is diagnostic, not release authorization. Cloud revision monitoring
fingerprints the installed source, not a userdata marker; creating the
marker alone does not ensure the persistent daemon reloads its provider.
Follow the Cloud project's controlled admission/reload and publication
procedure, with no multimedia interruption, before arming EmuELEC.

### FIX4: storage-view handoff across the filtered launcher

The source of the contradictory availability message is the explicit
`execve(..., env)` in `tools/src/seccomp-launch.c`: it preserves a minimal
allowlist, not the supervisor's `--setenv=MASQELEC_STORAGE_VIEW` argument.
FIX4 passes the ephemeral path as a systemd credential `storage-view`,
then validates and exports it in `frontend.sh`. The mutable XML itself
is never loaded as an immutable credential. The original security boundary,
manifest preflight, writer synchronization and backend admission are retained.
The per-volume informational status uses the same pilot state as the XML root.
No frontend patch changed: re-use a recorded build whose ABI and all pinned
patch hashes match `package.frontend_bytes`. Physical proof is still required.

### R29-FIX5 — storage manager and exact catalog precedence

The user-facing storage XML contains only external USB devices. The private
reservation path continues checking internal capacity for operational data.
The manager polls bounded local status, shows one current row per exact
library/game/revision/destination, offers direct pause/resume and cancel,
and shows durable byte progress rather than optimistic success. The private
queue is never pruned by the projection.

The existing renderer exit/commit/prepare boundary is retained. The trusted
broker verifies the completed manifest, current signed revision and local
bytes before suppressing the corresponding Cloud row. Title-only portable
metadata is written via the existing gamelist compare-and-swap; the signed
editorial source and personal saves remain independent. Other USB copies and
different revisions are not removed. Unchanged platform XML is preserved.
The source inventory still refreshes (not an in-memory frontend delta).
The bounded proof can defer precedence if the USB is absent or very slow;
downloaded files remain ordinary USB games regardless. No production rollout.

The addon scraper is restricted to writable manual USB games; the native
standalone scraper remains unchanged. Cloud and managed offline installations
do not enter the provider's game allowlist.
