# R22-B6-A — homologación física local de Galaxy (NG)

Cloud aprueba el piloto **local** de 1.0.21. La prueba remota queda condicionada
a los resultados de esta fase y su coordinación con Cloud; no implementa IPC
native-ports/1. La documentación y el observador no cambian el ZIP ni el runtime.

## Preparación

1. Compilar y empaquetar el candidato mediante [R22-GALAXY-LOCAL.md](R22-GALAXY-LOCAL.md)
   en Ubuntu. Registrar commit, SHA256 del ZIP y del lanzador ARM64. Repetir
   las pruebas allí; no instalar un candidato que falla.
2. En MASTER NG preservar la instalación anterior para rollback, las partidas
   originales y el historial de recuperación. Confirmar espacio suficiente y
   que no hay reproducción/grabación en curso. No modificar firmware,
   dispositivos, políticas de aislamiento, relojes, HDMI, Cloud o VFS.
3. Preparar en un árbol local dedicado únicamente galaxy.aarch64, gamedata y
   embedded, variante RMGE01-r0-s1. La ruta que acepta el supervisor es
   /storage/roms/ports/smg. Si ya existe, inspeccionarla antes de copiar:
   no reemplazarla ni cambiar permisos de contenido personal. Verificar los
   datos contra el inventario R22-B3 ya generado y el ejecutable contra el
   SHA256 fijado por el registro. No copiar gamefiles, saves ni shadercache
   del original. El candidato gestionará su estado privado por variante.
4. Instalar el ZIP NG acordado, verificar su integridad y comprobar que el
   supervisor ofrece Galaxy en Ports. Si no aparece, recoger el journal
   y corregir la causa, sin abrir el sandbox.

## Tres rondas

Antes y después de **cada** ronda, con Kodi activo y fuera de EmuELEC,
capturar las identidades de procesos y los ocho montajes RO. Estado de
Kodi: debe regresar a activo y responder, no se exige conservar su PID,
porque la transición gráfica normal lo detiene/arranca. Backend Cloud,
rclone y Tvheadend sí deben conservar PID y tiempo de nacimiento (mismo
boot); conservar también ID de montaje, dispositivo, raíz, opciones,
filesystem y source. NRestarts de Cloud no debe aumentar. La salida del
observador no sustituye la comprobación visual de Kodi.

En todas las rondas usar misma configuración gráfica efectiva, resolución,
frecuencia HDMI, variante, escena, ruta y duración. Registrar las tres
ejecuciones individuales y la mediana. Medir por cronómetro externo o
captura de vídeo: selección -> primer fotograma válido -> menú interactivo
-> escenario jugable y vuelta a Kodi. El log de handoff y la detección de
mapeo ELF son marcas técnicas, no fotogramas. No atribuir el refresco del
televisor a los FPS del juego.

Conservar el estado de shaders entre rondas, anotando si se había usado
antes y si creció. No limpiar caché del SO, ni caché VFS, ni shaders ni
partidas. Denominar la ronda 1 **primera observada**, no fría garantizada.
Usar un estado de partida de prueba equivalente (sin borrar partidas
previas), registrar si la introducción/carga difiere y no comparar escenas
distintas como si fueran idénticas. Si no se puede repetir la misma escena,
reportar la limitación.

## Observador de solo lectura (Ubuntu -> MASTER NG)

Reutiliza el muestreador físico de N64 con opción Galaxy. No añade servicios
ni instala herramientas al dispositivo. Los JSONL se escriben solo en Ubuntu.
Ejecutar independientemente para N=1,2,3; no automatiza las pulsaciones del
mando ni lanza el juego. Cada subcomando se ejecuta en su momento.

```bash
cd /home/ubuntu/GitHub/EmuELEC-Addon
MASTER=root@192.168.1.113
# Seleccionar 1, 2 o 3. Crear una carpeta única una vez por sesión completa.
N=1
RESULTS=$(mktemp -d "$HOME/galaxy-r22-a.XXXXXX")
set -o pipefail
ssh "$MASTER" 'python3 -B - --snapshot' \
    < tools/sample-n64.py | tee "$RESULTS/before-$N.jsonl"
# Abrir EmuELEC, entrar en Ports. Antes de seleccionar Galaxy:
ssh "$MASTER" "python3 -B - --galaxy --label local-$N --wait 120 --seconds 120" \
    < tools/sample-n64.py | tee "$RESULTS/local-$N.jsonl"
# Durante la espera, seleccionar Galaxy; mantenerlo activo durante la
# ventana de medida, anotar fotograma/menú/escena. Tras complete, salir
# limpiamente de Galaxy y volver a Kodi. Luego:
ssh "$MASTER" 'python3 -B - --snapshot' \
    < tools/sample-n64.py | tee "$RESULTS/after-$N.jsonl"
ssh "$MASTER" 'journalctl -b -u masqelec-retro-game.service -n 100 --no-pager; journalctl -b -u masqelec-retro-supervisor.service -n 100 --no-pager' \
    > "$RESULTS/journal-$N.log"
```

Antes de rondas 2 y 3 cambiar N sin crear una carpeta nueva. No sobrescribir
las evidencias de una ronda anterior si hay que repetir por una incidencia.

El observador comprueba cgroup, mapeo de Galaxy, inode real del ELF dentro del
namespace, PID/start y SHA256 del binario acreditado. Hashea al terminar la
ventana de medida para no añadir I/O al inicio medido. El evento mapped
marca la observación de un mapeo, con granularidad de sondeo de 250 ms, no el
inicio exacto del juego. El evento complete exige ventana completa e identidad
verificada. Si el mapeo no aparece o el proceso termina antes, se devuelve
incomplete: investigar, no reetiquetar como éxito. No es un watchdog ni
mata procesos.

El muestreo recoge CPU de juego en porcentaje de un núcleo, RSS, iowait global,
contadores /proc/PID/io, tráfico por interfaz global y sensores disponibles.
Los contadores syscr/rchar no son aperturas ni bytes físicos por archivo;
read_bytes no acredita tráfico FUSE. Los contadores de red no se atribuyen
exclusivamente a Galaxy. La cobertura de intervalos se registra; valores
no disponibles no se sustituyen por cero. No hay medición directa de fps,
frametime o audio desde procfs.

Para el perfil de accesos por archivo, realizar una ronda separada después de
las tres rondas, con observabilidad acreditada que no requiera desactivar ni
ampliar las protecciones. Si no hay trazador compatible con el proceso ARM64
en el host, declararlo pendiente; no inyectar LD_PRELOAD o relajar seccomp.
No usar esa ronda para los tiempos comparativos.

## Entregable a Cloud

Para cada ronda: SHA256, modo HDMI/resolución/configuración, observaciones de
estado de shaders y cachés (SO desconocida salvo evidencia), marcas visuales,
JSONL, audio/vídeo/controles, retorno a Kodi y comparación de recursos
protegidos. Mediana de tiempos y rendimiento sobre rondas comparables; si
alguna queda incompleta, reportar el motivo y no calcular una mediana de tres
con datos inventados. Adjuntar perfil por archivo cuando se mida.
No pasar a B hasta registrar los resultados y coordinar el acceso remoto
con Cloud. No desplegar en CLIENTES.
