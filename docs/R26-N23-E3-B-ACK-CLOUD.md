# R26-N23-E3-B — G11-A compatibility, experimental NG source candidate

Parent EmuELEC: dcf3be4c914ce096ddf89311fefaa310461ceb10.
Frozen Cloud: 9b9244a18e668a1ad97427bbdbdae3cedbe1088f (2.3.43, 21).
Reviewed exact Cloud G8C/G9D/G10 documents and provider, protocol,
runtime, attach, IPC, mixed and navigation sources; no Cloud changes.

## ACK and operating boundaries

- Existing transport gaming-mixed/1; ordinary extended open unchanged.
  Separate capabilities [native-tree/1], then explicit view on the same
  boot/session, verifying digest, generation, library, expiry, exact signed
  native identity and unchanged ordinary rows. No implicit grant from metadata.
- Stable np identity and original gc identity remain separate. Only the
  root mixed session registers a stable launch token after authenticated
  native view, target, external owner, runtime and launcher checks.
  The signed library remains browsable even if denied.
- Existing frontend peer/cgroup, renderer handoff, download claim/barrier,
  reservation journal, native game unit and ARM64 launcher are reused.
  Root rechecks preferred USB/LOCAL content at launch; otherwise Cloud.
  Native projection is bound by descriptor, RO/noexec/nosuid/nodev, no raw
  remote root visible to the isolated launcher. PREPARE/STATUS/HANDOFF/
  ATTACH/STATUS lease renewal/RELEASE and terminal/absence proof are existing
  IPC operations. Cancel waits on the exact asynchronous G10 fenced response.
  Unknown or interrupted reservations remain journalled and use existing
  current-boot/historical restoration. No unmount or journal guessing.
- Cloud/USB/LOCAL within the experimental mixed session use the same
  external per-owner native archive. Exactly one admitted writable USB
  owner is required; ambiguity is fail-closed. No new internal state.
  If that external owner is unplugged, Cloud must not launch until the
  owner is available in a newly admitted session. No migration or deletion
  of historical internal saves. The independent multi-volume owner
  preference is not implemented. Existing standalone LOCAL mode remains
  unchanged. Current E3-A2 UI retains FileData, cursor, personal overlays
  for USB/Cloud changes; arbitrary live insertion and LOCAL origin changes
  are not newly implemented or physically validated by this phase.
- The original signed engine identity is 50d70cc8d3a9588b24475bb102485960160b1712bffa28131f8e4d90760394bf;
  R25 already accredited the packaged engine SHA
  9292636c9e9a77dfc0e842bc4297d13cba062559e0efb042c69c858edaca65f8.
  The new consumer accepts these two local identities only; the base ZIP's
  actual engine and all private runtime libraries are preserved byte-for-byte.
  Rebuild only the auxiliary static ARM64 launcher from existing source.
- On failed save or interrupted attached execution, preserve the newer RAM
  lane with unsaved-state marker, retain the previous good external archive,
  require operator recovery before another native launch. RAM is volatile:
  no assurance of post-power-loss recovery of unsaved changes.
- NG experimental only; NE existing behavior preserved, no native capability
  claim. Native tree downloads remain deferred; no production update,
  device installation, catalogue activation or Cloud marker creation here.

## Ubuntu candidate

Use the existing independently verified ARM64 GCC, ARM64 libseccomp and
private glibc prefix; do not use the ARM32 NG compiler. Run:

    cd ~/GitHub/EmuELEC-Addon
    git pull --ff-only origin master
    git log -1 --oneline
    export CC=/absolute/path/to/accredited/aarch64-gcc
    export R18_SECCOMP_PREFIX=/absolute/path/to/accredited/arm64/seccomp/prefix
    export NATIVE_PRIVATE_LIB=/absolute/path/to/accredited/arm64/usr/lib64
    bash tools/prepare-r26-n23-e3-b.sh

The three SDK paths are placeholders for the already accredited Ubuntu
toolchain; the script refuses unset variables and non-AArch64 compiler.
The script defaults to the reported E3-A2 frontend builds, verifies both
frontend receipt (patches/source/hash) and the pinned NG ZIP and Iconic ES
ZIP, requires a clean source tree and full Ubuntu regression PASS, compiles
only the launcher, checks ELF/markers/hash, installs the launcher and
updates the existing native-runtime receipt and SHA256SUMS in the new
candidate. No unrelated engine or runtime entry is replaced. Set
FRONTEND_BUILD/ES_SOURCE/NG_BASE/ICONIC_THEME if relocated. Set NE_BASE
to the pinned 1.0.31 ZIP to package NE (without new launcher).
The source candidate remains version 1.0.44 for manual testing only.
No physical or real target packaging evidence from this environment;
the operator must return the actual toolchain, test and ZIP output.

## G11-B/G11-C activation conditions (separate operator authorization)

