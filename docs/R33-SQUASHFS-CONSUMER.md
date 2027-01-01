# R33 / EmuELEC 1.0.53 — experimental SquashFS consumer

Source parent: b07fbb0f2b940c29abd09fca2d420342907fb22f (R32-FIX5).
Cloud contract: masQelec/service.cloud.masqelec, branch 21,
bb38062ab3ee50c81da562ccefdc924aac890cd1, documents SQUASHFS_R01_K6.md,
SQUASHFS_R01_L_M.md, SQUASHFS_R01_N.md and native protocol/runtime/attach
and SquashFS runtime/volume code. No changes to Cloud or producer.

## Contract and ownership

* Existing gaming-mixed/1 socket, mixed session, authenticated navigation
  pin and existing native sidecar. Ordered extensions native-tree/1,
  native-squashfs/1; exact DM_VERITY limits (6 GiB cache target, 4 GiB
  free floor, 600 s preparation, 1000 ms poll, progressive true). Never
  infer permission from a cached catalogue, legacy grant or available path.
  An ordinary/legacy Cloud server remains usable for ordinary ROM and local/
  USB ports; new remote native launch refuses without the SquashFS grant.
* R32 deferred admission at selection, local priority before IPC, same
  stable game identity and generation. No extra capability fetch after
  explicit grant/view; Cloud prepare checks admission again. R32 status,
  deltas, conditional view, persistent catalogue/projection untouched.
* Journal reservation UUID, four native identity fields and transport
  before prepare. PREPARING -> PREPARED -> OFFERED -> RUNNING.
  Poll the same reservation at 1 s. The PREPARED threshold is the actual
  profile's required verified bytes, not total image coverage. No
  additional copy, hash of game files, profile learning or cache manager.
  The native response bytes field remains signed uncompressed data size;
  it is not the image byte count used by the progress UI.
* Progress counts verified planned image blocks, not network bytes.
  The display shows real verified initial MiB/required MiB and a bar only
  once the required size is known. The log separately reports all five
  Cloud fields. No invented speed or ETA. Cancelling via existing input
  uses the same reservation; USB_REQUIRED is a specific translated error
  and never launches or downloads automatically. The image installation
  IPC is not supplied in R01-N; use existing supported USB installation
  separately, not a fictional SquashFS download operation. Other terminal
  reasons are logged and show the existing failure panel.
* Handoff requires exact deterministic /run/masqelec-j4-<uuid>/mount,
  mount ID, device, kernel source, squashfs, RO superblock and ro/noexec/
  nosuid/nodev mount. Reject aliases, nested mounts or replacement; pin
  only gamedata/embedded descriptors and reuse the proven RAM engine and
  worker gate. The launcher accepts SquashFS data only in the explicit
  Cloud mode (or the previously qualified LOCAL mode); the original
  projection path is hidden. Attach precedes opening .prepared and
  execution. Cloud independently validates its mapper and the game
  namespace. No engine/saves from Cloud. Same device and mount remain
  pinned during RUNNING; Cloud owns progressive I/O, multimedia priority,
  and lease renewal. Active status at 1 s, no catalogue polling.
* Cancel before attach and release after EXITED; uncertain dispatch
  consults status or retains journal for reconciliation. Explicit
  BUSY_NOT_DISPATCHED may be retried with same identity. Never remove the
  Cloud mount/cache/journal ourselves. Check terminal echo and absence
  of local projection path; Cloud terminal proof owns loop/mapper cleanup.
  Current and cross-boot historical recovery retain original transport
  (old journal without field means native-tree/1). No silent transport
  fallback. Kodi restore and exact historical proof remain existing gates.
* CLOUD/LOCAL internal saves, USB state on owning USB, no merge or
  conversion of Cloud cache into LOCAL. Existing NG runtime and engine
  receipt preserved. NE ordinary behavior unchanged; Cloud-native NE
  remains unqualified. No new firmware, FUSE, Galaxy build or frontend
  build is required for R33, only the auxiliary static ARM64 launcher.

