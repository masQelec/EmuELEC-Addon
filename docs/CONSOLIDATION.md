# Auditoría de consolidación EmuELEC

Esta revisión cubre los árboles de laboratorio NG y NE hasta
`0.0.7~lab2` y el fork de EmulationStation
`3097bf6bcc08e25a24cc1f9067d9e04df801d96f`. La evidencia física USB
corresponde a R19 en MASTER NG. El piloto GBA conserva su revisión
física `388fa58863789dc26c018e4f345a04799107a1d9` y su
[diagnóstico independiente](R22-AUDIO-Y-PARTIDAS.md).

| Campo | Resultado |
|---|---|
| CURRENT_HEAD | Base del hito USB `3794ce2914ada5a7cf6a8f6f3913ead53e25b6b4`. Los manifiestos de lab2 identifican los árboles de esta revisión. |
| EMUELEC_ADDON_ID | PASS LAB. Los dos manifiestos declaran `script.emuelec.masqelec` y muestran EmuELEC como nombre. |
| USERDATA_MIGRATION_REQUIRED | Sí, desde la identidad histórica. PASS LAB para copia atómica, repetición, enlaces y perfiles en conflicto. La instalación R22 pasó el invocador de migración en NG. La migración de partidas por origen sigue pendiente. |
| USB_ROM_DISCOVERY | PASS FÍSICO NG R19 para detección y ejecución del USB observado. PASS LAB R20 para la raíz común y selección por UUID. |
| USB_SCRAPER | PARTIAL. PASS LAB del traspaso de arte desde el área del scraper. Acceso al proveedor e incremental BLOCKED por el aislamiento de red. |
| USB_EXISTING_METADATA | PASS LAB. R15 importa gamelists con rutas relativas, texto y arte local, y lo muestra mediante la proyección. Presentación física NOT TESTED. |
| USB_MANUAL_METADATA | PASS LAB del puente de edición con gamelist de formato nativo. Interacción con el editor de ES en pantalla NOT TESTED. |
| USB_METADATA_PORTABILITY | PASS LAB para conservar identidad, ediciones y rutas de arte al cambiar el punto de montaje. El traslado entre decodificadores físicos queda NOT TESTED. |
| USB_SAVE_PORTABILITY | PASS LAB de escritura y relectura en dos DynamicUser en ext4. Compatibilidad entre núcleos o ABI y traslado físico NOT TESTED. |
| USB_READ_ONLY_SUPPORT | PASS LAB con aviso y guardado volátil para el dispatcher Libretro, comprobados en VM con motor de prueba. Núcleos reales y otros motores en USB RO quedan NOT TESTED físicamente. |
| USB_CLOUD_COMBINED_CATALOG | PARTIAL. `combine` acepta una vista C13 autenticada en laboratorio. El flujo normal abre USB y R22 utiliza un título Cloud fijo. |
| USB_PERSISTENCE_PATH | `emulators/personal/emuelec-v1/usb-<UUID>/<plataforma>/<id>.zip`; metadatos e imágenes en la carpeta nativa de la plataforma. Los datos históricos quedan en el decodificador que los creó. |
| CLOUD_PERSISTENCE_PATH | HISTÓRICA `StateDirectory/personal/<id>` en R22. OBJETIVO userdata interno del addon con la identidad C13. |
| MULTIPLE_USB_SUPPORT | PASS LAB para resolución conjunta por UUID, prioridades y rechazo de ambigüedad. NOT TESTED físicamente en simultáneo. |
| OFFLINE_SUPPORT | PASS LAB de detección, catálogo y ejecución USB desde una VM sin red con motor de prueba. Instalación limpia y uso offline físicos NOT TESTED. |
| SINGLE_ENTRY_LAUNCH | PASS LAB R20 para «Iniciar EmuELEC» y Ajustes. Su alcance efectivo es USB. |
| SPANISH_KODI | PASS LAB para recursos es_ES y navegación R20. Falta validar la presentación definitiva en Kodi. |
| SPANISH_EMULATIONSTATION | PASS LAB de empaquetado y siembra de es_ES en perfiles nuevos, con conservación de la selección previa. Menús, scraper y cambios de idioma en pantalla NG/NE NOT TESTED. |
| SPANISH_RETROARCH | PARTIAL. El lanzador carga la configuración acreditada y el menú rápido. Falta evaluar el idioma efectivo y su persistencia. |
| THEME_SUPPORT | PASS LAB de empaquetado, configuración y conservación de `ThemeSet` mediante el mecanismo nativo. Cambio y renderizado mediante mando NOT TESTED. |
| COMPATIBLE_THEMES | EmuELEC Ligero (predeterminado) y EmuELEC Contraste tienen formato 6 en NG y NE. Carbon, Simple, Art Book y Comic Book quedan NOT TESTED. Rendimiento visual y compatibilidad en hardware NOT TESTED. |
| ADDON_ICON | PASS LAB. PNG de 256×256, 20 612 bytes, declarado y con integridad verificada. Visualización Kodi NOT TESTED. |
| ADDON_FANART | PASS LAB. JPEG de 1280×720, 59 299 bytes, declarado y con integridad verificada. Visualización Kodi NOT TESTED. |
| IMPLEMENTED | Identidad, arte, siembra de presentación, importación de metadatos USB, ejecución USB RO y recursos de recuperación y aislamiento acreditados. |
| PENDING | Colecciones portátiles, scraper en línea e incremental, retirada en uso, navegación y admisión combinadas y homologación NG/NE. |
| PROPOSED_CHANGES | Resolver las colecciones nativas por identidad de juego y comprobar las actualizaciones de catálogo y partidas ante retirada y reconexión. |
| CLOUD_CHANGES_REQUIRED | Entrega autenticada del catálogo antes de abrir ES y admisión de la selección Cloud desde una sesión de biblioteca combinada. La reserva fija R22 cubre un solo título. |
| REBUILD_REQUIRED | Sin reconstrucción de motores. Una modificación de escritura nativa o de recarga ES exigirá reconstruir solo ES si su interfaz actual resulta insuficiente. |
| IMPLEMENTATION_PLAN | Validar la escritura USB por procedencia y el flujo nativo de metadatos. Integrar después el contrato combinado y homologar instalación y presentación en NG/NE. |
| BLOCKERS | Contrato combinado, acceso del scraper a proveedores bajo el aislamiento actual y ventanas físicas de homologación aún por autorizar. |

