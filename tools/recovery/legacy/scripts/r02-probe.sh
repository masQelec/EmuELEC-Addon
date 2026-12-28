#!/usr/bin/env bash
set -euo pipefail
export LC_ALL=C CCACHE_DISABLE=1
lab=$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")/.." && pwd)
case ${1:-} in
  ng) platform=ng.arm; target=armv8a-libreelec-linux-gnueabihf
      class=ELF32; machine=ARM; loader=ld-linux-armhf.so.3 ;;
  ne) platform=ne.aarch64; target=aarch64-libreelec-linux-gnu
      class=ELF64; machine=AArch64; loader=ld-linux-aarch64.so.1 ;;
  *) echo "Uso: bash scripts/r02-probe.sh {ng|ne}" >&2; exit 2 ;;
esac
build=$(realpath "$lab/../KodiELEC/build.CoreELEC-Amlogic-$platform-21")
cc="$build/toolchain/bin/$target-gcc"
cxx="$build/toolchain/bin/$target-g++"
sysroot=$("$cc" -print-sysroot)
[[ $("$cc" -dumpmachine) == "$target" ]]
[[ $(realpath "$sysroot") == "$build/toolchain/$target/sysroot" ]]
out=$(mktemp -d "$lab/build/r02-$1-XXXXXX")
mkdir "$out/tmp"
export TMPDIR="$out/tmp"
unset CPATH C_INCLUDE_PATH CPLUS_INCLUDE_PATH LIBRARY_PATH GCC_EXEC_PREFIX COMPILER_PATH
cd "$out"
printf 'Artefactos: %s\n' "$out"
cat "$build/BUILD_FILENAME"
"$cc" --version
"$cxx" --version
printf 'Sysroot: %s\n' "$sysroot"
flags=(--sysroot="$sysroot" -O2 -Wall -Wextra -Werror)
failures=0

probe() {
  local name=$1 compiler=$2 source=$3
  shift 3
  if (
    set -x
    "$compiler" "${flags[@]}" "$source" "$@" -Wl,-Map,"$name.map" -o "$name" &&
    file "$name" &&
    readelf -h -l -A -d -V "$name" > "$name.elf.txt" &&
    grep -Eq "Class:[[:space:]]+$class$" "$name.elf.txt" &&
    grep -Eq "Machine:[[:space:]]+$machine$" "$name.elf.txt" &&
    grep -Fq "Requesting program interpreter: /lib/$loader]" "$name.elf.txt" &&
    ! grep -Eq '\((RPATH|RUNPATH)\)' "$name.elf.txt"
  ); then
    if [[ $platform != ng.arm ]] ||
       grep -Fq 'Tag_ABI_VFP_args: VFP registers' "$name.elf.txt"; then
      printf '%s PASS\n' "$name"
      return 0
    fi
  fi
  printf '%s FAIL\n' "$name"
  failures=$((failures + 1))
}

cat > libc.c <<'SRC'
#include <stdio.h>
int main(void) {
    return puts("R02") < 0;
}
SRC
cat > cpp.cpp <<'SRC'
#include <iostream>
int main() {
    std::cout << "R02\n";
    return !std::cout;
}
SRC
cat > graphics.c <<'SRC'
#include <stdio.h>
#include <EGL/egl.h>
#include <GLES2/gl2.h>
int main(void) {
    EGLDisplay display = eglGetDisplay(EGL_DEFAULT_DISPLAY);
    if (display == EGL_NO_DISPLAY || !eglInitialize(display, NULL, NULL))
        return 1;
    printf("EGL vendor: %s\n", eglQueryString(display, EGL_VENDOR));
    return !eglTerminate(display) || glGetError() != GL_NO_ERROR;
}
SRC
cat > drm.c <<'SRC'
#include <xf86drm.h>
int main(void) {
    drmDevicePtr devices[16];
    int count = drmGetDevices2(0, devices, 16);
    if (count < 0)
        return 1;
    drmFreeDevices(devices, count);
    return count == 0;
}
SRC
probe libc "$cc" libc.c
probe cpp "$cxx" cpp.cpp
probe graphics "$cc" graphics.c -lEGL -lGLESv2
probe drm "$cc" drm.c -I"$sysroot/usr/include/libdrm" -ldrm

for dep in "$loader" libc.so.6 libstdc++.so.6 libdrm.so.2 libEGL.so libGLESv2.so; do
  for root in "$sysroot" "$build/image/system"; do
    path="$root/usr/lib/$dep"
    if [[ -L $path ]]; then ls -l "$path"
    elif [[ -f $path ]]; then file "$path"
    else printf 'Ausente: %s\n' "$path"
    fi
  done
done
[[ -f $sysroot/usr/lib/$loader ]] &&
  [[ -f $build/image/system/usr/lib/$loader ]] || failures=$((failures + 1))
(( failures == 0 ))
