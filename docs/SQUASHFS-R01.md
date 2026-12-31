# SQUASHFS-R01 — LOCAL native content admission (1.0.47)

MASTER NG reported kernel 4.9.269 with LOOP and SquashFS, a verified Galaxy
image (2,376 files, 79 directories), POSIX/mmap pass and a direct
ro,nosuid,nodev,noexec mount at /storage/roms/ports/smg. Version 1.0.46 rejected
the package-root mount boundary. The original C auxiliary launcher would
also reject group/other writable mode bits or non-root data ownership.

## Implementation and limits

- Only LOCAL native content with an already verified packaged engine opts in.
  The exact root of the SquashFS must be a unique direct mount, same kernel
  mount ID/device as the descriptor, root "/", parent as expected, mount
  and superblock RO, descriptor ST_RDONLY, nosuid,nodev,noexec. Aliases and
  nested mounts (including unrelated or ignored subdirectories) are rejected.
- The complete data tree is walked by no-follow descriptors. Data-only inode
  ownership/write bits are not relevant to mutability of this RO filesystem.
  Special files, symlinks, setuid/setgid and data unreadable by the game remain
  rejected. The prepared variant marker is read through the pinned descriptor.
- Full snapshots are checked before projection, descriptors pin the two data
  roots during execution; a metadata-only root and topology check before launch
  and during the existing game loop rejects disappearance/replacement. Stop the
  game unit before releasing its projection. The source LOOP mount is not
  unmounted by EmuELEC. This is not a cryptographic verification of an arbitrary
  LOCAL image or protection against privileged writes to its backing store.
  Keep the image verified and the backing store immutable throughout the test.
- The auxiliary ARM64 launcher independently permits these three LOCAL data
  paths only on the same SquashFS device with all four kernel flags. All engine,
  ELF, lane, runtime, USB and Cloud checks stay strict. No Galaxy engine changes.
  The NG package requires the new SQUASHFS_R01_LOCAL_DATA_V1 launcher marker;
  older launchers cannot silently be reused.
- In the mixed frontend, admitted USB keeps priority, otherwise LOCAL admission
  does not depend on a successful Cloud native grant. Existing identity
  de-duplication, USB archive and LOCAL/CLOUD private state are unchanged.
  Explicit offline USB-only mode is not changed. NE ordinary package remains
  supported; the existing native runtime is NG-only until NE is qualified.
- The Cloud FUSE transport, pilot flags, revision floor, production/downloads
  and firmware are not changed. A subsequent remote LOOP/rclone experiment
  requires a separate Cloud contract and physical validation.

## Ubuntu build (reuse SDK, engine and frontend)

    cd ~/GitHub/EmuELEC-Addon
    git pull --ff-only origin master
    git log -1 --oneline
    unset CC R18_SECCOMP_PREFIX NATIVE_PRIVATE_LIB NATIVE_LAUNCHER_REUSE
    export HOST_PYTHON=/usr/bin/python3
    export OUT="$HOME/GitHub/emuelec-artifacts/squashfs-r01-$(date +%Y%m%d-%H%M%S)"
    bash tools/prepare-r26-n23-e3-b.sh
    sha256sum "$OUT/ng/script.emuelec.masqelec-1.0.47.zip"

The existing script first runs full Ubuntu regressions, checks the pinned
R28-FIX ZIP, Iconic theme, frontend and R26 engine provenance, links only
the static auxiliary launcher with the private Linux 4.9 ARM64 glibc and
libseccomp, then packages and verifies the ZIP. NE remains optional via the
existing exact NE_BASE input; no new native NE accreditation. Do not select
an arbitrary ZIP or reuse the pre-R01 launcher.

## MASTER NG physical acceptance (manual, after installing the verified ZIP)

Before launch, leave the original verified image mounted and disconnect only
the competing game USB if needed, not any recording or Cloud storage.
Check /proc/self/mountinfo and the actual image source; do not activate any
new Cloud pilot or modify revision floor. Use LOCAL or the existing mixed menu
with no higher-priority USB Galaxy copy. The expected journal markers are:

    SQUASHFS_R01_LOCAL_ADMISSION=PASS mount_id=...
    R22 GALAXY_HANDOFF variant=RMGE01-r0-s1 ...
    SQUASHFS_R01_LOCAL_DATA_V1

    journalctl -b --since "10 minutes ago" --no-pager | grep -Ei 'SQUASHFS_R01|GALAXY|native port|GAME_FAILED|R15 GAME|projection'
    grep ' /storage/roms/ports/smg ' /proc/self/mountinfo
    systemctl is-active masqelec-cloud-backend.service
    pidof tvheadend

Test title/menu, introductory cinematics, cannon scene, continuity/audio,
save and reopen, return to EmulationStation and then Kodi. Ensure game state
is in the existing private internal variant, not the image, original USB or
OneDrive; compare Cloud backend, eight RO mounts, Tvheadend and catalogue
floor before and after. Reconnect competing verified USB and check single row
and USB priority. Do not deliberately detach a live loop carrying real data;
replacement/cleanup is tested on synthetic fixtures. Report evidence before
ACKing remote Cloud work. Keep production and client deployment HOLD.

The host regression uses synthetic mountinfo and real descriptor traversal
plus a compiled host C policy probe; neither proves physical kernel behavior
nor cross-links the ARM64 launcher. Ubuntu SDK/full regressions and MASTER NG
play are required before physical PASS.
