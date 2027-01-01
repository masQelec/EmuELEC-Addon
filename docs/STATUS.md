# Estado de EmuELEC

## R26-FIX — continuidad visual 1.0.32 (28/12/2026)

- R26/1.0.31: ejecución y menús de pausa validados físicamente en MASTER NG;
  posteriormente Carlos detecta el diálogo inicial separado, parpadeos negros
  durante el traspaso y cambios de aspecto del fondo. La homologación visual
  completa sigue pendiente.
- Corrección de fuente: ventana de fondo única en Kodi con mensajes sin barra,
  mismo arte sin cambio de luminosidad entre renderizadores y doble página OSD
  solo si el layout existente la acredita. Diagnóstico de HDMI/OSD de solo
  lectura. No se toca la resolución, el refresco, el aislamiento, Cloud, ni los
  motores/cores. Se reutilizan las compilaciones de R26.
- 40 pruebas dirigidas de presentación, arranque, cancelación, framebuffer,
  idioma y diagnóstico pasan. Regresión del entorno parcial: mismas incidencias
  de montaje, permisos y fuente ES ausente que la base R26; repetir suite
  íntegra en Ubuntu antes del empaquetado.
- Receta `bash tools/prepare-r26-fix.sh`; pendiente de empaquetado y
  validación física NG/NE. No se garantiza aún que el driver no blanquee
  durante el cambio de renderer. Véase [R26](R26.md).


## R25-FIX — aislamiento dual y permisos Kodi (27/12/2026)

- Los candidatos 1.0.29 NG/NE se empaquetaron con 16 núcleos por arquitectura. En MASTER NG la extracción desde Kodi perdió permisos de ejecución y el filtro dual rechazó la regla `clone3` con `-EFAULT` antes de iniciar el frontend.
- Diagnóstico físico aportado por el mantenedor: el SDK ARM antiguo define `SCMP_SYS(clone3)` como -10217, mientras la biblioteca resuelve 435 en ARM32 y AArch64. Se resuelve dinámicamente por nombre, se comprueba la disponibilidad en ambas ABI y se conserva la acción ENOSYS. El binario diagnóstico corregido obtuvo `MASQELEC_NG_DUAL_ABI=PASS`, aislamiento exit 0 y Kodi/Cloud activos. No se elimina ninguna regla ni se altera la política de dispositivos, red o namespaces.
- Se amplía la restauración de permisos desde el manifiesto confiable a los ejecutables fijos de frontend/supervisor y los opcionales instalados, incluido el canario ARM64 y RetroArch Vulkan. Se rechazan archivos alterados, enlaces duros/simbólicos, permisos inseguros y cambios de montaje. El cargador y motor nativo mantienen su gate de recibo independiente. El ZIP verifica sus modos Unix; las bibliotecas no se hacen ejecutables de forma indiscriminada.
- El supervisor registra el stderr acotado del canario antes de propagar el fallo. Se actualiza a 1.0.30. El launcher NG dual requiere recompilación; NE conserva el launcher nativo del runtime acreditado, sin introducir el filtro dual.
- Regresión del entorno parcial: 391 pruebas, 360 superadas, 13 omitidas, 17 errores y 1 fallo idénticos a la base de 387 pruebas (montaje raíz no acreditado, fuentes/recursos externos y límites del entorno). Las 12 pruebas dirigidas de seccomp, permisos y R23 pasan. No se declara PASS integral en este entorno.
- Receta reproducible: `bash tools/prepare-r25-fix.sh` en Ubuntu. Reutiliza frontend, RetroArch, núcleos y motor local acreditados; ejecuta la suite completa antes de construir el launcher y empaquetar NG/NE. No despliega ni reinicia servicios. Los ZIP 1.0.30, el arranque físico de ES y el retorno a Kodi siguen pendientes de verificación.

## R23-FIX — menú independiente de RetroArch (27/12/2026)

- Adaptador implementado en la revisión fijada de RetroArch. El PS/Hotkey dedicado de ES se autoriza por GUID y botón crudo; no se modifica la base SDL ni se reserva el índice 255. Se conserva Select+Start y el menú RGUI original.
- El menú independiente reutiliza el contexto GL del motor. El bucle principal deja de ejecutar el núcleo, mantiene el sondeo SDL, y usa el framebuffer cacheado. No crea una segunda ventana/superficie; salida por el cierre normal de RetroArch. Reanudar, reiniciar y salir; ranuras 0–9 y guardar/cargar estado si el núcleo ofrece serialización y no usa índice automático. Confirmación predeterminada en cancelar, liberación del mando antes de ejecutar/reanudar, cierre seguro si se desconecta el mando propietario. Los avisos y la persistencia siguen siendo los de RetroArch.
- Admisión condicionada a SDL2, mando configurado sin alias de juego, GL2 no multihilo, contenido inicializado y sin netplay/hardcore. Los demás caminos conservan el menú habitual. SNES/Snes9x participa por la misma ruta Libretro. El adaptador aún no es una implementación para Vulkan o motores autónomos.
- Nueve atlas de texto (192.000 bytes por idioma), seleccionados desde el perfil ES y verificados con SHA256. Inglés como alternativa para idiomas sin catálogo nativo. Sin copias en /run. El empaquetador exige un binario compilado que contenga el marcador del menú nuevo y preserve ABI y dependencias de la base.
- Pruebas: estado/navegación/renderizado C con UBSan, atlas de idiomas, despacho de SNES con perfil real simulado, rechazo del atlas corrupto, perfiles de mando y recibo de build. Parche comprobado sin fuzz sobre los extractos del pin suministrado. Regresión host: 351 pruebas, 322 superadas, 13 omitidas, 15 errores y un fallo idénticos a la base de 348 pruebas; no se acredita la suite integral en este entorno. No se ha compilado el binario completo NG/NE ni ejecutado en KodiELEC; no se publica ZIP 1.0.29.
- Pendiente: build NG/NE en Ubuntu y homologación física, adaptadores de ports (Galaxy incluido), proveedor Vulkan ARM64 y su compatibilidad real por motor. No forzar Vulkan en NG ARM32.


## R23-FIX — integración de idioma y transición (27/12/2026)

- Continúa el desarrollo sobre 1.0.28. No se publica todavía un ZIP 1.0.29.
- Se elimina el español fijo de RetroArch; la sesión toma `system.language` del perfil privado y lo convierte según el enum de la revisión fijada. SNES/Snes9x utiliza la misma ruta de lanzamiento Libretro, sin nuevo motor ni cambio gráfico.
- Se empaquetan los catálogos de ES que existan en su árbol fijado. Las cadenas nuevas de EmuELEC tienen catálogo común de inglés, español, francés, alemán, italiano, portugués (Portugal/Brasil), catalán y gallego; otras lenguas usan inglés para estas cadenas hasta incorporar su traducción. No se cambian las traducciones de Kodi ni los guardados del port.
- Se reutiliza el fondo de inicio acreditado. Variantes BGRA de texto comprimidas, lectura acotada, sin caché temporal en /run. El supervisor presenta un fondo neutro al liberar Kodi; el frontend no privilegiado añade su texto en el idioma seleccionado. El parche ES conserva el fondo de inicio hasta cerrar su splash y mantiene la salida confirmada a Kodi; compilación y transición física pendientes.
- El validador Vulkan exige ahora los dos SHA256 explícitos de los artefactos acreditados. No activa Vulkan ni admite otra ABI. VK27C/VK31 tienen evidencia física de sonda, no conformidad Vulkan ni homologación de todos los motores.
- Pruebas dirigidas: 49 PASS en el entorno de trabajo; aplicación del parche ES contra los extractos R21 suministrados PASS. La regresión completa anterior y posterior presenta limitaciones del entorno (fuentes Ubuntu ausentes, montaje raíz no acreditado y sockets AF_UNIX bloqueados); no se declara PASS integral. La traducción de Galaxy y el menú universal dentro de motores siguen pendientes de implementación/acreditación física; se mantiene intacto el menú original de RetroArch.
- Próximo: consolidar los adaptadores del menú universal y perfiles gráficos ARM32/ARM64, obtener el build limpio de PanVK publicado y generar candidatos NG/NE con los recibos definitivos; no se instala ni se distribuye esta revisión intermedia.

## R23 — candidato 1.0.26 (26/12/2026)

- Traducción Hotkey ES a GUIDE de SDL2, salida RetroArch con diálogo y launcher Galaxy con el mismo mapa.
- Recompilación RetroArch, ES y launcher ARM64 requerida; pruebas físicas pendientes.
- Menú visual Galaxy traducido solo como parche fuente; otros motores autónomos pendientes de adaptación.
- Sin cambios Cloud; ver [R23-CONTROLLER-MENU.md](R23-CONTROLLER-MENU.md).

## R22-B6-A — audio USB confirmado por el operador (26/12/2026)

- 1.0.24: build ARM64 y regresión Ubuntu 313 pruebas (299 superadas, 14 omitidas). Carlos confirma audio audible; continúa en inglés. No se declara homologación integral de Galaxy.
- Diagnóstico físico: el motor ignoró language=1 en options.txt y seleccionó UsEnglish pese a existir UsSpanish. El código upstream confirma language=1 en saves/settings.txt. Corregidos el candidato 1.0.25 y la herramienta offline para el snapshot USB RMGE01-r0-s1, con respaldo y conservación de los demás miembros. La prueba física del idioma sigue pendiente.
- Prioridad siguiente acordada: Galaxy remoto con catálogo editorial, antes de NextOS. La prueba remota exige coordinación previa con Cloud; no se abre el contrato unilateralmente, no se distribuye a clientes.

## R22 — presentación editorial de ports nativos (26/12/2026)

- 1.0.25: candidato con importación opcional del gameinfo.xml, carátula y captura de la fuente acreditada; proyección ES en RAM, sin modificar identidad o persistencia del port. [R22-NATIVE-EDITORIAL.md](R22-NATIVE-EDITORIAL.md).
- No sustituye la homologación física audiovisual de 1.0.24. Próxima prueba: comprobar Iconic con los tres archivos editoriales del USB. NextOS y Cloud permanecen sin cambios.

## R22-B6-A — Galaxy USB audio e idioma (26/12/2026)

- 1.0.23: lanzamiento físico desde USB, render Mali-G31 GLES 3.2 a 1920x1080 y retorno a ES observados; usuario confirma juego usable, pero sin audio y en inglés. No se cierra la homologación física.
- 1.0.24: candidato con PCM ALSA privado 48 kHz/S24_LE y preferencia española inicial si no existe selección previa. Sin cambios de Cloud o firmware; compilación ARM64 y verificación HDMI/idioma pendientes. [R22-GALAXY-AV.md](R22-GALAXY-AV.md).

## R22-B6-A — referencia USB Galaxy (26/12/2026)

1.0.22: se acredita el montaje privado RO/exec de un único archivo en el MASTER, conservando el USB original noexec. El candidato conserva noexec también para el original del ejecutable: verifica y prepara únicamente su ELF en RAM; los dos árboles siguen directamente en USB. Persistencia USB de partidas y shaders mediante el broker. Compilación y homologación física pendientes; no se ha instalado 1.0.21. Sin cambios Cloud, NE o NextOS. Ver [R22-GALAXY-USB.md](R22-GALAXY-USB.md).

Desarrollo en `master`. Los paquetes de desarrollo requieren homologación física antes de distribuirse a clientes.

## R19-C — recuperación histórica (25/12/2026)

- EmuELEC 1.0.14 instalado en MASTER NG, arranque bloqueado por reserva USB mixta de un boot anterior. Cloud RC16 normal; su respuesta no acredita recursos históricos.
- Candidato 1.0.15: consumidor historical-recovery/1, comprobaciones locales, reintento controlado y migración exacta de unidad. [Contrato y procedimiento](R19-HISTORICAL-RECOVERY.md).
- Pendiente regresión Ubuntu, empaquetado NG/NE y homologación física conjunta con RC17. Mantener el journal; sin cambios Cloud, firmware ni rollout CLIENT.

## MASTER NG

| Comprobación | Estado |
|---|---|
| Instalación ZIP desde Kodi, arranque de EmulationStation y selección USB | PASS FÍSICO en la serie anterior |
| Ejecución USB GBA y corrección de `EACCES` | PASS FÍSICO en `0.0.7~r24.2`, confirmado por Carlos y por `R15 GAME_EXIT status=0` |
| Regreso a EmulationStation y Kodi | PASS FÍSICO en `0.0.7~r24.2`, sesión completada y retirada |
| Audio durante GBA USB | FAIL FÍSICO, cortes confirmados por Carlos |
| Guardados y relectura USB | Pendientes de confirmación |
| GamingCloud mixto | Pendiente de homologación con Cloud `gaming-mixed/1` |
| Instalación y funcionamiento de 1.0.0 | Pendientes en MASTER NG |
| NE | Pendiente de homologación física |

La instalación observada fue `0.0.7~r24.2`, manifiesto `5360c7b2b92ccff4794d1639f806432939deb279ac69aad51fab01317d3c3baf`. Consultar el [registro de la corrección USB](R24-USB-EACCES.md) y el [diagnóstico de audio](AUDIO.md).

## Catálogo

NG consume la vista autenticada de Cloud tras la admisión Gaming v1. Proyecta localmente la generación fijada y combina por plataforma las entradas de la vista, incluidos juegos con estrategia o motor pendientes. El estado muestra si falta verificación o conexión. La portada, el logo y la captura proceden de los medios locales que devuelve Cloud y se cotejan con los descriptores de la generación. Los medios se materializan en segundo plano. Su actualización visual queda por comprobar en EmulationStation real.

La ejecución Cloud inicial sigue limitada a GBA de un archivo de hasta 64 MiB por `LOCAL_PREPARATION`. Solo una identidad admisible en el catálogo C12 puede solicitar reserva. La navegación no lee ROMs ni recorre el montaje remoto. USB conserva sus guardados y su independencia. NE conserva su catálogo USB.

La vista de navegación local no necesita una firma adicional y carece de autoridad de ejecución. La incorporación automática de ROMs visibles que todavía no figuren en C12 requiere el inventario y el contrato de navegación de Cloud. La interfaz actual reúne USB y Cloud en un catálogo común. El proceso de EmulationStation vuelve a abrirse al retornar de un juego mediante el mecanismo R15. Conservar un único proceso durante el juego requiere acreditar la cesión y recuperación de GPU, framebuffer y audio sin relanzar el frontend.

