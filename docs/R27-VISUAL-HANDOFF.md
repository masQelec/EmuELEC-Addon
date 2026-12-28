# R27-B — 1.0.33 visual handoff candidate

Baseline: master `fa708ed25b62fc5ba263ac2c2a7c159eca2b79a4` (R27-A,
1.0.32); physical video of 2026-12-28. Source candidate, not an installed
or physically accepted release.

## Root causes verified in source

- `default.Loading` has the art and a Kodi skin font; the supervisor then
  writes bare BGRA artwork, the wrapper writes a differently composed label,
  and ES substitutes its own artwork again. These are separate ownership
  phases, not one continuous renderer.
- The pinned ES Renderer.cpp swaps once in createWindow and again in init
  before any UI is drawn. These two empty presentations are avoidable.
- frontend.sh explicitly reassigns the cold splash after consuming a game
  request and rebuilding its projection. Additionally upstream
  ViewController::preload unconditionally calls renderSplashScreen once even
  with --no-splash.
- Upstream initial goToStart(true) can still schedule theme fade/slide through
  playViewTransition. The first menu camera is now set synchronously.

## Policy and scope

From the first Kodi screen, one packaged opaque frame presents the existing
arcade artwork and locale-neutral EmulationStation title. Before commitment,
Kodi overlays real localized phase messages below the baked title and honors
Back. At handoff commitment only that supplemental label is hidden: the image
is never reloaded. Kodi, the two accredited FB layouts, and initial ES render
the same composition (native scaling may differ). No further phase text or
theme splash is drawn on it. The startup image is generated from the same source artwork
and is not stored in user preferences. The two empty native swaps are omitted
only during the first admitted initialization; the GLES drawing buffer is
cleared without swapping. The first view goes directly to final camera
position; normal subsequent animations are unchanged.

Return from a game remains a complete isolated frontend restart. The wrapper
keeps the existing return/cleanup status, projects the catalog again and
uses the existing 64-character resume token. It launches ES with --no-splash;
the native startup latch also suppresses the unconditional preload splash.
There is no cold artwork, no artificial wait, no suspended renderer competing
for the GPU. Error/guard/save/USB commit and Kodi return flows are unchanged.
If SDL/EGL/HDMI itself blanks before the menu is drawn, this cannot be
eliminated by a source-level assertion. A long blank on resume requires
physical trace before designing additional continuity.

## Build and artifact preservation

The new patch is applied after the existing six patches against ES revision
`3097bf6bcc08e25a24cc1f9067d9e04df801d96f`; the build receipt includes
all seven SHA256 digests. Both ABI builds relink only the existing ES graph,
including Renderer.cpp and Renderer_GLES20.cpp. The new packaging recipe
accepts the exact original R26 NG/NE archives (hash and manifest pinned in
repackage-r27.py); it overlays only the visual source files, generated visual
assets, and the newly verified ES binary/registry entry. It preserves all
other files and executable modes and verifies the output manifest and ZIP.

On the Ubuntu accredited builder, with clean master, run:

```bash
bash tools/prepare-r27-visual.sh /path/to/emuelec-lab \
  /path/to/accredited-R26-NG.zip /path/to/accredited-R26-NE.zip \
  /path/to/new-r27-output
```

This requires the existing pinned ES source and ABI build graph/SDK inputs
used by build-emulationstation.py. All R27 changes and recipe are versioned;
the broader restoration of those historical lab inputs from a clean Ubuntu
installation is a separate outstanding prerequisite, not certified by this
visual candidate. Preserve the accredited ZIPs and build receipts. No
installation, firmware change, Cloud restart or Tvheadend change is performed.

## Validation

Review source patch applying cleanly to the pinned upstream units after
existing patches. Regression run in review environment: 397 tests, 368 passed,
13 skipped, 15 errors + 1 failure, identical failing test identities to
baseline (394 tests, 365 passed, same skips/errors/failure). Existing errors
are environmental restrictions (AF_UNIX and trusted filesystem). The three
new tests plus previous directed transition tests pass. Require clean full
regression and actual NG/NE link/ZIP verification on Ubuntu before install.

Physical MASTER NG acceptance (same mode/renderer and game, with a video and
read-only trace from tools/trace-visual-handoff.py):

1. Cold start from Kodi: cancel before commitment also remains functional.
2. Same artwork and final title from commitment through fully loaded theme;
   no separate native progress or avoidable black frame.
3. Launch both Libretro and native game (where admitted); universal and legacy
   pause menus, resume, exit, saved-game persistence unchanged.
4. Return to same cursor with no cold artwork; measure any black interval.
5. Exit ES to Kodi; verify Cloud/Tvheadend and journal recovery intact.
6. Repeat NE separately; record first-frame effects and driver trace, not
   merely an ES process-ready indicator.

No physical PASS until Carlos verifies the actual device.

## R27 recovery — complete frontend build

The previous seven-patch partial relink is superseded. The recovered laboratory
had lost its historical objects. NG and NE were rebuilt as full source trees
from the same ES commit, with the verified pugixml archive, Mali SDL2, mixer,
FreeImage and portable VLC dependencies. The eighth patch restores the
KodiELEC-mode early return in Scripting::fireEvent. It does not replace the
explicit native catalog handoff. The build refuses an old receipt or a binary
missing the visual/scripting markers, wrong ABI or a build-time RPATH.

The builder consumes the dependency prefixes under the supplied build root
and a KodiELEC SDK (default sibling KodiELEC, or --kodi-root). The source is
read from the pinned git object, not the current worktree. Pugixml SHA256 is
checked against the committed recovery lock. Each target has a new source
and build directory; no historical .o or .a is selected from audit paths.
The ScreenScraper registration macro is explicitly defined empty.

For an NG-only recovered base use the same prepare-r27-visual.sh command
with "-" in place of the NE ZIP. This produces both frontend receipts but
only the NG package; NE packaging remains pending. The legacy R18
regression source can be selected with EMUELEC_ES_SOURCE.

This is not yet a full disk-loss recovery certificate: rebuilding the SDK,
other runtime dependencies, cores, Vulkan and native engines independently
of an accredited ZIP, and proving clean NG and NE packages, remain required.
The previously observed successful isolated source builds are not physical
acceptance, and the changed permanent recipe must pass on Ubuntu.
