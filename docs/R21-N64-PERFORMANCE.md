# R21 — N64 performance comparison on MASTER NG (1.0.20)

Carlos reported stutter / interrupted sound in Banjo-Kazooie on the S905X3.
Ubuntu validated commit a48e239e4e50968e6617bda874595404f75cf47d:
278 tests, 264 passed, 14 skipped, NG and NE ZIPs built successfully.
Physical performance is not yet measured.

## Source audit

- Mupen64Plus-Next pinned source: [222acbd](https://github.com/libretro/mupen64plus-libretro-nx/tree/222acbd3f98391458a047874d0372fe78e14fe94). The core option `mupen64plus-ThreadedRenderer` accepts `True` or `False`, defaults to False, and warns about additional input lag. The option is read in the startup-only branch of `update_variables`; enabling it creates a separate emulation thread with GLideN64. It is not RetroArch's `video_threaded` setting and it is not a new RDP plugin.
- RetroArch pinned source: [850cc561](https://github.com/libretro/RetroArch/tree/850cc561968846b08a268421bf904d680724f303), recorded in LAB2-CIERRE.md. `runloop.c` implements RETRO_ENVIRONMENT_GET_CLEAR_ALL_THREAD_WAITS_CB and POLL_TYPE_OVERRIDE; the core uses the callbacks in its threaded startup/exit/save paths. This establishes source-level compatibility, not physical stability.
- Its `gfx/video_driver.c` statistics overlay reports nominal core FPS, frontend frame rate, frame time, deviation, dropped frames, audio buffer saturation and near-underrun/blocking percentages. The frame rate is frontend throughput, not the count of distinct game-rendered frames; audio underrun percentage is a near-empty-buffer statistic, not a counted ALSA XRUN total.

## Controlled comparison

Do not change firmware, CPU/GPU clocks, HDMI mode, voltage, the normal Cloud/Kodi lifecycle, RSP/RDP plugin, vsync, audio latency, RetroArch video_threaded or resolution between runs. Keep 1.0.20; no rebuild is needed.

1. Launch the same Banjo-Kazooie ROM on MASTER NG. Start+Select opens the RetroArch menu. Verify GLideN64, Threaded Renderer disabled, 320x240 4:3 (or the same observed internal resolution for both runs), native factor 1, Hybrid Filter disabled. Preserve any pre-existing personal options; if inherited settings differ, record them and use identical values in both trials.
2. Enable Settings > On-Screen Display > On-Screen Notifications > Notification Visibility > Display Statistics (Spanish: Ajustes > Presentación en pantalla > Notificaciones > Visibilidad de notificaciones > Mostrar estadísticas). Do not save unrelated global settings.
3. Choose a repeatable scene, e.g. the same location/camera or repeated route in Spiral Mountain. Warm up 30 seconds; capture 60 seconds with `tools/sample-n64.py` via SSH from Ubuntu. Keep the same scene/activity during the sample. Photograph the statistics overlay near the end. Note audio, input response and artifacts.
4. In Quick Menu > Core Options > GLideN64, enable Threaded Renderer. Save game-specific core options through Manage Core Options if needed. Exit the game cleanly, relaunch it, and confirm the setting stayed enabled; the startup-only option cannot be evaluated with a menu toggle alone. Re-enable the same statistics overlay if necessary. Repeat the same warm-up and sample. If it does not persist, report that instead of editing unknown files.
5. Check normal game save/exit and ES/Kodi return. If severe stutter, artifacts, input delay or a crash occurs, stop the trial; revert only the renderer option via the menu if available. If startup/exit is blocked, preserve state and collect logs rather than removing journals or game files.
6. Restore the original renderer value after the comparison if improvement is not yet established. Do not change global defaults until evidence supports it. A/B/A repeat is useful if the difference is small.

## Read-only telemetry

From Ubuntu (replace address only if MASTER NG changed):

```sh
ssh root@192.168.1.113 'python3 -B - --label single --seconds 60' < tools/sample-n64.py | tee n64-single.jsonl
# During the second, separately relaunched, operator-confirmed threaded run:
ssh root@192.168.1.113 'python3 -B - --label threaded --seconds 60' < tools/sample-n64.py | tee n64-threaded.jsonl
```

The sampler checks the existing game/frontend service cgroup and loaded N64 core,
rejects PID reuse or multiple candidate processes, and reads only procfs/sysfs
and the known seed options file. It runs one sample per second, with no writes
or new services. A seed options snapshot is informational; RetroArch may
prioritize an existing .opt file. The operator must confirm the active mode.
CPU usage uses one-core percentages (100% = one fully occupied core), system
CPU percentages exclude idle/iowait, and process RSS is in MiB. CPU frequency
is the reported scaling_cur_freq in kHz; GPU and thermal values are raw
available sysfs metrics, not invented utilization or actual measured clocks.
An absent sensor is not zero utilization. Report the final `event=complete`
JSON line for each run plus both on-screen statistics. If the run ends early,
the final event is incomplete; it is not evidence of a complete comparison.

Compare frontend FPS against the nominal core FPS, frame time/deviation,
dropped frames, near-underrun, hot threads, system CPU distribution, frequency
and temperatures, input response and exit behavior. Do not treat high CPU/GPU
usage alone as proof of the bottleneck, and do not assume threaded rendering
will improve all games or NE. No client rollout or ports expansion.