La activación en MASTER NG y la comparación entre el inventario del slot 3 y la generación publicada siguen en coordinación. [Cloud #8](https://github.com/masQelec/service.cloud.masqelec/issues/8#issuecomment-7874947213)

## Historial

Los procedimientos R09–R24 describen sus snapshots originales. La referencia `archive/pre-1.0.0-feature-r13-c13` conserva la estructura anterior. [Continuidad de pruebas físicas](CONTINUITY_2026-12-14.md) · [Herramientas vigentes](DEVELOPMENT.md)

## 2026-12-20 — 1.0.2 NG, prueba física USB GBA

Operador Carlos: PASS 7/7 (instalación, EmulationStation, mismo GBA USB, audio audible sin cortes durante 60 segundos, velocidad correcta, regreso a ES y Kodi). Empaquetado: ZIP verificado y 32/32 entradas del registro R15 coincidentes. Candidato de código `07dae027a8e85e8c2a215e1a9f4b075730d2854a`. Se conserva alsathread sin cambios HDMI. Pendiente de captura PCM y confirmación del driver efectivo, recuperación técnica de Cloud/servicios, otros núcleos y NE. No implica homologación general ni ausencia demostrada de XRUN.

## 1.0.3 — persistencia USB

En 1.0.2 Carlos confirmó pérdida de SRAM y savestate. MASTER: ext4 /dev/sda1 (8:1) RW en PID 1 y RO en el frontend con ProtectSystem=strict; superblock RW en ambos. El broker publica las identidades y rutas admitidas para escritura en la credencial de sesión; el dispatcher aplica esa capacidad antes de construir el catálogo y ejecutar/guardar. Sin autorización permanece RO. El broker mantiene sus comprobaciones de montaje y escritura. Regresiones añadidas, ejecución y prueba física pendientes. Audio sin cambios. No reorganizar módulos históricos hasta estabilizar funcionalidades.

## 1.0.4 — navegación y ordenación pendientes de homologación

Carlos informa de error genérico al iniciar Gaming con el candidato anterior; causa pendiente del journal del dispositivo. No confundir con el fallo de guardado de 1.0.2. Se registra el error del supervisor y la salida del proceso de lanzamiento en Kodi.

Cloud 2.3.38, commit 7338e3bb9af49e2b537843a63cfa098cf2c9b7cf, publica gaming-navigation/1, generación eba5cafb75b22af21791a34660d10f3791c25744af0bc46e439a17a2124d4324. El consumidor NG obtiene la vista local por el controlador verificado, fija su generación, proyecta las entradas junto a USB y solo permite una reserva GBA mediante resolve contra C12 fijado. El inventario real publicado produjo 1479 entradas (GBA 192, NES 630, SNES 657) sin leer ROMs, y sin autoridad de ejecución por sí solo. 3 pruebas dirigidas de navegación y 6 de R19 pasaron en host. USB: la prueba de capacidad pasó; el entorno host deniega crear sockets Unix, por lo que las pruebas del broker requieren Ubuntu. Sin prueba física ni ZIP.

Limpieza solicitada: perfil ES y guardados Cloud deben migrar a /storage/.kodi/userdata/addon_data/script.emuelec.masqelec/ (USB conserva datos particulares). Hoy el perfil privado reside en /storage/.masqelec-retro/data, expuesto exclusivamente mediante el bind de StateDirectory. No cambiar el montaje ni borrar el perfil anterior hasta diagnosticar el arranque y preparar una migración reversible de unidades persistentes. Los nombres r15- de plataformas son parte del handoff en FileData.cpp y ViewController.cpp del binario ES fijado; renombrar solo el XML rompería el lanzamiento. Requiere cambio coordinado de las dos unidades y empaquetado con el binario correspondiente. No retirar módulos activos.

## 1.0.5 — simplificación de admisión

La última sesión física de 1.0.3 alcanzó CLOUD_PREPARE, falló con Unverified Gaming response y fue cancelada/retirada sin detener Kodi. capabilities respondió después NORMAL, LOCAL/USB, deadline 15 s, 1,13 s. No había montaje GamingCloud, pero existía el índice local. La causa exacta no está acreditada; se trasladó la incidencia a Cloud [#8](https://github.com/masQelec/service.cloud.masqelec/issues/8#issuecomment-7891014515). Se mantienen una sola preparación/confirmación por sesión, el deadline original, autenticación e identidad; intervalos de consulta mayores, reobservación solo de status ante timeout transitorio y clasificación de timeout, rechazo y respuesta no verificable. Kodi muestra la causa sin presentar el montaje remoto como requisito de USB. No se repite PREPARE ni se autoriza el juego cuando Cloud no está en READY. La ausencia de Cloud instalado y de montajes sigue permitiendo USB independiente. Con Cloud instalado se conservan las puertas de coordinación aunque no exista GamingCloud montado. 5 pruebas dirigidas de admisión, 7 de lanzamiento R23 y 6 de R19 PASS host. Sin cambios Cloud, firmware, motores ni intervención física. Próximo: consolidar un ZIP NG y probar arranque/guardado con la ventana coordinada; perfil y nombres nativos pendientes.

## 1.0.6 — perfil de EmulationStation recién creado

En NG con 1.0.5 se confirmó admisión y handoff: Kodi detenido, fondo de transición, frontend iniciado; R15 abortó con Insecure profile directory antes del menú y Kodi se recuperó. La captura física muestra data UID/GID 64721:64721 modo 0700, .emulationstation y collections root:root modo 0755, ambos creados durante el arranque. La preparación del supervisor crea/verifica esos directorios antes de pedir el tmpfs de colecciones, con propietario del StateDirectory y modo 0700. Solo repara el patrón root:root 0700/0755 con el contenido esperado, mediante descriptor, sin enlaces ni submontajes. No modifica archivos del perfil ni el montaje de los USB. Los errores del perfil incluyen ruta, UID y modo. 5 pruebas dirigidas, 4 de StateDirectory y 6 de R19 PASS host. Corrección manual de los dos directorios propuesta a Carlos para comprobar 1.0.5 sin reinstalar; resultado físico pendiente. La migración del perfil al userdata requiere transacción de actualización del bind persistente y de la unidad existente; no se mezcla con esta reparación.

## 1.0.7 — perfil persistente dentro del userdata

Nueva ubicación: /storage/.kodi/userdata/addon_data/script.emuelec.masqelec/runtime/data. El padre runtime es root:root 0700, el bind a /var/lib/private/masqelec_retro y el alias StateDirectory no cambian. Configuración de EmulationStation, mandos, temas y datos GamingCloud internos recorren el mismo HOME, ahora respaldado por userdata. No cambia la persistencia particular USB.

La actualización reconoce exclusivamente la unidad bind anterior exacta. Antes de migrar verifica Kodi activo, cgroups EmuELEC vacíos, ausencia de sesión pendiente y estado de sus unidades. Detiene únicamente su propio bind/storage si están activos; conserva intacto /storage/.masqelec-retro/data como copia de rollback. Copia de forma atómica y conserva permisos/propietarios; no sigue enlaces ni cruza montajes. Si el destino contiene datos sin recibo válido, bloquea sin sobrescribir. Cambio de unidad atómico y daemon-reload; el supervisor vuelve a exigir el bind mediante systemd. En instalaciones nuevas no copia y el servicio de almacenamiento crea directamente userdata. Los caminos operativos del recuperador mantienen compatibilidad; no se otorga acceso al resto de userdata de Kodi.

7 pruebas dirigidas de migración (incluida unidad exacta y reanudación), 4 del StateDirectory y 7 del arranque R23 PASS host. No demuestran montaje real en NG/NE. El operador confirmó el cambio manual de permisos de 1.0.5 pero informó otro error de inicio, cuyo registro todavía falta. La migración no se declara corrección de ese error no identificado. Ninguna intervención física ni cambio Cloud. No borrar la copia de rollback; para revertir, parar sesión y reconciliar Cloud, mantener el perfil nuevo, reinstalar ZIP 1.0.6 y restaurar exclusivamente la unidad bind exacta de ese paquete con las unidades propias inactivas y Kodi activo; recargar systemd y verificar bind antiguo. Si se han creado guardados nuevos, reconciliarlos explícitamente antes de retornar al perfil antiguo.

## 1.0.8 — BIOS por origen

USB: `emulators/bios/` del volumen seleccionado por identidad (biblioteca antigua: `bios/` del volumen). LOCAL: `runtime/data/bios/` del userdata privado. Se reconocen gba_bios.bin para mGBA/gpSP y scph5500.bin, scph5501.bin, scph5502.bin y scph1001.bin para PCSX. Identificación por nombre, tamaño y MD5 publicado en la documentación de Libretro (compatibilidad, no autenticación); una selección explícita mantiene SHA-256 obligatorio y la copia temporal se coteja por SHA-256. Se rechazan enlaces, submontajes, archivos inválidos y BIOS de otra fuente. gpSP conserva la obligación de BIOS; mGBA/PCSX pueden arrancar sin BIOS si no existe ninguna válida seleccionada; una BIOS presente inválida bloquea. No se distribuye firmware ni se modifica la BIOS original o el guardado. Las BIOS antiguas en perfiles se preservan pero no se entregan automáticamente a otro origen.

GamingCloud: la ubicación acordada es /storage/emulators/bios, pero el consumidor actual solo recibe un archivo GBA autorizado. No puede abrir BIOS remotas sin reserva autenticada de sus recursos. La extensión de conjunto de contenido se coordina con Cloud (#8); no se inventan endpoints ni se accede al montaje directamente desde el motor. Los juegos GBA Cloud siguen usando el comportamiento previo sin BIOS externa.

4 pruebas dirigidas de selección con datos sintéticos y una regresión de salida/persistencia PASS host. No prueba física, no se recompilan motores ni frontend. Pendientes: lectura en NG/NE con permisos efectivos, uso real por los núcleos, contrato de BIOS Cloud, y homologación de la migración 1.0.7.

Referencias de compatibilidad: https://docs.libretro.com/library/mgba/ ; https://docs.libretro.com/library/gpsp/ ; https://docs.libretro.com/library/pcsx_rearmed/ ; https://docs.libretro.com/library/beetle_psx/

## 1.0.9 — reparación de actualización del perfil y unidad transitoria

MASTER NG con 1.0.8: tres ejecutables de recuperación coinciden con SHA256SUMS. Supervisor failed, MainPID=0, FragmentPath=/run/systemd/transient/masqelec-retro-supervisor.service. El journal conserva restore_pending=false y cloud_session=null. El perfil userdata todavía no existe; mountinfo confirma el bind ext4 179:130 de /.masqelec-retro/data a /var/lib/private/masqelec_retro. El mensaje de recuperación ocultaba stderr, por lo que la excepción física concreta no se ha capturado.

Se corrigen dos defectos en la migración: TrustedTree está deliberadamente limitado a sistemas de archivos locales de paquetes (no tmpfs), de modo que no se debe aplicar directamente a /run. El nuevo bloqueo valida el directorio de control mediante descriptores, propietario, modo 0700, identidad de montaje, archivo regular y flock sin enlaces. No se amplía la política de confianza de paquetes. Se detectan binds por mountinfo, incluyendo montajes del mismo dispositivo, en vez de Path.is_mount(). Se conserva el cotejo del origen mediante samefile, la prohibición de montajes apilados y la copia de rollback.

Antes de provisionar, solo se permite reset-failed del supervisor transitorio exacto si está fallido, MainPID=ControlPID=0, cgroups vacíos, Kodi activo y sin transacción de recuperación pendiente; se espera a su retirada por systemd. No se eliminan unidades ni se fuerzan sesiones. Los errores RECOVERY_SETUP_FAILED se registran en kodi.log antes de devolver el mensaje traducido.

19 pruebas host PASS (9 migración, 3 supervisor transitorio, 7 inicio R23). Sin compilación, sin intervención física, sin cambios Cloud. Pendiente comprobar actualización física desde 1.0.8, que el bind antiguo se sustituye y el perfil original se conserva. No declarar causa física exacta ni PASS físico hasta obtener el nuevo diagnóstico.

## 1.0.10 — retirada del par de unidades

NG 1.0.9: reset-failed dejó el supervisor inactive, MainPID=ControlPID=0, Transient=yes, CollectMode=inactive-or-failed, FragmentPath exacto, Job vacío. Se capturó el error de espera y list-dependencies --reverse muestra masqelec-retro-frontend.service fallido manteniendo la dependencia BindsTo/After. La versión anterior no retiraba el frontend ni contemplaba un supervisor ya inactive. La migración aún no se ejecutó en esa sesión.

La preparación comprueba el par frontend/supervisor bajo el lock de sesión y conserva las puertas de cgroups, Kodi activo y journal sin transacción. Verifica ambos antes de reset-failed sobre las unidades transitorias exactas que estén failed, en orden frontend -> supervisor; no sustituye ni elimina archivos de servicio. Espera la retirada de ambas con list-units, evitando show durante la espera. Se mantiene la dependencia de seguridad BindsTo y el resultado del frontend para no confundir un fallo gráfico con una salida normal. 4 pruebas dirigidas de retirada (incluyendo la captura failed/inactive) y 7 regresiones de inicio PASS host. Sin compilación ni prueba física ni cambios Cloud. Pendiente comprobar arranque repetido y migración del perfil en NG.

## 1.0.11 — recuperación de USB/LOCAL tras reinicio

PASS físico parcial 1.0.10 NG: frontend abrió y bind migrado a userdata, UID 64721 modo 0700, ext4 179:130. Reinicio cambió boot ID f5b57367-7396-4918-94a1-45df3d1fb263 -> efcf2d0d-b2b5-4aac-857b-81b9a0eecf31. Diario USB CONFIRMED histórico conservó restore_pending=true, sin mixed_reservation. Cloud en el nuevo boot devolvió capabilities NORMAL/OK (LOCAL/USB) y status del session_id histórico NORMAL/ERROR/SESSION_UNKNOWN. El contrato Gaming v1 publicado establece estado volátil en /run y rechazo de solicitudes de otro boot; implementación Cloud 7338e3b devuelve exit 2 para ERROR. Se usa solo esta observación para retirar el diario local, no como admisión ni RELEASE. ACK nuevo solicitado en #8, todavía pendiente; no se cambia contrato ni Cloud.

Se valida identidad completa y JSON de salida, exit 2 exacto y comprobación del controlador aun cuando devuelve error. La operación normal Gaming.call sigue rechazando nonzero. Exclusivamente LOCAL/USB con boot distinto y sin reserva mixed, instancia Kodi distinta estable y todos los cgroups/units y jobs de juego vacíos antes y después. Se retira atómicamente el diario con cloud_session=null y restore_pending=false, preservando el histórico. El timer de boot obtiene el controlador instalado cuando es necesario; el lanzamiento reintenta esta recuperación independiente si el timer anterior ya falló. CLOUD y reservas mixed siguen bloqueados para recuperación externa. Sin cambios Cloud, firmware o binarios.

4 pruebas nuevas dirigidas con respuesta física reproducida, 18 regresiones PASS host (5 admisión, 6 R19, 7 R23). Pendiente homologación física del reinicio y arranque posterior. No declarar PASS físico general.

## 1.0.12 — limpieza de runtime y plataformas nativas

Se reemplazan los directorios históricos r13/r14/r15/r16/r20/r22/r23/r24/native_ports por módulos funcionales en un único runtime. Se ajustan los imports, rutas de ejecución, comprobaciones de confianza, herramientas de prueba y empaquetado. El paquete omite las copias históricas del runtime fijado y renombra su registro a engines.json tras cotejar el registro original. No se eliminan datos personales; .r14/.r15 del perfil antiguo y MASQELEC_R15_SOURCE se conservan como compatibilidad de datos y ABI del seccomp-launch ya acreditado. No se cambia el motor ni la política de admisión, audio, recuperación o los montajes Cloud.

El catálogo temporal usa nombres de sistema gba, nes, psx, etc., marcadores .game y catalog-systems.cfg. Conserva XML de usuario sin modificarlo, elimina duplicados de plataformas representadas y oculta los sistemas r15 antiguos en la proyección. La selección nativa valida ruta exacta bajo catalog, sistema y token hexadecimal; el retorno restaura el cursor por ruta completa. El parche catalog-platforms.patch se aplica sobre ES 3097bf6 y afecta FileData.cpp, SystemData.cpp y ViewController.cpp. Se conserva el parche de scraper existente y la opción --objects-from para reutilizar sus cinco objetos. La nueva versión no puede empaquetarse con un frontend anterior: package.py requiere --frontend-build apuntando al directorio NG/NE y coteja recibo de build, hashes de ambos parches, ABI y protocolo. No se ha compilado aquí: herramientas y artefactos ARM están en Ubuntu. No se publica ZIP sin construir y verificar allí.

3 pruebas dirigidas de limpieza/proyección/empaquetado y 30 regresiones dirigidas PASS host; parche aplicado a los tres archivos exactos del ES fijado. El intento de suite general encontró restricciones del entorno (sockets Unix, topología overlay/no root, fuentes completas de laboratorio ausentes); las pruebas con estas dependencias se dejan para Ubuntu, no se califican como PASS. No se modifica Cloud; el último diagnóstico físico de GamingCloud indicaba presence=ABSENT y mount_health=NOT_MOUNTED, que no autoriza montar desde EmuELEC. Pendientes: compilar y enlazar ES NG/NE, empaquetar y validar visualmente el catálogo y el retorno por mando; homologar recuperación 1.0.11. Conservar 1.0.11 como rollback.

## 1.0.13 · consolidación de desarrollo (20/12/2026)

- Base master 000eb936a019201c67dbd063d4c0c6b6932c179a; 22 commits
  acumulados hasta 10c02914be7c819df8ca09a4cbb82a369450c460. Se incorporan
  por avance rápido, sin reescritura. No es una release homologada.
- Cloud ACK editorial 64cae197; MASTER-only scraper ACK 7b61f2c1.
  USB y GamingCloud únicos orígenes, LOCAL interno. Se conserva Gaming v1.
  Datos USB portátiles; Cloud internos en userdata del addon.
- REMOTE_READ y metadatos ampliados: código candidato, no PASS físico.
  Registro de motores existente, sin nuevos ports. Mapeo compartido de los
  ocho campos opcionales, generación pública verificada e índice privado
  bajo autoridad Cloud; no lectura completa de ROM previa para REMOTE_READ.
- 27 pruebas dirigidas PASS en el snapshot de código disponible, incluidas
  tres nuevas de metadatos, persistencia Cloud/USB y capturas portátiles.
  Suite parcial de 110: 89 PASS, 6 omitidas, 14 errores y 1 fallo derivados
  de socket Unix prohibido, montajes del entorno no fiables y fuente ES
  ausente (el fallo restante comprueba un archivo que no pudo escribir el
  broker). No sustituye una regresión completa en Ubuntu.
- C13 incremental pendiente de contrato exacto: ver
  [propuesta](C13_INCREMENTAL_PROPOSAL.md). No se escribe el nuevo formato
  hasta el acuerdo. Pendientes cola real y scraping GamingCloud MASTER,
  comprobación de proveedor y UI, compilación NG/NE y piloto físico.
- Ningún ZIP nuevo, despliegue ni intervención Cloud/MASTER en este cierre.

### C13 v2 · transporte y cola MASTER

Contrato Cloud fijado a 18b7dd732e664c851a9761eae27308b5bf613b0c,
[ACK Cloud](https://github.com/masQelec/service.cloud.masqelec/issues/8#issuecomment-7895344879)
y [ACK EmuELEC](https://github.com/masQelec/service.cloud.masqelec/issues/8#issuecomment-7895363329).
Se acepta el marcador separado, ACK terminal, negociación y revisión opaca
de 64 hex. Gaming v1 y el exportador legacy no cambian.

- `c13_incremental.py`: validación de lote/medios, generación cerrada por
  SHA, marcador atómico, un lote global pendiente, ACK exacto y reintento
  idempotente. Presupuesto local conservador de 64 MiB de imágenes por lote.
  El entrypoint privilegiado exige capability MASTER, reposo y confirmación
  explícita de derechos; no hay autorización por un ajuste local.
- `editorial_queue.py`: actualización explícita desde Ajustes, para NG,
  sin consultas al proveedor. Persiste por biblioteca/gc-id/revisión,
  conserva estado de revisiones coincidentes, descarta trabajos obsoletos
  de la vista, omite entradas sin revisión y plataformas no soportadas
  por el proveedor. Enriquecimiento mínimo: descripción y carátula;
  campos opcionales ausentes no fuerzan scraping repetitivo. Aplica el
  ACK exacto solo a las revisiones coincidentes. Ruta:
  `userdata/addon_data/script.emuelec.masqelec/scraper/queue/<library>.json`.
- 15 pruebas dirigidas PASS (6 nuevas; otras 9 de fronteras afectadas).
  No se realizó consulta real a ScreenScraper, envío real al inbox, build
  NG/NE ni intervención física. Capability Cloud aún no activa según ACK.
- Pendiente: trabajador real de scraping GamingCloud, identificación y
  revisión manual, política de reintentos, derechos de redistribución, enlace
  del trabajador al exportador, y validación conjunta. El acceso a Ajustes
  está visible, pero CLIENT/NE o Cloud sin capability no pueden crear la
  cola. USB legacy conserva su comportamiento.


### C13 · trabajador ScreenScraper y revisión privada

- Trabajador de un trabajo por invocación desde Ajustes, utilizando el
  transporte ScreenScraper existente y los campos XML comprobados en
  EmulationStation 3097bf6b (ScreenScraper.cpp). No consulta ROMs ni rutas
  Cloud. Busca por título/plataforma y conserva hasta cinco candidatos;
  una coincidencia por nombre no equivale a identidad comprobada.
- Proceso temporal DynamicUser con credenciales systemd, red restringida y
  almacenamiento de medios oculto. Hasta una carátula si la coincidencia
  es única y textual exacta; otros candidatos conservan metadatos para
  revisión. Preferencia es/en y EU/global, no configurable todavía.
- Resultado privado persistido antes de cambiar la cola; selección desde
  Ajustes vinculada al recurso exacto. Los reintentos se espacian 1h,
  2h, 4h y 8h; tras el quinto fallo pasa a revisión; presupuestos locales 12 MiB por resultado
  y 256 MiB en revisión, sin borrado automático. Sin autorización por
  selección local: preparar delta requiere confirmación explícita de
  derechos; conserva título y valores editoriales ya presentes.
- El supervisor verifica la ausencia del proceso editorial antes de
  admitir Gaming. El trabajo manual usa el mismo lock de sesión; un
  lanzamiento concurrente puede ser rechazado hasta que termine.
- 19 pruebas dirigidas PASS (cuatro nuevas). Proveedor simulado, sin
  probar unidad systemd real, Internet ni UI Kodi. Capability Cloud
  pendiente. No se conecta automáticamente el delta local al inbox,
  ni se programa por temporizador hasta verificar la cancelación segura
  ante un lanzamiento y acreditar derechos del proveedor. No hay
  publicación ni nuevos servicios residentes.

### C13 · simplificación definitiva (scraping manual)

- Decisión del mantenedor: el MASTER realiza el scraping manual desde
  EmulationStation cuando incorpora juegos o quiere corregir sus datos.
  Cloud detecta altas, bajas y cambios de inventario y distribuye el catálogo
  autenticado; no ejecuta scraping. CLIENT conserva su biblioteca USB offline.
- Se retiran la cola de Ajustes, el trabajador editorial por pasos, sus
  reintentos, el selector paralelo de candidatos y el parser duplicado.
  No se borran datos de usuario ni se modifica Gaming v1/mixed.
- Se conserva el scraper nativo con su transporte Unix restringido y el
  exportador C13 v2. El transporte retira únicamente un marcador y su ACK
  terminal verificado antes de publicar otro lote de la misma biblioteca;
  un ACK huérfano bloquea para reconciliación, sin sobrescribirlo.
- Contrato Cloud fijado a 200f6e20e5c886f09b0eb926d2fcad81bd28aca6.
  La nueva decisión sustituye la cola y worker descritos en los hitos
  anteriores. No se toca la activación del catálogo ni la ejecución remota.
- 15 pruebas dirigidas PASS y compilación sintáctica Python PASS.
  No hay nuevos binarios, ZIP, despliegue o intervención física.
- Pendiente: enlazar el scraper nativo para entradas GamingCloud del MASTER,
  guardar edición manual privada y conectar su cierre al exportador
  incremental C13 v2. El scraping nativo actualmente cubre USB escribible;
  no afirmar que el flujo editorial Cloud gráfico funciona hasta validarlo.
  No redistribuir contenido de proveedor sin acreditar derechos.


### C13 · scraping incremental MASTER y biblioteca USB del CLIENT (1.0.13 desarrollo)

- Sustituye la decisión anterior de limitar el scraping a MASTER manual.
  El MASTER usa su cola por biblioteca, gc-id y resource_revision; el
  servicio Kodi existente realiza un paso acotado tras reposo y permite
  desactivarlo en Ajustes. Se requiere capability C13 v2 y Gaming NORMAL.
  El proveedor temporal se cancela antes del traspaso de Kodi. Las
  consultas y la espera del proveedor quedan fuera del bloqueo de sesión;
  los bloqueos launch/editorial/session evitan arranques concurrentes.
- Coincidencia única exacta: selección privada; ambiguos: revisión manual.
  El delta conserva campos existentes, excluye vídeos y datos personales.
  Sin autorización de redistribución Cloud provisionada por el operador,
  ningún resultado se exporta. Con permiso explícito, lotes de hasta ocho
  filas y 8 MiB de imágenes, una entrega pendiente, ACK exacto y preservación
  de la generación anterior; no se modifican contratos ni código Cloud.
- El CLIENT nunca consulta proveedores para GamingCloud. El scraper
  manual USB se limita a entradas particulares escribibles y credenciales
  locales; la detección y relectura offline siguen independientes de Cloud.
- Validación: 28 PASS dirigidas (worker, transporte C13, perfil y gates
  launch) y 7 PASS adicionales de navegación/limpieza/scraper. Dos pruebas
  de socket Unix bloqueadas por EPERM del ejecutor, no FAIL del producto
  acreditado. Compilación sintáctica Python PASS; no recompilación de
  motores/frontend, nuevo ZIP ni intervención física.
- Pendiente: verificar proceso systemd real, UI automática/selector,
  proveedor real y permiso de redistribución, entrega conjunta y recarga
  física. No homologar 1.0.13 aún. NE mantiene el alcance previo, sin
  trabajador C13; la edición Cloud gráfica nativa sigue pendiente.

### Preparación del paquete 1.0.13 (NG/NE)

- `tools/prepare-candidate.py` localiza los árboles runtime por SHA exacto
  del manifiesto y valida todos los archivos antes de compilar; reusa el
  frontend si su recibo acredita el commit, ambos parches, ABI y protocolo.
  Si falta, `--build-frontend` autoriza exclusivamente el relink previsto
  por el constructor existente. No construye firmware, cores ni ports.
- Conserva el checkout y todos los árboles anteriores: exige fuentes limpias
  y crea un directorio nuevo en el audit del laboratorio. El ZIP se verifica
  con el empaquetador existente y `candidate.json` registra HEAD, ABI,
  manifiestos, recibo frontend y SHA del ZIP. No instala ni publica releases.
- 5 pruebas dirigidas PASS (2 nuevas de localización, 3 de limpieza y
  fronteras de empaquetado). No se dispone de los binarios/laboratorio Ubuntu
  en este ejecutor: no se ha generado ni homologado un ZIP.
- Comando en Ubuntu tras sincronizar master por avance rápido:
  `python3 tools/prepare-candidate.py ng --lab-root /home/ubuntu/GitHub/emuelec-lab --build-frontend`.
  Conservar el respaldo instalado y coordinar exclusividad antes de cualquier
  despliegue. NE se construirá con su ABI cuando NG esté listo.

### 1.0.13 · primer arranque físico NG y corrección

- Build Ubuntu de e5f83ebd74f6fdf026bed3d728f0d2359fd2f2d2:
  ocho unidades ES y enlace PASS. SHA frontend
  d6896e2233728f9fae081bfa42e42f10dc424c0e15309ab600a4a60e9cf77c18;
  ZIP fc7b9395a649c65106d00ab80524f7d52131e7ef4903eca605a736bf9fcbfa5b.
- Instalación 1.0.13 NG acreditada por el mantenedor. Primer frontend FAIL:
  theme_setup.py se ejecuta con -IB y no encuentra profiles, porque faltaba
  el bootstrap de módulos locales que usan los demás entrypoints aislados.
  Recuperación Kodi PASS observada, Tvheadend activo, restore_pending=false
  y cloud_session=null. No se acredita cierre Cloud NORMAL por ese diario.
  El catálogo Cloud no estuvo disponible y el proveedor USB tampoco.
- Corrección Python exclusivamente: añadir ruta del runtime empaquetado al
  entrypoint sin retirar -I ni aceptar PYTHONPATH. Prueba dirigida PASS
  invocando el script aislado real, con tema personal preexistente y
  módulo externo simulado. No modifica firmware, motores ni Cloud.
- Reempaquetar 1.0.13 de desarrollo reutilizando el frontend ya construido;
  pendiente segundo arranque físico y validación de catálogo autenticado.

### 1.0.13 · segundo arranque y SRAM GBA USB

- Frontend gráfico y ejecución GBA USB PASS físico informado por el mantenedor.
  Tres cierres RetroArch status=0 mediante L3+R3. El archivo portátil contiene
  content.srm (65536 bytes), content.state (49546 bytes) y configuración mGBA.
  Slots conservados; carga de partida interna FAIL físico informado.
- Discrepancia observada: el broker entrega content.gba, RetroArch persiste
  content.srm/content.state, pero la orden anterior solicitaba game.srm y
  game.state. Se alinean ambos argumentos únicamente para este flujo,
  copiando aliases legacy si el destino no existe, sin borrar ni sobrescribir
  partidas existentes. Se registran tamaños SRAM al iniciar y salir.
- 8 pruebas dirigidas PASS (3 nuevas): orden de lanzamiento, archivo portátil
  serializado y restaurado en otro workspace, aliases conservados, regresión
  BIOS/salida. Motor simulado; la causa y solución requieren nueva prueba
  física de carga de partida sin usar un slot. Sin recompilar binarios.
- Tres selecciones Cloud denegadas tal como exige el catálogo sin autorización;
  USB independiente sigue operativo. Pendiente binding firmado/resolver por
  Cloud, no confundir visibilidad de catálogo con admisión remota.

### 1.0.13 · preparación nativa Kodi

- La entrada Juegos usa DialogProgress de Kodi, con hitos de almacenamiento,
  biblioteca, coordinación Cloud, comprobación PVR y cierre de Kodi. Se conserva
  la cancelación antes de la decisión de admisión, sin mostrar confirmaciones
  nuevas. El fondo de EmuELEC se presenta después de liberar la gráfica.
- Durante STOPPING_KODI se solicita cerrar únicamente el toast 10107. Es una
  medida visual de mejor esfuerzo; no modifica Elementum, otros addons ni los
  servicios, y no garantiza ocultar avisos emitidos después de finalizar el
  script. Errores de admisión y recuperación siguen visibles.
- 3 pruebas dirigidas PASS (1 nueva, 2 regresiones); Kodi simulado. No se
  recompilan motores ni frontend. Pendientes validación visual y diagnóstico
  del nuevo fallo de inicio comunicado con Cloud actualizado en MASTER NG.

### 1.0.13 · separación de runtime GamingCloud

- Evidencia física MASTER NG 21/12: systemd migró el RuntimeDirectory público
  del frontend a /run/private al lanzar la unidad Cloud (19:45). El primer
  juego salió correctamente, pero el frontend perdió su directorio. La
  segunda unidad falló con 233/RUNTIME_DIRECTORY (File exists, 20:02).
- La unidad de juego administra masqelec-retro-game-runtime sin Preserve;
  un bind RW solo en su namespace conserva la ruta lógica del lanzador
  acreditado. El frontend conserva su propio RuntimeDirectory. El recurso
  remoto sigue entregado por bind RO, con seccomp y gates sin cambios.
- La recuperación retira la unidad de juego fallida antes del frontend y
  supervisor, tras verificar cgroups vacíos y ausencia de recuperación
  pendiente. Entre juegos solo se retira la unidad de juego terminada antes
  de otra reserva; se registran los errores del gestor de unidades.
- 9 pruebas dirigidas PASS (5 nuevas y 4 regresiones); opciones de systemd y
  lifecycle simulados. Pendiente comprobar dos lanzamientos Cloud consecutivos
  y USB en el mismo arranque NG, junto al progreso nativo. No se recompilan
  binarios ni se alteran datos persistentes o Cloud.

### 1.0.13 · disponibilidad y traducciones

- Mantenedor confirma funcionamiento tras la separación del runtime de juego
  (sin detalle de los casos individuales). El catálogo muestra explícitamente
  plataforma, formato, lectura remota o admisión de sesión no habilitados;
  no se incorporan motores ni se amplían los permisos del contrato Cloud.
- RetroArch recibe user_language=3 (español) en la configuración adicional
  compartida de los juegos Cloud/USB/LOCAL. Se preservan hashes de los perfiles
  base, guardados y demás preferencias. Verificación física pendiente.
- EmulationStation ya siembra system.language=es_ES sin sobrescribir elecciones
  nativas. La fuente ES fijada (3097bf6) usa gettext solo con HAVE_INTL en Linux:
  falta verificar el binario y empaquetar el catálogo español correspondiente.
  No se relanza la compilación hasta acreditar qué soporte está presente.
- 8 pruebas dirigidas PASS (1 prueba nueva con cinco escenarios, 7 regresiones);
  sin despliegue, recompilación ni cambios Cloud.

### 1.0.13 · catálogo español nativo

- Mantenedor acreditó HAVE_INTL=YES en el grafo de compilación NG. Se
  reutiliza el ejecutable existente; no se recompila ES ni ningún motor.
- El empaquetador extrae exclusivamente el PO es_ES del ES fijado 3097bf6
  (blob de476207ff585ddd89e7fb54b8000e1cc65a6023), genera el MO con msgfmt
  y comprueba MENÚ PRINCIPAL/SALIR. El MO y LC_MESSAGES privado quedan en
  SHA256SUMS; no se modifican locales de KodiELEC. La preparación automática
  pasa build/r13-es como fuente sin duplicar ni clonar el repositorio.
- LC_MESSAGES=en_US.UTF-8 con LANGUAGE=nativo (es_ES por defecto) evita
  el bloqueo de gettext por LC_ALL=C/C.UTF-8. Solo el hijo ES cambia el
  directorio a bin para el bind relativo ./locale/lang del ES acreditado.
  Se conserva la elección nativa del usuario y no se modifica el firmware.
- 5 pruebas dirigidas PASS (2 nuevas y 3 regresiones), incluyendo gettext
  libc real en host con MO sintético y locale privada. Quedan pendientes
  compilación del catálogo completo con msgfmt en Ubuntu y comprobación
  visual NG; la generación del ZIP valida el catálogo real antes de empaquetar.
  Sin nuevas compilaciones de ejecutables ni cambios Cloud.

### 1.0.13 · reducir sobrecarga de la sesión GamingCloud

- TrustedTree recorre prefijos compartidos y combina los archivos exigidos con
  el escaneo de lib en una sola visita por nodo y verificación. Conserva los
  dos controles antes/después del IPC, propietarios, permisos, descriptores,
  identidad de montaje, archivos requeridos y rechazo de enlaces.
- No se inician nuevas peticiones de imágenes de la sesión mixta mientras
  se prepara/ejecuta un juego Cloud. Una petición ya en vuelo puede concluir;
  la publicación reanuda al terminar. No afecta al catálogo ni a las partidas.
- El control periódico de juego Cloud pasa de 250 ms a 1 s, como el frontend
  USB/LOCAL. Los gates PVR, Kodi, cgroups, admisión y recuperación permanecen.
- El diario desglosa las operaciones IPC de inicio/admisión/cierre en
  trust_pre, cloud y trust_post (segundos); sin rutas, tokens ni contenido.
  No se registra una línea por imagen. Conservar lectura directa REMOTE_READ.
- 16 pruebas dirigidas PASS (2 nuevas y 14 regresiones; una adicional omitida
  por faltar ZIP Cloud histórico). Cinco pruebas de recorridos con raíz
  sintética normalizada en el ejecutor; tres pruebas de topología NG capturada
  sin normalización. Sin compilación ni despliegue. Ahorro real en NG pendiente
  de medir. Eliminar procesos Python por llamada requiere acordar transporte
  persistente con Cloud; no se cambia el contrato unilateralmente.

### Ampliación de plataformas · candidatos MAME

- Inventario comunicado por el mantenedor: diez núcleos iguales en NG/NE; no se recompilan. SDK KodiELEC local confirmado para ARM hard-float y AArch64.
- `tools/build-mame.py` reutiliza las versiones y SHA-256 de las recetas de KodiELEC `coreelec-21` para MAME 2003-Plus y MAME 2010. Extrae y compila en un directorio nuevo del laboratorio; no instala en el sysroot ni cambia firmware, Cloud o los paquetes vigentes. Conserva binario, licencia, recibo, dependencias ELF y log por ABI. Trabajo secuencial con paralelismo limitado.
- Tres pruebas host del gate ABI y sintaxis Python: PASS. Compilación cruzada real, dependencias en destino, compatibilidad ROMset y homologación física pendientes. No se registra ningún motor nuevo como disponible ni se incorpora a ZIP sin verificar el resultado y la política de licencia.
- MAME 2003-Plus preferido para arcade clásico; MAME 2010 opcional según rendimiento. FBNeo se conserva. Los sets MAME y FBNeo no son intercambiables; la admisión remota de juegos con dependencias sigue pendiente de su contrato.

### Coordinación Cloud 2.3.43 RC4 · 2026-12-22

- Referencia de integración Cloud: `6366975c3fe5195e8b860be70532002d5d612d3a` (`feature/gamingcloud-integration`), issue #8. ACK del traspaso técnico: IPC persistente sin cambio de contrato; conservar cliente actual, CONTROL/BULK y PREPARE directo por gc-id.
- Evidencia física comunicada por Cloud (MASTER NG, RC3 → RC4, muestras limitadas): PREPARE 6269 → 359 ms; identificación FUSE 6241 → 336 ms; VIEW 664 → 11 ms; OPEN 102 → 95 ms; HANDOFF 129 → 129 ms; ATTACH 114 → 111 ms; RELEASE 111 → 109 ms. No son garantías de latencia; VIEW depende de caché. No constituye una nueva prueba física EmuELEC.
- Mantener REMOTE_READ, montaje Cloud de solo lectura y persistencia de juegos Cloud en userdata interno. Para USB escribible, preservar datos particulares portátiles en el volumen propietario según la política existente; USB/LOCAL independientes de Internet.
- Próxima ventana autorizada: medir selección→GAME_START→PREPARE/HANDOFF/ATTACH→primer frame realmente visible (o, por separado, audio activo como proxy), salida y recuperación Kodi. Comparar arranques frío/caliente con el mismo juego y distinguir tiempo de frontend/supervisor, IPC, motor y E/S. No repetir R09 sin regresión y no modificar controles ni montar otra biblioteca para ganar latencia.
- RC4 es candidato Cloud estable para integración; CLIENTES y NE pendientes de homologación. Continúa separadamente la compilación MAME NG/NE; formatos multidisco, BIOS y dependencias arcade quedan sujetos a verificación específica. Ninguna intervención física ni cambio de cliente por este ACK.

### MAME · compilación cruzada acreditada, integración de laboratorio

- Resultado comunicado por el mantenedor: cuatro binarios compilados con SDK KodiELEC y las fuentes fijadas. ABI/exportaciones verificadas por `build-mame.py`, sin errores. Los hashes completos quedan fijados en `tools/mame_overlay.py`. MAME 2003-Plus depende de libm y libc; MAME 2010 añade libstdc++, libgcc_s y libz. Falta comprobar carga y rendimiento reales en destino.
- `prepare-candidate.py --mame-build <directorio>` añade únicamente los dos binarios fijados de la ABI elegida, con verificación de recibos, SHA-256, ABI, licencias y referencias de fuente. Se actualiza el registro de integridad; no se recompila ningún componente existente. El empaquetado ordinario sin esa opción permanece sin MAME.
- Directorios USB: `emulators/roms/mame/` (MAME 2003-Plus; alias mame2003-plus/mame2003_plus), `mame2010/` (MAME 2010), `arcade/` y `fbneo/` (FBNeo). Identidades y perfiles independientes. No se convierte ni selecciona un ROMset por nombre; el usuario elige directorio/motor. No se habilita arcade remoto ni se promete el cierre de dependencias, CHD, BIOS o persistencia NVRAM hasta verificarlo.
- Las versiones fijadas de MAME tienen licencias no comerciales. Los ZIP con MAME son candidatos de laboratorio para uso no comercial; no se incorporan a la distribución de clientes por defecto. Revisar condiciones de licencia y disponibilidad del código fuente antes de cualquier distribución.
- Pruebas host dirigidas: 10 PASS (3 MAME, 2 formatos remotos, 2 preparación de candidato, 3 limpieza/proyección); sin ejecución real de motores nuevos, sin ZIP final construido aquí y sin intervención física.

### Candidatos MAME 1.0.13 y siguiente lote NG/NE

- Empaquetado comunicado por el mantenedor, fuente `00ef784fa9d01af229c5d176c07bceb77fd3f6af`: NG `emuelec-1.0.13-00ef784fa9d0-ng-wpi6farn`, ZIP SHA-256 `4c674d5fd3b96acd0645ff356a26f8a20766e23b93a816516ffda14572ee98b9`, manifiesto `961a6a8f318dfd268b7389d8ad9c4b945c68f7eaa08050aaadaf8c75a7fd532f`; NE `emuelec-1.0.13-00ef784fa9d0-ne-hivlz_sp`, ZIP SHA-256 `3d8e5596676c0c5d1730269d421981e6c25a4ff85c00d23c086bb18f3c6cd4f4`, manifiesto `165d7c35c52f13410e1564d0fdc406c590e4fb11615c664a248e0b0b96788fde`. MAME_LAB_OVERLAY y catálogo español PASS en ambos. NG reutilizó frontend; NE recompiló ocho unidades y enlazó correctamente. Candidatos no homologados físicamente.
- `tools/build-platform-cores.py`: lote independiente PicoDrive (Sega 32X), melonDS (Nintendo DS), Mupen64Plus-Next (Nintendo 64), fijado a archivos fuente de recetas KodiELEC/EmuELEC. Reutiliza SDK, guardia ABI y logs del constructor MAME. PicoDrive baseline C sin ASM ARM; melonDS software/offline; Mupen GLES3 sin paralelo/Vulkan. Son opciones de compilación a validar, no acreditación de rendimiento. Fallos parciales no impiden conservar/completar los otros builds. Sin instalación o empaquetado automático. Cinco pruebas host de parámetros/probe PASS; compilación real pendiente.
- PSP/PPSSPP y Dreamcast/Naomi/Atomiswave/Flycast requieren verificar dependencias y submódulos: recetas de referencia PPSSPP `f8261ae7ff93baa30f94214965547ed0f124da14`, Flycast `bf2bd7efed41e9f3367a764c2d90fcaa9c38a1f9`. El probe SDK registra presencia de bibliotecas/cabeceras relevantes por ABI, no certifica compatibilidad. No activar plataforma/BIOS/ROMset ni redistribuir motores sin revisión de licencia, integridad y pruebas.

### Lote de plataformas · reintento dirigido

- Resultado comunicado de `audit/platform-cores-iiquyw39`: Mupen64Plus-Next NG compilado, SHA-256 `c1b83e60be6bbcd8bc513b1471c22a8a469253b8eb25ba6365688b520ac4311f`, dependencias EGL/GLESv2/libstdc++/libm/libgcc_s/libc. Los otros cinco candidatos fallaron. No se habilita el motor hasta cerrar integración y pruebas físicas.
- PicoDrive: el fallback de revisión Git en el tarball produce el comodín `???` y argumentos inválidos (jni/comillas); se fija GIT_REVISION a la revisión fuente. melonDS: macro bind de tres argumentos interfiere con libstdc++ GCC 13; preinclusión de <functional> en C++ evita la colisión observada. Mupen NE: símbolos `__aarch64_ldadd*` sin resolver; `-mno-outline-atomics` para C/C++ AArch64 genera atomics de línea base, sin introducir una variante de libgcc. Soluciones pendientes de compilación cruzada real.
- `--retry-from` conserva la auditoría anterior, reutiliza archivos fuente cotejados por SHA-256 y copia solo el binario NG acreditado por hash/recibo/ABI/licencia. No repite el probe SDK en el reintento. Deben recompilarse los cinco intentos fallidos al cambiar parámetros; no se repite MAME, frontend ni el éxito NG.
- Probe SDK comunicado: EGL/GLES2/GLES3, ALSA, FFmpeg y zlib presentes en ambos; SDL2/libpng/libzip no localizados en las rutas inspeccionadas. Pendiente localizar dependencias existentes de laboratorio, no se afirma ausencia en firmware ni se reconstruye todavía.
- Siete pruebas host PASS y sonda sintética de preinclusión C++ con macro bind PASS; compilación cruzada, empaquetado y homologación de los nuevos motores siguen pendientes.

### Reintento de plataformas: melonDS NE

- Evidencia de compilación facilitada por el mantenedor: `platform-cores-vlssvg5o` contiene cinco éxitos verificados por el constructor (PicoDrive NG/NE, melonDS NG y Mupen64Plus-Next NG/NE). Único fallo pendiente: melonDS NE en el enlace de Teakra (`__aarch64_ldadd4_acq_rel`, `__aarch64_swp1_acq_rel`). No equivale a homologación física.
- Aplicar también a melonDS NE `-mno-outline-atomics` en C/C++; el mismo ajuste permitió completar Mupen NE. Conservar los argumentos NG y el resto de motores.
- Reintento con múltiples `--retry-from`: usar `platform-cores-vlssvg5o` para los cinco binarios y `platform-cores-iiquyw39` para archivos fuente fijados por SHA-256. Verificar recibos, ABI, dependencias, hashes de binarios fijados y blobs de licencia upstream; preservar las auditorías originales. Solo recompilar melonDS NE.
- Siete pruebas host dirigidas PASS. Compilación NE pendiente de ejecución en Ubuntu; empaquetado e integración física pendientes. Sin cambios Cloud, firmware, frontend ni MAME.

### Lote Sega 32X / Nintendo DS / Nintendo 64 — compilación completa e integración local

- Evidencia del mantenedor: `platform-cores-wbv2ob4o`, `BUILD_COMPLETE=1 FAILED=`. Se reutilizaron cinco binarios; melonDS NE compiló con SHA-256 `316a08d0ae3412e4f70199f73afa82369a3a5b7a06b08f0221bac84735ad7ce9`. Seis hashes fijados en verificador compartido entre constructor y empaquetador; no hay nuevas compilaciones.
- `--platform-build` explícito incorpora los tres núcleos del ABI seleccionado con recibos, licencia upstream, referencia de fuente y registro SHA-256. PicoDrive prohíbe el uso comercial: lote exclusivamente de desarrollo no comercial; no se añade a ZIP por defecto ni se distribuye a clientes. MAME sigue siendo un overlay separado y optativo; puede combinarse en laboratorio.
- Catálogo local/USB: `sega32x` (alias `32x`, `.32x/.bin`), `nds` (alias `nintendods`, `.nds`), `n64` (alias `nintendo64`, `.n64/.z64/.v64`). Visible solo si el núcleo exacto está registrado; Cloud puede mostrar entradas pero no adquiere autoridad REMOTE_READ. Sin nuevos formatos de disco, 64DD ni DSi.
- melonDS usa el fallback FreeBIOS descrito por el código libretro de la revisión fijada; incorporación de BIOS/firmware particulares, controles táctiles y compatibilidad real pendientes. N64 GLES y rendimiento/JIT, PicoDrive SH2 y guardados deben comprobarse en destino. No se alteran seccomp ni montajes; scraping automático para nuevos sistemas pendiente.
- Validación host: 7 pruebas constructor, 3 overlay, 3 MAME y 2 preparación de candidato PASS. No se han ejecutado juegos ni generado ZIP en este entorno. Siguiente: empaquetar ambas ABI reutilizando frontend y runtime existentes, comprobar en MASTER NG coordinado y luego NE. Sin cambios Cloud, firmware o publicación para clientes.

### ZIP de desarrollo con 15 núcleos — confirmación del mantenedor

- Fuente `109d7fc6374ffb774c1d134d229922620101dc24`. Ambas ABI `BUILD_COMPLETE=1`, `MAME_LAB_OVERLAY=PASS`, `PLATFORM_LAB_OVERLAY=PASS`, frontend reutilizado, catálogo español PASS. Sin nueva compilación de los 15 núcleos.
- NG: `audit/emuelec-1.0.13-109d7fc6374f-ng-lsg31ky5/script.emuelec.masqelec-1.0.13.zip`, SHA-256 `0be0dbcb224056a89faed1b678871027e6d8b53c04642a7b400aba576820bf6b`, manifiesto `3cafd2e44028b097b59d908b4937003be32d23326b8adf6cb75d20538b74db10`.
- NE: `audit/emuelec-1.0.13-109d7fc6374f-ne-us3qmguy/script.emuelec.masqelec-1.0.13.zip`, SHA-256 `025d44c5c80012dcc8384d35c7ad1018075cd75fc610fc3251ed87e4aaaa9aeb`, manifiesto `1bee9373a055c2036c6c3e10ea07edf80b47cb39776e50cba718503891cf16cc`.
- Paquetes de laboratorio no comerciales; no instalados ni homologados físicamente por este hito.

### Siguiente lote: Dreamcast / PSP

- Constructor independiente `tools/build-disc-cores.py`, revisiones fijadas por las recetas EmuELEC `flycastsa` (`bf2bd7efed41e9f3367a764c2d90fcaa9c38a1f9`) y `PPSSPPSDL` (`f8261ae7ff93baa30f94214965547ed0f124da14`), contrastadas con sus CMakeLists y gitmodules. Checkout Git por commit y submódulos selectivos por gitlink, no HEAD flotante; licencia principal verificada por blob. Nuevo directorio de auditoría, no modifica firmware ni los lotes previos.
- Flycast Libretro GLES3, libzip/libchdr/zlib/zstd incluidos, sin SDL standalone ni Vulkan. PPSSPP Libretro GLES, FFmpeg del SDK (probe previo positivo para sus cabeceras/bibliotecas, versión/API aún por comprobar en CMake), libpng/libzip incluidos, no SDL standalone ni Vulkan. CMake aislado al sysroot, flags ARM32 hard-float y NE sin outlined atomics. Mantener distintas configuraciones y builds por ABI, exportaciones Libretro/ELF/NEEDED/recibos verificados al terminar.
- Cinco pruebas host dirigidas PASS. Configuración y compilación cruzada pendientes en Ubuntu; no se amplía aún el catálogo, no se incorporan assets/BIOS ni se concede acceso GamingCloud. Si faltan dependencias o patches, examinar logs antes de ampliar el SDK. Ningún cambio Cloud o deployment.

### Disc cores: compilación acreditada e integración inicial

- Cuatro binarios verificados por el mantenedor, seis pruebas del constructor PASS; hashes fijados en disc_overlay.py. Overlay explícito de desarrollo, assets PPSSPP desde blobs Git de la revisión fijada. No recompila ni altera Cloud.
- Dreamcast CHD y PSP ISO/CSO por Libretro en catálogo USB; PSP deja de ser standalone. Recursos PPSSPP en system_directory temporal, verificados por registro. Sin autorización REMOTE_READ nueva. Naomi/Atomiswave, GDI, BIOS Dreamcast externa, revisión completa de licencias de recursos y dependencias, pruebas de persistencia PSP y pruebas físicas pendientes. No distribuir a clientes.

### RC5 — corrección de compatibilidad antes del empaquetado (2026-12-22)

- Base EmuELEC `946e836e1ce8471c7b1431764c8d6b31842e4df3`; contrato Cloud `5cab184b3ae43acf3395651950421d86a1f3c8a3`, `gaming-mixed/1` + `direct-content/1`. Se mantiene el digest de conjunto opaco según DIRECT_CONTENT_V1, comprobado entre las tres transiciones.
- Restaurada la lista REMOTE_READ antigua RC4; 32X/N64/NDS/PSP y aliases nuevos requieren negociación RC5 y formato fijado. El dispatcher pasa las selecciones admitidas (incluidos conjuntos) al puente raíz; los tokens del supervisor, el motor registrado y PREPARE/HANDOFF/ATTACH siguen siendo las puertas de ejecución. La oferta simple no puede sustituir un conjunto firmado. Límite de HANDOFF/credencial de juego de 64 KiB, coherente con IPC CONTROL. La limpieza se limita al directorio de reserva sin montajes activos.
- 32 pruebas dirigidas PASS en la copia de fuentes del commit (11 direct-content, 5 navegación, 2 formatos, 2 discos, 3 overlays, 1 GDI, 8 BIOS). Suite preliminar: 192 pruebas, 13 omitidas; errores de infraestructura por sockets AF_UNIX restringidos, raíz overlay no admitida y fuentes ES del laboratorio ausentes. No es una regresión completa acreditada. El mantenedor comunicó PermissionError de compileall por __pycache__ preexistentes; usar compile() en memoria y -B, sin cambiar permisos del repositorio.
- Pendiente ejecutar regresión en Ubuntu con sus fixtures, empaquetar 17 núcleos por ABI usando los tres overlays acreditados, y homologar en MASTER NG coordinado. NE Cloud continúa bloqueado. Sin nuevas compilaciones cruzadas, instalación, modificación Cloud, distribución de BIOS ni publicación de ZIP para clientes.

### RC5 — candidatos NG/NE verificados en Ubuntu (2026-12-22)

- Fuente inmutable de ambos paquetes: `eb92672265bb83f8ee16a7a415fdea60783fb2c2`. Evidencia del mantenedor: SYNTAX=PASS, 194 pruebas contabilizadas, 180 PASS y 14 omitidas (5,475 s), sin fallos. Las omisiones no se consideran PASS. Los tres overlays MAME/plataformas/discos y el catálogo español pasaron; frontend reutilizado en ambas ABI; BUILD_COMPLETE=1.
- NG: `audit/emuelec-1.0.13-eb92672265bb-ng-lkv2sx6l/script.emuelec.masqelec-1.0.13.zip`; SHA-256 `518d00fd4505fa7274040b986b94aad6cec6efae3cbb149b55231ce9c475848e`; manifiesto `1baa9caf572a9f96c8dd5e7c2a0cbcb27ec533aaaeddd7befaa5c35ef43da5e5`.
- NE: `audit/emuelec-1.0.13-eb92672265bb-ne-qmrg8q_r/script.emuelec.masqelec-1.0.13.zip`; SHA-256 `5e25a9a6003d922db0deb50369baecd87fff31b8d7003a60e867104526448ca6`; manifiesto `52c421c24b4b56829cc2a581f5f471d76f4ee5d2097ea8c7c09c1d13851a2922`.
- Próximo hito: ventana exclusiva MASTER NG con Cloud RC5 operacional y candidato NG anterior disponible para rollback. Probar primero ROM sencilla por USB y REMOTE_READ, luego conjuntos privados realmente admitidos (MAME/FBNeo, disco y BIOS según política), guardar/cargar, salida, Kodi y cierre Gaming. No repetir compilaciones ni instalar NE hasta su ventana; Cloud NE aún no homologado. Sin distribución a clientes ni cambios de firmware, Cloud o código funcional en este registro.

### RetroBat — planificación de migración a GamingCloud 5 TB (2026-12-22)

- Cloud RC6 observado en `dbd137f9e3afae27576202dec1a0d7066e781e76`. El mantenedor comunica nueva cuenta empresarial vacía; no se ha intervenido sobre su montaje.
- Inventario facilitado: RetroBat 24,623 GiB, roms 15,088 GiB, bios 2,919 GiB, emulationstation 2,455 GiB. Las fichas existentes no equivalen a ROMs disponibles (MAME 2927 fichas frente a 601 ZIP; Mega Drive 1156 frente a 466 ZIP). No publicar fichas huérfanas.
- `tools/plan-retrobat.py` genera exclusivamente un JSON local de planificación: identifica cartuchos con una sola ROM compatible, preserva nombre de archivo, clasifica SMS/32X por formato, bloquea parches/colisiones/rutas indebidas, cruza gamelist e imágenes estáticas existentes, y valida BIOS conocidas por el registro del addon. No extrae archivos, no utiliza credenciales ni escribe en la nube. Las declaraciones arcade esperan identificación ROMset + dependencias; PC Engine y otros sistemas no integrados quedan pendientes. No migrar ejecutables Windows, vídeos o configuraciones personales al catálogo compartido.
- Cuatro pruebas sintéticas PASS. Siguiente: ejecutar plan sobre biblioteca real, revisar conteos, autorizar contenido y preparar importación por lotes más reutilización C13. El JSON contiene nombres y metadatos particulares; no publicar en GitHub. Todos los temas requieren inspección de XML, licencias y compatibilidad visual/rendimiento antes de incorporarse. Sin nueva compilación de destino, despliegue o cambio Cloud.

### RetroBat — primer plan real y staging local

- Evidencia Ubuntu: READY=2685, HELD=1006, 6.650.471.565 bytes de ROM previstos (aprox. 6,19 GiB), 2685 fichas asociadas, 2681 con referencias de imagen existentes. No equivalen a homologación física ni verificación de imagen completa.
- Diez BIOS con MD5/tamaño esperado y SHA-256 calculado; tres con hash distinto (`bios_CD_U.bin`, `firmware.bin`, `scph1001.bin`). No activar grupos DS/Sega CD incompletos; conservar únicamente BIOS verificadas en la preparación privada y usar admisión vigente. Arcade 728 ZIP pendientes, PC Engine 217 ZIP pendientes; no inferir ROMsets por nombre.
- `tools/stage-retrobat.py` prepara un directorio nuevo en filesystem local: copia/descomprime exclusivamente los miembros planificados tras contrastar fuente/formato/tamaño; lectura ZIP hasta EOF (CRC), SHA-256 de cada archivo, control de cambios durante copia y comprobación de BIOS. Separa `library/roms`, `library/bios` de `editorial/index.json` y blobs de imagen por digest; filtra campos C13 y nunca incorpora estadísticas, vídeos, rutas Windows ni ejecutables. Los blobs se comprueban con el verificador de cabecera existente (no implica decodificación completa). El staging falla sin publicar el directorio final si hay error de contenido; no modifica origen ni montaje. Las copias legítimas y el derecho de uso/publicación de metadatos requieren confirmación del mantenedor antes de su transferencia.
- Siete pruebas sintéticas PASS (4 planificación, 3 staging). Ejecutar sobre plan real, revisar recibo y coordinar inventario RC6 antes del paso de transferencia y enlace editorial C13. Sin paquetes NG/NE nuevos, sin cambios Cloud y sin intervención física.

### RetroBat — staging real completado

- Evidencia del mantenedor: `retrobat-stage-20261222-182813`, STAGE_COMPLETE=1, CLOUD_UNCHANGED=YES, SOURCE_UNCHANGED=YES. 2685 ROM (6.650.471.565 bytes), 10 BIOS, 2685 fichas editoriales, 2676 con imágenes aceptadas por guardas de cabecera y 2651 objetos únicos (194.665.396 bytes). Manifest SHA-256 por recurso preparado, no se ha probado ejecución.
- Primer intento bloqueado por espacio; comprobación posterior sobre el mismo directorio audit: 50,96 GiB libres, 6,19 GiB de ROM. Reintento completado sin modificaciones del importador.
- Ceder coordinación de la transferencia al proyecto Cloud RC6 (cuenta empresarial 5 TB); preservar separación: library contiene ROM/BIOS; editorial es privado y se enlazará al inventario autenticado mediante C13/2 tras confirmar derechos. No enviar el JSON local o archivos editoriales a GitHub directamente. Los 728 ZIP arcade siguen retenidos hasta identificar ROMset/dependencias. Sin nueva instalación, pruebas físicas ni compilaciones.


## RC7 editorial media consumer — development

Cloud RC7 b1007044169920a1864684bbbffdf21b84436a79. EmuELEC transport, supervisor pin and RO projection implemented; receipt pin IDs must be 64 lowercase hexadecimal characters as in Cloud Pins.release. No disk quota. Legacy IPC projection retained. Physical sandbox visibility, extensionless PNG/JPEG/WebP decoding, and crash ordering (Cloud reconciliation versus frontend cgroup termination) are not yet accredited. Do not distribute or install as a validated RC7 release until these checks pass. No changes to Cloud.


### RC7 Ubuntu regression

Operator result for 890299353a9e9081fac431023e98e6b780dcd081: 210 tests, 196 passed, 14 skipped, zero failures/errors, exit 0. Pinned ES ImageIO.cpp uses FreeImage_GetFileTypeFromMemory and FreeImage_GetFileType; extensionless decoding is supported by the source design, actual NG/NE decoding and sandbox visibility remain unverified. Supervisor executable mode restored. Crash ordering remains open; no physical release approval.


### RC7 editorial preparation regression

Operator validation at 692ab692ad7b435343a1d6ce8996b46c84c3fe8e: 213 tests, 199 passed, 14 skipped, zero failures/errors, exit 0 (6.017 s). Separate root test_gaming_ipc.py: 11/11 passed (0.713 s). Synthetic editorial preparation tests pass; actual producer mapping, import, extensionless texture/size decoding and physical sandbox/pin lifecycle remain pending. No physical release approval.


RC7 frontend: extensionless raster size detection and early file closure; ImageIO.cpp rebuilt into libes-core.a. Third patch digest required by packaging. Pending ARM compilation and physical verification. Existing MaxVRAM retained. Rescale failure and peak decode memory remain separate open hardening items.

### R20 — Arcade cache consumer 1.0.16 (development, not physically qualified)

Cloud R19-E reported R19 physical recovery PASS; R20 identified remote
arcade ZIP random I/O as the bottleneck. See [R20-ARCADE-CACHE.md](R20-ARCADE-CACHE.md).
The consumer implements optional negotiated arcade-cache/1 and keeps the
RC17 direct and historical recovery paths. RC18 live contract testing,
Ubuntu full regression, candidate packaging and physical validation remain
required. Do not install on MASTER or distribute to clients until both
projects have qualified their coordinated candidates.

### R21 — presentation and video settings 1.0.17 (25/12/2026)

Carlos confirms 1.0.16 installed and games run; arcade first/repeat PREPARE
timings improved with Cloud RC18. Visual progress and first frame are not yet
qualified. R21 addresses the native handoff, graphics panel, menu background,
Libretro video settings and immediate Kodi return, and retires the obsolete
Kodi scraper UI/idle scheduler. See [R21 presentation](R21-PRESENTATION.md).
Cloud RC18 and 18 core binaries remain unchanged. Ubuntu full regression,
new NG/NE frontend receipts, ZIP packaging and physical validation pending.
No install or client distribution from this source change.

## R21 — 1.0.19, seguimiento físico (26/12/2026)

- 1.0.18 NG: Carlos confirma avance en transiciones, ajustes de vídeo y retorno; PC Engine sigue rechazado. Diario físico: systemd arranca la unidad, pero el consumidor devuelve `Bind remoto no acreditado` antes de RetroArch; otro juego ejecuta y libera normalmente.
- 1.0.19 deriva un destino privado `content.pce` para el recurso principal PC Engine (no cambia el nombre firmado, la revisión, el descriptor, el núcleo ni la verificación RO). Evita escapes de espacios de systemd para esta plataforma. Las rutas de dependencias arcade y discos se conservan; no atribuir un fallo de esas plataformas a la misma causa sin evidencia.
- Fondo arcade de neón aprobado por Carlos, sin icono compuesto en el centro; progreso sobre negro, centrado, con cuenta de bytes real cuando está disponible. Retorno con fases correspondientes a guardado USB, liberación Cloud y recuperación del catálogo; el splash nativo de ES se vuelve a mostrar al recargarlo. No se simulan porcentajes ni se cambia el modo HDMI.
- Reutilizar frontend y los 18 núcleos acreditados. Validar de nuevo PC Engine con nombre con espacios, aspecto por defecto, MAME frío/caliente, USB y recuperación Kodi. Candidato de desarrollo; no distribuir a clientes. R22 ports permanece aplazado.

## R21 — 1.0.20, textos de transición y perfil N64

- Carlos observa caracteres deformados en mensajes de progreso y tirones/sonido entrecortado en N64. Los textos BGRA empaquetados usan frases ASCII, sin modificar la traducción española de ES.
- Auditoría del núcleo fijado `222acbd3f98391458a047874d0372fe78e14fe94` (`libretro/libretro_core_options.h`, `custom/mupen64plus-next_common.h`, `libretro/libretro.c`, Makefile): GLideN64, RSP HLE y DYNAREC ya son las opciones del binario NG/NE. La resolución 4:3 de fábrica del núcleo es 640x480 y la panorámica 960x540; el filtro híbrido advierte de coste en GPU limitadas. El perfil inicial utiliza 320x240, 640x360 panorámico, factor nativo 1 y desactiva el filtro híbrido. No cambia reloj, frameskip, emulación de framebuffer, sincronización ni resolución HDMI.
- El dispatcher compartido LOCAL/USB/Cloud configura `core_options_path` únicamente para `mupen64plus-next`: archivo privado por juego, inicializado una vez, preservando cualquier opción ya existente. Los ajustes de aspecto de ES y el guardado previo permanecen independientes. La persistencia real de opciones modificadas en el menú RetroArch debe comprobarse físicamente, incluido el broker USB.
- Mantener binarios y frontend acreditados, Cloud intacto y ports aplazados. Comparar misma escena/juego N64 antes/después, fluidez, audio y guardado, y verificar transiciones. No afirmar FPS ni mejora cuantitativa medidos hasta homologación física.
- Regresión del cambio en el entorno de revisión: 77 pruebas específicas superadas; suite completa 278 pruebas (1 fallo, 15 errores, 13 omitidas) con exactamente los mismos tests fallidos y errores que la copia base 1.0.19 (272 pruebas), por restricciones de sockets y acreditación del filesystem del entorno. Repetir la regresión completa en Ubuntu antes de empaquetar; no es una homologación física.

### R21 — N64 physical A/B, preparation

- 1.0.20 at a48e239e4e50968e6617bda874595404f75cf47d: Ubuntu regression PASS (278 tests, 264 passed, 14 skipped); NG and NE package builds PASS (operator evidence). Banjo-Kazooie confirmed as the N64 test title.
- See [N64 performance comparison](R21-N64-PERFORMANCE.md): pinned RetroArch 850cc561 implements the two extensions required by GLideN64's threaded renderer; the core option is startup-only and warns about input lag. Added read-only sampling tool and five synthetic regression tests. No runtime/default changes and no new package until physical evidence.

## R22 — Galaxy local NG

- Piloto opcional 1.0.21: runtime ARM64 privado, selección local y juego aislado; sin IPC native-ports/1.
- Pruebas sintéticas del overlay y del ciclo de unidad; compilación ARM64 y pruebas físicas pendientes.
- Véase [R22-GALAXY-LOCAL.md](R22-GALAXY-LOCAL.md). NextOS no está habilitado.


## R25 — separación de motores de ports (27/12/2026)

Decisión y ACK saliente: [R25-PORTS-ARCHITECTURE.md](R25-PORTS-ARCHITECTURE.md).
Se introduce el overlay opcional de motor local acreditado R25 en NG,
manteniendo compatibilidad explícita con el runtime /1. No habilita
Galaxy NE o GamingCloud, no modifica el idioma español ya validado ni
recompila los componentes R24. Menú, mandos, compilación del motor,
regresión Ubuntu, empaquetado 1.0.29 y homologación física pendientes.

## R27-B — 1.0.33 visual handoff (MASTER NG physically validated)

See [visual handoff](R27-VISUAL-HANDOFF.md): fix duplicate cold start on
game exit, native empty setup swaps and initial theme animation; shared
committed frame, no overlapping renderers. On 2026-12-28, Ubuntu reported
397 tests (383 passed, 14 skipped), both complete source frontend builds,
and NG ZIP integrity. Carlos reported all nine physical MASTER NG checks
passed, including RetroArch and Galaxy, catalog selection, Kodi return and
Cloud/Tvheadend. NG ZIP SHA256:
`cfa021a9a2069ad050d0dfa73d31968c10e7e1653abbb3bbafada18314d1736f`.
NE ZIP/physical acceptance and full disk-loss recovery remain pending.

## R27-FIX — 1.0.34 (source candidate)

[Scope and recipe](R27-FIX.md): prefer the south confirm button in KodiELEC
ES only, keep the existing preference override and game maps, and remove
the native duplicate return label while keeping opaque handoff artwork.
Directed native and package checks passed in review; Ubuntu full regression,
both ARM builds, NG package and physical recheck are still required.
Cloud, Tvheadend, game engines and recovery protocol are not modified.

## R28 — 1.0.35 (source candidate)

See [R28 candidate](R28-CANDIDATE.md). Both patched frontends have been
compiled in Ubuntu and reported PASS. The presentation-only NG repackager
uses the accredited 1.0.33 ZIP, original Iconic ES archive, pinned locale
catalogues, and existing R28 build receipts. Full candidate packaging and
physical checks are still required; no new NE base is available.

## R29 — offline download queue foundation (development)

See [R29 GamingCloud Offline](R29-GAMINGCLOUD-OFFLINE.md). Added the
transport-independent single-worker queue and durable private journal,
fail-closed pause/recovery policy, and reservation/preflight coverage.
35 focused Python tests passed in review (synthetic). Pending: actual
persistent owner, Cloud transfer contract/ACK, verified USB staging and
publication, saves, frontend integration, complete Ubuntu regression and
physical NG/NE checks. No change to release version or active services.

### R29 — verified staging and ordinary USB publication

Added a normalized offline content plan, descriptor-bound staging,
resource rehash, PSX CUE/M3U closure checks, atomic no-replace directory
publication, and verification of published receipts against an externally
authenticated manifest. Reservation revalidation checks remaining peak
space and original mount identity. 57 focused tests passed in review,
including ordinary USB discovery for synthetic GBA and PSX content.
Arcade dependency placement, BIOS and native ports are not admitted yet.
Signed Cloud transfer/manifest integration, persistent worker ownership
and recovery, protected-disk exclusions, frontend and saves remain gates.
No release, physical deployment or Cloud service changes.

### R29 — final Iconic archive importer

Full package input now requires an explicit SHA256 with the manually
translated Iconic ZIP. Exact assets replace all previous bundled theme
assets; final ZIP readback verifies the same set and content. Historical
R28 generation is retained only for old repackagers. Ubuntu verified
the final archive on 2026-12-28 (1044 assets, 233 XMLs, exact digest in
R29-GAMINGCLOUD-OFFLINE.md). Candidate validation is pending.

### R29 — Iconic editorial consumer correction

The semantic Cloud artwork mapping is now cover→thumbnail,
screenshot→image, logo→marquee for navigation and legacy mixed views.
No schema/IPC or cache changes; approved Iconic assets, manual USB
gamelists, native ports and game admission remain unchanged.
Six new focused tests passed. Full Ubuntu regression, candidate and
physical NG/NE evidence are pending. Cloud transfer negotiation,
persistent worker, offline UI and save reconciliation remain pending.

### R29-A — presentation and destination preflight model

Separate canonical Cloud titles from availability status and mark only
projected Cloud game entries for a trailing native font cloud glyph.
Preserve existing launch and save identities and manual USB metadata.
Require the new frontend patch in NG/NE build receipts.
Add read-only multi-USB/internal capacity projection with explicit
reservation-aware preflight and no selection without negotiated
transport. Live contextual Download, persistent transfer integration,
offline catalog refresh and save coordination remain pending.

### R29-B1 — storage and download availability UI

Publish a read-only, session-bound, periodically refreshed storage
snapshot from the existing supervisor; show its capacities and
unavailable-download status in the main menu and Cloud game options.
Preserve protected-disk exclusions, existing services, mount topology
and admission rules. Require the new native frontend patch in the
build receipt. 72 directed tests passed; broad review-host regression
has the same named environment failures as R29-A. The download queue
controller, authenticated Cloud transport, actual download action,
live installed-game refresh and save coordination remain pending.

### R29-B2 — guarded download controller

Add a transport-independent trusted controller over the exclusive durable
queue, with startup reconciliation, authenticated admission/ACK boundaries,
handoff fences, uncertain-command recovery and read-only queue projection.
75 download tests passed; the broad review-host regression has the same
named environment failures as B1. No production transport, new service,
mount or live supervisor activation. Durable plan/lease recovery, the
Cloud transfer contract, live host integration, contextual Download,
catalog refresh and save coordination remain pending.

- R29-B5 (development): private per-transfer plan/USB/space-intent records,
  descriptor-bound 1 MiB sequential writes, fsync-before-ACK checkpoints,
  prefix revalidation and safe hidden-stage reopen; exact-tree publication
  remains mandatory. Recovery after a durable receipt but before rename is
  supported. Production transport, signed-envelope admission, recovered
  reservation accounting and supervisor reconciliation remain gated.

- R29-B6A (development): rebuild advisory USB reservations from independently
  rehashed durable prefixes; preserve peak margin and full-file limits, check
  fresh mount/capacity snapshots, and expose the existing recovery store to a
  future adapter under the controller owner's lock. Prefix inspection no
  longer blocks the controller lock. Cloud's cited R30 branch/commit is not
  visible through GitHub yet; IPC integration and download activation remain
  on hold. 91 directed download tests passed; broad review-host failures
  unchanged from B5.

- R29-B6B (development): bounded local installer worker, joined-result barrier,
  recovery of a verified atomic publication after lost acknowledgement,
  durable identity-bound cancellation cleanup, and a narrow catalog delta
  using ordinary USB game identity. Remote deduplication requires authenticated
  exact revision evidence. The 102 directed download tests pass; the 530-test
  broad suite has the same named review-host failures as B6A. The real Cloud
  adapter, live catalog update and contextual download activation are still
  gated on bilateral integration; no physical deployment or cross build.

- R29-B7 (development): actual R30-C wire consumer, pinned Ed25519 manifest
  and signed range validation, persisted Cloud request/transfer identity,
  local worker integration and dual quiescence/publication evidence. A
  paused provider retains the single transfer slot. Tests cover synthetic
  install and pause/resume; opt-in real provider test targets e230e5e.
  Cloud R30-C permits only NORMAL, whereas the existing frontend session
  remains GAMING even while browsing. Do not bypass the quiesce gate;
  request explicit catalog-idle admission before live activation. No
  production rollout, physical deployment or cross build.

- R29-B8 (Cloud FIX1 pending): independent verified local/Cloud identity,
  conservative SRAM fallback and atomic seed, plus affected-system catalog
  refresh primitive after acknowledged metadata commit. 118 directed tests
  passed, one opt-in bilateral test skipped. No production wiring, activation,
  new service/mount, or NG/NE package. Current per-origin save keys preserved.

- R29-B9 (FIX1 consumer): negotiate navigation-admission/1 against the
  published Cloud 60506b5 contract; fence local scheduling and writer,
  perform two-step launch pause, verify transfer identity and one-shot
  launch claim, recover uncertain returns and rotate session tickets.
  127 directed tests passed, one opt-in provider test skipped; broad
  review-host regression retains the baseline named failures.
  Runtime host/USB broker/UI wiring, Ubuntu bilateral regression and
  NG/NE physical qualification remain pending. Production disabled.

- R29-B10 (trusted host): integrated exclusive queue owner, signed manifest
  binding, USB descriptor lease and reservation, durable per-block
  progress, FIX1 admission and joined writer, restart/cancel and ordinary
  USB catalogue-entry inspection. 136 directed tests passed and one
  exact-provider test skipped; 566 broad tests retain the B9 error/failure
  names. Supervisor trust verification covers the host module, but no
  production caller/UI activation or actual save/catalogue routing yet.
  Physical tests and NG/NE packages pending; production disabled.

- R29-B11 (supervisor lifecycle): B10 Ubuntu evidence 568 cases,
  553 passed, 15 skipped. Connect optional root-armed MASTER owner
  to USB supervisor/dispatcher and mixed/native bridge, same-peer
  launch gate, renderer-return admission and existing storage status.
  143 directed tests passed, two skipped in review environment;
  broad errors/failure names unchanged. Native download controls,
  USB broker refresh for newly installed games and live catalogue/save
  routing remain pending. No marker installed, no activation or package.

- R29-B12 (1.0.37 candidate, disabled by default): native USB download actions
  and status, dispatcher-only broker mapping refresh, idle catalog completion
  refresh with existing commit/no-splash lifecycle, exact Iconic ES package
  recipe. 148 directed cases, 146 passed and 2 skipped; broad 579 cases with
  the same 1 failure and 16 error names as B11, 16 skipped. No real ARM ZIP or
  physical test here. Cross-origin save routing and deduplication by verified
  identity remain unfinished; keep the MASTER pilot unarmed until closed.

- R29 SRAM pilot: existing USB/Cloud launch paths now call missing-save
  fallback behind the authenticated launch fence and verified completed-job
  identity. No cross-origin overwrite or fast-state/config migration.
  Restricted to qualified single-file cartridge engines; see R29 document
  for exclusions. Physical validation and both ABI package gates remain.

### R29-FIX (1.0.38 source candidate)
Context access independent of download admission; per-game controls, logical
select/Share download manager, origin prefixes, fixed trailing download column,
and system-only Iconic foreground seam mitigation. Addon-specific menu guards.
The authenticated broker, writer/transport pause barrier, offline publication,
SRAM policy and explicit MASTER pilot remain unchanged. NG/NE compilation and
physical validation pending; see R29-GAMINGCLOUD-OFFLINE.md.

### R29-FIX2 (1.0.39 source candidate)

- On MASTER NG 1.0.38 the system help overlapped the clock, a child
  dialog closed game options, and the USB port row showed NO GLYPH.
- Reserve a right-hand footer area; move/scale the full help grid in addon
  mode only. Keep the contextual window for modal options and close on launch
  or destructive/navigation operations. Use the existing FontAwesome plug
  glyph U+F1E6 for USB (pinned font blob
  ed9372f8ea0fbaa04f42630a48887e4b38945345; U+F287 is absent).
- Report the distinct conservative states disabled, usb-required, paused,
  and blocked. No mutation authority comes from the XML view or UI.
- `tools/r29-download-preflight.py` is read-only and uses the existing IPC
  to identify actual MASTER role, advertised download capability, FIX1
  operations, pinned key, markers and candidate manifest count.
- Neither pilot marker is created by the addon. Require Cloud's approved
  MASTER NG pilot, one signed manifest for a supported game, normality and
  bilateral physical validation before downloads; NE remains unqualified.
- Build and verify on Ubuntu; physical acceptance remains pending.

### R29-FIX3 (1.0.40 source candidate)

- MASTER reports a plug icon instead of the desired local storage icon.
  Render all non-Cloud origins using U+F0A0 (the existing local HDD glyph).
  Retain U+F0C2 for Cloud; no theme/font replacement.
- ES external handoff exits before launching the engine; temporary catalog
  regeneration discarded play statistics. Record a successful dispatcher
  return (Libretro, Cloud, native), atomically, in the existing private
  profile `personal/play-history.json`, physically under
  `userdata/addon_data/script.emuelec.masqelec/runtime/data/`. Reproject
  `playcount` and `lastplayed` using stable keys; import the greater
  existing legacy values, never double-count or overwrite unrelated USB
  metadata. Failed/cancelled launches do not count. Disconnected content
  retains its private history; no heuristic cross-origin identity merge,
  no new requirement for USB write access or Cloud. No reconstruction
  of previously discarded stats. The existing native recent collection
  filters playcount > 0 and sorts by lastplayed (max 50).
- Latest MASTER preflight: both markers absent, no manifest candidates,
  no download or navigation capability advertised, public key PASS.
  This is **not** evidence that the negotiated protocol is broken:
  RC19 configuration returns no provider without explicit authorization.
  The deployed RC19 source has not yet been accredited. Extended read-only
  preflight compares critical installed modules with FIX1 Git blob IDs.
  Coordinate installation/controlled reload and one authenticated
  content manifest with Cloud before arming either marker; no forced
  service restart, implicit activation, production or CLIENT rollout.
- Validate on MASTER NG: play Cloud, USB, and native; exit normally, check
  recent ordering, return to Kodi, restart addon and verify history and
  icons. NE package still requires its preserved/rebuilt base.

### R29-FIX4 (1.0.41 source candidate)

- MASTER NG: both pilot markers and FIX1 negotiation accredited by Cloud; root
  storage view reported `downloads="pilot"` and a compatible external USB, but
  the EmulationStation menu still said unavailable. The verified source defect
  is that `seccomp-launch` explicitly constructs its environment, dropping
  `MASQELEC_STORAGE_VIEW` supplied by the supervisor via systemd --setenv.
- Deliver only the session-specific XML *path* via LoadCredential=storage-view.
  The existing frontend shell validates the bounded /run path and exports it
  after the filtered exec. The root-owned snapshot continues to be atomically
  replaced; no bind of a stale file inode, no cached XML in the credential,
  no change to seccomp, download authority, or Cloud. Log VISIBLE/UNAVAILABLE.
- Use the same live pilot state for the volume's informational transport
  status; UNKNOWN_SIZE means authenticated manifest and space preflight are
  still required. Internal storage is never a download destination.
- The existing scraper broker admits only writable external USB games on
  supported platforms; Cloud editorial remains provider-owned. Bulk scraper
  menu filtering is separate from this transport fix.
- Frontend patches and ELF binaries are unchanged; reuse the matching NG/NE
  frontend receipts via repackage-r29.py, with the original accredited bases.
  Physical retry on MASTER NG, actual download/pause/resume/offline execution,
  NE package and qualification, and production authorization remain pending.
- Review environment: 20 directed storage, package, launch and presentation
  checks passed. Broad comparison: 595 cases before vs 596 after; both have
  the same 16 error names, one failure name and 16 skips (restricted sockets,
  missing pinned native source, environment-specific trust/USB fixtures).
  Ubuntu regression and physical runtime are the release gates; not a full
  green regression here.

### R29-FIX5 (1.0.42 source candidate)

- MASTER NG user reports first real download and USB execution, with duplicate
  Cloud/USB game, duplicate historical queue row and static controls.
- Native storage manager: live two-second status publication, collapsible
  download list, themed progress bar, direct left/accept pause/resume and
  right cancel, confirmation only for cancellation; physical layout pending.
- No internal volume is exported in the frontend view. Internal capacity
  checks remain private to the reservation engine; only admitted USB is writable.
- On renderer-safe refresh, the root broker verifies completed signed
  manifests against the current signed navigation revision and actual USB
  bytes before returning exact Cloud-to-USB token aliases. Local selection
  takes precedence, with Cloud editorial title persisted through the existing
  USB gamelist CAS where writable. No name-based deduplication.
- The existing renderer-safe rebuild remains; unchanged platform XML is not
  rewritten and the replaced game's cursor token is remapped. Source inventory
  and collections are still reconciled, not an in-place native hot mutation.
  Revalidation is bounded; a missing, changed or slow-to-prove installation
  does not hide the Cloud row. No new transport, mount or service.
- Scraper exposes only eligible writable manual USB entries; managed
  offline download directories are excluded in both UI and provider allowlist.
  The existing session-scoped scraper allowlist is not broadened on hotplug.
- NG/NE builds and physical validation still required; no production enablement.

### R29-FIX6 / R29-UI (1.0.43 source candidate)

- MASTER NG user reports that cancelled transfers remain in the download list,
  the UUID fragment is unnecessary, and the menu has inconsistent spacing and
  no uniform icon family.
- Read-only publication now excludes confirmed COMPLETE and CANCELLED rows only
  after exact content/destination deduplication. CANCELLING, PAUSING, PAUSED,
  RUNNING, QUEUED and FAILED are retained. The persistent owner journal and
  completion generation remain unchanged; the native manager also rejects
  terminal rows if reading an older snapshot.
- The download header expands/collapses, with a specific empty state for a
  valid snapshot. USB labels are USB 1, USB 2, etc.; UUIDs remain internal
  selection keys. Preserve cursor identity when the queue or USB inventory
  changes; fall back to the queue header when a selected row disappears.
- Remove manual refresh from the download manager, retaining it only under
  System settings > Advanced as a diagnostic fallback in an admitted refresh
  session. The existing automatic completion refresh remains in force.
- Fifty original 24x24 monochrome SVGs are tracked under
  addon/bin/resources/masqelec-menu. The common MenuComponent paths, custom
  text-first menu rows, download manager, modal dialog icons and help footer
  share a fixed icon column, theme foreground/selection colors, and scalable
  padding. Default roles are semantic for 313 translated static menu labels;
  dynamic/unclassified text rows use a neutral settings icon. Standalone
  mode and independently implemented custom screens are not redesigned.
  Back is an outline circle; accept is a cross. Download pause/resume and cancel
  retain existing actions and use stable left/right icon columns.
- No Cloud protocol, mount, journal, scraper admission, launch barrier,
  engine registry policy or production marker changes.
- Remaining functional work: true in-memory single-game replacement and
  automatic library hotplug reconciliation. Existing Lifecycle.peer(library=True)
  rejects maintenance while the renderer is active; a live delta must use a
  separately authenticated, renderer-safe publication and preserve FileData/
  collection references. Do not weaken this gate or simply call reloadAllGames
  and claim incremental support. The existing safe renderer-exit refresh is
  retained. Failed tasks are shown; retry remains through the existing game
  download action, not a new queue-row dismissal/ retry protocol.
- Review environment: all previous 17 frontend patches applied to the
  individually Git-blob-verified pinned source files; new patch applies.
  153 download tests (2 skipped) and 27 R29 tests passed, including package
  fixture and SVG/terminal-state checks. AF_UNIX is restricted in this
  environment; Ubuntu full regression, NG/NE builds, physical UI and controlled
  download/USB validation remain mandatory. No production or CLIENT rollout.

### R29-FIX6-HOTFIX1 (1.0.43)

- MASTER-side Ubuntu regression for the original candidate: 605 tests,
  OK (16 skipped); NG CMake configure passed. Native compilation stopped
  at MenuComponent.cpp:167 because the new argument `label` collided
  with the existing standalone glyph variable `std::string label`.
- Rename the argument to `menuLabel` in the declaration, definition and
  PremiumMenu lookup only; preserve legacy glyph handling, call sites,
  icon assets, downloads, Cloud and Tvheadend unchanged.
- Replay the corrected patch on the pinned, previously patched frontend
  baseline; all other touched frontend files are byte-identical to FIX6.
  The extracted real C++14 function and PremiumMenu header reproduce the
  original compiler error with minimal UI stubs; the corrected version
  compiles (-Wall -Wextra -Werror) and exercises premium semantic/explicit
  icons, standalone theme icons, glyph fallback and empty legacy roles.
  This is a focused host probe, not a full native frontend build.
- Focused regression in the review workspace: 28 R29 tests PASS, 153
  download tests OK (2 skipped). Full Ubuntu regression, NG and NE cross
  compilation, package generation and physical validation remain pending.
  The candidate version remains 1.0.43; no production deployment.

### R29-FIX7 (1.0.44 source candidate)

- Retain the FIX6 main-menu entries/icons and replace its legacy footer with
  KodiELEC Gaming. In addon mode, move semantic outline icons to nonselectable
  group headings; ordinary selectable entries retain native controls without
  decorative prefixes. Prefer the pinned bundled bold face when installed.
  Preserve RTL ordering and standalone theme behavior.
- Group navigation/display/list preferences, music sources, controllers,
  player assignments, collections, filters, game/storage/metadata options,
  scraper sources and systems. Keep all existing settings, access rules,
  mapping callbacks and the diagnostic-only USB refresh.
- Use dedicated fixed-advance origin glyph aliases for projected Cloud and USB
  games; flags and favorites follow the title rather than shifting it.
  Keep actual titles instead of filenames, without modifying saved preferences
  or canonical metadata. Maintain controller bindings and clock reservation;
  use clear outline help icons and the unfilled circle for Back.
- Storage/download headings are not actions; show current transfers directly,
  hide completed/cancelled rows as before, and use nonselectable empty states.
  The selected transfer is restored by identity; on disappearance, use Back
  rather than silently selecting another transfer. Existing broker operations,
  admission, incremental catalog/renderer fencing and pilot flags are unchanged.
- Device information now uses bounded local reads and actual frontend data;
  no internal disk/path listing, no active network probe and no Tvheadend
  entry in gaming services. Catalog loaded is not Internet/Cloud availability;
  unverified services are labeled as such. USB count is from the fresh host
  snapshot. Cloud version/last synchronization and live service status require
  an authenticated read-only status source; no fabricated data.
- Preserve the exact final Iconic ES ZIP and NG/NE base SHA checks. Build
  receipts include the new presentation patch; repackage also checks the
  KodiELEC Gaming binary marker. No runtime, Cloud, Tvheadend, firmware,
  recovery, download admission or service files are changed.
- Review: all 19 patches replayed on verified touched files from the pinned
  frontend; final layout delta replay matched the edited source. 35 directed
  R29 tests PASS (including an extracted C++14 origin-mapping probe);
  153 download tests OK (2 skipped). Full local discovery: 611 tests,
  1 failure, 16 errors, 16 skipped, identical failure/error names to the
  604-test 1.0.43 baseline (host mount trust, blocked AF_UNIX and missing
  full pinned Ubuntu checkout). No complete target-native compilation or
  physical rendering here. Do not equate this evidence with ARM build PASS.
- Ubuntu: use tools/prepare-r29.sh with the same accredited NG 1.0.36 base,
  pinned ES checkout, final Iconic ES ZIP and optional NE 1.0.31 base.
  It runs the complete regression, compiles NG and NE and creates only
  candidate ZIPs. Actual NG/NE builds and physical validation remain gates;
  production downloads and distribution must stay disabled.

### R26-N23-E1 (fuente; no paquete ni activación)

- Auditada base 578f96e y entrega G2: gaming-native-catalog/1 aporta
  metadatos firmados, no disponibilidad, ejecución ni descarga. Consumidor
  opcional verifica Ed25519 y vínculo exacto con navegación, inventario
  cerrado, engine local, límites e identidad por variante. El cliente no
  crea entradas ni elimina el rechazo ports de gaming-mixed/1.
- Base instalador compartido admite árboles nativos (directorio explícito,
  cero bytes, archivos por bloques, recuperación y cierre SHA, publicación
  atómica sin reemplazo, comprobación auxiliar ext4/inodos).
  No conecta aún cola/IPC/ledger de descarga ni cambia producción.
- Contrato de coordinación y gates de reserva/proyección, descarga e
  identidad: docs/R26-N23-EMUELEC-CLOUD.md. G2 interoperable como metadatos;
  las extensiones operativas requieren aceptación y pruebas Cloud.
  Pendiente consumidor activo, biblioteca y guardados compartidos,
  integración y homologación física NG; NE no declarado ejecutable.
- 13 pruebas N23 PASS, 153 download tests OK (2 skipped).
  Regresión local: 624 pruebas, 1 fallo, 16 errores, 16 skipped;
  exactamente las mismas pruebas con fallo/error que la base local de 611,
  limitada por confianza del host y checkout ES incompleto. No es un PASS
  de la regresión general Ubuntu. Sin binarios nuevos ni ZIP 1.0.44
  alternativo; R29/firmware, Cloud/PVR, montajes y datos reales intactos.

### R26-N23-E1-FIX1 (packaging regression, 1.0.44 unchanged)

- Ubuntu E1: 13/13 native tests and 152/153 download tests (one skipped).
  Full discovery: 626 tests, 16 skipped, only error in R29Package when the
  generated SHA256SUMS inherited the caller's umask. Reproduced that exact
  error at 0002 and 0077, not at 0022, on unchanged E1 source.
- Canonical pack normalizes the generated regular, single-link SHA256SUMS
  to 0644. The synthetic fixture also sets engines.json to 0644. The R29
  input validator, pinned base and manifests remain unchanged.
- Four directed package tests pass under all three umasks; malicious
  group-writable input remains rejected. No target build/deploy.

### R26-N23-E2 (consumer candidate, 1.0.44 source HOLD)

- Reviewed Cloud G3 FIX1 606ff83 and accepted the existing
  projection-<reservation> mount/source convention. Contract delta and
  exact proposed navigation ID, IPC grants, replies and recovery:
  docs/R26-N23-E2-ACK-CLOUD.md.
- Add native mixed selection binding, negotiated native-tree/1 grant,
  bounded reservation lifecycle, mount descriptor verification, existing
  PID/cgroup attach gate and strict original-journal reconciliation.
  Candidate adapter stages only authenticated local engine, exposes just
  RO/noexec data roots, private LOCAL saves and shadercache with Spanish
  seed. New ARM64 launcher source supports attach; no engine rebuild.
- Logical priority selector tested USB > LOCAL > CLOUD, separate variants
  and ambiguous owners rejected. Actual ES/dispatcher mapping, favorites,
  history and USB save-owner migration are not wired; no fake game entry.
  CLOUD_NATIVE_ENABLED module gate is False and no
  frontend invokes it; old mixed selector still rejects ports.
- Native-tree-download/1 awaits signed ranges and owner integration.
  Cloud G4 must implement/agree the operational reservation and real
  projection; G2 remains launch=false/download=false. NG launcher binary,
  real FUSE, NG/NE packages and hardware validation remain HOLD.
- 11 new E2 directed tests (24 total N23) PASS; host C helper compiled
  with -Wall -Wextra -Werror, Spanish test PASS. Full local regression
  637 tests, 16 skipped, 1 failure, 16 errors, same error/failure names as
  the 626-test E1-FIX1 run. No target binary or package generated.
  Do not equate synthetic protocol/host C evidence with physical PASS.

### R26-N23-E3-A1 (library stage, source candidate 1.0.44 / HOLD)

- Reviewed live Cloud G7 and G8A owner ACK at 61280f2 / 3176bc6.
  G7 activation 3490 rows reported PASS by Cloud, G8A native IPC still
  denies grants and real FUSE/attach/watchdog qualification remains.
- Authenticated native metadata mapping and stable np marker, USB priority,
  stale-source fallback, Premium metadata/indicators, legacy history
  alias and external archive namespace wired. Dormant Cloud candidate
  now requires explicit external owner and new ARM64 launcher marker.
- Ordinary ROM snapshot merge uses narrow single-game replacement with
  stale/collision rejection. Actual live FileData mutation and hotplug,
  owner selection/admission and combined physical runtime still E3-A2 /
  joint gates. Do not describe the existing safe ES refresh as live update.
- Source-only stage and Ubuntu commands/ACK: docs/R26-N23-E3-A1-ACK-CLOUD.md.
  No target binary, device, production publication, native execution grant
  or native download grant. Preserve existing base packages and NE policy.

### R26-N23-E3-A2 (live identity candidate 1.0.44 / HOLD)

- Reviewed Cloud G8B and latest G8C fca237c1; accept explicit native
  view proposal for E3-B joint fixtures, no capability grant.
- Existing FileData origin changes on UI thread via bounded root-owned
  storage view; no automatic ES restart on completed ordinary download.
  Real launch resolves fresh aliases and re-proves after writer drain.
  Signed native fallback is metadata-only. Cursor, logical identity and
  personal overlay retained; arbitrary live insertion and legacy
  collection migration remain outstanding.
- External-state requirement fences ordinary completed-alias Cloud
  launches when the USB route cannot be used; no second internal save.
  Independent owner selection/staging and legacy save migration pending.
- Directed N23 41 PASS; downloads 154 run (2 skip); R29 37 PASS.
  Full local 655 run, 16 skips, 1 failure, 16 errors; same failing
  test names as A1 local baseline. Ubuntu full suite and NG/NE C++
  builds still required. No package, installation or production change.
- Details, limits, Ubuntu commands and Cloud ACK:
  docs/R26-N23-E3-A2-ACK-CLOUD.md.

### R26-N23-E3-B (experimental G10 source candidate, 1.0.44)

- Frozen Cloud 9b9244a inspected at the real Git tree. Root-owned mixed
  consumer negotiates native-tree/1 and G8C explicit view without replacing
  the ordinary extended pin. Same journal, game unit, attach and recovery
  barriers; experimental route uses admitted external owner only.
- Stable native token routes through root USB > LOCAL > Cloud verification
  within the admitted mixed session. The existing A2 UI and personal overlay
  are unchanged. Exactly one writable external save owner is required;
  multiple owners or disconnected owner fail closed. No legacy save
  migration or new in-place insertion; standalone LOCAL behavior unchanged.
- Auxiliary launcher-only repackage opt-in, preserves accredited Galaxy
  engine/private runtime and all unrelated base bytes. Ubuntu recipe:
  `bash tools/prepare-r26-n23-e3-b.sh` (see required SDK variables).
- Local full regression: 660 run, 627 pass, 16 skips, 1 failure, 16 errors;
  fresh dcf3be4 baseline 655 run with the identical failing/error test names
  and skips. All five added tests pass; no claim of full Ubuntu PASS.
  Directed N23 45 (including exact async cancel), downloads 154 (2 skips),
  R29 38, native USB 9. Real target launcher/ZIP and NG physical validation
  remain pending. No new grants on NE; no native downloads, catalogue
  activation, device changes, new branch, Cloud writes or production release.
- Technical ACK, conditions, reproducible candidate and rollback:
  [R26-N23-E3-B-ACK-CLOUD.md](R26-N23-E3-B-ACK-CLOUD.md).

### R27 SDK persistent / E3-B-FIX1 (development)

- Persistent native SDK recovery, pinned source hashes, cross environment,
  explicit fresh build and export scripts: see R27-SDK-PERSISTENT.md.
- Cloud and LOCAL now use the same private internal native state variant;
  USB keeps its own authenticated archive. Disconnection between sessions
  falls back to internal storage without overwriting either copy.
- Interrupted USB execution marks the RAM state before launch, retaining it
  if saving fails; after verified stop, attempt a distinct internal recovery
  ZIP under runtime/native-recovery. No automatic merging; if archival fails,
  RAM is retained but is not power-loss durable. Recovery remains manual.
- Ordinary ROM Cloud fallback retains its internal workspace; previous USB
  ownership is a status, not a reason to forbid internal play.
- New launcher requires R26_N23_INTERNAL_STATE_V1; old E3-B launcher is
  rejected for Cloud launch. NG target compile, real mount noexec and
  physical play pending. NE native graphics remains unqualified.
- Cloud, signed catalogue activation, native downloads and production unchanged/HOLD.
- Lab source regression: 665 tests, 16 skipped, 16 errors and 1 failure;
  exact same failing test identifiers as the 660-test E3-B baseline
  (missing pinned ES checkout and unsupported lab mount trust). No additional
  failure identifiers. Directed R26-N23: 47 PASS; native USB: 10 PASS;
  downloads: 154 executed / 2 skipped; R29: 38 PASS; SDK: 2 PASS.
- Actual AArch64 link and full Ubuntu regression on FIX1 are pending; the
  previous Ubuntu link evidence refers only to 9d4401f. FUSE and production
  gates remain untouched.


### R27-SDK-FIX1 — Ubuntu host environment

- Ubuntu 7fd0b87 full regression: 667 tests, 16 skips, zero failures/errors
  (Python 3.14.4, Pillow 12.1.1). Recovered SDK validation PASS.
- Fixed SDK PATH contamination, explicitly selected host Python, preliminary
  packaging dependency gate, selected SDK validation, and fresh-shell export.
- No changes to addon runtime/saves, Cloud, firmware, or accredited dependency
  binaries. Physical test and production remain HOLD.
- Lab SDK regression: six directed tests PASS, including a poisoned inherited
  PATH, NG/NE/NG-native selection, cross-variable isolation and synthetic SDK
  export. Full lab run: 669 tests, 16 skips, same 16 errors and one failure
  identifiers as the prior local baseline. Host Pillow probe PASS; local
  packaging preflight correctly reports missing msgfmt. New Ubuntu full
  regression and candidate link/ZIP required.

### R26-N23-E3-B-FIX2 (1.0.45, MASTER NG candidate)

- Physical FIX1 shows native catalogue row but NATIVE_CLOUD_HOLD; no
  native selection in the sampled mixed pin. The native capability
  inherited an ordinary 2s deadline despite Cloud G10's full signed
  index/resolver verification. Reproduced simulated slow grant against
  original code, corrected native-specific 30s budget and logged denial
  reasons. Exact physical IPC rejection remains to be measured.
- G8C view is a pin mutation, not automatically replayed after lost reply.
  REMOTE_READ requires live authorization and the exact bridge token.
- 49 N23 tests pass; IPC 13 (8 root-only skipped), R29 38 pass. Full lab
  regression 672, same 16 errors and 1 failure identifiers and 16 skips
  as 669-test baseline. Ubuntu full suite/package and physical G11-C pending.
- No Cloud changes; launcher can reuse exact accredited FIX1 ELF.
  [FIX2 evidence and commands](R26-N23-E3-B-FIX2.md).

### R26-N23-E3-B-FIX3 (1.0.46, MASTER NG source candidate)

- FIX2 physical grant/view PASS; trusted bundle and launcher markers PASS;
  engine c596953b... is absent from the original/R25 Cloud allowlist.
  R26 pause relink and immutable R27/R28 package chain audited in source.
- Fixed per-target executable registry without changing GAMES content identity.
  Mandatory pinned historical ZIP/receipt/actual ELF check and exact hash
  preservation; abort packaging if observed bytes do not match. Real archive
  audit pending on Ubuntu; no local digest from a receipt alone is authority.
- Explicit engine release/hash and denial logs. No new Cloud permission,
  firmware, engine or launcher compilation required. USB/LOCAL and NE
  unchanged; physical G11-C, client and production HOLD.
- See [FIX3 evidence and commands](R26-N23-E3-B-FIX3.md).
- Lab: 53 N23 PASS, 38 R29 PASS, 154 download tests (152 PASS, 2 skipped).
  Full 676 tests: same 16 error and one failure identifiers as FIX2's
  baseline, 16 skipped; real Ubuntu full suite required before ZIP.

## SQUASHFS-R01 (1.0.47, source candidate)

- MASTER NG kernel SquashFS/LOOP and inventory verified by the operator;
  1.0.46 blocked the exact LOCAL native root mount.
- Explicit data-only mount admission, full descriptor walk, pinned projection
  and live revalidation; auxiliary ARM64 launcher checks LOCAL SquashFS only.
  Packaged Galaxy engine and firmware unchanged. Runtime/USB/Cloud trust and
  private save ownership unchanged.
- See docs/SQUASHFS-R01.md for reproducible NG build and physical acceptance.
  Source candidate only; Ubuntu package, physical LOCAL play, remote Cloud LOOP,
  NE native qualification and distribution remain pending/HOLD.

## R32 (1.0.48) — first performance candidate
See [R32-PERFORMANCE.md](R32-PERFORMANCE.md). Batch stable systemd observations,
replace immutable SquashFS full snapshot filtering with O(depth) lookup,
remove redundant immutable scans while preserving pinned descriptors,
and suspend display-only status work during admitted play. New phase
timings and read-only MASTER CPU sampler provided. Physical comparison,
Ubuntu packaging, NE physical qualification and production remain HOLD.

## R32-FIX2 (1.0.49) — shorter startup path
See [R32-FIX2-STARTUP.md](R32-FIX2-STARTUP.md). MASTER 1.0.48 stabilizes
Galaxy supervisor at 4.645% mean (two reported game samples); all 27
engine threads allowed CPUs 0–3. Startup was ~86 s. Defer native Cloud
view/grant to a remote-only selection; local priority bypasses this wait.
Use already decoded IPC bulk views, reuse unchanged same-session native
runtime proof, and combine frontend locale/label imports. New timings
separate index/sidecar, Kodi stop command, and frontend dispatcher.
Physical R32-FIX2, package NG/NE and production remain HOLD.

## R32-FIX3 (1.0.50) — overlap clean Kodi stop with startup work
[Physical measurements and coordination](R32-FIX3-OVERLAP.md): 1.0.49
~53 s versus ~86 s in 1.0.48. Overlap LOCAL port discovery and optional media
pin with synchronous clean Kodi stop; no concurrent gaming worker. Prevent
repeat optional attempts, keep USB ownership, release early pin on failed
handoff, log precise IPC failure. Cloud pin still requires Cloud-side profiling;
no Cloud changes or longer deadline. Candidate HELD for physical testing.

## R32-FIX4 (1.0.51) — persistent incremental ES presentation

See [R32-FIX4-PERSISTENT-LIBRARY.md](R32-FIX4-PERSISTENT-LIBRARY.md).
Reuse durable derived XML, stable markers and authenticated sidecar; keep
offline catalog display-only. Existing USB/live-origin/personal routes and
Cloud contracts remain. Generation-only IPC and remote revision deltas
await Cloud coordination. MASTER NG candidate packaging and physical
measurement pending; NE and production HOLD.

## R32-FIX5 (1.0.52) — negotiated incremental navigation

[R32-FIX5-INCREMENTAL-IPC.md](R32-FIX5-INCREMENTAL-IPC.md): adopt Cloud
fa1d539d's status/changes/conditional view over existing IPC. Reuse the
private catalogue and exact inode receipt on unchanged status, verify
canonical delta/snapshot before atomic commit, retain legacy and offline
fallback, and distinguish catalog metadata, storage and mixed authority.
Preserve existing native signature and revision binding, USB/LOCAL/CLOUD
ownership and persistent per-system projection. No SquashFS V3 hypothetical
IPC; await Cloud R01-G/H/I/J. No Cloud or firmware changes.

Lab full regression: 726 tests reported, 16 skipped, 16 errors and one
failure, exact same failure/error identifiers as FIX4 baseline (710
tests). Targeted R32: 37 PASS (16 new); N23: 57 PASS; downloads: 154 tests,
2 skipped, zero failures; R29: 38 PASS; IPC: 13 tests, 8 skipped due to
root socket requirement, zero failures. Restricted lab mount/build
fixtures remain; full Ubuntu PASS is the package gate. No real NG/NE ZIP
or physical performance evidence in this workspace; clients/production
HOLD.

## R33 (1.0.53) — experimental native SquashFS consumer

[R33-SQUASHFS-CONSUMER.md](R33-SQUASHFS-CONSUMER.md): integrate Cloud
bb38062's existing mixed native-squashfs/1 DM_VERITY contract. Exact
grant/view and reservation, verified initial progress, pre-attach
cancel, authenticated mount proof, existing ARM64 engine and attach gate,
session release/reconcile including historical transport. Preserve R32
incremental catalogue and save ownership. No Cloud cache or content
validation duplicate. No image installation IPC invented.

Directed integration 65 PASS, R29 39 PASS, R32 37 PASS, downloads
154 tests/2 skipped, local SquashFS 9 PASS. Full lab 735 tests, 16 skipped,
16 errors and one failure; identical failure/error names to R32-FIX5
baseline, not a full pass. Ubuntu full regression and actual static
ARM64 launcher/package still required. MASTER NG physical HOLD until
joint gates, NE physical/clients/production HOLD.

## R33-FIX1 (1.0.54) — terminal exit and native supervision

R01-O7 physical report: cached Galaxy gameplay is fluid; normal exit
showed a preparation failure. See [R33-FIX1-TERMINAL.md](R33-FIX1-TERMINAL.md).
Exact authenticated game-instance/exit race only, fresh local exit
proof, captured systemd-run completion before cleanup, separate local
mount checks even on BUSY, stage-specific errors and recovery fencing.
No cadence change pending Cloud ACK. NG candidate from Ubuntu, no
deployment, no NE qualification or production publication.
Lab: 69 N23 (including 4 new FIX1 tests), 39 R29, 37 R32 PASS.
Full 739 tests: 706 PASS, 16 skipped, 16 errors and one failure;
same exact failing/error test IDs as R33 baseline in this environment.
Ubuntu full regression and actual MASTER NG package/physical tests
remain required; this is a source candidate, not an installed release.

## R33-FIX2 (1.0.55) — authorized adaptive native status

[R33-FIX2-RUNNING-IPC.md](R33-FIX2-RUNNING-IPC.md): owner confirmed FIX1
normal exit; Cloud R01-O8 authorized MASTER NG SquashFS only. Separate
native local supervision from one serialized remote status worker:
5 s incomplete, 10 s verified complete, ~1 s transient retry, confirmed
lease/30 s uncertainty fence, no extra status on normal exit. Existing
release/recovery and legacy cadence preserved. Ubuntu package and joint
physical performance validation pending; production and clients HOLD.
Lab: full 748 tests, 715 passed, 16 skipped, 16 errors and one failure;
identical error/failure identifiers to the 739-test FIX1 baseline (no new
failures). Nine added tests passed; native mixed 43 PASS, IPC 15 tests
(7 PASS, 8 skipped due to root socket requirement). Full Ubuntu PASS and
actual binary ZIP remain required before physical testing.

## R34 1.0.56 – native history and retro audio (source candidate)

- Managed .game ports now participate in EmulationStation automatic collections
  while retaining scraper PLATFORM_IGNORE. Persistent identity/history unchanged.
- Only the two requested audio rows are hidden in addon mode; default firmware
  Kodi navigation sounds, favorites and three compact original retro playlists.
- A fresh frontend build receipt is required. See [R34](R34-HISTORY-AUDIO.md).
- MASTER NG compilation/physical checks pending; NE physical and production HOLD.

## R34-FIX1 — 1.0.57 (source candidate)

Fixed background track across navigation, persistent explicit selection,
nine overlap-mastered original Ogg loops, no frontend end-of-song callback
in addon mode. Kodi sounds, history, favorites, R32/R33 and other runtime
behavior retained. See [R34-FIX1-LOOP.md](R34-FIX1-LOOP.md). Ubuntu cross
build and physical listening on MASTER NG pending; NE and production HOLD.
