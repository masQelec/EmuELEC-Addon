# R21 — Presentation and native Libretro video preferences (1.0.17)

Development candidate, not physically qualified. Base 1.0.16
`e67f3f3f41c26879776f8c6864a6f842beb18028`, Cloud 2.3.43 RC18 unchanged.

## Physical observation

Carlos reports that Iconic ES starts normally, but selecting a game zooms the
background and leaves it frozen until launch. A distorted line appears briefly,
then the game runs. The R20 journal shows successful PREPARE/STATUS and OSD
updates (22:00:19–22:00:29), not proof of on-screen presentation. The supplied
framebuffer has 1920x1080 visible, 1920x2160 virtual, stride 7680, 32 bpp.
First and second arcade preparation measured approximately 9 and 2.5 seconds,
respectively; these are not times to the first game frame.

## Behavior

- Render the native game splash with a preparation message before ES quits.
  Do not reverse the launch animation or queue a catalogue reload after the
  admitted marker has been written.
- Update a smaller bottom panel without clearing the remaining game image.
  Only after ES exits, before USB commit, and before starting another renderer.
  For an exactly validated double-height framebuffer both page panels are
  written, without panning, changing HDMI, writing outside the panel or
  retaining a framebuffer descriptor. Otherwise only the verified viewport
  is used. A failed display update logs a diagnostic; it does not authorize
  or prevent a game. The panel is generated for NG and NE. A real Amlogic
  scanout/first-frame observation is still required.
- Local/USB and synchronous Cloud report real preparation phases (no invented
  byte counts). Arcade RC18 retains authenticated byte progress and the existing
  asynchronous cancellation; no new cancel is introduced during USB commit,
  legacy PREPARE or HANDOFF. HANDOFF/LAUNCHING barriers close the framebuffer
  before the supervisor verifies graphics ownership. No Cloud protocol change.
- On accepting Return to Kodi, draw the message in ES before requesting quit;
  after ES exits, present the existing return asset before USB commit. The
  supervisor's actual recovery, pin release and Kodi restart are unmodified.
- Re-show selected system extras when the menu relinquishes top-window focus.
- Remove all three obsolete Kodi scraper/editorial settings. The old optional
  Kodi idle scraper is no longer scheduled; worker, actions and existing
  editorial data are retained, and Cloud remains responsible for its catalogue.
  Native ES scraping remains available for writable local/USB content.

## Native video

In ES Game Settings, global and per-system options are exposed independently of
firmware scripting discovery. Advanced game options address the stable projected
`system["<token>.game"]` key, including collection entries. In catalogue mode
the game settings expose the supported Libretro video options rather than
unimplemented firmware scripting choices. Native settings outside that mode
are unchanged. SystemConf persists values in the existing private
`prototype.conf`; explicit game settings override system then global, and AUTO
inherits. Closing a menu without a change does not overwrite existing settings.

Default: actual fullscreen (stretch, no fixed HDMI mode), VSync on, integer
scaling off and native unfiltered pixels unless existing preferences say
otherwise. Original core aspect, 4:3 and 16:9 are selectable; integer scaling
forces aspect preservation when combined with full stretch. The ES bilinear
filter can be inherited or explicitly enabled/disabled. No bezel system,
resolution change or standalone/PortMaster video override is introduced.
The immutable launch configuration, existing allowlisted audio/video
preferences, game tokens, save/state paths and BIOS policies remain intact.
Core-provided aspect index 23 follows the source-era Libretro ratio ordering;
the effective enum and displayed aspect must be checked in physical NG/NE.

## Verification and release

- Source patch applies on files fetched at the exact pinned ES commit with
  verified Git blob identities after the existing catalogue patch.
- Ten directed tests pass, including the C++ video-menu helper probe,
  immutable save paths, inheritance, bounded two-page rendering, exit order
  and NE packaging. This is not a full native frontend link.
- Full regression in the restricted execution environment has the same
  pre-existing blocked cases as 1.0.16 (socket/root/local SDK restrictions).
  Ubuntu regression, actual NG/NE cross-link and ZIP inspection required.
- Package receipts now require the fourth patch and force relinking each ABI.
  Reuse accredited libraries, 18 cores, theme and all other build inputs.
- Next: on MASTER NG, verify first and cached launch of 3 Count Bout, visible
  preparation, actual time to first frame, local/USB launch, menu back on the
  same system, global/system/game aspect settings, immediate return to Kodi.
  Check release, NORMAL, protected processes/mounts, and saves. No client rollout.
