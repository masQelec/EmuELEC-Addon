# Continuidad del proyecto EmuELEC masQelec — R00 a R12

Fecha de corte: 2026-12-14. Documento de traspaso entre chats y Codex.
**No es una release ni acredita resultados adicionales.** Los PASS físicos y de laboratorio aquí recogidos proceden de informes de Codex comunicados por el operador; consultar los logs y artefactos locales antes de reproducirlos. Las recetas upstream citadas fueron inspeccionadas durante la investigación. La rama remota master conserva el addon histórico; el desarrollo activo y sus evidencias están en el laboratorio local. No sustituir ese trabajo por esta rama documental.

## Coordinación formal con Cloud — 2026-12-14

Desde ahora Cloud se desarrolla en su propio proyecto y rama `feature/emuelec-coordination` (base 21, Cloud 2.3.36). EmuELEC no modifica Cloud. Contrato canónico y estado:
- https://github.com/masQelec/service.cloud.masqelec/blob/feature/emuelec-coordination/service.cloud.masqelec/docs/EMUELEC_COORDINATION.md (commit inicial 36610e17f014cb4854295989c1cde38d0e35aaab).
- https://github.com/masQelec/service.cloud.masqelec/blob/feature/emuelec-coordination/service.cloud.masqelec/docs/STATUS_EMUELEC.md (commit inicial 8d543ca02c0e014f9633dcc26e1ab3f019af0063).

Contrato v0 BORRADOR, no API implementada. Cloud es propietario de montajes, credenciales/OAuth, admisión y planificación; EmuELEC de supervisor, ciclo Kodi/ES/juego, ROMs local/USB, partidas y cachés. No duplicar trabajadores, importar módulos internos Cloud, tocar credenciales, forzar DRAINING ni interpretar offline como fallo de seguridad. Antes de parar Kodi exigir READY válido de sesión mediante mecanismo acreditado. Si Cloud no responde o versión incompatible, fallo seguro sin cerrar Kodi a ciegas. Trabajar con fixtures/mocks versionados cuando estén publicados, registrar SHA y versión consumidos; no declarar E2E físico con mocks. Cambios del contrato se proponen en Cloud; consultar STATUS_EMUELEC antes de cada integración. Cada Codex preserva WIP local, usa su propio worktree y coordina una única ventana de piloto; no instalar ni reiniciar simultáneamente. Publicaciones/despliegues sujetos a autorización.

Almacenamiento EmuELEC: ruta local por defecto propuesta /storage/roms, configurable; USB automático o manual por UUID/partición, subcarpeta roms configurable, múltiples fuentes y catálogo combinado. Reutilizar montaje del firmware, no formatear ni modificar discos sin autorización. Mantener compatibilidad bios, ports y ports_scripts; validar scripts, rutas y permisos; no ejecutar contenido desconocido automáticamente. Identidad estable de juego y fuente, gestionar duplicados y retirada de USB, preservar partidas/caché/configuración local independiente de la ruta física. Cloud futuro opcional activable en ajustes; catálogo local funciona offline y con cero montajes remotos. No mover Galaxy/Luigi sin auditar rutas. No introducir dependencia obligatoria de OneDrive.

Orden: auditar WIP y establecer adaptador de contrato; continuar almacenamiento local/USB e integración PortMaster con pruebas de laboratorio mientras Cloud diagnostica DRAINING y entrega pausa mínima; coordinar prueba física Kodi -> ES -> Galaxy -> ES -> Kodi cuando contrato compatible y piloto disponible; cerrar R09, consolidar 0.0.7 y validar NE. Mantener 50 Hz provisional y seis rondas preparadas, Luigi #5532 pendiente. No esperar al daemon completo para trabajo independiente; no afirmar nuevos PASS físicos. Solo documentación remota en esta actualización.

## Actualización R12 — comparativa cancelada por Cloud DRAINING; PortMaster 19 pruebas PASS

Informe del operador/Codex: Kodi permanece activo a 1080p50. Cancelada la espera mientras Cloud estaba en DRAINING, liberada la pausa y desarmados temporizadores. Ninguna de las seis rondas comparativas llegó a iniciarse (0/6). No atribuir el DRAINING a una tarea concreta sin examinar evidencia local. No inferir que el mecanismo de pausa sea fiable para producción a partir de recuperaciones anteriores.

Rondas preparadas: 45 s de gameplay por ronda, copias idénticas de guardado y caché, frecuencias alternadas 50/60 Hz. Se conservan cinco pruebas físicas anteriores y perfil provisional 1080p50, caché caliente, VSync on, SDL 512. Pendiente medir el mismo recorrido y avance real del juego, además de cuadros presentados.

