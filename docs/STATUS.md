# Estado de EmuELEC masQelec

Rama de desarrollo `feature/r13-c13`. Base publicada de R19
`0c7bdcc711baf161a179ea9df20d4bd159864dcc`. ES
`3097bf6bcc08e25a24cc1f9067d9e04df801d96f`, Cloud 2.3.36.3
`8573d6ec654a8dafccc42694d0841948e010c6b3`, Gaming v1
`2ebff0c03f72b4db86480283e52c54ee202aa9da`. Contrato C13 fijado en Cloud
`417a4783399e2e0ae382eb1873e28a275ccbb92b`.

## R20 · PASS LAB de los cambios independientes

- NG y NE se empaquetan como `script.emuelec.masqelec`. En Juegos, «Iniciar EmuELEC»
  abre el catálogo de todos los USB seleccionados por UUID en Ajustes o detectados
  automáticamente. LOCAL permanece disponible internamente para compatibilidad.
- La raíz común de cada USB es `emulators/`, con `roms/<sistema>/`, `bios/`,
  `ports/` y `ports_scripts/`. Se conserva la carpeta de ROMs configurada
  como alternativa. Los ports usan el registro de ejecución verificada existente.
- La migración copia el perfil Kodi con activación atómica y conserva el original.
  Las partidas, metadatos personales y favoritos del runtime conservan su ubicación
  privada. Se mantienen los nombres de las unidades, los cgroups y el journal para
  preservar las puertas de Cloud y el rollback.
- Cinco pruebas nuevas y seis regresiones PASS. Solo se reenlazó el lanzador
  seccomp para el nuevo ID, con la política de cada arquitectura.
  [Receta de ensamblado](../lab/stage-r20.py).
- SHA-256 de `SHA256SUMS` NG
  `aa61c564eabedcf2d39b190d8321429606260de2801d79efb753bb91d4b5fe9d`.
  NE `74d0f8c395af8a0c16dbd06afcc3a49ad338b76ef8f0495c1318075efad93575`.
  Artefactos y pruebas en `audit/r20/` del laboratorio.

## R48 / R22 · PASS LAB del candidato NG

- Revisión Cloud 4 y clave R47 verificadas. Solo Advance Wars 2 usa la
  preparación local de 8 MiB en este piloto. Se comprobó el perfil
  RetroArch/mGBA y las dependencias directas contra la referencia NG.
- El supervisor consume el contrato de Cloud `024578c2ae33383a4105b01e2a3ed001e197f5c1`.
  Verifica el traspaso después de CONFIRMED y enlaza un archivo RO al
  DynamicUser. El recuperador precedente conserva la prueba de cierre
  para la retirada. Se reutilizan el seccomp, binarios y configuración de R20.
- 13 pruebas dirigidas, intercambio con el controlador Cloud y bind RO en
  VM PASS. Cloud acredita el canario aislado en MASTER NG. Evidencias
  EmuELEC en `audit/r22/` del laboratorio.
- Preflight MASTER NG PASS. ZIP y manifiesto de EmuELEC cotejados en el
  área de pruebas, instalación verificada por `TrustedTree` y cierre
  dinámico RetroArch/mGBA resuelto por el cargador ARM del firmware.
  Mando detectado, Kodi y Tvheadend en reposo durante la observación.