## Test evidence and package gate

Restricted development workspace, exact base file blobs verified against
GitHub. Full regression 735 tests, 16 skips, 16 errors, one failure:
same 17 error/failure identifiers as base (726 tests, 16 skips). This
is NOT a full pass. Directed N23 65 PASS (8 new); R29 39 PASS (1 new;
includes real localized panel generation); R32 37 PASS; downloads 154
tests/152 pass/2 skipped; local SquashFS 9 PASS (includes host C policy).
New cases cover exact grant, partial readiness, offer and lease, mount
flags/aliases, cancellation before attach and USB_REQUIRED, lost prepare
reply, both transport recovery and real progress. The existing lab
mount/owner/source fixture errors remain. No ARM64 cross compiler/private SDK
or actual base ZIP in this workspace; neither target ELF nor real NG/NE ZIP
nor physical game is claimed validated.

On Ubuntu (use existing accredited SDK, preserved NG/NE frontend and
pinned source archives, no arbitrary environment substitution):

    cd ~/GitHub/EmuELEC-Addon
    git pull --ff-only origin master
    git log -1 --oneline
    export PYTHONPATH="$PWD/addon:$PWD/addon/runtime:$PWD/tools:$PWD/tests"
    export PYTHONDONTWRITEBYTECODE=1
    /usr/bin/python3 -m unittest discover -s tests
    unset NATIVE_LAUNCHER_REUSE
    export SDK_ROOT="$HOME/GitHub/EmuELEC-SDK"
    export OUT="$HOME/GitHub/emuelec-artifacts/r33-1.0.53-$(date +%Y%m%d-%H%M%S)"
    bash tools/prepare-r26-n23-e3-b.sh

Packaging runs full regression again as a hard gate, checks base ZIP,
Iconic ES and frontend SHA256, audits unchanged R26 engine, builds only
native-galaxy-launch, checks R33_NATIVE_SQUASHFS_V1 marker and builds
localized R33 panels. NE optional using the exact pinned NE_BASE; no
unsupported native Cloud launcher overlay for NE.

## Joint validation and ACK

Do not stage/enable pilot until full Ubuntu regression passes on both
projects, the Cloud R01-N candidate is installed through its guarded
procedure and MASTER NG has been checked for dm-verity, LOOP, SquashFS,
veritysetup/dmsetup and real slot3 VFS options. Cloud owns its signed
descriptor, hash tree, profile, marker, cache, mount and release.
No special manual mount or journal edit from EmuELEC.

Physical sequence: preserve previous ZIP, saves, Kodi/TVH baseline and
multimedia mount IDs; confirm revision/generation and real capabilities.
Check ordinary ROM, offline LOCAL/USB and save continuity first. Then
without preferred USB/LOCAL duplicate select Cloud Galaxy, observe real
PREPARING counts and PREPARED/OFFERED/RUNNING; check engine first frame,
audio/cinematics, cold/warm restart, active progressive loading and
supervisor CPU; check USB_REQUIRED and cancellation in approved test
conditions, restore frontend/Kodi, confirm no reservation/mount/mapper
left and TVH/multimedia unaffected. Cache may remain. Test network cut,
recovery and same generation when safe. Rollback only after normal exit
or verified recovery, with Cloud R01-N disarm/slot3 owner procedure if
needed; never decrease floor or remove saves or journals manually.

ACK_EMUELEC_SQUASHFS_R01_N=ACCEPTED (source consumer)
R33_TARGETED_REGRESSION=PASS
R33_FULL_LAB=BASELINE_FAILURES_UNCHANGED
R33_UBUNTU_FULL_REGRESSION=PENDING
R33_NG_PACKAGE=PENDING
R33_NATIVE_CLOUD_PHYSICAL=HOLD
NE_PHYSICAL=HOLD
USB_SQUASHFS_IMAGE_INSTALL_IPC=NOT_AVAILABLE
CLIENT_DEPLOYMENT=HOLD
PRODUCTION=HOLD
