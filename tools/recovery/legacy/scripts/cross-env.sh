# Source from a build script after setting lab and passing the target.
case ${1:-} in
  ng) platform=ng.arm; tuple=armv8a-libreelec-linux-gnueabihf; cpu=armv8-a ;;
  ne) platform=ne.aarch64; tuple=aarch64-libreelec-linux-gnu; cpu=aarch64 ;;
  *) echo 'Selecciona ng o ne' >&2; exit 2 ;;
esac
sdk=$(realpath "$lab/../KodiELEC/build.CoreELEC-Amlogic-$platform-21/toolchain")
export PATH="$sdk/bin:$PATH"
export CC="$sdk/bin/$tuple-gcc" CXX="$sdk/bin/$tuple-g++" AR="$sdk/bin/$tuple-ar"
export RANLIB="$sdk/bin/$tuple-ranlib" CCACHE_DISABLE=1 LC_ALL=C
unset CPATH C_INCLUDE_PATH CPLUS_INCLUDE_PATH LIBRARY_PATH GCC_EXEC_PREFIX COMPILER_PATH
sysroot=$("$CC" -print-sysroot)
[[ $("$CC" -dumpmachine) == "$tuple" && $sysroot == "$sdk/$tuple/sysroot" ]]
export PKG_CONFIG_PATH= PKG_CONFIG_SYSROOT_DIR="$sysroot"
export PKG_CONFIG=/usr/bin/pkg-config
export PKG_CONFIG_LIBDIR="$sysroot/usr/lib/pkgconfig:$sysroot/usr/share/pkgconfig"
jobs=${JOBS:-2}
[[ $jobs =~ ^[1-9][0-9]*$ ]]
cross=(-DCMAKE_SYSTEM_NAME=Linux "-DCMAKE_SYSTEM_PROCESSOR=$cpu" "-DCMAKE_SYSROOT=$sysroot"
       "-DCMAKE_FIND_ROOT_PATH=$sysroot" -DCMAKE_FIND_ROOT_PATH_MODE_PROGRAM=NEVER
       -DCMAKE_FIND_ROOT_PATH_MODE_LIBRARY=ONLY -DCMAKE_FIND_ROOT_PATH_MODE_INCLUDE=ONLY
       -DCMAKE_FIND_ROOT_PATH_MODE_PACKAGE=ONLY)