- **PARTIAL físico en MASTER NG.** Cloud R48 cedió la exclusividad.
  `388fa58` completó preparación local verificada, READY, CONFIRMED y
  ejecución RetroArch/mGBA. HDMI 1080p50, ALSA activo y mando abierto.
  Imagen y sonido percibidos, mando interactivo y guardado/relectura
  quedaron sin comprobación. Salida ordenada, Kodi recuperado,
  `RELEASED/NORMAL`, ocho montajes preservados y misma instancia
  de Tvheadend. Exclusividad devuelta. [Cierre en #8](https://github.com/masQelec/service.cloud.masqelec/issues/8#issuecomment-7845588469).
- **Segunda sesión física con mando.** El operador confirmó imagen y
  mando correctos. Detectó cortes de audio. El estado de RetroArch y
  la SRAM quedaron en el almacenamiento interno tras salir. La carga
  del estado sigue pendiente. Kodi recuperado, cgroups vacíos,
  `RELEASED/NORMAL`, reserva liberada y multimedia y Tvheadend
  preservados. [Cierre y devolución de exclusividad](https://github.com/masQelec/service.cloud.masqelec/issues/8#issuecomment-7846511298).
- **Diagnóstico R22 dirigido.** PASS LAB de escritura y recarga de
  SRAM y savestate en dos procesos del candidato exacto con una ROM
  sintética. El ensayo reproduce el rechazo del ajuste a 50 Hz.
  Los cortes físicos siguen sin causa confirmada y la restauración
  física queda pendiente. [Audio y partidas](R22-AUDIO-Y-PARTIDAS.md).

La [auditoría de consolidación](CONSOLIDATION.md) fija la política de
persistencia por procedencia y las pruebas pendientes en NG y NE.

## Consolidación · PASS LAB de identidad y lectura USB

- Los árboles `0.0.7~lab1` NG y NE declaran el nombre EmuELEC, icono
  256×256, fanart 1280×720 y changelog. Reutilizan los binarios de R20,
  36 catálogos nativos de EmulationStation y dos temas ligeros. Los
  valores iniciales conservan idioma y tema elegidos por el usuario.
- La proyección lee gamelists relativos, carátulas, logos y metadatos
  USB. Mantiene identidades por origen, UUID y ruta relativa. Un USB
  visto como RO por la unidad tiene aviso visible y ejecuta los núcleos
  Libretro compatibles en un workspace volátil, sin escribir partidas
  en el perfil interno. La escritura portátil en USB sigue pendiente.
- 19 pruebas dirigidas y regresiones PASS. Una VM sin red acreditó la
  ejecución de un fixture USB RO con metadatos y guardado volátil.
  Los dos árboles conservan
  la ABI y los binarios acreditados. Verificación estructural de
  manifiestos, temas y arte PASS. La interfaz real de ambos destinos
  requiere una nueva ventana autorizada.

## Consolidación · USB portátil en laboratorio

- `0.0.7~lab2` guarda partidas, estados, capturas y configuración
  particular en el USB propietario. VM offline PASS con dos DynamicUser
  y puntos de montaje distintos. Escritura directa en ROM y BIOS
  rechazada por el sandbox. R22 sigue PARTIAL.
- PASS LAB de traspaso de metadatos al gamelist USB con un fixture de la
  estructura nativa, incluidos favoritos, estadísticas y arte. Siguen
  pendientes las colecciones, el acceso a un proveedor de scraping y el
  contrato Cloud para selección desde el catálogo conjunto.
- Árboles y ZIP de desarrollo por ABI verificados. Véanse hashes,
  alcance y procedimiento de actualización en la
  [auditoría de consolidación](CONSOLIDATION.md).

## Consolidación · Cierre lab2 en laboratorio

- `0.0.7~lab2.1` proyecta colecciones USB de miembros estables al
  selector nativo. PASS LAB al cambiar el punto de montaje y al
  restablecer valores del editor en el gamelist USB.
- PASS LAB en VM para cancelación, desmontaje durante la transferencia
  y recuperación al reconectar. PASS LAB NG ↔ NE con SRAM y estado de
  la ROM sintética de mGBA. Una ROM de identidad distinta rechaza ese
  estado en ambas ABI.
- Se mantiene el aislamiento de red. Scraping con proveedor y admisión
  Cloud desde el catálogo conjunto siguen pendientes. El procedimiento
  de instalación y la prueba física dirigida están en el
  [cierre de lab2](LAB2-CIERRE.md).

## R23 · Inicio directo y transporte de scraping

- Inicio directo desde Juegos, comprobación automática de
  reproducción y PVR, preparación cancelable y USB automático, con
  wrapper de splash nativo en EmulationStation. PASS LAB para abandono
  antes de CONFIRM y para conservar Kodi ante una grabación activa.
- Scraper de EmulationStation enlazado para NG y NE con servicio Unix.
  PASS LAB de autorización, medios permitidos y fecha USB con fixtures.
  Quedan pendientes proveedor real, homologación Kodi y ACK del catálogo
  Cloud. [Candidatos y ventana dirigida](R23.md).

## R24 · Homologación en MASTER NG

- **PASS FÍSICO** de icono, fanart y ajustes contextuales, confirmado
  por Carlos. La instalación manual coincide con el manifiesto R23
  `4536c111…`. Kodi registró después la instalación mediante ZIP y
  los archivos coincidieron con el manifiesto.
- El primer arranque rechazó los permisos del directorio de
  unidades. Kodi había retirado también permisos de ejecución.
  [FIX1](R23-FIX1.md) cubre los dos hallazgos y prepara la ventana
  de actualización y arranque.
- Cloud entregó la exclusividad al terminar el escaneo de Kodi.
  R22 quedó aplazado por prioridad de FIX1. El proveedor de
  scraping carece de configuración local.
  [ACK R24](https://github.com/masQelec/service.cloud.masqelec/issues/8#issuecomment-7867307493).
- **PASS FÍSICO** de FIX1 para llegar desde Juegos al catálogo.
  **FAIL FÍSICO** de selección del juego USB y continuidad visual.
  [FIX2](R23-FIX2.md) restaura el enlace R15 y presenta el fondo
  al liberar el framebuffer.
- **PASS FÍSICO** de actualización FIX2, inicio desde Juegos y recuperación
  de Kodi. **FAIL FÍSICO** de continuidad visual y ejecución USB en FIX2.
  **PASS LAB** de la transición de ida y vuelta y del retorno al catálogo
  ante fallo del motor en FIX3. [Evidencias y candidatos](R24-FIX3.md).
- FIX3 en MASTER NG registró la selección USB y el código 1 del juego,
  seguido de regreso a EmulationStation y Kodi. Reproducido en el equipo
  `EACCES` al abrir la ROM GBA USB desde la identidad del frontend.
  `0.0.7~r24.2` prepara por el broker solo la ROM GBA admitida que dé
  ese error. La ejecución con el nuevo ZIP está pendiente del ACK físico.
  [Diagnóstico y candidatos](R24-USB-EACCES.md).

## Catálogo combinado

`0.0.7~r24.1` consume `gaming-mixed/1` en NG con Cloud `ee348cc`.
**PASS LAB** de vista autenticada fijada, combinación por plataforma,
dos reservas consecutivas y entrega RO al DynamicUser en VM. La
ejecución integrada se limita a GBA con `LOCAL_PREPARATION` de hasta
64 MiB. El montaje real, el juego desde el catálogo mixto y la
homologación Kodi quedan pendientes en MASTER NG. NE conserva su
catálogo USB. R22 utiliza su selección fija y mantiene pendiente la
prueba física dirigida. [Contrato y candidatos R24](R24-MIXED.md).

MASTER NG conserva FIX2 como instalación de desarrollo. R22 y R19
se conservan como artefactos acreditados.
En R19 pasaron físicamente Juegos, Ajustes, LOCAL, USB, persistencia
histórica, HDMI y Gaming v1. Recuperación R09 8/8.
[R19](../lab/stage-r19.py), `audit/r19/physical/RESULTS.md`.
