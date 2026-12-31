# R32-FIX3 — startup overlap (1.0.50)

## Physical observations supplied by MASTER NG

1.0.48: approximately 86 seconds from preflight start to menu render.
1.0.49: approximately 53 seconds (38% shorter); not measured from addon click.
Native Cloud admission changed from 25.298 s to 0.0009 s during startup.

1.0.49 phase evidence:
- Kodi systemctl stop 13.511 s, CPU 2.1 ms. Kodi was deactivated successfully;
  systemd/Kodi, not supervisor polling, account for this delay.
- navigation index 3.303 s, sidecar 7.544 s, admission 3.338 s.
- LOCAL native discovery 2.112 s; editorial pin 5.008 s then ProtocolError.
- catalog projection 2.149 s; dispatcher prepare 5.03 s; ES render ~4 s.
- start_frontend 11.209 s includes the individual supervisor phases above;
  do not sum nested timings.

## Changes

Run the existing blocking systemctl stop command in a single temporary worker
while supervisor performs independent LOCAL port discovery and requests the
existing optional editorial pin. Join before checking Kodi stopped, PVR and
graphics ownership; no worker remains in steady gaming. Do not force-kill Kodi,
change systemd/firmware, or start EmulationStation before graphics release.

Only attempt each preparation once within a session. A previously selected USB
native candidate keeps priority; a previously discovered LOCAL candidate is not
treated as a USB owner. Launch still applies existing content and runtime checks.
A received media pin is retained to frontend stop, or released before recovery
if the handoff failed before frontend creation. The existing fallback image
transport remains when a pin fails. Uncertain mutations are not replayed.
Log IPC error code, not just Python exception class. Per-thread CPU measurements
for overlapping work avoid double attribution; parent stop_kodi spans both.

Potential saving with the supplied timings: overlap up to 7.12 seconds, around
46 seconds under comparable conditions; physical improvement is not yet measured.
The overlap does not fix a failed Cloud pin or speed up Kodi itself.

## Cloud coordination (no Cloud changes here)

At Cloud 21 HEAD 461035c16b2066cefe2dad0ea51191ac5b9d2960 and frozen
9b9244a, gaming_media_pins.py blob aa2ba8e18f52b6afa1bfc2c886162e6891dee80d
calls Store._read_uncached() and media_ready() on pin acquisition under the
activation lock. Store.read() normally uses the authenticated snapshot cache.
Cloud should reuse the validated active snapshot and editorial readiness
receipt when still valid, using the existing activation lock without recursive
acquisition. Profile native catalog manifest retrieval and pin, return
precise errors, and avoid revalidating an unchanged full catalogue or thousands
of images per frontend. Keep generation and ownership checks, no new protocol.
Do not merely increase the timeout. No Cloud code/runtime changed.

## Ubuntu/MASTER

Run the existing source candidate recipe (no Galaxy rebuild):
```bash
cd ~/GitHub/EmuELEC-Addon
git pull --ff-only origin master
export OUT="$HOME/GitHub/emuelec-artifacts/r32-fix3-1.0.50-$(date +%Y%m%d-%H%M%S)"
bash tools/prepare-r26-n23-e3-b.sh
```
After installation on MASTER NG, compare from preflight to menu render:
```bash
journalctl -b --no-pager -u masqelec-retro-supervisor.service -u masqelec-retro-frontend.service | grep -E 'R32 PERF|R32 FRONTEND|editorial RO|editorial media|gaming-native-catalog/1|gaming-media-ro/1|A6 ES_START|R27 VISUAL ES_MENU_RENDER'
```
Expected: native_discover/editorial_pin nested in startup_overlap and overlapping
kodi_stop_command; no repeated phase at start_frontend. Verify LOCAL Galaxy,
USB priority, regular ROM, exit to Kodi and CPU in a stable game. NG physical,
NE package/physical and production remain pending/HOLD.