## Avance acreditado en laboratorio

`0.0.7~lab1` incluye lectura de gamelists USB relativos y recursos
gráficos existentes. Mantiene favoritos y estadísticas importados en
la vista y excluye vídeos y comandos del gamelist. Las pruebas conservan
la identidad al mover el mismo volumen entre dos rutas y muestran como
distintos dos juegos homónimos de UUID diferentes. La edición y el
scraper aún requieren el traspaso de escritura al gamelist nativo.

Los Libretro compatibles pueden arrancar desde un USB cuya vista
montada es de solo lectura. El catálogo lo indica en la selección y
los datos temporales se descartan al cerrar el motor. La prueba
dirigida comprueba que se evita el userdata interno. Una VM sin interfaz
de red y con DynamicUser/seccomp ejecutó el frontend con un motor de
prueba, proyectó los metadatos y descartó un guardado escrito en el
directorio volátil. El guardado USB durable y la retirada inesperada
quedan para su propio hito. La inspección posterior de la imagen ext4
de la VM, en solo lectura, confirmó que el USB conserva únicamente los
archivos del fixture y que el perfil interno carece de `personal/`.
Esta inspección cubre la comprobación que el script invitado intentó
hacer con `find`, ausente en esa imagen.

Los candidatos de laboratorio reutilizan 36 ficheros PO del fork
acreditado, con «Volver a Kodi» añadido a es_ES. El selector nativo
lee los temas EmuELEC Ligero y EmuELEC Contraste, ambos de formato
6 y con recursos pequeños. Los ajustes se siembran en el perfil ES
solo cuando falta el valor. La compatibilidad visual y el cambio
de estilo por mando siguen sin prueba física.

```sh
python3 -B lab/stage-consolidation.py ng "$R20_NG_ADDON" "$ES_REPOSITORY" "$LAB_NG_ADDON"
python3 -B lab/stage-consolidation.py ne "$R20_NE_ADDON" "$ES_REPOSITORY" "$LAB_NE_ADDON"
```

Manifiestos de laboratorio NG `482186ed20c98933fe204221f09a4d098f8a48be60846644eb6f8db22e5ae2d6`
y NE `0685e81f366fb6bc0cb83774a949adc7b631d13c3551697427824874e08cf614`.
Se conservan los ELF de ES, RetroArch, mGBA y seccomp por ABI. La
evaluación inicial usa paquetes separados porque el manifiesto y los
binarios difieren por plataforma. Un ZIP único necesita selección y
verificación de arquitectura antes de activar las unidades de arranque.
El conjunto de ensayo excluye el comparador de núcleos y los fixtures.
La distribución instalable definitiva queda sujeta a la homologación.

## Política de persistencia

### Avance `0.0.7~lab2`