Integración PortMaster: 19 pruebas de laboratorio PASS según informe, no equivale a relevo físico ES -> port -> ES -> Kodi. Pendientes: dicho relevo, ensayos R09 restantes, consolidación 0.0.7 y NE físico. Luigi intacto y bloqueado #5532.

Prioridad propuesta: diagnosticar causa del DRAINING mediante registros y estado de trabajadores, distinguir tareas críticas de aplazables, verificar cancelación y reanudación; diseñar espera acotada y diagnóstico por tarea, sin forzar cierre, matar rclone ni relajar guardas. Si requiere cambio de Cloud, preparar diff aislado, regresiones y rollback, sin publicación ni despliegue no autorizado. Reutilizar pausa validada para ensayar ES -> Galaxy -> ES -> Kodi antes de repetir benchmark; conservar benchmark preparado y perfil provisional. Separar compatibilidad de port de disponibilidad de Cloud. No declarar ninguna ronda nueva ni release PASS.

## Actualización R12 — optimización Galaxy NG: cinco variantes, decisión pendiente

Informe del operador/Codex 14-12-2026: PASS físico parcial. Cinco sesiones con escenas sin clasificar; no permiten seleccionar frecuencia HDMI definitiva ni atribuir causalidad a pequeñas diferencias entre sesiones.

| Variante | FPS medios | 1% low FPS | P99 ms | Underruns ALSA |
| --- | ---: | ---: | ---: | ---: |
| 50 Hz referencia | 34,79 | 16,62 | 34,14 | 0 |
| 60 Hz | 46,82 | 13,93 | 37,24 | 0 |
| Caché fría | 33,93 | 12,21 | 42,20 | 2 |
| VSync off | 33,82 | 12,09 | 42,03 | 1 |
| Búfer 1024 frames | 36,09 | 16,84 | 34,18 | 0 |

Configuración provisional 1080p50, caché caliente persistente, VSync on, búfer SDL 512 frames. Caché fría añadió 10 s de preparación de shaders; búfer 1024 duplicó capacidad ALSA aproximadamente 32 a 64 ms, sin mejora de underruns respecto a referencia. Framebuffer interno fijo 640x456 según informe; no contador GPU fiable en firmware. No confundir presentación HDMI, cuadros únicos y velocidad de simulación. A 60 Hz media +34,6%, 1% low -16,2% frente a referencia; comparaciones descriptivas de muestras mixtas, no benchmark causal. Próximo: misma escena de gameplay, mismo guardado, ruta y duración, caché caliente, 512 frames y VSync on; alternar 50/60 Hz con al menos tres repeticiones por variante, separar carga/menús, medir distribución de frame times, velocidad del juego, audio y temperatura; verificar metodología 1% low y origen de timestamps. Mantener perfil configurable si no hay ganador claro, sin cambios globales. 

Recuperación PASS: Kodi 1080p50, Cloud reanudado, SSH/Tvheadend/BlueZ/dos rclone activos, boot ID estable, hashes Galaxy/Luigi coinciden, 16 regresiones locales PASS. No declarar NE, Luigi #5532 ni release 0.0.7 validados. Conservar configuración reproducible y consolidar integración tras prueba comparativa.

## Actualización R12 — Super Mario Galaxy PortMaster PASS físico NG

Informe del operador/Codex del 14-12-2026: primer port 3D de Wii validado físicamente en NG, con juego efectivo confirmado por operador y mando Bluetooth recuperado. AArch64, Mali-G31, OpenGL ES 3.2, salida HDMI 1080p50 (no confundir con resolución interna). 2372 archivos preparados coinciden con manifiesto. Originales Galaxy y Luigi conservados.

Segunda sesión: 8049 cuadros en 233 s, 34,51 FPS medios, 1% low 16,40 FPS, P95 35,48 ms, P99 41,48 ms, máximos RSS 314 MiB / PSS 227 MiB, SoC 58,7 °C. Muestra mixta menús y partida, no benchmark de gameplay aislado. ALSA abrió HDMI y registró tres recuperaciones por underrun. No afirmar audio perfecto ni velocidad original del juego. Revisar metodología del 1% low y de timestamps antes de comparar.

Recuperación Kodi y Cloud PASS; SSH, Tvheadend y montajes rclone operativos; sin reinicio. Luigi permanece BLOCKED #5532; no es requisito para continuar PortMaster. Siguiente propuesta: conservar y reproducir configuración exacta funcional, documentar integración PortMaster/mandos, medir gameplay separado de menús con condiciones reproducibles y ajustar una variable por vez (resolución interna si configurable, frecuencia HDMI compatible, caché de shaders y audio), sin overclock ni cambios globales. Confirmar velocidad de simulación y objetivo FPS del port. No declarar 60 FPS, 1080p interno ni compatibilidad NE sin pruebas. Consolidación del addon y demás pruebas pendientes después de asegurar reproducibilidad.

