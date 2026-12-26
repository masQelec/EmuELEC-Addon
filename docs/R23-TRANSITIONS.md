# R23 — UI handoff and controller groundwork (development)

The existing Galaxy executable, language, HDMI profile, USB state and Cloud
admission contract are unchanged. This is not a complete unified game menu.

- Kodi retains its progress until it submits a fullscreen fanart window. The
  supervisor waits for a distinct per-launch UI acknowledgement before stopping
  Kodi. This acknowledges submission, not the physical first rendered frame.
  If acknowledgement is missing, normal recovery applies without stopping Kodi.
- EmulationStation latches the return splash immediately on YES and suppresses
  subsequent menu rendering; the normal GUI teardown still owns object lifetime.
  The patch preserves the Window class layout and rebuilds Window.cpp in the
  pinned static core archive, along with GuiMenu.cpp.
- The supervisor attempts the return framebuffer after the frontend/game closes
  and before releasing editorial media, with the existing graphics-owner check.
- Controller profiles parse ES joystick GUID/name and dedicated/shared hotkeys
  without changing existing RetroArch or Galaxy controls. Shared Select must
  not become an unconditional pause action. Engine integration requires exact
  input translation and an explicit exit confirmation; double-press alone is
  not equivalent to a menu confirmation.

Rebuild the frontend for each ABI using the normal candidate producer and
`--build-frontend`; old receipts intentionally do not match R23. Test on MASTER
NG before considering NE or any client deployment. Native port cloud tests
remain pending until the local controller/menu work is complete.
