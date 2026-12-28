# R28-FIX 1.0.36 (candidato)

Physical baseline: 1.0.35 MASTER NG, SHA-256
`588558d64c41304cc5dbf452417d6efb8049f994198719e66340091ce67d6a3a`.

## Persistent settings
The native `Paths::loadCustomConfiguration(true)` in pinned ES tests
`isDirectory()` even for file-valued INI overrides. Consequently the
standalone default `/emuelec/configs/emuelec.conf` can survive the override
and is inaccessible in the addon sandbox. In KodiELEC mode only, native ES
now uses `<home>/prototype.conf`, the file already read by the dispatcher.
The persistent StateDirectory is physically:

    /storage/.kodi/userdata/addon_data/script.emuelec.masqelec/runtime/data

`prototype.conf` contains native system/game preferences and language;
`.emulationstation/es_settings.cfg` contains interface settings. The
storage mount, UID, isolation, USB policies and engines are unchanged.
If an older INI points elsewhere, missing keys from a private legacy
`emuelec.conf` are carried forward once; canonical entries win, the
legacy file remains unchanged. The INI is normalized to the canonical
file, and subsequent launches do not reinsert removed settings.
Menu-wide close runs the native settings close/save/finalizer instead
of deleting settings dialogs; writes fail without clearing pending
changes, and replace the old file only after successful writing.
No change to the standalone native storage paths.

## Presentation
On native GUI reload snap the new view and system carousel to their
actual final positions, clear stale fades, activate extras and refresh
bindings. Do not change HDMI mode, insert sleeps, or replay the session
cold splash. Native theme language now reads the same persisted config
as gettext. Translate case variants and dynamic theme option labels;
generate optional collection logos only where the source archive has
matching assets. Preserve existing Spanish descriptions and brand names;
use a concise Spanish fallback where a platform description only has
a non-Spanish source text.

## Gates
`tools/prepare-r28-fix.sh` rejects unaccredited inputs, runs regression,
builds the pinned NG and NE frontends, validates the frontend receipts
and creates only the NG ZIP. All base members, engine hashes and modes
outside the explicit overlay are preserved. NE still lacks its
accredited base ZIP. No automatic installation.

Physical validation required: choose a different visible setting
(clock/appearance), close with Circle and with the global menu button,
return to Kodi, restart ES, then reboot the box and verify persistence.
Check native video preferences, language/collections and option labels,
selected background after reloading the interface without moving the
cursor, RetroArch and Galaxy, return to Kodi, Cloud and Tvheadend.
A localized platform description fallback is not a full translation
of every original historical description or every third-party theme.