## Actualización R12 — Paddle PASS físico, Luigi #5532 BLOCKED

Según informe del operador/Codex: red pública IPv4 funcionó con LAN bloqueada; Luigi llegó al logo y terminó con identificador #5532 y código de salida 1. Recuperación automática de Kodi, Cloud, SSH y política de red acreditada en esa ventana, sin reinicio ni pérdida de Tvheadend, BlueZ o ambos montajes rclone.

- Auditoría posterior: Hub localiza instalación mediante LBHUB_GAMES, directorio de trabajo correcto y archivos visibles. Lanzador original detecta noexec y usa su alternativa temporal /dev/shm. No hay evidencia de que renombrar las carpetas resuelva #5532 ni de que esta versión del juego admita esa ubicación. No atribuir el error a una protección concreta ni a noexec sin confirmación.
- Informe de ayuda oficial: EmuELEC usa roms/ports para Hub y roms/ports_scripts para entradas de menú. Consulta al proveedor preparada pero no enviada: canal del Hub adjunta automáticamente datos del dispositivo y registros. Requiere revisión y consentimiento antes de transmitirlos.
- Paddle propio: PASS físico Mali-G31, 50,048 FPS en 1500 cuadros, P95 20,413 ms, P99 20,690 ms, HDMI 1080p50. Kodi y Cloud restaurados, SSH activo, sin reinicio. No extrapolar a Luigi ni declarar rendimiento del juego acreditado.
- Siguiente: consulta oficial sobre #5532 y plataforma/ubicación de ejecución soportada, sin alterar comprobaciones. En paralelo continuar mediciones con ports abiertos de mayor carga 3D y pruebas pendientes del addon; evitar repetir auditoría de rutas sin evidencia nueva.

## Última actualización — instalación Luigi's Mansion PASS; arranque pendiente de Orbit

Informe del operador/Codex: Luigi's Mansion instalado mediante el Hub original en NG. PACK y DISK originales conservan sus hashes. La instalación oficial está acreditada; no inferir que se haya aclarado el significado de binary_md5 ni que el juego sea ejecutable todavía.

- El Hub mostró antes una advertencia que exige desactivar SSH para jugar. Respetar esta condición; no ocultar SSH ni alterar comprobaciones. Recuperación autónoma validada: Hub cerrado tras 6 min 35 s; Kodi, SSH y Cloud restaurados automáticamente, Tvheadend, BlueZ y dos montajes rclone conservaron sus procesos, sin reinicio.
- Arranque BLOCKED: pantalla solicita conexión para actualizar «orbit». El registro confirma fallos DNS del catálogo, pero no identifica el componente ni acredita que sea guardado en nube. No atribuirle una función sin documentación.
- 194 muestras del Hub; ningún FPS, frame pacing ni audio del juego acreditados.
- Siguiente paso: identificar texto exacto del aviso y documentación oficial de Orbit; si exige red, solicitar autorización explícita para la conexión temporal mínima necesaria a destinos oficiales verificados, preservando aislamiento, TLS, integridad, originales y recuperación. Usar exclusivamente actualización oficial. Probar juego instalado después, sin nuevas descargas de PACK/DISK salvo necesidad acreditada. No declarar quiesce Cloud de producción PASS: recuperar detalle de la pausa usada en laboratorio.
- No se ha encontrado explicación pública de Orbit en la guía oficial consultada. Mantener el bloqueo si el proveedor no ofrece un procedimiento autorizado o no se pueden verificar los destinos/requisitos.

## Actualización posterior — R12: Mali AArch64 PASS físico y Hub visible

Esta actualización prevalece sobre los estados pendientes del snapshot histórico inferior. Informe comunicado por el operador; consultar registros locales para evidencia original.

