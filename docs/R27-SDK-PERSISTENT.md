# R27 — persistent SDK (development; no deployment)

Ubuntu reported GCC 13.2.0, private AArch64 GLIBC min Linux 4.9.0,
static seccomp 2.6.2 and a successful private static link at 9d4401f.
See tools/sdk/evidence.json; these are observations, not signatures or
a guarantee of byte-identical rebuilds. If a rebuilt seccomp differs,
the validation gate stops until an independently reviewed candidate hash
is explicitly supplied as EXPECTED_SECCOMP_SHA256.

Keep /home/ubuntu/GitHub/EmuELEC-SDK independent of emuelec-lab/build.
Sources under SDK_ROOT/sources, installed native prefixes under ng-native.
The NG ARM32 and NE ARM64 GCC toolchains remain in the pinned KodiELEC
build tree; SDK_TOOLCHAIN can point at an independently recovered matching
toolchain. The NG Native launcher uses NE's compiler, never NG's ARM32 GCC.
This increment does not yet make either frontend SDK independently rebuildable.
Preserve the complete KodiELEC toolchains, exact KodiELEC revision, source
archives, and historical frontend dependency prefixes separately; validate
their relocation before qualifying a standalone NG/NE SDK.

```bash
cd ~/GitHub/EmuELEC-Addon
source tools/sdk/env.sh
sdk_env ng-native
bash tools/sdk/validate-native.sh
# Only if rebuilding in a NEW SDK_ROOT with verified sources:
# bash tools/sdk/build-native.sh
OUT="$HOME/GitHub/emuelec-artifacts/sdk-native-$(date +%Y%m%d-%H%M%S)"
bash tools/sdk/export-native.sh "$OUT"
(cd "$OUT" && sha256sum -c SHA256SUMS)
```

Optional independent cross-toolchain backups (large; ensure space first).
The source tree must have a clean tracked revision. Parts are each 1000 MiB
and can be backed up with the same immutable copy/check procedure:

```bash
bash tools/sdk/export-toolchain.sh ng "$HOME/GitHub/emuelec-artifacts/sdk-toolchain-ng"
bash tools/sdk/export-toolchain.sh ne "$HOME/GitHub/emuelec-artifacts/sdk-toolchain-ne"
```

Recover into a fresh filesystem location, verify each part against the
independently retained manifest, concatenate in lexical order and extract
only the trusted archive. Restore original absolute paths if relocation
fails, and run sdk_env for both targets before any build. Frontend prefixes
and other pinned source archives are not in these toolchain backups.

Distribution: private masQelec/EmuELEC-SDK repository, versioned development
Releases, immutable archive + SHA256SUMS. Source archives and installed
prefixes are separate from binary game runtimes. Review licensing and include
corresponding source before broader redistribution. Do not upload credentials,
tokens, games, saves, or firmware images. Release creation is manual:

```bash
gh repo create masQelec/EmuELEC-SDK --private
META="$HOME/GitHub/EmuELEC-SDK-distribution"
git clone https://github.com/masQelec/EmuELEC-SDK.git "$META"
cp docs/R27-SDK-PERSISTENT.md "$META/README.md"
mkdir "$META/recipes"
cp tools/sdk/* "$META/recipes/"
git -C "$META" add README.md recipes
git -C "$META" commit -m 'R27 persistent native SDK recipes'
git -C "$META" push -u origin HEAD
# After pushing that initial source commit:
gh release create r27-native-20261230 --repo masQelec/EmuELEC-SDK \
  --draft --title 'R27 native SDK candidate' "$OUT/"*
```

Independent OneDrive backup: use a configured private backup remote, outside
GamingCloud/Cloud catalog, not a sync or move. Example (replace SDKBackup
with the actual remote; no credentials in Git):

```bash
rclone copy "$OUT" "SDKBackup:EmuELEC-SDK/$(basename "$OUT")" --immutable
rclone check "$OUT" "SDKBackup:EmuELEC-SDK/$(basename "$OUT")" --download
```

Restore into a new directory only. Verify SHA256SUMS against an independently
retained trusted copy before extracting the trusted archive. Re-run
validate-native.sh and inspect the new launcher link trace. No pilot marker,
production update, or firmware rebuild is part of this procedure.

## R27-SDK-FIX1 — host Python isolation

Ubuntu evidence at 7fd0b87: native SDK ABI and pinned libseccomp PASS;
667 regression tests, 16 skipped, zero failures/errors using Ubuntu
/usr/bin/python3 3.14.4 and Pillow 12.1.1. Previously the prepended SDK
bin selected KodiELEC Python 3.11 without Pillow.

sdk_env resets PATH to /usr/bin:/bin:/usr/sbin:/sbin and clears inherited
PYTHONHOME/PYTHONPATH (set the addon PYTHONPATH afterwards, if needed).
Compiler and binutils are absolute crossed paths. Only the optional native
dependency rebuild's configure/make subshell has the cross bin appended
after host tools for legacy triplet lookup; no dependency rebuild is
required for the recovered SDK. The historical recipes are unchanged.

HOST_PYTHON defaults to /usr/bin/python3. An explicit absolute trusted
host venv interpreter outside the SDK/KodiELEC may be supplied. Regression and packaging subprocesses also clear cross compiler and
pkg-config variables without changing the parent link environment. The package
preflight checks Python >=3.10, Pillow imports and host git, msgfmt,
localedef, unzip, sha256sum, readelf before output creation. Install missing
host packages only in Ubuntu, not inside the cross toolchain.

Export-native now initializes its own compiler and prefixes; the child
validator checks exactly those selected paths. The candidate preparation
also validates the actual selected triple (CC, R18_SECCOMP_PREFIX,
NATIVE_PRIVATE_LIB), not a different default SDK. To select the recovered
NG-native environment explicitly, even after a previous NG/NE selection:

```bash
cd ~/GitHub/EmuELEC-Addon
git pull --ff-only origin master
source tools/sdk/env.sh
sdk_env ng-native
bash tools/sdk/validate-native.sh --selected
bash tools/prepare-r26-n23-e3-b.sh
```

The candidate script runs its own full regression before linking the
auxiliary launcher, checks pinned artifacts and emits the candidate ZIP
and host-python.txt. No changes to Cloud, game engine, firmware or pilot.
Real target build, physical trial and production remain HOLD.
