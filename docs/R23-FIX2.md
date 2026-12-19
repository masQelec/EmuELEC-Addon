# R23-FIX2 · Lanzamiento USB y transición visual

Base `d1eb1012fb8d7efe31406bbf1641939ad5c616f7`. En MASTER NG,
`0.0.7~r23.1` abrió EmulationStation desde Juegos y mostró el
catálogo GBA. Carlos observó una pantalla negra entre Kodi y
EmulationStation y el juego USB quedó sin lanzar.

El binario R23.1 usó los objetos C13 de `FileData` y `ViewController`
por delante de sus revisiones R15. El frontend tenía el catálogo y
las variables de traspaso, pero no apareció el marcador de lanzamiento.
FIX2 prioriza los objetos R15 acreditados, que implementan la selección
USB y el retorno al catálogo. Se reenlazó EmulationStation en NG y NE
con los objetos existentes. Los motores y sus núcleos conservan sus hashes.

Los registros monotónicos situaron el cierre de Kodi unos 17 s después
de pedir su parada y el inicio de la unidad frontend unos 8 s más tarde.
FIX2 deja el fondo de Kodi bajo control de Kodi durante su cierre. Tras
verificar que el dispositivo gráfico quedó libre, escribe una vez el
mismo fondo en la página visible de `/dev/fb0` y cierra el descriptor
antes de iniciar EmulationStation. No cambia el modo HDMI ni el
desplazamiento de página. Usa el framebuffer de 720p o 1080p si el
formato BGRA es compatible. MASTER reportó una geometría 1080p
compatible en lectura. El tiempo sin imagen durante el apagado físico
de Kodi o la inicialización de vídeo queda por medir con el nuevo ZIP.

Pasaron 10 pruebas dirigidas, la verificación de los ZIP y el arranque
de EmulationStation con `--help` en QEMU para ambas ABI. Los dos
binarios contienen las rutas de selección y reanudación R15. La
selección real del juego, el retorno a Kodi y la continuidad percibida
quedan pendientes de la prueba de FIX2 en MASTER NG.

Artefactos en `audit/r23-fix2-candidates.cuhGT1HD/`.

| ABI | SHA-256 de `SHA256SUMS` | SHA-256 del ZIP |
|---|---|---|
| NG | `8e35db6fc674bcab3ca4057ded901fac8762dd079515cc12750c0b97e65c97b7` | `70cd50a94f35e0dcfe949fd1fc045264ddbc324639f21b5ed33eafaa0cca69b7` |
| NE | `699e3f381b7b36acad8837894f3e4a79117ecb1c6eb2388c3b085b8a16c2eddc` | `59610f9d8b5572a22854e59bcb378b9e37696db557517b0f12c8cba66264dd7c` |