- Sonda gráfica: ARM Mali-G31, OpenGL ES 3.2, 50,49 FPS, P99 20,355 ms en 250 cuadros. PASS físico de aceleración nativa AArch64 sobre NG ARM32; no equivale a benchmark de Luigi's Mansion.
- OldBits Hub: PASS de visualización confirmado por operador; mando detectado, Mali y framebuffers abiertos. Terminó por sí solo con exit 0; causa no demostrada. Registro con fallos DNS bajo aislamiento. No asumir que DNS causó el cierre.
- Kodi y Cloud restaurados; SSH mantuvo acceso de recuperación, boot ID estable, Tvheadend, BlueZ y dos montajes rclone conservaron sus procesos. El informe no especifica cómo se resolvió la pausa Cloud en esta ventana; recuperar mecanismo exacto y verificarlo antes de reutilizarlo. No declarar quiesce de producción PASS.
- Luigi's Mansion: aún sin instalar/ejecutar, sin FPS. Copias verificadas PACK/DISK en carpeta privada indicada por Hub; originales intactos. Pendiente instalación manual oficial en interfaz, manteniendo acceso SSH y controles originales.
- Próximo objetivo: reproducir la ventana segura ya utilizada, abrir Hub original, registrar duración y causa de salida si se repite, probar instalación manual con archivos locales, medir juego real si es aceptado. No repetir sonda ya acreditada salvo cambios relevantes. Mantener aislamiento; si proveedor exige conexión, documentar necesidad y valorar política mínima específica autorizada, sin alterar verificaciones. Restaurar Kodi/Cloud y comprobar servicios. R09 5/8 y 0.0.7 siguen pendientes, NE no validado físicamente.

## 1. Objetivo y restricciones permanentes

Recuperar el addon EmuELEC para KodiELEC 21 Omega, con ejecución nativa NG ARM32 y NE AArch64. RetroArch y Libretro como motor inicial; EmulationStation como frontend; emuladores independientes y ports nativos como motores adicionales. Detener Kodi para liberar recursos y recuperarlo sin reiniciar el equipo. Mantener el acceso a la biblioteca, mandos, partidas y ajustes. Evitar tocar el firmware, sustituir bibliotecas globales, alterar frecuencias, detener servicios ajenos o ejecutar software de terceros con privilegios. No Docker/QEMU como motor en el equipo. No permitir actualizaciones del firmware desde EmulationStation. No publicar paquetes ni modificar otros proyectos sin autorización. Respetar licencias, autorizaciones e integridad de software de terceros.

Repositorios masQelec: EmuELEC (mirror de historial), EmuELEC-Addon, emuelec-emulationstation, KodiELEC, service.cloud.masqelec y cloud.masqelec. En Ubuntu, consultar el laboratorio emuelec-lab junto a los repositorios GitHub. Leer primero AGENTS.md, docs/STATUS.md o STATUS.md, ROADMAP.md, ADR, informes R09/R12 y git status. No resetear ni sobrescribir cambios locales, ni repetir compilaciones acreditadas. Los nombres exactos de rutas de documentos deben comprobarse localmente. Codex tiene acceso al entorno local; este documento no proporciona acceso remoto ni credenciales.

## 2. Base técnica y trabajo anterior

- R00–R02: forks independientes; auditoría de EmuELEC histórico y pin de ES; toolchains NG ARM hardfloat y NE AArch64. GCC/G++ 13.2, glibc del firmware 2.34 y GLIBCXX 3.4.32 en los probes históricos. NG kernel ARM64, userspace ARM32; NE userspace AArch64.
- R03–R05: SDL2 2.32.10 con Mali/fbdev, GLES y ALSA; ES y RetroArch compilados para ambas arquitecturas. No empaquetar Mali/EGL/GLES incompatibles ni usar rutas absolutas de build. VLC y dependencias revisados.
- R06: FCEUmm, Snes9x, Genesis Plus GX, Gambatte, mGBA, gpSP, PCSX ReARMed y FBNeo compilados para ambas arquitecturas. Piloto NES con ROM propia. Los cores oficiales de Kodi game.libretro.* solo se reutilizan tras comprobar ABI y dependencias; game.libretro no es RetroArch.
- R07–R08: supervisor independiente de Kodi, transiciones exclusivas y recuperación PID 1; paquetes NG/NE verificados; acceso a operaciones administrativas de ES restringido.
- R09: detección de Kodi por cgroup/proc en lugar de depender de pgrep; boot ID y estados persistentes/efímeros; launcher seccomp nativo independiente de systemd (systemd del NG compilado sin SECCOMP), ejecución sin privilegios, capacidades vacías y restricciones de archivos/red/dispositivos. Cgroup v1 probado; no dar por válido cgroup v2 sin su mecanismo equivalente.
- Versiones 0.0.2–0.0.6 de laboratorio, rollback y artefactos preservados. 0.0.7 NO consolidada. NE compilada pero NO validada físicamente.

## 3. R09: evidencia física NG y trabajo pendiente

Equipo piloto: Amlogic S905X3, Mali-G31 Dvalin, KodiELEC NG ARM32; última versión comunicada 21.3.5, kernel Linux 4.9.269 AArch64. Revalidar inventario al abrir otra ventana. Tvheadend, BlueZ y dos montajes multimedia rclone independientes deben permanecer operativos. Registrar boot ID y estados antes y después.

### Gráficos ARM32 y seguridad

