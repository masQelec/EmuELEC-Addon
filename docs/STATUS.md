# Estado de EmuELEC masQelec

La rama de trabajo es `feature/r13-c13`. El candidato R18-FIX4 fija
EmuELEC-Addon `3410486b26a69f4a50900fb29203fd5f69c5e673`,
EmulationStation `b8bab00f44b18f3ddc8681a71fc9f8cd5bd0d793` y
Cloud 2.3.36.3 `8573d6ec654a8dafccc42694d0841948e010c6b3`.
El contrato Gaming v1 sigue fijado a
`2ebff0c03f72b4db86480283e52c54ee202aa9da`.

| Área | Estado |
| --- | --- |
| C13 | Exportador MASTER y activación local CLIENT integrados en laboratorio. Recarga y cierre editorial gráficos pendientes. |
| LOCAL | PASS físico en NG para DynamicUser, catálogo, lanzamiento y juego de 2048 con mando Bluetooth. |
| Salida y partidas | La salida por mando no quedó acreditada. El temporizador recuperó Kodi y systemd escaló a SIGKILL al vencer el plazo de SIGTERM. Guardado y reapertura físicos pendientes. |
| USB | PASS LAB para catálogo y lectura con fixture. En NG, sysfs y udev ven el Kingston y su UUID. La comprobación de disco del sistema se detiene dentro del sandbox al quedar oculto el respaldo de `/flash`. |
| Libretro | Catálogo NG disponible. FCEUmm y PCSX quedan pendientes desde el catálogo del piloto FIX4. |
| Recuperación | Kodi, HDMI, montajes, journals y servicios verificados tras el rollback. R09 se mantiene en 5/8. |
| Kodi / R19 | Pendientes categoría Juegos, conexión de Settings al perfil del dispatcher y recorrido gráfico con el operador. |
| NE | Artefacto de laboratorio verificado. Validación física pendiente. |

La ventana física terminó con Cloud 2.3.36.1 y el addon previo
restaurados. R18-FIX4 permanece congelado para un próximo piloto
expresamente autorizado. [Reproducción y evidencias](R18-REPRODUCTION.md).

## Revisión del modo Gaming nativo

R09 conserva la ejecución nativa exclusiva con Kodi detenido. La
revisión distingue el coste a medir de los fallos de integración
en USB y salida de RetroArch. El protocolo de comparación mantiene
grabaciones, servicios y montajes. [Arquitectura y mediciones](NATIVE-GAMING.md).

## R18-FIX5

- PASS LAB del traspaso USB con `LoadCredential` y de la
  configuración de salida normal de RetroArch. Candidatos congelados
  sobre FIX4. El modo ordinario conserva el recuperador y carece del
  plazo externo del piloto.
- NG: `232dfec77f89e48b94a2375049c2d56d7b4a466e7705d8233fa266de339befad`.
  NE: `a5eabd1d57561caf8c3e5995798e0146255657e62a7c4d989a977ba3c3db5534`.
  [Receta FIX5](../lab/stage-fix5.py).
- Pendientes salida y partidas físicas, Kingston en sandbox, R09
  5/8 y recorrido gráfico R19. [Protocolo de medición](NATIVE-GAMING.md).

### Piloto NG de FIX5

- FCEUmm y PCSX arrancaron desde el catálogo LOCAL y volvieron a
  EmulationStation. FCEUmm tuvo imagen, cruceta, audio y salida con L3 + R3
  confirmados. PCSX escribió una tarjeta local de 128 KiB. Quedan por
  acreditar la reapertura y las salidas de PCSX, 2048 y EmulationStation.
- Kingston pasó lectura de una ROM propia en una sonda NG con
  DynamicUser, credencial de discos y restricciones systemd del
  runtime. Siguen pendientes la partida y la reconexión en una sesión
  Gaming USB. 2048 conserva la evidencia física de FIX4.
- El frontend terminó con estado 11. Kodi y HDMI se recuperaron,
  Gaming v1 quedó en RELEASED/NORMAL y se restauraron ambos addons.
  Multimedia y servicios se conservaron. R09 sigue en 5/8 y R19 espera
  el cierre del bloque A.
- La muestra inicial de Kodi registró 2902068 KiB disponibles y la
  mediana con ES fue 3253168 KiB. El PSS del frontend fue 47653 KiB
  en ES, 46756 KiB con FCEUmm y 62740 KiB con PCSX. Observaciones de
  una ventana física. Evidencias externas en
  `audit/r18-fix5/physical/RESULTS.md` del laboratorio.

### Salida nativa posterior al piloto

- ES `3097bf6bcc08e25a24cc1f9067d9e04df801d96f` corrige un fallo
  reproducible al abrir una tubería y ofrece «Volver a Kodi» con
  confirmación en el modo KodiELEC. El lanzador registra y conserva el
  código de fallo. La traza física carece de pila para confirmar el
  origen exacto del estado 11.
- Tres pruebas dirigidas PASS. NG y NE relinkados con solo dos unidades
  de ES recompiladas. Manifiestos congelados sobre FIX5.
  [Receta y referencias](R18-REPRODUCTION.md#candidato-de-salida).
- La prueba física de salida, USB y reapertura de partidas requiere una
  nueva autorización. R09 sigue en 5/8. R19 partirá del punto de entrada
  y Settings existentes cuando cierre el bloque A.

### Cierre físico NG de la ventana R18

Dos salidas ordenadas mediante «Volver a Kodi». Kingston detectado
por el mismo UUID tras reconectar, ROM con SHA-256 idéntico y carga
de la partida local confirmada por el operador. El kernel recuperó
el journal ext4 al remontar. El código 11 no reapareció. Rollback
de ambos addons y exclusividad Cloud devuelta.

El recuperador confirmó RELEASED/NORMAL fuera del supervisor. El
primer intento de RELEASE se rechazó porque Cloud exige que el
cgroup del supervisor esté vacío. R09 sigue en 5/8. R19 empieza en
laboratorio con este requisito de cierre y el acceso desde Juegos.
Detalle en `audit/r18-exit/physical/RESULTS.md`.

## R19 · Juegos y Ajustes

PASS físico NG de Juegos y Ajustes con mando. LOCAL abre y juega con
el Kingston retirado. USB conserva la partida local y se expulsa desde
KodiELEC Settings. Ambos ciclos normales terminan en RELEASED/NORMAL
automático y restauran Kodi y HDMI sin reinicio.

NG queda como instalación de desarrollo, con respaldos y Cloud
2.3.36.3 `8573d6ec654a8dafccc42694d0841948e010c6b3`. Código efectivo del
addon `cb5fb7380025cf1cf8e5078f299ae05c72575218`. ES
`3097bf6bcc08e25a24cc1f9067d9e04df801d96f`.

- NG: `867180c63ef2fbd60c3facffe82504ae7485d4ecaa69a161a5e7c707473326ca`.
- NE: `ae8c8bffec9769a5343666e2cf55175b1dab38b3f4bd0946d6c685a0e2cd821d`.
- R09 8/8 físico. RetroArch devolvió 1 en inicialización, 124 en
  timeout y 137 con SIGKILL autorizado. Recuperación independiente,
  HDMI y RELEASE confirmados entre casos. El gate protegió el
  escaneo de Kodi hasta que terminó.
- Instalación de desarrollo conservada en NG con respaldos y
  exclusividad devuelta a Cloud. Siguiente fase: catálogo gráfico
  C13 MASTER/CLIENT y después ejecución remota cuando Cloud acredite
  la autorización correspondiente.

[Receta de R19](../lab/stage-r19.py). Evidencias en
`audit/r19/physical/RESULTS.md` del laboratorio.