1. Verify Cloud remains 9b9244a and 2.3.43 MASTER NG; existing G9D/G10 FUSE
   private runtime/worker available, root backend socket, slot 3 Direct,
   Kodi/Tvheadend and eight RO mounts healthy. Record PIDs, mount IDs,
   journal and DVR load. No active games, recovery debt, download
   ownership, pending transitions or unsaved-state lanes.
2. Build candidate above, full tests PASS and actual static ARM64 launcher
   receipt with both markers. Back up installed addon plus userdata,
   external archives and Cloud view/floor/pending state (consistent
   transaction, not live partial file copies). Manually install NG only
   in authorized window while marker absent; validate USB/offline,
   ordinary Cloud and return to Kodi, with PVR and mounts unchanged.
3. Signed revision 17 distribution candidate 2ffc6bdac44635ff136fa0f0cb7115329371d84c,
   generation 235b7db14b291f3e43e9214faf177cffd5a8e091c1e9693a81c4c8e44b4816c8,
   envelope SHA256 234f2e3b1d5be009db88a303a92fca131e993e6ec7a6a4251722fa7f6831a4ff.
   Use Cloud's existing authenticated activation transaction, not a
   hand-edited index or direct persisted-file replacement. Confirm 3490
   rows, gc-ad2a618c077dfc0c78e4b189167d1b50, np-ef033478f04ee2656decc40cd2d52a50,
   resource revision 6302d6ab76848111b40352672a1530a6511d5eee944dfb920b7d56c45d68d9ce.
   The catalogue itself grants neither launch nor download.
4. Only after upgraded consumer, successful offline checks, correct
   catalogue and admitted writable external owner; Cloud operator creates
   /run/masqelec-cloud-quiesce/native-tree-pilot-v1 as root 0600, JSON
   {"boot":"CURRENT_BOOT_UUID","extension":"native-tree/1"}.
   No auto enable, no client or NE marker. Start new mixed USB session
   (an admitted writable ext4 external save owner, no game copy required).
   Confirm native capabilities, explicit G8C view and actual projection
   before executing Galaxy. Keep native downloads disabled.
5. Verify real attach, first reads on demand, progression, exit and second
   launch with same external saves/language; no complete 3.39GB tree cached.
   Measure startup, FUSE 512 MiB cache, RAM, free disk and DVR performance.
   Test cancellation, normal release, connectivity failure, frontend/backend
   interruption, boot recovery. Check prior mount IDs, Kodi restoration and
   Tvheadend unchanged. Do not mark physical PASS until these are evidenced.

Rollback: remove only the temporary pilot marker first (new grant denied;
exact existing release/recovery remains). Stop through the existing
supervisor/recovery, verify absence of game unit/projection/reservation and
new Kodi invocation before changing packages. Preserve journal if uncertain;
do not force unmount or delete partial state. If native prepare was rejected
before any Cloud ownership was written and the exact recovery is unknown,
keep HOLD and coordinate an absence proof with Cloud rather than clearing
the journal on a generic BLOCKED. Never restore an older Cloud build that
cannot read revision 17, nor an old view by lowering the revision floor.
Use previous E3-A2 compatible consumer only after synchronized recovery
and with marker absent; rollback of Cloud catalogue requires Cloud's
approved forward-signed or transaction-compatible recovery plan.

## Test evidence

Targeted E3-B tests exercise exact G8C wire with arcade extension active,
altered/missing native grants, stable token admission, existing E2 synthetic
attach/release, and auxiliary launcher overlay. The full development
checkout has pre-existing missing pinned frontend sources/assets and
restricted AF_UNIX sockets; comparison with the actual base in the same
environment shows the same failing test names (see STATUS). Ubuntu
regression and physical FUSE/ARM64 integration remain mandatory.

CLOUD_SOURCE=FROZEN_9b9244a
EMUELEC_E3_B=EXPERIMENTAL_SOURCE
G8C_WIRE=IMPLEMENTED
NATIVE_PILOT=DISABLED
NG_PACKAGE=UBUNTU_REQUIRED
NE_NATIVE=HOLD
CATALOG_REVISION_17=SIGNED_READY_NOT_ACTIVATED
NATIVE_TREE_DOWNLOAD=DEFERRED
CLIENT_DEPLOYMENT=HOLD
PRODUCTION=HOLD

## E3-B-FIX1 — supersedes external-only consumer persistence

Cloud admission no longer requires a USB save owner. The native Cloud and
LOCAL adapter resolve the same existing private internal variant directories;
the Cloud launcher requires the new INTERNAL_STATE_V1 marker and retains
attach, RO content and noexec state checks. USB execution retains its own
archive and mount fence. Same game identity across origins, no implicit
overwrite or merge. Disconnect between sessions selects verified LOCAL or
Cloud; pending interrupted USB RAM data is retained for manual recovery and
archived separately in the private internal recovery directory when possible.
Cloud IPC contracts are unchanged. Physical validation and production remain HOLD.
