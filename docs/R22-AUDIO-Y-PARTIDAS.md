# R22 · Audio y restauración de partidas

El candidato físico NG se mantiene en `388fa58863789dc26c018e4f345a04799107a1d9`.
La segunda sesión confirmó imagen y mando, registró cortes audibles y
conservó `advance-wars-2.srm` (65 536 bytes) y `advance-wars-2.state`
(50 295 bytes) después de salir. La restauración de los dos archivos
queda sin prueba física. [Cierre físico y devolución de exclusividad](https://github.com/masQelec/service.cloud.masqelec/issues/8#issuecomment-7846511298).

## Audio

**FAIL FÍSICO** por los cortes. La primera sesión registró HDMI 1080p50
y el PCM ALSA `/dev/snd/pcmC0D1p` activo. La segunda aportó el síntoma
audible. La configuración del candidato usa `alsa`, `gl`,
`fbdev_mali`, vsync y vídeo sin hilo separado. El perfil R22 no fija
dispositivo, frecuencia, latencia ni refresco. Los valores del código
fijado incluyen 48 kHz, latencia solicitada de 64 ms, sincronización
de audio activa, ajuste dinámico con delta 0,005 y desviación máxima
aceptada de temporización de 0,05. ALSA negocia la frecuencia y el
búfer con el firmware del destino.

**PASS LAB** para la reproducción del desajuste. Con los mismos ELF,
mGBA anuncia 59,73 FPS y 48 kHz. Al configurar el frontend a 50 Hz,
RetroArch anuncia que rechaza corregir la temporización. Con 50 Hz
usa 48 000 Hz de entrada y con el refresco nominal predeterminado
usa 48 218,99 Hz. El PCM nulo negocia cuatro periodos de 768 tramas,
3 072 tramas por búfer y audio síncrono en los dos procesos.

**Causa física sin determinar.** El ensayo usó vídeo sin salida y
PCM nulo. La primera sesión registró el modo HDMI, pero no el refresco
efectivo del frontend. La segunda carece del muestreo de ALSA durante
los cortes. El backend puede recuperar `EPIPE` en silencio, por lo que
el registro disponible tampoco descarta underruns. Quedan por medir
los parámetros y el estado del PCM, el modo HDMI, el refresco
efectivo y la temporización verbose del frontend durante el síntoma.
Si el firmware y la pantalla ofrecen otro modo compatible, una
comparación controlada del refresco puede confirmar o descartar su
contribución. Se conserva la configuración del candidato mientras
falte esa evidencia.

## Escritura y restauración

| Operación | Laboratorio NG | MASTER NG |
|---|---|---|
| Escritura de SRAM | PASS LAB | PASS FÍSICO |
| Recarga automática de SRAM en el siguiente proceso | PASS LAB | NOT TESTED |
| Escritura de savestate | PASS LAB | PASS FÍSICO |
| Carga explícita de savestate en el siguiente proceso | PASS LAB | NOT TESTED |

El ensayo aisló dos procesos ARM con IDs de sesión distintos y una
ROM sintética del mismo nombre base. El launcher del artefacto resolvió
el workspace estable desde biblioteca, plataforma e ID de catálogo.
Conservó el mismo directorio privado `personal/5fe653f1…` entre
procesos y los dos archivos quedaron con modo 0600. RetroArch eligió
los nombres basados en la ROM en los directorios configurados.
El segundo proceso recuperó el byte SRAM `0x5A` al arrancar.
El byte EWRAM `0xA6` apareció solo después de `LOAD_STATE`.
La prueba conserva separado el efecto de cada mecanismo de restauración.

El ensayo reutiliza el paquete congelado, QEMU ARM, el cargador y las
bibliotecas NG existentes. En el laboratorio se sustituyeron la ROM, la
credencial de selección y la verificación de contenido, y se configuraron
entradas y salidas nulas. Las evidencias de admisión, aislamiento físico,
mando, salida y recuperación se conservan de las sesiones acreditadas.
Los guardados físicos quedan intactos. Una próxima ventana coordinada
debe probar su apertura real y el audio HDMI.

```sh
python3 -B lab/verify-r22-reload.py "$R22_NG_PACKAGE" "$QEMU_ARM" \
  "$NG_GUEST" "$NG_FIRMWARE_LIB" "$NEW_PRIVATE_OUTPUT"
```

El primer argumento es el directorio que contiene `SHA256SUMS` del
artefacto R22. El script comprueba el manifiesto y cada archivo antes
de ejecutar. El destino de la prueba debe ser un directorio nuevo
cuyo padre exista. Evidencias locales en `audit/r22-diagnostics/`
del laboratorio.