| Función | Evidencia |
|---|---|
| SRAM, savestates, configuración de juego y capturas USB | PASS LAB. El dispatcher guarda tras un cierre normal. Una VM offline con dos DynamicUser distintos restauró los mismos marcadores de SRAM y estado tras cambiar el punto de montaje. El sandbox devolvió `EROFS` incluso con ROM y BIOS de la prueba accesibles en escritura fuera de la unidad. |
| Importación, edición, favoritos y estadísticas | PASS LAB del traspaso entre un gamelist con la estructura nativa de EmulationStation y el USB. Se verificaron cambios de título, favoritos y contador, traslado del volumen y conservación de campos previos. Visualización y edición por mando en NG/NE quedan NOT TESTED. |
| Arte de scraper | PASS LAB del traspaso de una imagen sintética en la ruta nativa del scraper. Referencias USB relativas, límites de tamaño y comprobación del formato. Scraping con proveedor e incremental quedan BLOCKED por el aislamiento de red del frontend. |
| Colecciones | PENDING. El fork guarda las colecciones nativas como archivos `custom-*.cfg` con las claves de la sesión. Falta trasladar y resolver esos miembros sin persistir rutas temporales ni mezclar bibliotecas. |
| Catálogo mixto | PASS LAB para `combine()` con fixture C13 y preservación de la denegación de ejecución. BLOCKED en el flujo normal hasta disponer del traspaso autenticado y de la admisión por selección acordados con Cloud. |
| Presentación y paquetes | PASS LAB de manifiestos, arte, locales, temas, ABI, integridad ZIP y binarios comparados con R20. Instalación, actualización y presentación Kodi en los destinos quedan NOT TESTED físicamente. |

El supervisor mantiene el USB en solo lectura para el frontend y el motor.
El proceso de juego trabaja en el directorio temporal de la unidad. Un
canal Unix de una sola sesión acepta únicamente las operaciones de
persistencia previstas. Limita la escritura al volumen USB observado
y comprueba la identidad del montaje y las rutas sin seguir enlaces.
La sesión solo publica la nueva partida tras salir correctamente del
motor. Comprueba la revisión anterior y sincroniza los datos y el
directorio al sustituir el archivo. La VM acredita este límite en ext4.
Otros sistemas de archivos y la retirada durante escritura requieren su
propia validación. Un USB de solo lectura conserva el aviso y el guardado
temporal que se descarta al salir.

El almacén de partidas usa
`emulators/personal/emuelec-v1/usb-<UUID>/<plataforma>/<id>.zip`.
El ID deriva de la identidad del volumen y la ruta ROM relativa. Guarda
la configuración particular soportada y los archivos de juego. El límite
por partida es de 128 MiB. La configuración general de EmulationStation,
idioma y tema siguen en el decodificador. Las partidas de instalaciones
anteriores se conservan en su ubicación original porque falta un
traspaso con procedencia comprobada. La intercompatibilidad de estados
entre motores, revisiones y ABI se evalúa por separado.

