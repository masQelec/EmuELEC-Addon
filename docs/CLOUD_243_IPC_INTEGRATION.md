# EmuELEC ↔ Cloud 2.3.43 — IPC persistente

Contrato verificado: [Cloud issue #8, acuerdo implementado](https://github.com/masQelec/service.cloud.masqelec/issues/8#issuecomment-7928357203), commit Cloud `119dba930471c457e681e7d2763e3ec8a782722a`.

**Estado:** consumidor EmuELEC integrado en el código. Cloud 2.3.43 aún no está empaquetado ni homologado físicamente; no afirmar rendimiento o estabilidad NG/NE hasta probar ambos firmwares.

## Transporte normal
- Solo backend Cloud 2.3.43 o posterior. El socket exige root:root, 0700 directorio, 0600 socket, peer UID 0 y negociación `transport/1` válida.
- Dos sockets persistentes independientes, `CONTROL` para Gaming v1 / Mixed preparar, entregar, acoplar, liberar y navegación RESOLVE; `BULK` para catálogo e imágenes.
- Framing uint32 big-endian + JSON UTF-8. 16 KiB petición, 8 KiB petición nativa, 64 KiB control y 32 MiB bulk. No exponer socket a EmulationStation, emuladores o usuarios DynamicUser.
- Reconexión tras inactividad y errores **solo con peticiones de lectura**. Mutaciones inciertas requieren journal de boot, sesión y reserva y reconciliación; no reenvío automático ni cambio de transporte.
- `OPEN` fija biblioteca y generación. Se elimina RESOLVE anterior a PREPARE únicamente con `prepare-resolves-direct`, `REMOTE_READ` y coincidencia exacta de generación y biblioteca. HANDOFF / ATTACH / RELEASE conservan sus fases y comprobaciones de recurso.

## LOCAL/USB
- La caída de Internet por sí sola no deshabilita el socket ni la admisión LOCAL/USB.
- Si IPC está inaccesible **antes** de crear una nueva sesión, se acepta como excepción la CLI existente *solo* para admisión Gaming v1 LOCAL/USB. No se usa para CLOUD, mixed, Navigation, ni para repetir una operación incierta.
- Recuperación de sesiones ya iniciadas: **solo IPC**. Si falta, conservar journal y restaurar Kodi sin inventar prueba de liberación.

## Servicios y publicación
No se crea daemon, servicio systemd, rclone ni intérprete adicional por petición. Se conserva el supervisor actual, los montajes RO y el journal; C13 editorial mantiene inbox/ACK y usa Navigation por socket.

`addon/runtime/gaming_ipc.py` implementa la pasarela. `tests/test_gaming_ipc.py` cubre negociación, doble conexión, encuadre, límites, identidad root, BULK no bloqueante, rechazo de versión antigua, reconexión de lectura y ausencia de replay de mutación.

Pruebas dirigidas del transporte con servidor Unix simulado: **11/11 PASS en entorno de desarrollo root**. No equivalen a ejecución en MASTER NG ni validación del paquete.

## Comprobaciones antes de instalar candidato
1. Cloud publica `addon.xml` 2.3.43 con backend systemd autónomo y socket realmente disponible.
2. En Ubuntu: `python3 -m unittest discover -s tests -p test_gaming_ipc.py -v` (pruebas AF_UNIX se omiten sin root); para el servidor real de prueba: `sudo python3 -m unittest discover -s tests -p test_gaming_ipc.py -v`.
3. Ejecutar batería de pruebas de EmuELEC y crear ZIP NG desde HEAD con `tools/prepare-candidate.py`. Verificar `BUILD_COMPLETE=1`, manifiesto y SHA-256.
4. En MASTER NG: verificar socket/UID/version/capabilities/role, arranque LOCAL y USB sin Internet, arranque Cloud caliente/frío, dos juegos seguidos, guardados, fallo de red, caída del backend durante PREPARE, restauración de Kodi y permanencia de TVH/rclone.
5. Validar NE por separado. Medir tiempos desde selección hasta primer fotograma; no extrapolar latencias de pruebas simuladas.

**No desplegar EmuELEC IPC como candidato funcional GamingCloud sobre Cloud 2.3.42.**
