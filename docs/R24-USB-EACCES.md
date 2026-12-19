# R24 · Permiso de lectura de la ROM USB en MASTER NG

Boot `d676a2ca-a6e0-4d66-be20-48e51644c9a5`, addon instalado
`0.0.7~r23.3`. El journal observó `A6 ES_EXIT`, `R15 GAME_START`,
`R15 GAME_FAILED status=1` y un nuevo `A6 ES_START`. El marcador
pasó al dispatcher y se consumió. En FIX3, R15 ejecuta USB en el
cgroup del frontend. La unidad separada corresponde a Gaming Mixed.
El cargador ARM del dispositivo resolvió las dependencias de RetroArch
y mGBA.

La única ROM GBA de la biblioteca detectada tenía 8 MiB y era
`root:root` con modo `0600`. Sus directorios eran transitables
(`0755`). La apertura real en el dispositivo con UID/GID del frontend
y sus grupos suplementarios devolvió `EACCES (Permission denied)`.
Durante FIX3 se constató el código de salida. El propio motor no
emitió un diagnóstico utilizable en el journal.

La recuperación de FIX3 registró `COMPLETED` y `CLOUD_RETIRED`.
Kodi y Tvheadend estaban activos al verificar. Gaming v1 devolvió
`NORMAL` y la sesión anterior constaba retirada. Los tres cgroups
de EmuELEC estaban vacíos. [Coordinación Cloud](https://github.com/masQelec/service.cloud.masqelec/issues/8#issuecomment-7874486345).

La corrección conserva los permisos originales. R15 abre normalmente
las ROM legibles. Ante un fallo de permisos en GBA, solicita solo la
entrada del catálogo admitido al broker USB existente. El broker
comprueba el montaje, la identidad y el estado del archivo regular.
El frontend verifica la transferencia y usa el archivo temporal de
la sesión. El archivo temporal queda fuera del archivo de guardado y
se retira al terminar. El fallback admite GBA de hasta 64 MiB.

Artefactos en `audit/r24-usb-eacces-candidates.TTfUtIjv/`.
La instalación de `0.0.7~r24.2`, el arranque, el mando y el guardado
están pendientes de comprobación en MASTER NG tras recibir
exclusividad. Esta intervención conserva el Cloud efectivo R48.

| ABI | SHA-256 de `SHA256SUMS` | SHA-256 del ZIP |
|---|---|---|
| NG | `5360c7b2b92ccff4794d1639f806432939deb279ac69aad51fab01317d3c3baf` | `93d83256d348049b0bf402d34aa2647a7bf7f308b25bfcf13d895ce760ed7f34` |
| NE | `e56368034f22c4ea7c17a3238a70cade641cb36cf6b77541b895a802937ed63f` | `0e7dbd386b8a1722728cf9fe97c5b9aba5d8d0b87d7c6a39836222ebfaa02d8e` |
