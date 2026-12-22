# EmuELEC consumer RC5 — direct-content/1

Cloud source: [Cloud RC5 direct-content/1 contract](https://github.com/masQelec/service.cloud.masqelec/blob/5cab184b3ae43acf3395651950421d86a1f3c8a3/service.cloud.masqelec/docs/gaming-mixed/DIRECT_CONTENT_V1.md); implementation 5cab184b3ae43acf3395651950421d86a1f3c8a3. EmuELEC root: master. This document describes the *consumer implementation*, not a physical acceptance report.

## Negotiation, authority and lifecycle

Send extensions:["direct-content/1"] to gaming-mixed/1 capabilities. Only negotiate when echoed with exact limits resources=32, technical_bytes=33554432, descriptor_bytes=262144. For RC4 BLOCKED fall back to unextended capabilities and OPEN. Send extensions only on OPEN and VIEW, not on PREPARE/HANDOFF/ATTACH/RELEASE. Legacy view shape remains intact. Keep persistent CONTROL/BULK Unix IPC, same reservation, PVR gate, Kodi handoff and recovery journal. Never replay mutations after ambiguous completion.

Pinned extended view retains the existing SHA-256 digest over library, generation and platforms. Each extended game row carries format, romset or null and content_set bool. Public views never expose BIOS paths, hashes or private dependencies. A PREPARE content set binds content_digest to reservation, then OFFERED and RUNNING must repeat it; changed digest or content list is a failure. Do not compare by filename alone. A game is visible but unavailable when Cloud reports PREPARATION_UNSUPPORTED; missing core also blocks its selection.

## Platform / format / core matrix (NG only while Cloud NE is unqualified)

| Cloud system | Accepted format | Libretro | Advanced signed closure |
|---|---|---|---|
| nes | nes, fds | FCEUmm | fds needs signed BIOS |
| fds, famicom | fds | FCEUmm | yes |
| snes | sfc, smc | Snes9x | no for plain singles |
| gb, gbc | gb, gbc respectively | Gambatte | no for plain singles |
| gba | gba | mGBA | optional signed BIOS |
| megadrive, genesis | md, gen, smd, bin | Genesis Plus GX | no for plain singles |
| mastersystem, sms | sms | Genesis Plus GX | no for plain singles |
| gamegear | gg | Genesis Plus GX | no for plain singles |
| psx | chd, cue, pbp | PCSX ReARMed | cue/pbp only with signed closure; iso/gdi not yet accredited |
| sega32x | 32x, bin | PicoDrive | no for plain singles |
| n64 | n64, z64, v64 | Mupen64Plus Next | no for plain singles |
| nds | nds | melonDS | optional signed BIOS |
| psp | iso, cso | PPSSPP | official PPSSPP assets still required |
| dreamcast | chd, gdi | Flycast | signed BIOS, signed descriptor/tracks for gdi |
| segacd, megacd | chd, cue | Genesis Plus GX | signed BIOS, signed descriptor/tracks for cue |
| mame, mame2003, mame2003plus | zip | MAME 2003 Plus | signed ROMset, parent, arcade BIOS, CHD as declared |
| mame2010 | zip | MAME 2010 | signed ROMset, parent, arcade BIOS, CHD as declared |
| arcade, fbneo, fba, neogeo | zip | FBNeo | signed ROMset, parent, arcade BIOS, CHD as declared |
| naomi, atomiswave, naomi2, saturn, pcenginecd, ports | none | Not accredited | blocked |

The presence of a Libretro ELF is not proof of GPU, ROMset or BIOS runtime compatibility. Optional cores must appear in the signed addon engines manifest. No ROMset is inferred by name. Arcade .chd alone does not become a launchable MAME game. USB/LOCAL remain governed by their independent catalogue and permission model.

## Isolated resources

The supervisor reopens each signed relative file using O_PATH/openat on the existing RO FUSE root, checks mount ID and revision, then bind-mounts only the admitted files read-only into a fixed per-reservation directory. It does not duplicate ROM, parent ZIP, CHD or disc-track data. The existing game unit verifies its own bound file identities, checks private BIOS and CUE/GDI descriptor hashes, verifies descriptor references against the signed tracks and stages BIOS in a per-game writable temporary system directory. Game saves, VMU, settings and shader cache remain under the local private game workspace; no path under GamingCloud is writable.

Constraints: 32 resources, 32 MiB total private BIOS, 256 KiB descriptor, one pinned primary. RC4 still uses legacy single-file admission. The Cloud producer must separately sign and publish real private dependency policies and RC5 must be installed before an advanced game can be launched. No BIOS included in GitHub or the addon ZIP.

## Verification and release gates

Host regression: python3 -m unittest discover -s tests -v with PYTHONPATH addon:addon/runtime:tools. Root IPC-specific tests require root; external frozen fixtures remain explicitly skipped without supplied inputs. Tests for RC5 offer shape, cross-platform paths, budgets, digest mismatch, legacy fallback and installed core are in tests/test_direct_content.py and tests/test_direct_rc5_consumer.py. Packaging needs existing --mame-build, --platform-build and --disc-build overlays and full NG/NE ZIP verification. Physical MASTER NG tests must validate signed MAME ZIP with a real audited ROMset, FUSE file binds, private BIOS, save continuity, first frame/audio, and service PID/mount stability across Kodi->Emu->Kodi. Do not mark Cloud RC5 installed, real private signatures published, NE qualified, or physical emulator launched without evidence.
