# R22-B6-A — referencia Galaxy desde USB (NG, candidato 1.0.22)

Se conserva el almacenamiento USB original, incluso su opción noexec.
Prueba física independiente del montaje: systemd 255.4, bind RO inicial
noexec, remount RO/exec privado, SHA256 correcto, retorno 0 y montaje
original id 53 con noexec. Esto acredita la operación del kernel, NO
el arranque del nuevo candidato.

El lanzador no recibe CAP_SYS_ADMIN. En modo USB se prepara únicamente
el ELF acreditado (11.690.800 bytes) en un directorio tmpfs de /run,
y se comprueba su SHA256 antes de ejecutar. Si /run no es tmpfs
ejecutable, se bloquea, nunca se copia a flash. gamedata y embedded se
proyectan por descriptor, RO/noexec; no se copian al disco interno ni
a RAM. La ruta original USB se oculta en el namespace del juego.

Ruta admitida con common_layout: emulators/roms/ports/smg, dentro de
la fuente USB previamente admitida. No se toca el layout convencional
de ports ni se ejecutan scripts recibidos por USB. Se exige ext4
escribible, identidad y montaje de la fuente, árbol root-owned sin
escrituras de grupo/otros, links, archivos especiales ni submontajes.
Si hay más de una fuente Galaxy, seleccionar una sola en los ajustes.
No se usa el contenido LOCAL como fallback de USB.

Estado: saves y shadercache viven en una zona RAM privada de la unidad,
RW/noexec y de propietario dinámico acreditado. Se cargan y guardan con
el broker USB existente, en emulators/personal/emuelec-v1/usb-UUID/ports/
TOKEN.zip (TOKEN es SHA256 de la clave de entrada nativa, incluye variante
e identidad USB). Una transferencia incompleta o conflicto antes del commit no reemplaza
el archivo anterior; una respuesta perdida después del commit deja el
resultado incierto y conserva el estado en RAM para revisión. Límite del contrato USB: 128 MiB y 4096
archivos para la instantánea conjunta; no es una cuota de los juegos.
Si falla el guardado después de un juego terminado, queda una copia en
RAM, sin eliminar la anterior; se bloquea un nuevo lanzamiento nativo
mientras exista unsaved-state. Se requiere recuperar esos datos antes
de reiniciar; no se promete recuperación de RAM tras corte eléctrico.
No se modifican las partidas de origen ni se importan automáticamente.

Fase física: compilar de nuevo native-galaxy-launch ARM64 a partir del
HEAD 1.0.22, empaquetar el overlay NG con runtime R12 acreditado, instalar
manteniendo respaldo de 1.0.20 y seleccionar USB. Comprobar Ports,
arranque, menú, audio, control, rendimiento, HDMI, salida a ES y Kodi,
archivo personal USB, recarga de partidas y shaders, y procesos y
montajes protegidos. Usar tres ejecuciones individuales, sin alterar
cachés del sistema ni confundir una primera carga con caché fría.
No se habilita el port en Cloud o NE ni se inicia distribución.