- SDL2/udev inicial falló por AF_NETLINK bloqueado. Se mantuvo la política restrictiva y se adaptó SDL2 a enumeración/inotify/poll; RA usa entrada SDL2.
- EGL inicial falló por EPERM en /dev/fb1. El perfil B con /dev/fb0 a /dev/fb3 y /dev/mali0 permitió renderizar. No ampliar dispositivos indiscriminadamente.
- R09-A5-D/E: recreación completa EGL dentro del mismo proceso causó caída de aproximadamente 50 FPS a 5,62 FPS en 1080p50. Contexto persistente, recreación de superficie y cinco procesos frescos dieron ~50 FPS. Priorizar procesos independientes; no extrapolar a ARM64 sin prueba.
- R09-A6–A8: primer ciclo NES → ES → Kodi con mando y retorno voluntario PASS.
- R09-A9/A10: diez rondas físicas NG PASS. Modo B (cerrar ES durante juego) elegido: ~27 MiB PSS liberados, cursor NES restaurado 5/5, retorno al menú 1,27–1,49 s. Falta persistencia de navegación, colecciones, favoritos, estadísticas, ajustes y partidas en implementación de producción.
- Recuperación ante fallos: 5/8 PASS (ES SIGTERM, SIGKILL, timeout, fallo de inicialización; RA SIGTERM). Los tres ensayos RA restantes de la batería original siguen pendientes. El siguiente intento NO inyectó SIGKILL: Kodi agotó 30 s de parada, systemd terminó Kodi y un hijo rclone de función desconocida; recuperador restauró Kodi. No contar como PASS del ensayo. Servicios externos y boot ID preservados.
- Una ventana previa quedó BLOCKED por DDR 60,8 °C; conservar umbral preventivo 60 °C del protocolo (no es especificación térmica del fabricante). Últimos preflight comunicados alrededor de 50,8–51,3 °C SoC y 52,1–52,7 °C DDR, mando detectado, Kodi sin reproducción, montajes activos; en un preflight Tvheadend informó cero grabaciones activas/próximas y suscripciones.
- R09-A3: reinicio histórico inesperado, causa no demostrada. Mantener incidencia abierta; ante otro reinicio detener y conservar evidencias.
- Hubo desaparición de /storage/.masqelec-retro tras cambio de firmware; no atribuir sin prueba. Verificar perfil y rollback actuales, no reutilizar estado incompleto.

Cierre 0.0.7: resolver parada segura, completar tres ensayos RA, validar persistencia modo B, integrar perfil gráfico y ajustes Kodi 21, repetir regresiones afectadas, construir ZIP NG/NE reproducibles y verificar rollback. No declarar NE físicamente PASS ni publicar sin autorización.

## 4. R10: modalidades de ejecución

El addon histórico v3.9 (emuelec-addon.sh en historial EmuELEC) tenía ra_stop_kodi (por defecto 1), ra_log, ra_verbose y ra_es. La alternativa a detener Kodi usaba SIGSTOP/SIGCONT: NO equivale a cerrar Kodi ni a liberar RAM/contextos gráficos, y congela sus addons. No elegirla como solución principal.

Arquitectura actual: A = detener Kodi, validada NG; B = suspender Kodi, alternativa no validada y con limitaciones; C = cesión cooperativa de audio/vídeo/entrada, requeriría cambios en Kodi; D = coexistencia simultánea, no demostrada. Estos modos de Kodi son distintos del modo B de frontend (cerrar ES), que sí fue seleccionado. Ajustes borrador Kodi 21 español/inglés validados visualmente; solo modo exclusivo seleccionable hasta demostrar otros.

## 5. R11: Cloud Gaming y biblioteca

Diseño: tercer montaje rclone/OneDrive 5 TB dedicado a ROMs, BIOS y datos permitidos, independiente de películas/series. Cloud masQelec gestiona credenciales, montajes y descargas; EmuELEC no recibe secretos. MASTER organiza biblioteca y scrapes. CLIENT descarga paquetes locales por sistema con gamelist, imágenes, colecciones, temas y vídeos opcionales. Identificadores estables, manifiestos versionados, hashes, tamaño y actualización atómica con rollback. Partidas y datos personales separados.

Objetivo cero accesos al almacenamiento remoto durante navegación normal. Control sintético de 100/10000 entradas: cero accesos de navegación, uno al lanzar; ES --gamelist-only no garantiza ausencia de stat remoto, pendiente prueba real. Caché bajo demanda, LRU con juego activo protegido, reserva de disco, opción USB, BIOS locales, multidisco/CHD/ISO/BIN/CUE/M3U, catálogos offline, backoff ante 429/503 y evitar doble caché rclone. No hacer carga agresiva contra OneDrive ni distribuir contenidos sin permisos. R11 es diseño y experimentos, no producción validada.

