#!/usr/bin/env bash
set -euo pipefail
lab=$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")/.." && pwd)
source "$lab/scripts/cross-env.sh" "$@"
out="$lab/build/r04-$1"
prefix="$out/prefix"
sdl="$lab/build/r03-$1/prefix"
mkdir -p "$out/tmp" "$prefix/include" "$prefix/lib"
export TMPDIR="$out/tmp"
component=${2:?Componente: mixer, freeimage, vlc, vlc-preview, vlc-portable o espeak}
case "$component" in
  mixer) archive=SDL2_mixer-d79638a1b6ff6563a82b57732ce05ca27cc54338.tar.gz ;;
  freeimage) archive=FreeImage3180.zip ;;
  vlc|vlc-preview|vlc-portable) archive=vlc-3.0.17.4.tar.xz ;;
  espeak) archive=espeak-1.48.04-source.zip ;;
  *) exit 2 ;;
esac
(cd "$lab/sources" && awk -v file="$archive" '$2==file' SHA256SUMS | sha256sum -c -)
src=$(mktemp -d "$out/$component-XXXXXX")
cd "$src"
case "$archive" in
  *.zip) unzip -q "$lab/sources/$archive"; cd -- */ ;;
  *) tar -xf "$lab/sources/$archive" --strip-components=1 ;;
esac
case "$component" in
  mixer)
    cmake -S . -B build -G Ninja "${cross[@]}" \
      "-DCMAKE_FIND_ROOT_PATH=$sysroot;$sdl" "-DSDL2_DIR=$sdl/lib/cmake/SDL2" \
      "-DCMAKE_INSTALL_PREFIX=$prefix" -DCMAKE_INSTALL_LIBDIR=lib -DCMAKE_BUILD_TYPE=Release \
      -DSDL2MIXER_INSTALL=ON -DSDL2MIXER_SAMPLES=OFF -DSDL2MIXER_VENDORED=OFF \
      -DSDL2MIXER_WAVPACK=OFF -DSDL2MIXER_MOD=OFF -DSDL2MIXER_OPUS=OFF -DSDL2MIXER_MIDI_FLUIDSYNTH=OFF
    cmake --build build --parallel "$jobs"
    cmake --install build
    ;;
  freeimage)
    CFLAGS='-O2 -fPIC -fexceptions -fvisibility=hidden -DPNG_ARM_NEON_OPT=0' \
    CXXFLAGS='-O2 -fPIC -fexceptions -fvisibility=hidden -Wno-narrowing -std=c++11' \
    make -f Makefile.gnu -j"$jobs" libfreeimage-3.18.0.so
    install -m 755 libfreeimage-3.18.0.so "$prefix/lib/"
    install -m 644 Source/FreeImage.h "$prefix/include/"
    ln -sfn libfreeimage-3.18.0.so "$prefix/lib/libfreeimage.so.3"
    ln -sfn libfreeimage.so.3 "$prefix/lib/libfreeimage.so"
    ;;
  vlc|vlc-preview|vlc-portable)
    video=(--disable-avcodec --disable-avformat --disable-swscale)
    destdir=
    if [[ $component != vlc ]]; then
      prefix="$out/preview-prefix"
      video=(--enable-avcodec --enable-avformat --enable-swscale)
    fi
    if [[ $component == vlc-portable ]]; then
      destdir="$out/vlc-portable-root"
      prefix=/usr
    fi
    ./configure --host="$tuple" --prefix="$prefix" --disable-dependency-tracking \
      --disable-lua --disable-qt --disable-skins2 --disable-dbus --disable-nls \
      --without-x --disable-xcb --disable-dvbpsi --disable-a52 --disable-mad \
      --disable-libmpeg2 "${video[@]}" \
      --disable-postproc --disable-vlc --disable-sout --disable-vlm \
      --disable-chromecast --disable-vdpau --disable-libva
    if [[ $component == vlc-portable ]]; then
      sed -i 's|^#define CONFIGURE_LINE .*|#define CONFIGURE_LINE "VLC 3.0.17.4, cross build masQelec; see build logs"|' config.h
    fi
    make -C compat -j"$jobs"
    make -C src -j"$jobs" fourcc_tables.h ../include/vlc_about.h
    make -C src -j"$jobs" libvlccore.la
    make -C lib -j"$jobs" libvlc.la
    make -C src DESTDIR="$destdir" install-libLTLIBRARIES
    make -C lib DESTDIR="$destdir" install-libLTLIBRARIES install-pkgconfigDATA
    installroot="$destdir$prefix"
    mkdir -p "$installroot/include/vlc"
    cp include/vlc/*.h "$installroot/include/vlc/"
    if [[ $component != vlc ]]; then
      modules=(avcodec avformat swscale filesystem mp4 packetizer_h264 vmem alsa)
      targets=("${modules[@]/#/lib}")
      targets=("${targets[@]/%/_plugin.la}")
      module_args=()
      if [[ $component == vlc-portable ]]; then module_args+=(ALSA_LIBS=-lasound); fi
      make -C modules -j"$jobs" "${module_args[@]}" "${targets[@]}"
      if [[ $component == vlc-portable ]]; then
        bash "$lab/scripts/r05b-vlc-plugins.sh" "$1" "$PWD"
      else
        plugins="$installroot/lib/vlc/plugins"
        install -d "$plugins"
        for module in "${modules[@]}"; do
          install -m 755 "modules/.libs/lib${module}_plugin.so" "$plugins/"
        done
      fi
    fi
    ;;
  espeak)
    cp src/portaudio19.h src/portaudio.h
    make -C src -j"$jobs" AUDIO= CXXFLAGS='-O2 -std=gnu++11 -Wno-narrowing' libespeak.so
    mkdir -p "$prefix/include/espeak"
    install -m 644 src/speak_lib.h "$prefix/include/espeak/"
    install -m 755 src/libespeak.so.1.1.48 "$prefix/lib/"
    ln -sfn libespeak.so.1.1.48 "$prefix/lib/libespeak.so.1"
    ln -sfn libespeak.so.1 "$prefix/lib/libespeak.so"
    ;;
esac
