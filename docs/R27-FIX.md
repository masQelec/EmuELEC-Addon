# R27-FIX — 1.0.34

Baseline: source commit `323aa419a23e1fcac4781f1fe358b58575eafc7c`,
NG 1.0.33 ZIP SHA256
`cfa021a9a2069ad050d0dfa73d31968c10e7e1653abbb3bbafada18314d1736f`.
Physical MASTER NG acceptance of R27 was reported by Carlos on 2026-12-28.
The two remaining UX details are separate from disk-loss reconstruction.

## Changes

- ES has a native `InvertButtons` preference. With the EmuELEC build,
  the legacy default false assigns logical a (east) to confirmation and b
  (south) to back. In KodiELEC only, the new default is true: logical b
  confirms and a returns. The native action labels and help icons follow
  the same action variables; the previously hardcoded navigation bar help
  now uses BUTTON_BACK. Ordinary non-KodiELEC defaults remain unchanged.
- The existing ES preference loader still wins over defaults. The old
  default false is normally omitted by saveMap; an explicit false in a
  saved configuration is respected. Users can change the native switch.
  No es_input.cfg, per-device mappings, RetroArch config or Galaxy config
  are mutated by this change.
- Upon confirmed Kodi return, ES renders only the approved opaque addon
  fanart. The supervisor retains the localized message in its existing
  return frame. The native confirmation, renderer ownership/release,
  Kodi startup/recovery and cold/resume visual policies are unchanged.
  Missing return artwork or a hidden renderer does not block exit.
- The new ninth frontend patch is part of the build receipt and return
  policy binary marker. Both frontends must be built from source.

## Build

On the accredited Ubuntu builder (no device access):

```bash
bash tools/prepare-r27-fix.sh /path/to/rebuild-root \
  /path/to/accredited-ng-1.0.33.zip /path/to/new-output
```

The NG package is made from the exact physically tested R27 ZIP, changing
only addon.xml, changelog.txt, bin/emulationstation and the frontend digest
in engines.json if present (plus SHA256SUMS). All other bytes and executable
modes are verified, without regenerating artwork. The NE frontend is built
but no NE ZIP is fabricated, because its accredited base is missing.
No device installation or service change is performed.

## Acceptance

31 directed tests passed against the pinned source excerpts, including
compiled C++ probes for default/override, help icons, and artwork-only
handoff; a fixture verified the package overlay and manifest. This is not
an ARM build or a physical test of 1.0.34. Run full Ubuntu regression,
compile NG/NE and verify the resulting NG ZIP. Check on MASTER NG:
south confirms, east returns, prompts match, RetroArch/Galaxy controls
continue unchanged, one return message on addon background after confirming,
no new black flash; Kodi, Cloud and Tvheadend return normally.

The validated NG base ZIP and recovery inputs should be preserved externally.
Full SDK/runtime/core reconstruction and complete independent NE packaging
remain outstanding.
