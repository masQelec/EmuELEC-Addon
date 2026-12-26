# R22 — audio e idioma Galaxy NG (1.0.24)

## Evidencia de MASTER NG (26/12/2026)

1.0.23 ejecutó Galaxy RMGE01-r0-s1 desde USB con el port 0.1.15,
renderer Mali-G31 GLES 3.2, 1920x1080 y salida limpia a ES. El usuario
confirmó jugabilidad, pero sin sonido y en inglés.
El PCM físico observado fue card 0, device 1, tanto en Kodi como Galaxy.

| Parámetro | Kodi | Galaxy |
|---|---|---|
| Formato físico | S24_LE | S16_LE |
| Frecuencia | 48000 | 32000 |
| Canales | 2 | 2 |

El PCM de Galaxy estaba RUNNING; no demuestra audio audible. El EDID
admite también 32 kHz. La diferencia de formato es una hipótesis de
diagnóstico, no una causa probada. No cambiar HDMI ni el mezclador global.

## Candidato

- Se crea galaxy-alsa.conf exclusivamente en la proyección privada,
  si /proc/asound/card0/id identifica AMLAUGESOUND y /proc/asound/pcm
  acredita playback 00-01 TDM-B-T9015. No se aplica a otros endpoints.
- El lanzador exige archivo regular root-owned, sin escrituras, RO en
  el namespace y de tamaño acotado antes de entregar ALSA_CONFIG_PATH
  en su entorno explícito. PCM default usa plug, con salida 48000/S24_LE
  estéreo y conversor lineal integrado para evitar plugins externos.
- No se cambia el ALSA global, los permisos de dispositivos, seccomp,
  el runtime ARM64, la GPU, HDMI, Cloud, ni los montajes.
- En USB, antes de asignar el estado RAM al usuario dinámico, se añade
  language=1 a saves/options.txt solamente si no existe una asignación
  previa. La identificación de UsSpanish procede de la auditoría del
  ELF; se confirmará con el log Language del motor. El resto del archivo
  se conserva byte a byte; los archivos de partidas y shaders no se
  modifican. Si ya hay language=0, no se presupone que sea un valor
  involuntario; se requiere un cambio explícito de esa preferencia.
- La persistencia sigue el mismo broker y snapshot por UUID/variante.
  No se copia el contenido ni el estado de juego a flash.

## Puertas de aceptación

En Ubuntu: repetir la regresión completa y compilar el lanzador ARM64
con el mismo SDK y runtime R12 acreditados. En MASTER NG:
1. Seleccionar Galaxy desde el mismo USB.
2. Confirmar GALAXY_AUDIO_PROFILE=HDMI_48K_S24_STEREO y
   GALAXY_ALSA_CONFIG=private; comprobar el PCM 00-01 RUNNING a
   48000/S24_LE, escuchar música y efectos, evaluar cortes.
3. Confirmar Language: UsSpanish (o EuSpanish en la variante europea),
   comprobar visualmente textos, controles y carga de partida previa.
   Si se registra GALAXY_LANGUAGE=existing y sigue en inglés, revisar
   únicamente la preferencia del snapshot de ese USB.
4. Salir normalmente a ES y Kodi; comprobar partidas y shaders tras
   reentrada y preservación de servicios y montajes protegidos.

La configuración y la conversión se han ensayado con libasound de host:
PCM nulo en lugar del hardware, 32000/S16_LE a 48000/S24_LE, conversor
lineal. También se abrió el PCM default con SDL2 de host a 32000/S16_LE.
Estos ensayos no acreditan el driver HDMI, SDL2 ARM64 ni el audio real.
No se autoriza todavía la prueba remota ni la distribución a clientes.

## Resultado de 1.0.24 y preferencia USB explícita

El 26/12/2026 Carlos confirma audio audible y que Galaxy sigue en inglés.
La verificación del formato físico del PCM y el log exacto de idioma
quedan pendientes. La política no sustituye un language existente.

Con EmuELEC cerrado y Kodi activo, el operador puede cambiar solo la
preferencia del snapshot admitido RMGE01-r0-s1 mediante
tools/set-galaxy-usb-spanish.py. El script comprueba UUID, variante,
montaje, ausencia de sesión activa y estado pendiente; verifica los
miembros del ZIP, conserva un respaldo exacto en el propio USB y
reemplaza atómicamente el snapshot tras verificar la identidad.
Si ya existe language=1, no lo sobreescribe: corresponde revisar
la interpretación del motor y los datos de idioma. No se toca el
ejecutable, ni se borra partida o shader. El script no forma parte del
addon ni requiere instalar un candidato nuevo.


## Corrección de la ruta del idioma (1.0.25)

La prueba física de 1.0.24 registra:
- Options: line 17 of options.txt ignored: language=1
- Language: UsEnglish

El archivo gamedata/files/UsSpanish/MessageData/Message.arc está
presente en el USB. El código fuente del árbol upstream R12 confirma
que native_system.cpp::load_settings(saves) carga saves/settings.txt,
interpreta language=1 como UsSpanish/EuSpanish y conserva la selección
si el directorio correspondiente existe. galaxy_main.cpp llama primero a
load_settings(saves), después a load_port_options(saves, ...), y finalmente
a find_languages(disc). options.txt corresponde a los ajustes de
controles y pantalla, no al idioma. El árbol upstream no es un checkout
Git; la interpretación queda pendiente de confirmación con el ELF físico.

El candidato 1.0.25 siembra language=1 únicamente en settings.txt si no
hay una selección previa. Durante la restauración USB en RAM retira
exclusivamente una línea exacta heredada language=1 de options.txt si
es única, conservando el resto; no crea options.txt si no existía.
La herramienta offline apunta ahora a saves/settings.txt y mantiene
intactos los demás miembros del ZIP, incluido options.txt. Así puede
probarse el cambio inmediatamente en 1.0.24, con respaldo en el USB;
el aviso heredado de options.txt desaparece al migrar a 1.0.25.
No se modifica el ELF acreditado ni Cloud. Se requiere Language:
UsSpanish y confirmación visual antes de cerrar la incidencia.
