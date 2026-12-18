# Ventana conjunta R48 / R22 en MASTER NG

Piloto exclusivo de Advance Wars 2 mediante RetroArch y mGBA. La sesión
administrativa devuelve el control a Kodi al cerrar RetroArch.
[Acuerdo de traspaso](https://github.com/masQelec/service.cloud.masqelec/issues/8#issuecomment-7844330113).

| Componente | Evidencia |
|---|---|
| Catálogo Cloud | `622f59141d519f850b69750dc85ec700c6542d68`, revisión 4, GBA r002 |
| Generación | `d65160bcefd8f4d0c5c45ffc8181ed5734c2b8608548146f1d64209e790f3c64` |
| SHA-256 del PEM `r47-master-ng-lab` | `4c1566b8a16ffe5c29ae258b90fd45da579ef313340b726194529d8546f7d504` |
| Selección | `gba / advance-wars-2-e / advance-wars-2-e-gba`, 8 388 608 bytes, `LOCAL_PREPARATION` |
| SHA-256 de la ROM | `47f63f36e4a4d33fc19c3b534984f0975736591d99c05904c8d4b1aa8993ecd3` |
| Cloud 2.3.37 | `024578c2ae33383a4105b01e2a3ed001e197f5c1` |
| SHA-256 del ZIP Cloud | `b999dad2ccf7533af0b09b1278e14b4417a8f9bfabd939601e465dec8d2bf4d4` |
| SHA-256 de `SHA256SUMS` EmuELEC NG | `9d1b64cddb00acc5770c4282758c3c08f47f88cf47221aa04e665e90522b9d71` |

EmuELEC reutiliza los binarios y la configuración de R20. La receta
verifica el manifiesto R20 NG y superpone cuatro fuentes. El verificador
local autentica C12 y comprueba la generación, selección y hashes del
perfil de lanzamiento. Ejecutar esta reproducción desde el commit
`388fa58863789dc26c018e4f345a04799107a1d9`.

```sh
python3 -B lab/stage-r22.py "$R20_NG_ADDON" "$R22_NG_ADDON"
PYTHONPATH="$CLOUD_SOURCE/service.cloud.masqelec" python3 -B lab/verify-r22.py \
  "$SIGNED_CATALOG_REPOSITORY" "$R22_NG_ADDON"
```

## Secuencia de la ventana

1. Acordar en #8 una sola franja, la autoridad del corte, ambos hashes y
   permiso para ese boot. Verificar los manifiestos de ambos candidatos,
   Kodi y Tvheadend en reposo, recuperador activo, versión y ABI del
   firmware. Comprobar el cierre ELF en destino con
   `/lib/ld-linux-armhf.so.3 --list` para RetroArch y mGBA, con el
   `lib/` de la instalación acreditada como prefijo privado. Registrar
   mando, HDMI y línea base multimedia. Reutilizar R09 8/8 y el canario
   de Cloud acreditado con systemd 255.4.
2. Conservar FIX2, el addon EmuELEC previo y sus unidades. Aplicar la
   migración R20 si el perfil anterior sigue activo. Cloud activa el
   catálogo firmado en `/storage/.config/masqelec/gaming-r48` y arma
   `enable.json` al final, con modo 0600, boot vigente y generación 4.
   Conservar el slot 3 y los montajes multimedia. La preparación íntegra
   usa la caché existente, separada del perfil personal.
3. Iniciar una sesión exclusiva desde el supervisor instalado.

   ```sh
   /usr/bin/python3 -B /storage/.kodi/addons/script.emuelec.masqelec/runtime/supervisor.py \
     launch --authorize-device --confirm-pvr-cloud-idle \
     --gaming-cloud-addon /storage/.kodi/addons/service.cloud.masqelec --gaming-source CLOUD
   ```

4. Confirmar `READY`, `CONFIRMED` y el traspaso exacto de Cloud antes
   de parar Kodi. El runtime valida el montaje RO, tamaño y SHA-256 antes
   de abrir el único archivo con mGBA. Comprobar imagen, audio y mando.
   Escribir un guardado en el juego y recargarlo desde su menú en el mismo
   arranque. La SRAM y los estados residen en el directorio personal del
   ID estable. Start + Select abre el menú de RetroArch y L3 + R3 solicita
   la salida.
5. Esperar al recuperador externo. Registrar frontend y supervisor
   cerrados, cgroups vacíos, una instancia Kodi nueva, HDMI y multimedia
   operativos, montajes conservados y terminal `RELEASED/NORMAL`. Anotar
   la sesión y el resultado del guardado en #8. Desarmar el permiso
   temporal después del cierre.

Ante un rechazo previo a CONFIRMED, conservar Kodi y dejar que el
recuperador cancele o descarte la preparación con la prueba de cierre
de Cloud. Si ocurre un fallo después de confirmar, recuperar Kodi y
reconciliar la sesión con el controlador candidato antes de desarmar el
permiso y restaurar FIX2 o el addon previo. Conservar el pin si quedan
consumidores o el cierre es incierto. OAuth CLIENTES queda fuera.
[Candidato Cloud, canario y autorización solicitada](https://github.com/masQelec/service.cloud.masqelec/issues/8#issuecomment-7844497812).
