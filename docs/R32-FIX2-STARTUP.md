# R32-FIX2 — startup path (1.0.49)
Base: c6b9845ad764af49abc1b9b14ad84fc5514aa792 (1.0.48).
No Cloud source, catalogue, engine or firmware changed.

## Physical baseline provided by MASTER NG
R32 1.0.47 supervisor mean 33.37% of one core. In 1.0.48, two stable
Galaxy samples 5.11% and 4.18% (mean 4.645%, including reaped children
7.335%). 27 engine threads, every affinity 0–3, four cores online at
1908 MHz in performance governor. No affinity/governor changes.

Measured startup phases 1.0.48 (ms):
preflight 3160.9, usb_library 503.8, navigation 12089.5, admission 6531.7,
handoff 151.6, stop_kodi 14254.2, prepare 328.1, start_frontend 37472.2
(nested native_discover 3085.4, native_admission 25298.1, editorial_pin
5008.9, catalog_projection 2132.1, frontend_unit 1292.4).
About 12 more seconds until ES_MENU_RENDER. Approx. 86 s; excludes
unmeasured click-to-supervisor overhead. Selection-to-handoff observed
7.16 s, not first frame.

## Changes and expected scope
- Stage a request route only for an authenticated native identity matched
  to a live ordinary extended pin, registered target and installed runtime
  receipt. No native capabilities/view/reservation during startup. The
  frontend uses the existing REMOTE_READ request token with the explicit
  status "Se comprobará al iniciar". It is not a native grant.
- Local verified USB/LOCAL priority is checked before any Cloud grant.
  If not available, negotiate explicit native-tree/1 and full native view
  once on first remote port selection, with original generation, immutable
  identity, lease, pilot, reservation and attach checks. Denied/cancelled
  selection does not launch a motor or write a reservation; report failure.
  Reuse first newly constructed candidate for that launch only; subsequent
  sessions use fresh reservation identities. Ordinary ROMs do not trigger
  native negotiation. This shifts the first remote port's grant latency
  from startup to its selection; local play does not incur it.
- Reuse in-process authenticated native runtime from NG preflight only
  while complete path snapshot matches (including inode/mount/mode/ctime).
  No persistent cache; reject changed runtime. Skip absent local content
  discovery. No engine hashes changed.
- Gateway's framed peer-authenticated bulk views are already size-bounded
  and strictly decoded. Pass Python object directly to navigation and
  mixed digest validators rather than encoding and decoding again.
  Legacy byte transports remain unchanged; no wire protocol change.
  Skip redundant editorial token projection when navigation is available.
- Frontend reads prepare/return/video labels and UI locale in one Python
  invocation instead of four; preserves translations and reads on each
  frontend restart. Instrument dispatcher prepare, navigation index and
  sidecar, and synchronous Kodi stop.
- Preserve full ordinary view authentication, PVR, boot recovery,
  USB save ownership, storage barriers, native grant validity, engine
  receipt and mount checks. R32 1.0.48 stable poll changes untouched.

Physical impact of removing 25.3 s phase from the observed 1.0.48 startup
is a hypothesis, not a measured 1.0.49 startup result. Other phases still
require measurement. First remote-only selection may cost more than before.
Do not declare SquashFS Cloud V2 implemented or enable pilot/publication.

## Validation
8 new directed tests: 4 deferred selection/local/denied/cancel, 4 bulk
view/receipt/labels unit tests. Full shared workspace suite: 699 tests,
16 skipped, 16 errors, 1 failure, same failure identifiers as 1.0.48
environment baseline. Ubuntu full clean regression required before packaging.
NG build and physical qualification pending; NE physical remains HOLD.

On MASTER, record three comparable cold/warm runs:
    journalctl -b --no-pager -u masqelec-retro-supervisor.service -u masqelec-retro-frontend.service | grep -E 'R32 PERF|R32 FRONTEND|R32 NATIVE_ADMISSION|R26 NATIVE_|A6 ES_START|R27 VISUAL ES_MENU_RENDER|R15 GAME_START|R22 GALAXY_HANDOFF|R15 GAME_FAILED'
    /usr/bin/python3 /tmp/r32-profile.py --seconds 60
Confirm normal ROM launch, Galaxy LOCAL/USB without native grant, and
remote-native selection only if the existing pilot is authorized. Check
denial/cancellation, priority, source-specific saves, return to Kodi, TVH
and Cloud preservation. Compare first frame by video, not handoff marker.
Production, clients, NE physical HOLD.
