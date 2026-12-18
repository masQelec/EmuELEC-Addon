# Auditoría de consolidación EmuELEC

Base auditada `388fa58863789dc26c018e4f345a04799107a1d9`, EmulationStation
`3097bf6bcc08e25a24cc1f9067d9e04df801d96f`, Cloud R48
`024578c2ae33383a4105b01e2a3ed001e197f5c1`. Las evidencias físicas de R19
corresponden a MASTER NG. R20 aporta artefactos NG y NE y R22 valida el
piloto GBA en una sesión administrativa separada. R22 cerró como PARTIAL
físico. La preparación, ejecución y recuperación quedaron acreditadas.
En la segunda sesión, el operador confirmó imagen y mando correctos,
y cortes de audio. El estado y la SRAM permanecieron en memoria
interna tras la salida. La carga del estado sigue pendiente. Cada fila
expresa el alcance acreditado en la base auditada.
[Cierre físico R22 y devolución](https://github.com/masQelec/service.cloud.masqelec/issues/8#issuecomment-7846511298).

| Campo | Resultado |
|---|---|
| CURRENT_HEAD | 388fa58863789dc26c018e4f345a04799107a1d9 |
| EMUELEC_ADDON_ID | `script.emuelec.masqelec` en R20/R22. El nombre del manifiesto incluye todavía masQelec. |
| USERDATA_MIGRATION_REQUIRED | Sí, desde la identidad histórica. PASS LAB para copia atómica, repetición, enlaces y perfiles en conflicto. La instalación R22 pasó el invocador de migración en NG. La migración de partidas por origen sigue pendiente. |
| USB_ROM_DISCOVERY | PASS FÍSICO NG R19 para detección y ejecución del USB observado. PASS LAB R20 para la raíz común y selección por UUID. |
| USB_SCRAPER | PARTIAL. ES dispone de scraper nativo. R15 usa marcadores en un catálogo temporal y carece de entrega de cambios al USB. |
| USB_EXISTING_METADATA | PARTIAL. ES lee gamelists nativos. La proyección R15 reconstruye título y ruta del marcador. |
| USB_MANUAL_METADATA | PARTIAL. ES dispone de editor nativo. Su persistencia sobre el USB no está integrada. |
| USB_METADATA_PORTABILITY | NOT TESTED. Faltan rutas relativas de extremo a extremo y traslado entre dispositivos. |
| USB_SAVE_PORTABILITY | BLOCKED. El dispatcher guarda en el workspace interno histórico. |
| USB_READ_ONLY_SUPPORT | PARTIAL. La detección conserva `readonly`. Faltan modo sin guardado y aviso localizado por fuente. |
| USB_CLOUD_COMBINED_CATALOG | PARTIAL. `combine` acepta una vista C13 autenticada en laboratorio. El flujo normal abre USB y R22 utiliza un título Cloud fijo. |
| USB_PERSISTENCE_PATH | HISTÓRICA `StateDirectory/personal/<id>`. OBJETIVO el directorio `emulators/` del USB propietario. |
| CLOUD_PERSISTENCE_PATH | HISTÓRICA `StateDirectory/personal/<id>` en R22. OBJETIVO userdata interno del addon con la identidad C13. |
| MULTIPLE_USB_SUPPORT | PASS LAB para resolución conjunta por UUID, prioridades y rechazo de ambigüedad. NOT TESTED físicamente en simultáneo. |
| OFFLINE_SUPPORT | PARTIAL. USB conserva origen local y el control Gaming v1 local. Faltan validación offline física e instalación sin GamingCloud. |
| SINGLE_ENTRY_LAUNCH | PASS LAB R20 para «Iniciar EmuELEC» y Ajustes. Su alcance efectivo es USB. |
| SPANISH_KODI | PASS LAB para recursos es_ES y navegación R20. Falta validar la presentación definitiva en Kodi. |
| SPANISH_EMULATIONSTATION | PARTIAL. El fork aporta es_ES y selector nativo. Falta comprobar los recursos empaquetados, predeterminado y persistencia en NG/NE. |
| SPANISH_RETROARCH | PARTIAL. El lanzador carga la configuración acreditada y el menú rápido. Falta evaluar el idioma efectivo y su persistencia. |
| THEME_SUPPORT | PARTIAL. ES enumera y guarda `ThemeSet` nativamente. El candidato carece de un conjunto definitivo acreditado. |
| COMPATIBLE_THEMES | NOT TESTED para Carbon, Simple, Art Book y Comic Book en este empaquetado. |
| ADDON_ICON | PARTIAL. Hay icono histórico. Falta identidad visual definitiva declarada en `assets`. |
| ADDON_FANART | PARTIAL. Hay un PNG histórico. Falta el JPG original definitivo declarado en `assets`. |
| IMPLEMENTED | Unidades de recuperación, aislamiento, motores fijados, detección sysfs/mountinfo, perfil interno y admisión GBA exclusiva. |
| PENDING | Persistencia portable de USB, puente de metadatos y scraper, navegación y admisión combinadas, temas, interfaz y ZIP final. |
| PROPOSED_CHANGES | Introducir persistencia por procedencia y un adaptador de metadatos para la proyección existente. Consolidar la identidad y recursos de presentación. |
| CLOUD_CHANGES_REQUIRED | Entrega autenticada del catálogo antes de abrir ES y admisión de la selección Cloud desde una sesión de biblioteca combinada. La reserva fija R22 cubre un solo título. |
| REBUILD_REQUIRED | Sin reconstrucción de motores. Una modificación de escritura nativa o de recarga ES exigirá reconstruir solo ES si su interfaz actual resulta insuficiente. |
| IMPLEMENTATION_PLAN | Resolver primero identidad, metadatos y persistencia por procedencia en laboratorio. Integrar después el contrato combinado y validar paquetes NG/NE. |
| BLOCKERS | Contrato combinado, acceso USB de escritura acotado con DynamicUser y ventanas físicas de homologación aún por autorizar. |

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
quedan para su propio hito.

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
