#!/usr/bin/env bash
set -euo pipefail
lab=$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")/.." && pwd)
source "$lab/scripts/cross-env.sh" "$@"
out="$lab/build/r04-$1"
tree=$(realpath "${2:?Árbol VLC portátil}")
[[ $tree == "$out"/vlc-portable-* && $tree != "$out/vlc-portable-root" ]]
cd "$tree/modules"
for module in avcodec avformat swscale filesystem mp4 packetizer_h264 vmem alsa; do
    archive="lib${module}_plugin.la"
    directory=$(sed -n "s|^libdir='\(/usr/lib/vlc/plugins/[a-z_]*\)'$|\1|p" "$archive")
    [[ -n $directory ]]
    dest="$out/vlc-portable-root$directory"
    mkdir -p "$dest"
    if [[ $module == alsa ]]; then
        # The libtool install relink imports libasound's absolute SDK rpath.
        # Link its PIC object directly against the same target SONAMEs.
        "$CC" --sysroot="$sysroot" -shared -Wl,-z,defs,-Bsymbolic \
            -Wl,-soname,libalsa_plugin.so -Wl,--version-script=.libs/libalsa_plugin.ver \
            -o "$dest/libalsa_plugin.so" audio_output/.libs/libalsa_plugin_la-alsa.o \
            ../compat/.libs/libcompat.a -L"$out/vlc-portable-root/usr/lib" -lvlccore -lasound -lm
    else
        ../libtool --mode=install /usr/bin/install -c "$archive" "$dest"
    fi
done
