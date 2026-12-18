# Modo Gaming nativo en KodiELEC

R09 detiene Kodi mediante systemd, verifica que su cgroup se vacía
y entrega CPU, Mali, audio, HDMI, mandos y montajes del propio
KodiELEC a EmulationStation y al motor. El frontend cierra su
proceso al entregar el juego y vuelve al terminar. El supervisor
y el recuperador se ejecutan fuera del árbol de juego. La VM se
usó para verificar DynamicUser en laboratorio.

## Aislamiento y coste que queda por medir

| Control | Función en R09 | Impacto observado |
| --- | --- | --- |
| DynamicUser y StateDirectory | Separa identidad y datos privados del runtime. El bind conserva partidas localmente. | FIX4 resolvió el alias gestionado por systemd. Pendiente medir el coste de preparar el servicio y el estado. |
| Seccomp y control de dispositivos | Restringen llamadas y acceso a dispositivos sin interponer emulación. | El canario y el juego físico 2048 pasaron. Falta comparar tiempo de inicio y CPU con cargas representativas. |
| Namespaces de red y montajes | Restringen accesos a red, firmware y credenciales. Mantienen los dispositivos aprobados dentro del perfil. | La ocultación de `/flash` impidió identificar el disco de firmware desde el sandbox. Es una incompatibilidad del detector, que puede recibir la identidad del host por la vía propia de systemd. |
| Cgroups y recuperador | Permiten cotejar hijos, delimitar terminación y restaurar Kodi desde fuera de la sesión. | R18 verificó la restauración. El límite de 480 s del piloto provocó fin de sesión y escalado automático de systemd tras agotar SIGTERM. |
| Rutas verificadas | Protegen el código de confianza y la contención del perfil y de las ROMs. | La comprobación de rutas sigue siendo una condición de admisión. Su coste se incluye en la latencia de arranque. |

Conservar Tvheadend, grabaciones, recuperación, rclone y los montajes
necesarios, audio, BlueZ, SSH y la conectividad requerida. Cloud debe
coordinar los trabajos aplazables mediante Gaming v1. VNC ligado a
Kodi y otros servicios opcionales pueden perder su razón de uso en
Gaming. Cualquier pausa adicional requiere comprobar dependencias,
coste medido y restauración previa al cambio. Un proceso suspendido
sigue reteniendo su memoria.

## Comparativa reproducible

Usar una única ventana autorizada con el mismo firmware, boot ID,
temperatura inicial, perfil de frecuencias, HDMI, mando, ROM y
transportes. Anotar caché fría y caliente y conservar la actividad
PVR y multimedia equivalente. Capturar tres tramos comparables de
60 s en Kodi inactivo, EmulationStation, una escena fija en el motor
y Kodi restaurado. Repetir transiciones limpias para medir los
tiempos y publicar mediana y rango cuando haya varias muestras.

- **RAM y procesos.** Registrar `MemAvailable`, PSS/RSS por PID y por
  cgroup, inventario de procesos y dueños de descriptores Mali y ALSA.
  Comparar Kodi detenido con la misma muestra de servicios activos.
- **CPU y frecuencias.** Medir deltas de CPU por proceso y cgroup y
  ocupación total. Muestrear las políticas CPU y la frecuencia GPU
  cuando el driver exponga contadores verificables.
- **Temperatura y almacenamiento.** Registrar SoC, DDR y limitación
  térmica. Medir deltas de E/S por dispositivo y proceso, separando
  LOCAL, USB y GamingCloud autorizado. Conservar actividad de grabación.
- **FPS y latencia.** Capturar duración de frame p50/p95/p99, FPS
  presentados, transición desde la selección hasta la primera
  imagen y desde la salida hasta Kodi. Medir latencia del mando
  con observación externa y la pantalla a la misma frecuencia.

Se espera liberar la memoria ocupada por Kodi y la del frontend
mientras corre el motor. La magnitud queda pendiente. R09 observó
aproximadamente 37 MiB PSS retenidos por un frontend residente y
27 MiB por RetroArch en aquel escenario. No constituyen una
estimación de ahorro de FIX5. Verificar cada fase en el dispositivo.

## FIX5 y continuación

El ciclo normal usa salida ordenada de RetroArch y recuperación
del supervisor. La ventana física puede tener un límite externo,
documentado como plazo de intervención. Las sesiones ordinarias
del dispatcher carecen de ese límite. Se mantienen los plazos de
operaciones acotadas y la recuperación independiente. R19 comprobará
navegación en Juegos, Settings y lanzamiento desde Kodi después de
acreditar una salida limpia.

### Resultado de laboratorio FIX5

En sesiones USB, el supervisor conserva la identidad de los discos
de firmware y datos mientras puede ver los dos montajes del sistema.
systemd entrega esa información de solo lectura al proceso del juego.
El detector exige el arranque vigente, revalida el disco en sysfs y
comprueba que el almacenamiento visible pertenece al conjunto de
discos protegidos. El montaje, UUID y rutas de las ROMs se siguen
resolviendo en la unidad aislada. El arranque LOCAL carece de esta
dependencia.

En FIX5, RetroArch cargaba las rutas de partidas internas del piloto.
La [política vigente](CONSOLIDATION.md#política-de-persistencia) asigna
el destino definitivo según la biblioteca propietaria. Start + Select
abre su menú y L3 + R3 solicita
la salida normal en mandos compatibles. El proceso termina mediante el
ciclo de RetroArch, lo que permite guardar y que el dispatcher vuelva
a EmulationStation. Queda por comprobar ambos gestos y la reapertura
de partidas en el NG. Los temporizadores de los ensayos físicos
deben usarse como tope de esa intervención, con margen para comentar
el resultado antes de que venza.

Las pruebas de laboratorio comprobaron el traspaso de la credencial
USB, los catálogos, el rechazo de pruebas de otro arranque y el
archivo de configuración RetroArch. La VM con systemd real y
DynamicUser completó el ciclo USB de lectura, guardado y retorno con
fixtures. Quedan pendientes el Kingston real, la salida con mando y
los ensayos R09 para alcanzar 7/8 sin SIGKILL.
