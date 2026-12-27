# R25 — separación de motores y contenido

Decisión aprobada por el mantenedor el 27/12/2026, objetivo 1.0.29.
Base R24: dc62eb46. Compilaciones NG/NE de RetroArch y frontend preservadas;
363 pruebas reportadas por el mantenedor, 349 PASS, 14 omitidas.

## ACK EmuELEC → Cloud

EmuELEC posee el código, parches, compilación, selección por ABI, ejecutables,
dependencias, menú universal, internacionalización, mandos, audio, gráficos,
partidas, configuraciones, shaders, supervisor y recuperación de ejecución.
Cloud posee almacenamiento, montajes RO, inventario, catálogo firmado,
scraper/metadatos, integridad, caché, admisión y recuperación del transporte.
PortMaster no se ejecuta en CLIENT. LOCAL/USB no dependen de Cloud.

El manifiesto de contenido debe identificar el juego, motor lógico, revisión
y recursos necesarios, sin obligar a incluir el ejecutable. Cloud no determina
un comando, ruta de ejecución o biblioteca. Mantener IPC y manifiestos
existentes durante la transición; no eliminar ejecutables históricos,
republicar contenido ni modificar multimedia. La adaptación Cloud queda
sujeta a ACK recíproco y pruebas coordinadas; no se cambia aquí su repositorio.

## Primera migración: Galaxy

El overlay NG admite un motor ARM64 local autorizado mediante
`--native-engine PATH --native-engine-sha256 SHA256` junto a los cuatro
argumentos del runtime R12 existentes, en package.py y prepare-candidate.py.
Se instala en native-runtime/engines/galaxy.aarch64 y se registra en
SHA256SUMS y receipt emuelec-native-runtime/2. El runtime /1 mantiene
exclusivamente el binario histórico fijado para compatibilidad. Un /2
incompleto o alterado se rechaza; nunca se degrada a /1.
Con /2, LOCAL y USB no requieren el ejecutable del contenido: se copia el
motor verificado del paquete a la proyección privada RAM, conservando el
lanzador, seccomp, dos binds RO de recursos y persistencia previa. Un
ejecutable histórico que siga junto a los datos no se selecciona.
No se incluyen archivos de juego ni se distribuyen motores sin autorización
y revisión de licencia. El hash explícito acredita identidad, no procedencia
ni compatibilidad física.

Conservar la solución f2885fd: idioma del juego en saves/settings.txt
(language=1 español, confirmado físicamente en NG). El menú universal
heredará idioma de ES sin modificar dicha preferencia. Atlas 300x32x20,
acciones según capacidades; confirmar reinicio y salida. Adaptador de menú
y Start+Select pendientes de implementación y compilación reproducible.
No recompilar RetroArch/ES, ni cambiar contenido GamingCloud por este motivo.
NG usa runtime ARM64 privado; NE queda bloqueado para Galaxy hasta validar
su proveedor gráfico y cierre de dependencias. El catálogo Cloud de ports
no se activa con este cambio. No se amplía el catálogo.

## Gates para 1.0.29

- Regresión completa Ubuntu y pruebas de recepción de ambos esquemas;
  ejecutar el motor empaquetado con LOCAL/USB sin ejecutable en origen.
- Validar ausencia de fallback si falta motor /2, integridad y permisos.
- Validar adaptador de menú y combinación de mandos; preservar idioma/audio.
- Acordar contrato de recursos Cloud y probar ejecución remota.
- Empaquetar NG/NE y comprobar físicamente en cada dispositivo; no afirmar
  homologación por compilación. No instalar ni distribuir automáticamente.

## R25-B — tema activo de EmulationStation (aprobado)

El menú universal y las transiciones deben heredar el tema activo, variante,
idioma y resolución del perfil privado de ES. La fuente de selección es
es_settings.cfg (ThemeSet) y la configuración de rutas de emulationstation.ini;
no se impone iconic-es si el usuario ha seleccionado otro tema.
Resolver los elementos de menú del tema con sus includes y variantes reales;
no interpretar arbitrariamente elementos de las vistas de juegos como menú.
Adaptar fondo, colores, selección, tipografía e iconos cuando sean compatibles.
Los elementos ausentes usan valores de respaldo legibles. No prometer paridad
con animaciones ni shaders específicos de ES.

Generar recursos locales antes de liberar el frontend, con caché invalidada
por tema, dependencias, variante, idioma, resolución y versión del formato.
Publicación atómica, límites de tamaño y resolución, sin red ni ejecución de
código del tema; rechazar rutas fuera de raíces autorizadas y referencias
cíclicas. No mantener un segundo proceso gráfico durante el juego. Mantener
el atlas R24 como respaldo y no cambiar su ABI sin adaptar sus consumidores.
RetroArch GLES/Vulkan y Galaxy consumen la misma presentación lógica, con
acciones según capacidades; recompilar solo los consumidores que lo necesiten.
No modificar saves/settings.txt por cambios de tema o idioma del frontend.

