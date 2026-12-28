# R28: Spanish frontend and addon menus (1.0.35 candidate)

The source baseline is df2a21c. Carlos reported the ten frontend patches
applied cleanly, 401 regression tests (14 skipped), the verified original
Iconic ES import and both frontend builds. The following build receipts
were reported on 2026-12-28:

- NG ARM32 hardfloat: 986d864c2375c67a99f290425eeb35a1c7db902ef154deefc1ca48477817b921
- NE AArch64: 648f5b5fc6b8c2a66b2d8e84adc8e0923543f13fe5903378a9f6a28391e591d2

Use `tools/prepare-r28.sh FRONTEND_ROOT ACCREDITED_NG_1.0.33_ZIP ES_SOURCE ICONIC_ZIP NEW_OUTPUT_DIR`.
It verifies both frontend receipts against all ten committed patches and
checks the exact accredited base ZIP digest and original theme digest. No
frontend or engine is recompiled. The pinned Spanish catalogue and other
available PO catalogues are rebuilt; the original private libc message
locale is retained. Non-presentation member bytes and modes, including
the engine registry except for the frontend entry, must remain unchanged.
Run a full regression and verify the resulting Kodi ZIP and manifest.

The addon-only menu removes legacy EmuELEC host settings, leaving
frontend UI, language, information, music volume and other applicable
controls. Standalone Linux keeps the native menu. R27-FIX also switches
the default confirm/cancel controls and removes the duplicated return label.
The Spanish collections, logos and common frontend texts are localized.
Do not declare all theme platform descriptions or every native string
translated before physical review. User settings and save locations are
unchanged.

Physical validation on MASTER NG: confirm/cancel with Cross/Circle;
Spanish main/quit, options & theme labels; correct restricted settings;
collections and their logos; game launch, pause, return to catalog and Kodi;
Cloud and Tvheadend remain healthy. Existing explicit button inversion
preferences are respected. Report any remaining English strings or visible
theme issues. No automatic deployment or publication to client devices.

NE frontend builds are not proof of a complete NE package. Its accredited
base is missing; full reproducible runtime recovery remains separate.
R29 offline downloads/saves/USB storage are not included in this candidate.