## 6. R12: runtime dual ARM32/AArch64 y ports

### Hallazgos upstream verificados

EmuELEC 4.8 y CoreELEC 21 NG seleccionan el mismo paquete opengl-meson:
- PKG_VERSION=7bddce621a0c1e0cc12cfc8b707e93eb37fc0f82
- PKG_SHA256=15400e78b918b15743b815c195be472899d4243143e405a7b50d5be1cd07ffd1
- Dvalin r12p0 fbdev: lib/eabihf/dvalin/r12p0/fbdev/libMali.so y lib/arm64/dvalin/r12p0/fbdev/libMali.so
- Gondul r12p0 y Mali450 r7p0 tienen variantes ARM32/ARM64. Seleccionar por GPU y ABI real; no asumir que NE r37/r41 vale en NG. Paquete marcado nonfree: revisar permiso de redistribución.

Recetas:
- https://github.com/masQelec/EmuELEC/blob/v4.8/projects/Amlogic-ce/devices/Amlogic-ng/packages/opengl-meson/package.mk
- https://github.com/CoreELEC/CoreELEC/blob/coreelec-21/projects/Amlogic-ce/devices/Amlogic-ng/packages/opengl-meson/package.mk
- https://github.com/CoreELEC/opengl-meson/tree/7bddce621a0c1e0cc12cfc8b707e93eb37fc0f82
- https://github.com/masQelec/EmuELEC/blob/v4.8/packages/multimedia/SDL2/package.mk

SDL2 2.32.10, SDL_MALI=ON, SDL_KMSDRM=OFF, SDL_OPENGLES=ON, SDL_X11=OFF, SDL_WAYLAND=OFF, SDL_VULKAN=OFF, SDL_ALSA=ON para NG. Precedente histórico de addon RetroArch con hook aarch64_to_arm_userspace en S905X3/CoreELEC 19: referencia externa, no PASS de nuestro firmware. Consultar https://github.com/spleen1981/retroarch-kodi-addon-CoreELEC y https://discourse.coreelec.org/t/retroarch-kodi-add-on-for-coreelec/17482?page=2.

### PASS físico sin gráficos

- Ejecutables AArch64 nativos sobre NG ARM32 con Kodi activo, sin abrir dispositivos gráficos.
- glibc del SDK NE exigía kernel mínimo 5.4. Se compiló la revisión fijada para Linux 4.9 en prefijo privado; verificación de ABI y dependencias PASS.
- Seccomp modo 2 AArch64 y herencia fork/execve PASS. Primer intento systemd 217/USER corregido mediante usuario dinámico dedicado.
- Intérprete privado expuesto en /lib/ld-linux-aarch64.so.1 solo dentro de unidad systemd aislada: sonda directa PASS físico; sigue ausente fuera de la unidad. No crear enlaces globales ni alterar firmware.
- TAR reproducible de sondas: 3737600 bytes, SHA-256 4476eac051f04e6c8a27d6be3a01e314b5333616d79ae71d9c73ce46eeb06bcf. 16 regresiones locales PASS y ZIP históricos verificados, según informe.
- Dvalin r12p0 ARM64 candidato; sonda gráfica preparada y verificada. R12 Paddle, juego propio SDL2/GLES2 MIT, compilación AArch64 reproducible; registra renderer, extensiones, drawable, FPS y percentiles de frame time.
- **NO hay PASS físico de Mali AArch64 ni FPS de ningún port o Hub.** No confundir dependencias ELF directas satisfechas con ejecución real.

### OldBits: piloto actual Luigi's Mansion

