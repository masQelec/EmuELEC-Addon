# R22 — piloto local Galaxy NG (no homologado)

La extensión Cloud `native-ports/1` permanece en negociación. Este piloto
es local, opt-in y no depende de ella. No cambia rclone, Cloud, Tvheadend,
KodiELEC, /storage/.opt ni /flash. No autoriza distribución a clientes.
No se empaquetan ejecutables ni datos de los juegos.

## Alcance

- NG ARM32 con kernel AArch64: lanzador ARM64 estático y glibc/SDL/Mali
  privados del runtime R12 acreditado. No se usa un filtro seccomp ARM32
  antes de ejecutar el juego ARM64.
- Solo Galaxy con el ejecutable fijado en native_registry.py, y preparación
  RMGE01-r0-s1 o RMGP01-r0-s1. La prueba física actual es RMGE01-r0-s1.
- Ruta local dedicada al piloto: /storage/roms/ports/smg. Debe contener
  exclusivamente el ejecutable acreditado, gamedata y embedded, archivos
  root-owned, sin escrituras de grupo/otros, enlaces ni montajes internos;
  lectura y acceso para el usuario dinámico. No ejecutar el script del port.
- Una entrada Ports se añade al catálogo LOCAL/USB únicamente cuando los
  dos árboles y el runtime pasan la comprobación. Se conserva el acceso USB
  ordinario. No hay soporte de ports nativos por USB ni Cloud en este piloto.
- Proyección privada RO mediante tres binds acreditados por descriptor:
  ejecutable, gamedata y embedded. Los dos árboles de datos son noexec.
  El runtime privado conserva dos aliases para EGL/GLES del mismo inode Mali.
- saves y shadercache son RW únicamente en el almacenamiento privado de
  EmuELEC, por variante; no se copian ni borran las partidas originales.
- Se conserva el modo HDMI observado (no se fuerza un cambio de frecuencia).
  No se proclama que 60 Hz sea óptimo para Galaxy.
- Se reutiliza el canal de selección autenticado, la barrera gráfica, la unidad
  transitoria, el usuario dinámico, los dispositivos ya permitidos, el filtro
  y el retorno a ES. Un fallo de aislamiento bloquea el lanzamiento.

## Compilación y empaquetado (Ubuntu)

Usar el toolchain y el sysroot ARM64 que ya se utilizaron para R12. Seleccionar
el prefijo libseccomp acreditado, sin descargar nuevas dependencias.

```bash
LAB=/home/ubuntu/GitHub/emuelec-lab
REPO=/home/ubuntu/GitHub/EmuELEC-Addon
HOST_PYTHON=$(command -v python3)
"$HOST_PYTHON" -c 'from PIL import Image'
SDK=/home/ubuntu/GitHub/KodiELEC/build.CoreELEC-Amlogic-ne.aarch64-21/toolchain
OUT=$(mktemp -d "$LAB/audit/r22-native-launcher.XXXXXX")
(
set -e
export CC="$SDK/bin/aarch64-libreelec-linux-gnu-gcc"
test -x "$CC"
export PATH="$SDK/bin:$PATH"
"$CC" -dumpmachine
cd "$LAB"
SEC=$(find build/r09-a2c-ne -path '*/stage/usr/lib/libseccomp.a' -type f -print | sort | tail -1)
test -n "$SEC"
SEC=$(realpath "$SEC")
export R18_SECCOMP_PREFIX="$(dirname "$(dirname "$SEC")")"
export NATIVE_PRIVATE_LIB="$(realpath "$(cat build/r12-glibc.path)/sysroot/usr/lib64")"
test -d "$NATIVE_PRIVATE_LIB"
"$REPO/tools/build-native-launcher.sh" "$OUT/native-galaxy-launch"
)
RUNTIME="$LAB/build/r12-runtime-jplgNP"
(cd "$RUNTIME" && sha256sum -c SHA256SUMS)
sha256sum "$RUNTIME/SHA256SUMS" "$OUT/native-galaxy-launch"
```

El PATH del SDK se limita al subshell de compilación. El empaquetador debe
usar el Python de Ubuntu con Pillow, no el Python del SDK. Si la compilación
ya terminó, verificar el hash y reutilizar el lanzador: no recompilarlo por
un error de importación del empaquetador.

La ruta del prefijo de seccomp debe corresponder al artefacto AArch64 ya
acreditado. Si la ruta no existe, detenerse y localizarlo; no enlazar contra
la biblioteca ARM32 ni sustituir la ABI. La verificación comprueba ELF ARM64,
lanzador estático, hashes de los archivos y los hashes fijados de Mali/ld.so.
El manifiesto del runtime local es una entrada de laboratorio, no una
firma de distribución. El ZIP de NG convencional sigue siendo construible
sin el overlay. NE no acepta el overlay.

```bash
cd "$REPO"
PYTHONPATH=addon/runtime:addon:tools "$HOST_PYTHON" -m unittest discover -s tests
"$HOST_PYTHON" tools/prepare-candidate.py ng --lab-root "$LAB" \
  --mame-build "$LAB/audit/mame-cores-yy0c_368" \
  --platform-build "$LAB/audit/platform-cores-vlssvg5o" \
  --disc-build "$LAB/audit/disc-cores-dqkpssaj" \
  --pce-build "$LAB/audit/pce-fast-tc_brynr" \
  --iconic-theme /home/ubuntu/Downloads/EmuELEC-Themes/iconic-es.zip \
  --native-runtime "$RUNTIME" \
  --native-runtime-manifest-sha256 "$(sha256sum "$RUNTIME/SHA256SUMS" | cut -d' ' -f1)" \
  --native-launcher "$OUT/native-galaxy-launch" \
  --native-launcher-sha256 "$(sha256sum "$OUT/native-galaxy-launch" | cut -d' ' -f1)"
```

## Validación física pendiente

Primero comprobar el ELF estático y el candidato completo. Después, en MASTER
NG, preparar únicamente el árbol local necesario (no duplicar gamefiles, ni
copiar saves de origen); instalar de forma controlada y ejecutar Galaxy.
Verificar entrada Ports, arranque, controles, FPS/frametime, memoria, salida,
persistencia, identidad de procesos y montajes protegidos y retorno a Kodi.
No desactivar controles de seguridad si una comprobación falla. La medición
de aperturas/lecturas y escritura para Cloud se realizará sobre el piloto
físico, sin modificar los ejecutables originales. NextOS se aborda por
separado con su contrato PREPARE/1 y proveedor gráfico real.
