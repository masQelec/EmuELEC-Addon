# R19-C — EmuELEC 1.0.15 / Cloud 2.3.43 RC17

Fecha: 25/12/2026. Base EmuELEC: 4843e52f030d9a66d482d836657972eb20535b42.
Cloud RC16 comunicado por el mantenedor: 71e803226f64b998de9d161d9b25a60d2ace7236.
La versión 1.0.14 instalada en MASTER NG queda bloqueada por una reserva USB
mixta de un boot previo; no se ha modificado el dispositivo ni su diario.

## Contrato de recuperación histórica

Solo ante una reserva histórica, el supervisor negocia
`gaming-mixed/1 capabilities extensions=["historical-recovery/1"]` por el IPC
persistente existente. Si la respuesta no acredita explícitamente la extensión,
no se envía ninguna mutación. RC16 permanece bloqueado de forma segura.
La apertura ordinaria, las capabilities de direct-content/1 y los motores
autorizados no cambian.

Una respuesta `RECOVERED` es válida solo con los cuatro UUID exactos, modo
NORMAL y los cinco recursos Cloud en ABSENT: mixed_reservation, mixed_view,
technical_pins, editorial_pins, projection. El supervisor comprueba Kodi y
cgroups Gaming antes y después; comprueba el traspaso local, sin montajes
activos, antes de retirar conjuntamente cloud_session y mixed_reservation en
el diario. No se abre otra sesión, no se aceptan respuestas normales de
release/reconcile como pruebas históricas, no se borran ROM, BIOS, objetos
compartidos ni partidas. La operación puede repetirse con los mismos UUID.
Los intentos históricos tienen contador independiente de los arranques Kodi.

## Reintentos y actualización

El temporizador existente sigue siendo de arranque único. El servicio
boot-recovery reintenta cada 120 s al obtener código 75 (recuperación histórica
pendiente o lock ocupado). Los códigos ordinarios 1 y 2 no se reintentan por
esta regla. La migración del servicio solo acepta los bytes conocidos de 1.0.14
y exige el equipo inactivo, sin transacción de recuperación pendiente. No toca
ninguna unidad Cloud/Kodi/PVR. En el MASTER ya bloqueado, una vez instalados
ambos candidatos y validada la disponibilidad de RC17, el primer intento se
puede ejecutar mediante la unidad de recuperación existente; alternativamente
el lanzamiento reintenta antes de admitir una sesión. El primer arranque
posterior a la recuperación migra la unidad para futuros boots.
No se debe eliminar state.json. Si se restaura 1.0.14 tras migrar la unidad,
también debe restaurarse su unidad anterior exacta (solo tras comprobar que
no hay sesión/recovery pendiente). Los UI de fallos de configuración de más
de diez minutos se retiran únicamente si están identificados, sin mounts y
contienen solo el archivo stage terminal; se preserva el UI actual.

## Evidencia y límites

Pruebas dirigidas sintéticas del consumidor (12 tests): PASS. Recuperación
histórica no mixta existente (5 tests): PASS. Regresión completa del entorno
de ejecución restringido: comparar con la base; fixtures ES externos,
AF_UNIX y verificaciones de filesystem no están disponibles en este entorno.
Pendiente regresión completa en Ubuntu con los fixtures reales, generación
de ZIP NG/NE reutilizando los 18 núcleos y pruebas físicas conjuntas RC17.
No se han publicado artefactos para CLIENTES ni modificado Cloud.