Archivos originales preservados en /storage/OldBits del equipo de laboratorio; no se usa USB. Hub versión 2026.12.13-2044, extraído en ports privado; 59 archivos verificados byte a byte contra TAR original (distinguir archivos de entradas del inventario histórico).
- Sunshine revisión 2026.12.07-64f55d64: SHA-256 ejecutable coincide con PACK y catálogo, DISK MD5 correcto, binary_md5 discrepante.
- Luigi's Mansion revisión 2026.12.07-0f492bde: mismo patrón. MD5 declarado 3255c497ee53126d00f184aa57995fec; medido 28b1ba9f4a5a46ffb02e5bd18970d312. DISK tamaño/MD5 y ejecutable SHA-256 coinciden con manifiesto/catálogo. No concluir corrupción ni error de proveedor sin aclaración.
- El runtime cubre dependencias ELF directas de Luigi (SDL2/GLESv2); no se recompiló. El procedimiento oficial instala mediante OldBits Hub: extraer en ports, abrir OldBits Hub.sh, el Hub crea carpeta de juegos y gestiona instalación/actualización. https://oldbits.net/how-to-install
- ES actúa como lanzador; script localiza oldbits-hub junto a sí mismo, acepta LBHUB_GAMES privado y ejecuta ./lbhub. Hub menciona instalación manual offline; reutilización del par PACK/DISK todavía NO verificada en interfaz.
- Probar Hub original con verificación intacta y comprobar si acepta los archivos por su procedimiento oficial. No modificar hashes, binarios, mecanismos de autorización o protección. No ejecutar instaladores desconocidos como root. No redistribuir archivos propietarios ni datos comerciales. Consulta al proveedor preparada, no consta envío ni respuesta. Si rechaza, registrar error exacto y mantener BLOCKED.
- Prioridad del operador: jugar a Luigi's Mansion y medir fluidez real, no crear más juegos ni repetir auditorías. Sunshine aparcado. Si falla Hub/juego, sonda Mali y Paddle son independientes y permiten obtener evidencia física.
- Medir EGL/GL vendor, renderer, version, aceleración real, FPS/tiempos de cuadro, resolución interna y HDMI por separado, velocidad de juego, CPU/GPU (si medible), RAM/PSS, temperaturas, audio y mando. Ajustes predeterminados primero; no overclock. No extrapolar Paddle a juegos 3D.

### Integración posterior

Tres motores: Libretro, standalone, ports. Contrato declarativo de lanzamiento con arquitectura, versión, dependencias, rutas permitidas, licencias, SoC, datos, hashes, partidas y compatibilidad real. Sin comandos arbitrarios remotos. Runtimes privados ARM32/AArch64 separados, paquetes modulares y matriz NG/NE por SoC. Investigar PortMaster, proyectos de recompilación, sms-english/sms-pc-port y otros motores abiertos solo después del piloto; comprobar licencias de código y datos por separado.

## 7. BLOQUEO ACTUAL: Cloud y parada segura de Kodi

El proceso rclone que systemd terminó en R09-A9 sigue sin identificar; no atribuirlo a una operación concreta. La ausencia de rclone en una lectura puntual no garantiza que no aparezca durante el cierre.

Versión activa de Cloud confirmada por Codex: **2.3.36**. La copia 2.3.35 hallada en /storage NO es la que Kodi ejecuta. En GitHub rama 21 se inspeccionó service.py de 2.3.36 y addon.xml con xbmc.service start=startup. run_service invoca actualización PVR, bootstrap catálogo, recuperación legacy, normalización rclone, almacenamiento, mantenimiento biblioteca y trabajadores periódicos. _upload_log invoca rclone_utils.copy_to_tmp_then_move_remote; candidato, no causa demostrada. _stop_workers aplica presupuesto de join y puede informar trabajadores pendientes. Auditar toda ruta de admisión, incluidas manuales. Fuente: https://github.com/masQelec/service.cloud.masqelec/blob/21/service.cloud.masqelec/service.py.

La pausa temporal por deshabilitar Cloud vía API Kodi quedó **BLOCKED**: addon obligatorio por manifiesto de firmware. NO editar dicho manifiesto, base de datos de addons ni forzar su deshabilitación. No aumentar TimeoutStopSec ni cambiar KillMode para ocultar el defecto. No terminar procesos rclone indiscriminadamente. Los dos montajes FUSE están en unidades independientes.

### Solución inmediata: quiesce soportado por Cloud

Preparar cambio mínimo en rama de laboratorio de Cloud, con diff, regresiones y rollback, sin modificar firmware ni publicar. Solicitar autorización específica antes de instalar en NG. Protocolo compartido con supervisor:
- Solicitud identificada por boot ID y sesión, exclusión atómica de nuevas operaciones incompatibles y registro de trabajos activos; reutilizar serialización existente si cubre todas las rutas.
- DRAINING hasta que terminen trabajos activos, cancelar solo operaciones expresamente cancelables; READY únicamente si no quedan operaciones incompatibles ni pueden iniciarse nuevas.
- Exclusión válida durante parada, juego y regreso de Kodi. Recuperador independiente armado antes de cualquier intervención que requiera revertir estado; capaz de restaurar Kodi y liberar exclusión ante fallo.
- Timeout/estado inconsistente: abortar sin detener Kodi y restaurar estado. Verificar montajes externos, grabaciones, actualización de firmware, boot ID y temperatura.
- Pruebas de concurrencia, nueva tarea, transferencia, timeout, fallo de supervisor, reinicio de Kodi, estado obsoleto y reanudación. No considerar una bandera sin exclusión atómica suficiente.

### Mejora de arranque y arquitectura standby