ACK complementario a Cloud: la selección, interpretación, caché y renderizado
del tema son responsabilidad exclusiva de EmuELEC, independientemente de
LOCAL, USB o GamingCloud. No ampliar IPC, catálogo ni manifiestos por el tema.

Estado: diseño aprobado, implementación y homologación pendientes. Regresión
base cf9cbbc reportada por el mantenedor: 366 pruebas, 352 PASS, 14 omitidas.
Validar iconic-es y al menos otro tema, cambio de variante, idiomas, recursos
inválidos, funcionamiento offline, legibilidad y coste en NG/NE.

### R25-B.1 — primera integración funcional de colores

El lanzador obtiene una paleta del tema seleccionado para el menú independiente
de RetroArch (el mismo renderizador para GLES y Vulkan). Admite colores opacos
de los elementos explícitos `menuBackground`, `menuText` y `menuTitle`, includes
relativos y subsets reconocidos cuando su selección está escrita en ES.
Mejora el contraste si la combinación elegida no permite leer el texto.
No interpreta vistas de juego, imágenes, fuentes ni expresiones del tema.
Los paneles de progreso reutilizan estos colores sin modificar los splash
de inicio/retorno a Kodi. El atlas localizado mantiene su formato R24.
La paleta se resuelve de nuevo en cada lanzamiento/creación del panel; no hay
caché persistente ni assets adicionales que invalidar en esta etapa.
El permiso del perfil, los límites del XML, los includes y la frontera de
montaje se comprueban; si no es compatible, se mantiene el estilo anterior.

Pendientes: contrastar el esquema con el tema Iconic ES real y una segunda
familia de temas, implementar recursos visuales y tipografía, integrar el
adaptador de los ports nativos y verificar las transiciones restantes.
Se necesita recompilar RetroArch NG/NE y sus variantes Vulkan porque
cambia la huella del parche R23. No se altera Cloud ni el idioma del juego.

### R25-B.2 — recursos del menú RetroArch

Se amplía el contrato R25-B.1 con la imagen raster del `menuBackground.path`,
`menuText.fontPath` y `menuTitle.fontPath` (TTF/OTF), tamaño de fuente normalizado
y los iconos de menú que identifican inequívocamente una acción de pausa.
Las referencias son relativas al XML que las declaró, también en includes.
Se genera un atlas de dimensiones R24 y una textura RGBA de tamaño fijo
`MQSKIN1` (fondo de 416x316 e iconos de 24x24). El renderizador C de
RetroArch consume los datos directamente, sin decodificar imágenes o fuentes;
las zonas de texto usan superficies opacas legibles. Los archivos temporales
se eliminan al terminar el lanzamiento, no se escriben en las partidas.
El entorno recibido de terceros no puede seleccionar archivos de pausa.

La conversión usa Pillow si está disponible en el Python del dispositivo;
sin Pillow hay un decodificador PNG RGB/RGBA de 8 bits no entrelazado con
límites explícitos y escalado por vecino más próximo. JPEG, tipografías
y otros formatos dependen de Pillow; SVG no se interpreta. Los recursos
incompatibles conservan el atlas y/o paleta anteriores. No se afirma que
CoreELEC tenga Pillow instalado.
No se añaden códecs al runtime ARM32/ARM64 ni se reproducen assets de terceros
durante la compilación. Se requiere comprobación física con Iconic ES y otro
tema. La textura no implementa animaciones, nueve parches ni disposición
arbitraria de ES. El adaptador gráfico del port nativo sigue pendiente de
integrar y compilar contra su fuente acreditada; no se cambia el motor ni
el idioma de Galaxy desde este bloque. No se cambia Cloud.

### R25-B.3 — adaptador gráfico del menú nativo

El frontend prepara el atlas localizado acreditado y el tema ES seleccionado
con el mismo resolvedor que RetroArch. El port recibe cinco cuadros de
rectángulos RGB (tres focos, confirmación de reinicio o salida), en el formato
`MQGEOM1` de 640×360. La transferencia usa exclusivamente el directorio
privado de ejecución y el secreto de la selección vigente; el supervisor
valida tamaño, propietario, permisos, montaje y geometría antes de copiar
un archivo de solo lectura al carril RAM del juego. No se admiten rutas,
código ni directivas en el formato; el adaptador C++ vuelve a verificarlo.
Cada cuadro tiene como máximo 10.000 rectángulos (60.000 vértices GX).
Si el fichero falta o no es válido se conserva el menú incorporado.
La imagen de fondo se muestrea a 80×60 y el atlas de texto mantiene su
resolución; no son equivalentes a una textura GX de resolución completa.

El mecanismo no sustituye los controles HOME/A/B existentes ni añade acciones
que el motor no soporta. En confirmación A acepta y B cancela. No modifica
`saves/settings.txt`, el contenido, las partidas, Cloud ni el perfil de audio.
El adaptador se compila con el motor nativo; la compatibilidad de GPU y el
resultado visual quedan sujetos a la prueba real NG y NE, respectivamente.
