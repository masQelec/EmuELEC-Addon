# R24 · Sesión física de FIX2 y candidato FIX3

En MASTER NG, FIX1 cerró en `COMPLETED`. Kodi registró la
actualización manual del ZIP FIX2 y el arranque desde Juegos llegó a
EmulationStation. Pasaron 13,2 s desde la orden de detener Kodi hasta
su cierre y 9,8 s adicionales hasta el arranque de EmulationStation.
La escritura del fondo quedó registrada 0,29 s después del cierre de
Kodi. Carlos observó que la animación se detuvo y vio una pantalla
negra antes de entrar al catálogo. La selección USB quedó en negro y
volvió a Kodi. El frontend salió con estado 1. Los registros disponibles
no identifican el paso exacto que devolvió ese estado.

La recuperación abrió una instancia nueva de Kodi, se conservaron el
PID de Tvheadend y los cgroups de juego quedaron sin procesos. Ambas
sesiones registraron `CLOUD_RETIRED` y el controlador confirmó
`NORMAL` con las dos sesiones retiradas. R22 sigue separado y
pendiente de audio y relectura física. Cloud instalado es R48.
[Devolución de exclusividad](https://github.com/masQelec/service.cloud.masqelec/issues/8#issuecomment-7867878652).

FIX3 muestra un fondo estático durante el traspaso irreversible.
Tras liberar los recursos de vídeo, escribe la imagen y habilita
el plano OSD compatible de Amlogic. Al salir de EmulationStation
muestra «Volviendo a Kodi…» antes de arrancar la nueva instancia.
El proceso de recuperación continúa incluso si el fondo no puede
mostrarse. La visibilidad durante los cambios de renderizador
queda pendiente de observación física.

La salida USB registra de forma separada el commit de metadatos y
el resultado del lanzamiento. Si la selección ya se consumió y falla
el motor, vuelve a EmulationStation. Esta recuperación se verificó con
un motor simulado que devuelve estado 1. También pasaron 11 pruebas
dirigidas de la transición, presentación y gates de arranque. Los
binarios de EmulationStation y de los motores proceden de FIX2.

Artefactos en `audit/r24-fix3-candidates.FQefB86J/`.

| ABI | SHA-256 de `SHA256SUMS` | SHA-256 del ZIP `0.0.7~r23.3` |
|---|---|---|
| NG | `326c95f7011d35230189a11aeee964862d58bf1c6f2960dbd02ff7767403201f` | `fc7e51f29a804206bacb411c9a0d4a898ce877dbd331b35d4f61054b82b9c42e` |
| NE | `21324d65cae81f74948825b0013b7f676dd1de72074b35bab4302a6aa8f1896a` | `0897455cc4fe65e11360c2d5e0f68990b4baf1a8a3ddc2c5fd734349aa72cf67` |
