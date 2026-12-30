# Source from bash; never overwrites toolchain or firmware.
SDK_ROOT=${SDK_ROOT:-$HOME/GitHub/EmuELEC-SDK}
KODIELEC_ROOT=${KODIELEC_ROOT:-$HOME/GitHub/KodiELEC}

sdk_host_env() {
    # Ignore inherited toolchain/virtualenv PATH, including a previous SDK call.
    # Host utilities and child processes must not discover target SDK programs.
    export PATH=/usr/bin:/bin:/usr/sbin:/sbin LC_ALL=C CCACHE_DISABLE=1
    hash -r
    unset PYTHONHOME PYTHONPATH PYTHONEXECUTABLE __PYVENV_LAUNCHER__
    export HOST_PYTHON="${HOST_PYTHON:-/usr/bin/python3}"
    export SDK_ROOT KODIELEC_ROOT
}

# Run regression/packaging in a subshell without target compiler settings.
# The parent retains its selected cross toolchain for the launcher link.
sdk_run_host() (
    export PATH=/usr/bin:/bin:/usr/sbin:/sbin
    hash -r
    unset CC CXX AR RANLIB AS LD NM STRIP OBJCOPY OBJDUMP READELF
    unset PKG_CONFIG_PATH PKG_CONFIG_SYSROOT_DIR PKG_CONFIG_LIBDIR PKG_CONFIG
    unset SDK_CROSS_BIN SDK_SYSROOT R18_SECCOMP_PREFIX NATIVE_PRIVATE_LIB
    unset CPATH C_INCLUDE_PATH CPLUS_INCLUDE_PATH LIBRARY_PATH GCC_EXEC_PREFIX COMPILER_PATH
    "$@"
)

sdk_host_python() {
    local resolved path
    [[ "$HOST_PYTHON" == /* && -x "$HOST_PYTHON" ]] || {
        echo "HOST_PYTHON must be an absolute executable host Python path" >&2
        return 1
    }
    resolved=$(realpath -e -- "$HOST_PYTHON") || return 1
    # Reject known build/SDK interpreters even if explicitly selected.
    for path in "$HOST_PYTHON" "$resolved"; do
        case "$path" in
            "$KODIELEC_ROOT"/*|"$SDK_ROOT"/*)
                echo "HOST_PYTHON points into KodiELEC or the SDK: $path" >&2
                return 1 ;;
        esac
        if [[ -n "${SDK_CROSS_BIN:-}" && "$path" == "$SDK_CROSS_BIN/"* ]] ||
           [[ -n "${SDK_TOOLCHAIN:-}" && "$path" == "$SDK_TOOLCHAIN/"* ]]; then
            echo "HOST_PYTHON points into the cross toolchain: $path" >&2
            return 1
        fi
    done
    sdk_run_host "$HOST_PYTHON" -c 'import sys
if sys.version_info < (3, 10):
    raise SystemExit("Host Python 3.10 or later is required")
from PIL import Image, ImageDraw, ImageFont, __version__
ImageDraw.Draw(Image.new("RGB", (1, 1)))
print("HOST_PYTHON=" + sys.executable)
print("PYTHON_VERSION=" + sys.version.split()[0])
print("PILLOW_VERSION=" + __version__)' || {
        echo "Host Python/Pillow unavailable; check Ubuntu dependencies, not KodiELEC" >&2
        return 1
    }
}

sdk_require_packaging() {
    local tool
    sdk_host_python || return 1
    for tool in git msgfmt localedef unzip sha256sum readelf; do
        command -v "$tool" >/dev/null || {
            echo "Missing Ubuntu packaging tool: $tool" >&2
            return 1
        }
    done
}

sdk_env() {
    local target=${1:?ng, ne or ng-native} platform tuple toolchain cc sysroot
    sdk_host_env
    case "$target" in
      ng) platform=ng.arm; tuple=armv8a-libreelec-linux-gnueabihf ;;
      ne|ng-native) platform=ne.aarch64; tuple=aarch64-libreelec-linux-gnu ;;
      *) return 2 ;;
    esac
    toolchain=${SDK_TOOLCHAIN:-$KODIELEC_ROOT/build.CoreELEC-Amlogic-$platform-21/toolchain}
    toolchain=$(realpath -e -- "$toolchain") || return 1
    cc="$toolchain/bin/$tuple-gcc"
    unset CPATH C_INCLUDE_PATH CPLUS_INCLUDE_PATH LIBRARY_PATH GCC_EXEC_PREFIX COMPILER_PATH
    [[ "$("$cc" -dumpmachine)" == "$tuple" && "$("$cc" -dumpfullversion)" == 13.2.0 ]] || return 1
    sysroot=$("$cc" -print-sysroot) || return 1
    [[ "$sysroot" == /* && -d "$sysroot/usr/include" ]] || return 1
    export SDK_CROSS_BIN="$toolchain/bin" SDK_SYSROOT="$sysroot"
    export CC="$cc" CXX="$toolchain/bin/$tuple-g++"
    export AR="$toolchain/bin/$tuple-ar" RANLIB="$toolchain/bin/$tuple-ranlib"
    export AS="$toolchain/bin/$tuple-as" LD="$toolchain/bin/$tuple-ld"
    export NM="$toolchain/bin/$tuple-nm" STRIP="$toolchain/bin/$tuple-strip"
    export OBJCOPY="$toolchain/bin/$tuple-objcopy" OBJDUMP="$toolchain/bin/$tuple-objdump"
    export READELF="$toolchain/bin/$tuple-readelf"
    export PKG_CONFIG=/usr/bin/pkg-config PKG_CONFIG_PATH= PKG_CONFIG_SYSROOT_DIR="$SDK_SYSROOT"
    export PKG_CONFIG_LIBDIR="$SDK_SYSROOT/usr/lib/pkgconfig:$SDK_SYSROOT/usr/share/pkgconfig"
    if [[ "$target" == ng-native ]]; then
        export R18_SECCOMP_PREFIX="$SDK_ROOT/ng-native/libseccomp/stage/usr"
        export NATIVE_PRIVATE_LIB="$SDK_ROOT/ng-native/glibc/sysroot/usr/lib64"
    else
        unset R18_SECCOMP_PREFIX NATIVE_PRIVATE_LIB
    fi
}
