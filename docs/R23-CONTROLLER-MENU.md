# R23 — control y confirmación de salida (EmuELEC 1.0.26)

> Documento histórico de 1.0.26. La implementación 255 y apertura del menú rápido descrita
> abajo fue retirada tras la incidencia física. El nuevo adaptador es independiente del menú
> RetroArch; véase [Estado actual](STATUS.md). No reutilizar el binario anterior ni instalar
> un paquete 1.0.26/1.0.27 como solución al bloqueo.

Estado: implementación del candidato, sin homologación física. Se reutilizan
los cambios R23 de transición Kodi/ES ya incorporados en 1.0.25.

El botón Hotkey definido en la configuración de mandos de EmulationStation
se traduce a GUIDE de SDL2 por GUID. No se presupone que PS sea el mismo
índice físico para todos los modelos. El mando aportado tiene GUIDE físico
10. Se usa una traducción explícita de los controles ES a posiciones SDL
(sur/este/norte/oeste, cruceta y ejes); no se inventan entradas ausentes.
Si la configuración es incompleta, ambigua, compartida con un botón de juego
o no se puede leer con seguridad, se conserva la base de mandos SDL.
En RetroArch queda Start+Select como alternativa para abrir el menú, no
para salir. Galaxy conserva GUIDE y no tiene esa alternativa acreditada.
Un mando sin botón dedicado necesita todavía una política común de pulsación
larga/combinación; no se convierten Select ni Start en salidas accidentales.

RetroArch: parche sobre el pin 850cc561, reconoce el identificador reservado
255 exclusivamente como GUIDE lógico en SDL2 (jamás como botón crudo), abre
el menú rápido, pausa el núcleo y elimina el antiguo L3+R3 de salida directa.
El cierre pide confirmación explícita: Aceptar sale, Atrás cancela; ambos
botones tienen que liberarse antes de confirmar. Las opciones de guardar y
cargar estado dependen de la capacidad del núcleo. Se conservan ajustes de
núcleo y controles. No se modifica la gestión de partidas.

Galaxy: el adaptador pasa el mismo mapa SDL al motor acreditado, sin cambiar
el ejecutable ni el contenido. Su menú nativo ya confirma la salida. El
parche independiente galaxy-menu-r23.patch mejora los textos y tamaño del
menú, pero **no se aplica al binario ya homologado de Galaxy**. La compilación
del port y acreditación de su nuevo SHA256 y compatibilidad quedan pendientes.
Otros motores autónomos no implementan todavía un contrato de menú común.
No se afirma unificación visual universal ni homologación física de R23.

## Compilación NG en Ubuntu

El productor exige un recibo nuevo de RetroArch y del frontend R23. Verifica
ABI, SHA256, identidad del parche y continuidad de DT_NEEDED contra la
base acreditada. El runtime de Galaxy también necesita launcher recompilado.
Se usa una carpeta de auditoría nueva, sin sobrescribir precedentes.

```bash
(
set -euo pipefail
REPO=/home/ubuntu/GitHub/EmuELEC-Addon
LAB=/home/ubuntu/GitHub/emuelec-lab
cd "$REPO"
git pull --ff-only origin master
test -z "$(git status --porcelain)"
PYTHONPATH=addon/runtime:addon:tools /usr/bin/python3 -m unittest discover -s tests
STAGE=$(mktemp -d "$LAB/audit/r23-build.XXXXXXXX")
"$REPO/tools/build-retroarch-r23.sh" ng "$LAB" "$STAGE/retroarch-ng"
(
  cd "$LAB"
  lab="$LAB"
  source scripts/cross-env.sh ne
  export R18_SECCOMP_PREFIX="$LAB/build/r09-a2c-ne/build-EGBMHn/stage/usr"
  export NATIVE_PRIVATE_LIB="$LAB/build/r12-glibc-Mvd74a/sysroot/usr/lib64"
  "$REPO/tools/build-native-launcher.sh" "$STAGE/native-galaxy-launch"
)
RUNTIME="$LAB/build/r12-runtime-jplgNP"
(cd "$RUNTIME" && sha256sum -c SHA256SUMS)
cd "$REPO"
/usr/bin/python3 tools/prepare-candidate.py ng --lab-root "$LAB" \
  --runtime "$LAB/audit/r24-usb-eacces-candidates.TTfUtIjv/ng/script.emuelec.masqelec" \
  --retroarch-build "$STAGE/retroarch-ng" --build-frontend \
  --mame-build "$LAB/audit/mame-cores-yy0c_368" \
  --platform-build "$LAB/audit/platform-cores-vlssvg5o" \
  --disc-build "$LAB/audit/disc-cores-dqkpssaj" \
  --pce-build "$LAB/audit/pce-fast-tc_brynr" \
  --iconic-theme /home/ubuntu/Downloads/EmuELEC-Themes/iconic-es.zip \
  --native-runtime "$RUNTIME" \
  --native-runtime-manifest-sha256 "$(sha256sum "$RUNTIME/SHA256SUMS" | cut -d' ' -f1)" \
  --native-launcher "$STAGE/native-galaxy-launch" \
  --native-launcher-sha256 "$(sha256sum "$STAGE/native-galaxy-launch" | cut -d' ' -f1)"
echo R23_NG_BUILD=PASS
)
```

Si alguna ruta acreditada cambió, localizarla antes de compilar; no forzar
un recibo ni sustituir bibliotecas. El argumento de tema debe apuntar al
mismo ZIP Iconic de los candidatos anteriores. No se reinstala ni se
transfiere automáticamente.

## Gate físico

1. Kodi → progreso → fanart → ES sin que reaparezca Kodi.
2. En un juego RetroArch y uno N64, Hotkey abre menú; volver al juego,
   guardar/cargar si se admite; L3+R3 no termina el juego.
3. Salir del juego → cancelar conserva el juego; repetir y confirmar termina
   normalmente, muestra transición y vuelve a ES.
4. Galaxy USB: mismo Hotkey, audio y español conservados; probar las acciones
   de juego, cancelar Salir y confirmar después. Verificar archivo personal USB.
5. En ES, confirmar volver a Kodi: cerrar los menús y mostrar fanart
   inmediatamente. No modificar procesos, servicios ni montajes protegidos.

La próxima fase de Galaxy Cloud depende de este gate y autorización Cloud
para la proyección remota. No se cambia RC18, no se activa native-ports/1,
no se modifica firmware y no se autoriza el rollout de clientes.
