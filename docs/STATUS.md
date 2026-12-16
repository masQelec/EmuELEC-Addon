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

## Catálogo combinado y piloto

La propuesta recibida de Cloud mantiene la admisión Gaming v1 para LOCAL/USB
y la vista local C13 autenticada para navegación. El dispatcher ya compone la
vista con una entrada C13 de prueba y bloquea su ejecución con
`CLOUD_RESOURCE_UNVERIFIED`. Queda pendiente integrar la entrega autenticada
de la vista activa al runtime, fijar la generación a la sesión y comprobar la
recarga segura. Identidad editorial por biblioteca, plataforma e ID estable.
Identidad de ejecución USB por UUID y ruta relativa validada.

R19 sigue instalado en NG como respaldo, con el addon efectivo
`cb5fb7380025cf1cf8e5078f299ae05c72575218`. Juegos, Ajustes, LOCAL, USB,
persistencia, HDMI y Gaming v1 pasaron físicamente. Recuperación R09 8/8.
[R19](../lab/stage-r19.py), `audit/r19/physical/RESULTS.md`.

La actualización física R20 requiere autorización, coordinación con Cloud y
sesión Gaming cerrada. Copiar el perfil con Kodi detenido mediante
`runtime/r20/migration.py /storage/.kodi/userdata/addon_data`, conservar el
perfil antiguo y respaldar las unidades. Restaurar los archivos de servicio
previos y volver al addon R19 si falla la comprobación de recuperación o USB.
