# R23 — Private Vulkan provider / architecture gate

The physical VK31E test of VK27C, SDL2 2.32.10 with Mali FBDEV Vulkan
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
named differently and are deliberately inadmissible to the ordinary
GLES package producer. The original two GLES builds remain usable.
The new build is **not** pre-accredited by the earlier VK27C probe.

## Runtime boundaries and outstanding physical qualification

- NG RetroArch and libretro cores are ARM32; the ARM64 Vulkan provider
  cannot load into them. NG ARM64 ports have a separate interpreter and
  runtime. Only a specifically qualified ARM64 consumer may use the provider.
- NE RetroArch is ARM64. Its independent pause renderer currently supports
  GL only. Verify actual Vulkan context, physical swapchain, shader/pixel
  output, controller navigation and normal exit before adding Vulkan pause
  rendering or ordinary package admission.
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
