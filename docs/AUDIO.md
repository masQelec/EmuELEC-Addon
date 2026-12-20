# Cortes de audio en MASTER NG

Carlos confirmó los cortes reproduciendo un juego GBA desde USB en `0.0.7~r24.2`. El journal acredita finalización con código 0, regreso al catálogo y recuperación de Kodi.

En ese boot, MASTER NG informó `1080p50hz`. El kernel registró reactivaciones consecutivas de TDM1 y SPDIF-A a 48 kHz antes de la salida del juego. Es evidencia de reinicios del flujo PCM durante el tramo registrado. El journal conserva los eventos del controlador, sin el estado de ALSA en la aplicación, por lo que queda por confirmar si se trata de XRUN, y si hay relación con la sincronización de vídeo o la planificación.

El perfil empaquetado usa `alsa`, `fbdev_mali`, vsync y vídeo sin hilo separado. Deja en el motor la negociación de dispositivo, frecuencia y latencia. La receta original de EmuELEC en la revisión `7051dda96e` configura `alsathread` y vídeo en hilo separado. La regla de 44,1 kHz de esa receta es específica de Odroid XU3. Es una comparación de configuración, sin una medición en hardware equivalente con esa receta. La evidencia anterior recoge el valor de 59,73 FPS anunciado por mGBA. [Evidencia anterior](R22-AUDIO-Y-PARTIDAS.md)

`tools/sample-audio.py` corresponde a una toma de solo lectura durante una sesión GBA que ya esté abierta con coordinación. Registra HDMI, nodo PCM, parámetros de hardware y software, estado de búfer, tiempos de planificación y carga. Para correlacionar el corte audible, conservar el journal del mismo intervalo y la observación de Carlos. La prueba de una sola variable de audio o vídeo queda condicionada al resultado de esa toma. Se conservó la configuración efectiva de audio.

## 1.0.1 — prueba A

El operador comprobó ALSA, Threads y la cadena `alsathread` en el binario NG instalado. Esto no acredita todavía la inicialización del controlador. Se cambia únicamente el driver del perfil común `nes.cfg`; PCSX, HDMI, vídeo y latencia se conservan. El perfil común también afecta a otros núcleos y a NE, pendientes de homologación. Validar audio audible, estado PCM y journal durante al menos 60 segundos de GBA estable, velocidad y retorno a Kodi. No declarar resuelto hasta la prueba física.

## 1.0.2 — reparación del empaquetado

MASTER NG 1.0.1: tres intentos USB_GBA_READ_OK seguidos de Engine integrity mismatch y status=2. No se llegó a acreditar el arranque de RetroArch con alsathread. El empaquetador conserva la verificación del runtime original y sincroniza únicamente los hashes de perfiles canónicos autorizados; el piloto R22 conserva su comprobación explícita con el nuevo hash. Pendiente de empaquetado y prueba física.

## 2026-12-20 — 1.0.2 NG, prueba física USB GBA

Operador Carlos: PASS 7/7 (instalación, EmulationStation, mismo GBA USB, audio audible sin cortes durante 60 segundos, velocidad correcta, regreso a ES y Kodi). Empaquetado: ZIP verificado y 32/32 entradas del registro R15 coincidentes. Candidato de código `07dae027a8e85e8c2a215e1a9f4b075730d2854a`. Se conserva alsathread sin cambios HDMI. Pendiente de captura PCM y confirmación del driver efectivo, recuperación técnica de Cloud/servicios, otros núcleos y NE. No implica homologación general ni ausencia demostrada de XRUN.