Separar arranque real del dispositivo de reinicio de Kodi/addon usando /proc/sys/kernel/random/boot_id y estado por tarea (último éxito, pendientes, versión, intervalos). No repetir mantenimiento costoso completado en el mismo boot; no omitir recuperación necesaria, actualizaciones de versión ni comprobaciones de salud. Mantener trabajadores periódicos y conservar plazos. Evitar duplicar informes de arranque.

A largo plazo estudiar motor Cloud independiente systemd y addon Kodi como interfaz/puente IPC local. Tvheadend y los montajes rclone son precedentes locales de procesos externos. Los hilos Python internos no sobreviven a la terminación de Kodi; no confundir standby de un daemon con SIGSTOP de Kodi. Inventariar dependencias xbmc/xbmcaddon/xbmcgui/JSON-RPC; separar planificación, catálogo, transferencias, OAuth y estado de operaciones que necesitan Kodi (escaneo/limpieza, UI, PVR según función). Standby de bajo consumo, aplazar trabajos incompatibles, reconectar y reanudar al regresar Kodi. Mantener montajes y Tvheadend activos. Medir RSS/PSS/CPU y latencia. Migración gradual, no reescribir todo Cloud para el primer piloto.

## 8. Próxima acción concreta

1. Recuperar estado local de Codex y verificar versión activa Cloud; identificar el rclone histórico si los logs lo permiten. No repetir pruebas físicas ya acreditadas.
2. Implementar/probar quiesce mínimo en Cloud y supervisor; presentar cambio y obtener autorización de instalación/ventana física. No esperar a migración completa a daemon ni optimización general de arranque.
3. Preflight: mando, temperatura <=60 °C según protocolo, Kodi en menú, Tvheadend sin grabaciones incompatibles, Cloud y montajes sanos, perfil de aislamiento y recuperador independiente válidos.
4. Adquirir exclusión, READY, armar recuperación, detener Kodi limpiamente. Si falla, abortar, restaurar y conservar evidencia.
5. Sonda Mali AArch64 breve; comprobar renderer y presentación real. Después OldBits Hub original en unidad privada y, si admite instalación oficial e integridad/autorización válidas, Luigi's Mansion. Si Hub bloquea juego, Paddle como alternativa independiente. No repetir compilaciones.
6. Medir juego real y permitir prueba del operador. Restaurar Kodi/Cloud, verificar boot ID, Tvheadend, BlueZ, ambos montajes, procesos y temporizador.
7. Terminar R09-A9 (tres fallos RA), persistencia de producción modo B y consolidación 0.0.7. NE sigue pendiente de prueba física. Continuar R11/R12 modular después.

## 9. Documentos locales a recuperar

AGENTS.md, STATUS.md, ROADMAP.md, ARCHITECTURE.md, REQUIREMENTS.md, GRAPHICS.md, PERFORMANCE.md, SECURITY.md, BUILD.md, TESTING.md, COMPATIBILITY.md, STORAGE.md, LICENSES.md, UPSTREAMS.md, EMULATORS.md, ADR; R12 NATIVE_PORTS.md, NATIVE_RUNTIME.md, OLDBITS_AUDIT.md (piloto prioritario Sunshine), STATIC_RECOMPILATION.md, PORTMASTER_COMPATIBILITY.md, PORT_COMPATIBILITY_MATRIX.md; R11 CLOUD_GAMING.md, ROM_CACHE.md, CATALOG_PACKAGES.md. Algunos fueron propuestos y no se confirma su existencia exacta: localizar sin inventar. Recuperar informes R09/R12, logs y artefactos con sus hashes. Este snapshot público excluye credenciales, direcciones privadas, logs sin depurar y archivos de juegos.

## 10. Prompt para otro chat / Codex

Continuar el proyecto addon EmuELEC masQelec desde docs/CONTINUITY_2026-12-14.md en la rama docs/continuity-2026-12-14 de masQelec/EmuELEC-Addon. Contrastar con AGENTS.md y el estado local actual de emuelec-lab; los datos más recientes verificados prevalecen. No repetir R00–R12 ya acreditadas. Prioridad: quiesce mínimo Cloud 2.3.36 (obligatorio, API no permite deshabilitarlo), después parada limpia de Kodi y primera prueba física Mali AArch64 + OldBits Hub original + Luigi's Mansion mediante instalación autorizada. Mantener integridad y aislamiento; no eludir verificaciones del proveedor. Si no se puede arrancar el juego, ejecutar sonda/Paddle cuando la parada sea segura. Medir y restaurar Kodi. Después completar R09 5/8 → 8/8 y 0.0.7. Mantener el diseño de standby independiente de Cloud y R11 para evolución posterior. Informar PASS físico, PASS lab, FAIL y BLOCKED por separado, con evidencias. No modificar firmware ni publicar releases sin autorización.
