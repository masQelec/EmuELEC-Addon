# R23 — Private Vulkan provider / architecture gate

The physical VK31E test of VK27C, SDL2 2.32.10 with Mali FBDEV Vulkan
> La ruta experimental NG posterior está documentada en [R24-NG-VULKAN.md](R24-NG-VULKAN.md). Las restricciones NE-only descritas aquí corresponden al estado previo.
callbacks and the private 1.3.280 loader presented 600 frames, with two
swapchain images, at 60.249 FPS on PanVK-G31 MC1. Six legacy KBASE ioctl
messages were observed; normal services recovered. This qualifies the
reported probe, not any emulator, general Vulkan conformance or a new build.

## Rebuild from source

The separate driver repository is `masQelec/mali-panvk`, branch `kodielec`,
commit `2f43c3a4bac4773242bd7ee6424bde26b2a1bfff`.
The producer uses the existing cross toolchain, native Mesa tools and
reference Meson command-line options, but builds a clean clone. The
`perfetto` option at this revision is boolean. No system libraries, firmware,
validated probes or existing RetroArch builds are replaced.

```bash
REPO="$HOME/GitHub/EmuELEC-Addon"
LAB="$HOME/GitHub/emuelec-lab"
V="$HOME/GitHub/vulkan-research/mali-panvk"
STAGE=$(mktemp -d "$LAB/audit/r23-vulkan.XXXXXXXX")
"$REPO/tools/build-vulkan-provider.sh" "$V" "$STAGE/driver"
# Optional, separate NE experimental binary. Do not copy it over bin/retroarch.
"$REPO/tools/build-retroarch-r23.sh" ne "$LAB" "$STAGE/retroarch-ne-vulkan" \
    "$STAGE/driver/provider"
```

The provider directory holds the clean driver, authenticated VK16 loader
and local build receipt, plus SHA256SUMS. The experimental NE RetroArch
builder checks the local receipt and enables the source's KHR-display
context, which is not an SDL Vulkan window. Its artifact and receipt are
named differently and are deliberately inadmissible as the ordinary
GLES executable. The opt-in package integration below admits the separate
experimental engine after its additional pause patch. The original two
GLES builds remain usable.
The new build is **not** pre-accredited by the earlier VK27C probe.

## Runtime boundaries and outstanding physical qualification

- NG RetroArch and libretro cores are ARM32; the ARM64 Vulkan provider
  cannot load into them. NG ARM64 ports have a separate interpreter and
  runtime. Only a specifically qualified ARM64 consumer may use the provider.
- NE RetroArch is ARM64. The ordinary independent pause renderer supports
  GL; the separate experimental binary adds Vulkan. Verify actual Vulkan
  context, physical swapchain, shader/pixel output, controller navigation
  and normal exit before promoting it.
- Vulkan is private to the selected process. An ICD manifest, loader, driver
  **and all transitive dependencies** must be verified for that process;
  never override firmware GLES, replace its loader or export Vulkan settings
  globally. Do not fabricate descriptor-indexing support (G31 v7).
- Confirm actual game/core compatibility. SNES and other software-rendered
  cores can keep their existing GLES output; the universal pause menu is
  independent of whether hardware acceleration is selected.
- Use the existing physical VK31E probe with a fresh private workspace and
  repeat the 600-frame and recovery test on the clean build. Keep transient
  files bounded: previous /run saturation blocked unrelated games.
- Galaxy and NextOS currently use GLES. The common menu still requires their
  engine-side adapter and physical checks; no game binaries are bundled.

Do not advertise Vulkan as definitive or install a release on the basis
of a successful build/compiler receipt alone. The driver, ordinary GLES
builds, independent menu and transition fixes have separate qualification.

## Opt-in package integration (after the clean compiler result)

The reported clean VK32 candidate has driver SHA256
`eae1f626c5337f30ff5fe8732d9e12cbcbbf11884fa113f34f690171ca1f4a40` and
loader SHA256 `b038053e0e8ff5986a9479e1c456440358325cc07b44b5873a62fe661ac8579b`.
Package admission pins those exact files, not just a self-generated receipt.
The ICD manifest is generated for the fixed private library path, with the
1.4 API family specified by the pinned PanVK Meson ICD target. The actual
physical device API/features still come from the driver. This is not Vulkan
1.4 certification.

- `--vulkan-provider PATH`: optional isolated `vulkan-runtime/` provider,
  ARM64 on either firmware; inert on NG.
- `--retroarch-vulkan-build PATH`: optional NE-only independent executable;
  requires the provider and new Vulkan-specific menu patch receipt.
- Neither option replaces `bin/retroarch`, `lib/` or the firmware loader.
- The ordinary GLES RetroArch builds (main patch SHA256
  `9125a41d704482b152687d22f9167c159fd4f26bb37b0d25e3a4167428187c31`)
  can be reused. Only the experimental Vulkan engine must be rebuilt
  using the same provider directory; new EmulationStation receipts include
  the localized graphics selector patch.
- Automatic stays GLES. Explicit Vulkan is limited to NE, SNES/Snes9x,
  1080p60, an installed executable, named firmware ARM64 Mali provider and
  the accredited independent menu/controller. Unsupported requests select
  GLES before starting the game and log the reason. No automatic replay
  after a core starts, and no global library-path or ICD changes.
- The separate Vulkan pause patch uses the existing 32-bit BGRA menu
  texture interface and cached software frame. Build success alone does
  not verify actual rendering, synchronization or menu input.
- The original Select+Options RetroArch menu is unchanged. PS opens the
  independent menu if its controller profile and atlas are available.
  The available functions for standalones/ports still need their own
  adapters. NG ARM64 ports remain isolated from ARM32 RetroArch.

The following replaces the earlier optional experimental engine build
step using the already produced provider (no new driver build needed):

```bash
R="$HOME/GitHub/EmuELEC-Addon"
L="$HOME/GitHub/emuelec-lab"
P="$L/audit/r23-vulkan-fix2.chLeQGA6/driver/provider"
O=$(mktemp -d "$L/audit/r24-ne-vulkan.XXXXXXXX")
"$R/tools/build-retroarch-r23.sh" ne "$L" "$O/ne-vulkan" "$P"
```

When packaging, retain all existing accredited overlays and add the two
flags above only for the NE experiment. NG may be built without the provider.
A physical test must confirm the actual renderer (not just the selection
log), menu opens and resumes, save/load, normal exit, restored catalog/Kodi,
HDMI mode and unchanged protected service PIDs. Do not describe this
candidate as definitive until these tests pass.