El puente compara los cambios de EmulationStation con la proyección
inicial y los aplica al `gamelist.xml` del USB propietario. El arte nuevo
se guarda bajo `images/` por hash para reutilizar imágenes idénticas. Las
imágenes existentes mantienen sus referencias relativas. La admisión
de recursos Cloud continúa bajo el contrato vigente. La solicitud de
handoff autenticado y admisión por selección ya está registrada en Cloud.
[Solicitud de coordinación en #8](https://github.com/masQelec/service.cloud.masqelec/issues/8#issuecomment-7845588469).

La próxima ventana física R22, cuando se autorice, tiene una sola
medición dirigida. Registrar modo HDMI y refresco efectivo, temporización
verbose de RetroArch y `hw_params` y `status` del PCM HDMI durante los
cortes. Comprobar la restauración de los dos guardados existentes en el
mismo candidato. [Diagnóstico R22](R22-AUDIO-Y-PARTIDAS.md).

### Reproducción y actualización del candidato

Para empaquetar por ABI sobre la base R20 acreditada, usar un directorio
nuevo `script.emuelec.masqelec` por destino.

```sh
python3 -B lab/stage-consolidation.py ng "$R20_NG_ADDON" "$ES_REPOSITORY" "$LAB_NG_ADDON" --zip
python3 -B lab/stage-consolidation.py ne "$R20_NE_ADDON" "$ES_REPOSITORY" "$LAB_NE_ADDON" --zip
```

Cada ZIP contiene la raíz del addon y su `SHA256SUMS`. El archivo
`.zip.sha256` permite comprobar el ZIP con `sha256sum -c`.
Artefactos locales en `audit/usb-consolidation-candidates.k3Eidj4E/`.

| ABI | SHA-256 de `SHA256SUMS` | SHA-256 del ZIP |
|---|---|---|
| NG ARM | `873b73f3635926ac132a336135f4e3d31b407784dbc54d41ba59a92b8d68a1f6` | `16b0d08195b52f622b938a6e6bdbedcd53b2b2427d4190a99726b2f99bb3d101` |
| NE AArch64 | `a5a95c3635cff93652e1b953777ca0c5f0446b651f7780b96ce5209f28b6525c` | `ef5c89d563824d98f90c9ef0048d952ee48bb4c4199bb516b147f8c6086bfca0` |

En una
ventana autorizada, conservar una copia del addon instalado y del
userdata, seleccionar el ZIP de la ABI del destino en «Instalar desde un
archivo ZIP» y verificar la versión en Kodi antes de lanzar. Las
evidencias de instalación limpia, actualización desde una versión
previa y recuperación deben quedar asociadas al hash del candidato.
La revisión de licencias de redistribución, la compatibilidad cruzada
de partidas y la homologación física siguen pendientes.

Para reproducir el grupo de regresiones dirigidas desde la raíz del addon.

```sh
PYTHONDONTWRITEBYTECODE=1 PYTHONPATH=lab/runtime:lab/tests python3 -m unittest -q \
  test_usb_persistence test_consolidation test_r18_fix1_storage test_r19_launch \
  test_r18_fix5_exit test_r18_es_exit test_r20
```

La evidencia VM (`current.log`) y sus scripts de prueba se conservan en
`audit/usb-persistence-vm.eAk5yQUd/` del laboratorio.

### Destinos definitivos

- USB conserva juegos, recursos, gamelists e imágenes existentes y todos
  los datos personales de esa biblioteca en `emulators/`. Las rutas de
  persistencia se resuelven desde el USB propietario por UUID y por un ID
  de juego derivado de su ruta relativa validada. Los metadatos con
  procedencia USB siguen el gamelist nativo y se excluyen del exportador C13.
- GamingCloud aporta metadatos e imágenes compartidos desde la generación
  firmada. `/storage/emulators` permanece en solo lectura. El workspace
  definitivo reside en el userdata interno del addon y se identifica por
  biblioteca, plataforma e ID estable de catálogo.
- El decodificador conserva idioma, tema, configuración general y ajustes
  de hardware. Las ubicaciones históricas solo se leen para migración.
  Cuando existan copias divergentes se conservan ambas y se indica el
  conflicto. Un USB de solo lectura ofrece sus metadatos y, si el motor lo
  permite, ejecución con aviso explícito de que el guardado está desactivado.
- La portabilidad de SRAM se valida por juego y motor. Los savestates
  se acreditan por arquitectura, versión y núcleo. Un estado no acreditado
  se conserva sin cargarlo automáticamente.

El inventario `licenses/CORE-SOURCES.tsv` de R20 fija las mismas revisiones
de núcleo en NG y NE, con ELF distintos. mGBA expone la SRAM mediante
`RETRO_MEMORY_SAVE_RAM` y usa una ruta de serialización separada para
estados. La igualdad de la revisión facilita la prueba con la misma ROM.
La transferencia de estados entre ABI, configuraciones o motores requiere
un ensayo por combinación. Faltan una partida portable acreditada y las
pruebas cruzadas en hardware. Snes9x, Genesis Plus GX y FBNeo figuran
como no comerciales en el inventario existente. La revisión de licencias
de distribución debe completarse con los avisos íntegros por componente.

## Decisiones de integración

1. Reutilizar la detección de `r13/storage.py`, el catálogo de
   `r14/library.py`, el dispatcher R15, la vista C13 y los motores
   acreditados. El catálogo proyectado conserva IDs opacos y metadatos
   acotados, sin interpretar comandos provenientes del USB.
2. Evaluar las rutas nativas de ES y RetroArch con los dos tipos de
   filesystem del piloto. La escritura requiere pruebas de propietario,
   UUID y montaje real, sin conceder al motor escritura general sobre la
   biblioteca. Probar retirada controlada, fallos de escritura y colisión
   después de reconectar antes de declarar portátil.
3. Coordinar con Cloud una vista local autenticada fijada a la sesión y una
   autorización por juego cuando el usuario elija la fuente Cloud desde ES.
   Preservar el ciclo v1 de restauración y la identidad de recursos. La
   navegación USB debe seguir disponible sin catálogo ni red.
4. Verificar el manifestado Kodi, la traducción es_ES, el selector nativo
   de ES y los recursos de tema con licencias de distribución. Kodi admite
   icono PNG 256/512 y fanart horizontal JPG. Se fija un fondo de 1280×720
   inferior a 1 MiB. [Estructura y arte de addons Kodi](https://kodi.wiki/view/Add-on_structure).
5. Construir primero paquetes de desarrollo por ABI a partir de los
   artefactos acreditados. La instalación estándar debe poder elegir el
   runtime correcto y conservar una actualización previsible. Excluir
   fixtures, partidas, credenciales y BIOS propietarias. Acreditar por
   separado instalación limpia, actualización y retorno Kodi en NG y NE
   antes de generar la entrega definitiva.
