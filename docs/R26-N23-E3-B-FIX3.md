# R26-N23-E3-B-FIX3 — 1.0.46 (MASTER NG only)

Base source: 8820325a9f03d7c027a45965b53459c8c07b064d.
Cloud stays frozen on 9b9244a18e668a1ad97427bbdbdae3cedbe1088f (2.3.43).

## Evidence and cause

MASTER NG 1.0.45: capability 5.919 s, explicit view 14.656 s, both PASS;
runtime/admission HOLD PermissionError. BUNDLE and TRUSTED_TREE PASS,
both attach/internal-state launcher markers present. Installed engine SHA256
c596953b7bf64caf2ca7e12edd38e670ea2107d9507b7f8cae524db91fe60ad2.
The previous consumer explicitly allowed only original
50d70cc8d3a9588b24475bb102485960160b1712bffa28131f8e4d90760394bf
and R25 9292636c9e9a77dfc0e842bc4297d13cba062559e0efb042c69c858edaca65f8.
Thus the verified runtime could not receive the stable token or REMOTE_READ.

The source chain explains the distinct executable:
* prepare-r25-fix.sh pins R25 SHA. prepare-r26.sh invokes
  relink-galaxy-pause.py for pause and calculates a new SHA on its output.
* The R26 original NG archive and manifest are pinned in repackage-r26.py,
  repackage-r27.py and prepare-r26-fix.sh. STATUS.md records R26 pause/game
  physical qualification and R27-B 1.0.33 physical Galaxy acceptance.
* R27-B uses the original R26 archive; R28 uses 1.0.33; R28-FIX uses 1.0.35;
  the repackagers enforce preservation of unrelated binaries. R29/FIX2
  uses the pinned 1.0.36 archive and replaces only the auxiliary launcher
  and receipt, not the native engine. The prior Ubuntu report verified
  that base archive SHA256 before packaging.
* No historical binary is present in the source review environment.
  The observed digest must be independently confirmed against the pinned
  historical archive on Ubuntu; source lineage alone does not establish
  its exact bytes. Do not treat this review as real archive verification.

## Security and package gate

GAMES still authenticates original user-supplied content. A separate local
Cloud execution registry admits only the original, R25 and exact observed
R26 pause engine, scoped to Galaxy NG ARM64; no digest supplied by a
catalogue, external user, download or local receipt can extend the list.
The trusted runtime, snapshot, ELF and launcher gates still run before
admission; unknown fixed hashes produce NATIVE_ENGINE_NOT_ACCREDITED.
USB/LOCAL policy is unchanged. No change to Cloud session, recovery,
download grants, NE, firmware or engine binaries.

The candidate recipe must verify the actual 1.0.36 ZIP against the
previously fixed SHA256, then original runtime manifest, receipt and
actual engine bytes against the exact observed R26 SHA. Repack also checks
the engine again and proves it was not replaced. A mismatch aborts; do
not override pins or install the candidate. A read-only audit tool
supports independently retained 1.0.31, .33, .35 and .36 archives.
For 1.0.31 it also verifies the pinned original manifest SHA.
No game data is extracted or fetched.

## Ubuntu command

    cd ~/GitHub/EmuELEC-Addon
    git pull --ff-only origin master
    git log -1 --oneline
    export PATH=/usr/bin:/bin:/usr/sbin:/sbin
    export HOST_PYTHON=/usr/bin/python3
    export PYTHONPATH="$PWD/addon:$PWD/addon/runtime:$PWD/tools:$PWD/tests"
    export PYTHONDONTWRITEBYTECODE=1
    export NG_BASE="$HOME/GitHub/emuelec-artifacts/r28-fix-1.0.36-20261228-190608/ng/script.emuelec.masqelec-1.0.36.zip"
    /usr/bin/python3 tools/audit-native-engine.py 1.0.36 "$NG_BASE"
    export NATIVE_LAUNCHER_REUSE="$HOME/GitHub/emuelec-artifacts/r26-n23-e3-b-fix1-20261230-172230/native-galaxy-launch"
    export OUT="$HOME/GitHub/emuelec-artifacts/r26-n23-e3-b-fix3-$(date +%Y%m%d-%H%M%S)"
    bash tools/prepare-r26-n23-e3-b.sh

Expected: NATIVE_ENGINE_ARCHIVE=PASS, NATIVE_ENGINE_PROVENANCE=PASS,
NATIVE_LAUNCHER_REUSED=PASS, E3B_NG_PACKAGE=PASS, E3B_PHYSICAL=HOLD.
Only after archive, complete regressions and package integrity pass,
return ZIP SHA and install manually on MASTER NG using existing procedure.
Keep Cloud/revision floor/pilot as already configured; no client or
production distribution.

During a fresh EmuELEC session, expect NATIVE_GRANT=PASS,
NATIVE_VIEW=PASS, NATIVE_ENGINE=PASS release=R26_PAUSE,
NATIVE_ADMISSION=PASS before launch. Capture subsequent prepare,
handoff, attach, first frame, playable state, saves, release and Kodi
return and service/mount preservation. No claim that these physical
steps have passed yet. Native downloads and NE physical tests remain HOLD.

## Source regression evidence

53 N23 tests PASS (including real discovery code with synthetic trusted
tree, fixed-hash and deny cases, signed view to dispatcher token, and
pinned ZIP fixtures); 38 R29 PASS; 154 download tests (152 PASS, 2 skipped).
All-suite lab run: 676 tests, 16 skipped, 16 errors and one failure;
identical issue identifiers to the 672-test FIX2 lab baseline.
The constrained lab lacks target mount/permissions and other inputs.
Ubuntu must complete the real regression before packaging.
