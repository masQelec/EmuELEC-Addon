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

La [auditoría de consolidación](CONSOLIDATION.md) fija la política de
persistencia por procedencia y las pruebas pendientes en NG y NE.

## Catálogo combinado

La navegación combinada conserva la admisión LOCAL/USB y la vista C13
autenticada. El piloto R22 utiliza una selección fija administrativa. La
entrega de la vista activa al catálogo combinado y su recarga segura
siguen pendientes. La identidad editorial usa biblioteca, plataforma e
ID estable. La ejecución USB usa UUID y ruta relativa validada.

R19 sigue instalado en NG como respaldo, con el addon efectivo
`cb5fb7380025cf1cf8e5078f299ae05c72575218`. Juegos, Ajustes, LOCAL, USB,
persistencia, HDMI y Gaming v1 pasaron físicamente. Recuperación R09 8/8.
[R19](../lab/stage-r19.py), `audit/r19/physical/RESULTS.md`.

La actualización física R20 requiere autorización, coordinación con Cloud y
sesión Gaming cerrada. Copiar el perfil con Kodi detenido mediante
`runtime/r20/migration.py /storage/.kodi/userdata/addon_data`, conservar el
perfil antiguo y respaldar las unidades. Restaurar los archivos de servicio
previos y volver al addon R19 si falla la comprobación de recuperación o USB.
