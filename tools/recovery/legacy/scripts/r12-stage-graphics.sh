#!/usr/bin/env bash
set -euo pipefail
lab=$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")/.." && pwd)
cd "$lab"
source scripts/cross-env.sh ne
runtime=$(cat build/r12-runtime.path)
[[ $runtime == "$lab"/build/r12-runtime-* ]]
(cd "$runtime" && sha256sum -c SHA256SUMS)
glibc=$(cat build/r12-glibc.path)
seccomp=$(cat build/r09-a2c-ne/source.path)
stage=$(mktemp -d "$lab/build/r12-graphics-XXXXXX")
mkdir "$stage/bin" "$stage/lib"
for library in ld-linux-aarch64.so.1 libc.so.6 libm.so.6 libdl.so.2 libpthread.so.0 \
    librt.so.1 libgcc_s.so.1 libstdc++.so.6 libMali.so libSDL2-2.0.so.0 libudev.so.1 libasound.so.2; do
    install -m755 "$runtime/lib/$library" "$stage/lib/"
done
ln -s libMali.so "$stage/lib/libEGL.so.1"
ln -s libMali.so "$stage/lib/libGLESv2.so.2"
install -m755 "$runtime/bin/sdl-gles2" "$stage/bin/"
# Reuse the production checks and add only the exact validated framebuffer minors.
python3 - "$stage/filter.c" <<'PY'
from pathlib import Path
import sys
source = Path("runtime/security/seccomp-launch.c").read_text()
line = "            bool display = has_fb && number == fb.st_rdev;"
assert source.count(line) == 1
source = source.replace(line, """            bool display = has_fb && major_no == major(fb.st_rdev)
                           && minor(fb.st_rdev) == 0 && minor_no <= 3
                           && !strchr(permissions, 'm');""")
Path(sys.argv[1]).write_text("#define main original_seccomp_main\n" + source + r'''
#undef main
#define STAGE "/storage/.masqelec-r12-graphics"
int main(void)
{
    char *args[] = {
        STAGE "/lib/ld-linux-aarch64.so.1", "--inhibit-cache",
        "--library-path", STAGE "/lib", STAGE "/bin/sdl-gles2", NULL
    };
    char *env[] = {
        "LC_ALL=C", "HOME=" DATA, "XDG_RUNTIME_DIR=" RUN,
        "SDL_VIDEODRIVER=mali", "SDL_KODIELEC_UDEV_SCAN_ONLY=1",
        "SDL_VIDEO_GL_DRIVER=" STAGE "/lib/libGLESv2.so.2",
        "SDL_VIDEO_EGL_DRIVER=" STAGE "/lib/libEGL.so.1",
        "SDL_JOYSTICK_DISABLE_UDEV=1", "SDL_HIDAPI_JOYSTICK_DISABLE_UDEV=1",
        "SDL_JOYSTICK_HIDAPI=0", NULL
    };
    if (!unprivileged() || !close_extra_fds() || !unit_boundary() ||
        !immutable(STAGE, true) || !immutable(STAGE "/bin", true) ||
        !immutable(STAGE "/lib", true) || !immutable(args[0], false) ||
        !immutable(args[4], false) || load_filter(false) || !filtered())
        return refuse("sonda gráfica: aislamiento o rutas no acreditados");
    execve(args[0], args, env);
    return refuse("sonda gráfica: no se pudo abrir el ejecutable autorizado");
}
''')
PY
private_lib=$(dirname "$(find "$glibc/sysroot" -name libc.a -print -quit)")
"$CC" -std=c11 -O2 -Wall -Wextra -Werror -static -no-pie -B"$private_lib/" \
    -I "$seccomp/stage/usr/include" "$stage/filter.c" "$seccomp/stage/usr/lib/libseccomp.a" \
    -L "$private_lib" -o "$stage/bin/graphics-probe"
readelf -Wn "$stage/bin/graphics-probe" | grep -F 'ABI: 4.9.0'
if readelf -Wl "$stage/bin/graphics-probe" | grep -q INTERP; then
    exit 1
fi
for elf in "$stage"/bin/* "$stage"/lib/*; do
    readelf -Wd "$elf" | sed -n 's/.*(NEEDED).*\[\([^]]*\)\].*/\1/p' | while read -r needed; do
        if [[ ! -f $stage/lib/$needed ]]; then
            printf '%s: dependencia ausente %s\n' "$elf" "$needed" >&2
            exit 1
        fi
    done
done
python3 scripts/r12-audit-versions.py "$stage"
(cd "$stage" && find bin lib -type f -print0 | sort -z | xargs -0 sha256sum > SHA256SUMS)
printf '%s\n' "$stage" > build/r12-graphics.path
