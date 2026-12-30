# Source from bash; never overwrites toolchain or firmware.
SDK_ROOT=${SDK_ROOT:-$HOME/GitHub/EmuELEC-SDK}
KODIELEC_ROOT=${KODIELEC_ROOT:-$HOME/GitHub/KodiELEC}
sdk_env() {
    local target=${1:?ng, ne or ng-native} platform tuple toolchain
    case "$target" in
      ng) platform=ng.arm; tuple=armv8a-libreelec-linux-gnueabihf ;;
      ne|ng-native) platform=ne.aarch64; tuple=aarch64-libreelec-linux-gnu ;;
      *) return 2 ;;
    esac
    toolchain=${SDK_TOOLCHAIN:-$KODIELEC_ROOT/build.CoreELEC-Amlogic-$platform-21/toolchain}
    export CC="$toolchain/bin/$tuple-gcc" CXX="$toolchain/bin/$tuple-g++"
    export AR="$toolchain/bin/$tuple-ar" RANLIB="$toolchain/bin/$tuple-ranlib"
    export PATH="$toolchain/bin:$PATH" LC_ALL=C CCACHE_DISABLE=1
    unset CPATH C_INCLUDE_PATH CPLUS_INCLUDE_PATH LIBRARY_PATH GCC_EXEC_PREFIX COMPILER_PATH
    [[ "$("$CC" -dumpmachine)" == "$tuple" && "$("$CC" -dumpfullversion)" == 13.2.0 ]] || return 1
    export SDK_SYSROOT="$("$CC" -print-sysroot)"
    test -d "$SDK_SYSROOT/usr/include" || return 1
    export PKG_CONFIG_PATH= PKG_CONFIG_SYSROOT_DIR="$SDK_SYSROOT"
    export PKG_CONFIG_LIBDIR="$SDK_SYSROOT/usr/lib/pkgconfig:$SDK_SYSROOT/usr/share/pkgconfig"
    if [[ "$target" == ng-native ]]; then
        export R18_SECCOMP_PREFIX="$SDK_ROOT/ng-native/libseccomp/stage/usr"
        export NATIVE_PRIVATE_LIB="$SDK_ROOT/ng-native/glibc/sysroot/usr/lib64"
    fi
}
