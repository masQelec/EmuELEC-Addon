# R13 · Integración EmuELEC de C13

El addon histórico sigue en `master`. Esta rama reúne los adaptadores
del desarrollo activo de `emuelec-lab`. El fork EmulationStation usa su
rama local `feature/r13-c13`. Cloud se fija a
`417a4783399e2e0ae382eb1873e28a275ccbb92b`, el catálogo de laboratorio a
`a078e4317c1fff5d72adef2ac99d5e0a6f48cba3` y Gaming v1 al contrato
`2ebff0c03f72b4db86480283e52c54ee202aa9da`. Los requisitos editoriales
y criptográficos siguen definidos en el contrato de Cloud.

- [Catálogo y entrega C13](https://github.com/masQelec/service.cloud.masqelec/blob/417a4783399e2e0ae382eb1873e28a275ccbb92b/service.cloud.masqelec/docs/catalog-v2-draft/README.md#c13--entrega-a-emuelec-y-apertura-del-canal)
- [Gaming v1](https://github.com/masQelec/service.cloud.masqelec/tree/2ebff0c03f72b4db86480283e52c54ee202aa9da/service.cloud.masqelec/docs/gaming-v1)

## MASTER de laboratorio

`launch-master.sh` envuelve la invocación existente de ES en un perfil
editorial privado. Recibe `MASQELEC_C13_ROLE=MASTER`,
`MASQELEC_C13_EDITORIAL_CONFIG` (JSON con `plan`, `confirmed_export`,
`scrapes`, `inbox`, `cloud` y `library_id`) y
`MASQELEC_C13_EDITORIAL_DELTA` (ruta privada de EmuELEC). `cloud`
apunta a las fuentes verificadas e inmutables de ese SHA, mantenidas
disponibles desde un checkout fijado. El perfil de ES debe apuntar cada
sistema editorial a la raíz `scrapes/<sistema>` con sus marcadores
`.cloud` y usar esa misma carpeta para escribir su gamelist nativo.
Se conserva un gamelist completo por plataforma con los juegos que
no necesitan un scrape nuevo.

El adaptador cruza los objetos de lanzamiento del plan con el cursor
confirmado por Ubuntu y con la última revisión editorial cerrada.
El scraper nativo limita el lote a esos marcadores y reutiliza imágenes.
En el hilo de UI, el final del lote espera los callbacks de metadatos,
escribe y cierra atómicamente el XML y llama al ejecutable fijo del
perfil. `master.py` normaliza imágenes dentro de la raíz de staging y
llama al exportador C13 existente. Una huella EmuELEC de los ficheros
cerrados permite reintentar un fallo del exportador sin repetir scraping.
El exportador Cloud conserva la responsabilidad sobre `ready.json`.
Cloud sigue validando los recursos y las bajas antes de publicar.

## CLIENT de laboratorio

El coordinador llama a `client.stage_available` con el adaptador
`CloudFrontend` ya existente, el `state.json` oficial de Cloud y el gate
propio de sesión. Debe serializar esta llamada con la admisión del
runtime. La rutina relee `active` después de que el adaptador verifique y
materialice la vista local. Activa un alias local `current` por rename.
Si hay una sesión, la generación es incompleta o el puntero cambia,
conserva la vista anterior. Otra llamada tras el reinicio usa el estado
persistente de Cloud. EmuELEC no escribe ese estado.

`MASQELEC_C13_CLIENT_VIEW` apunta al alias local. Los sistemas Cloud del
perfil ES usan rutas absolutas `<alias>/<sistema>`. Las imágenes apuntan
a la generación local que las contiene. En el hilo de UI, ES detecta el
cambio de alias y usa `ViewController::reloadAllGames` cuando están
inactivos el lanzamiento, el scraper y el hasher. Conserva el sistema y
la entrada estable cuando siguen visibles. El perfil debe configurar
`MASQELEC_C13_PERSONAL` con una carpeta local privada por `library_id`.
El overlay nativo conserva favoritos, contador, fecha y tiempo de juego
por sistema e ID. Los saves, ajustes y colecciones usan el perfil local.
Las vistas se conservan para evitar retirar archivos en uso.

La conexión al gestor de perfiles que provea el acceso verificado desde
Cloud y arranque ES con estos dos perfiles debe validarse en el runtime
integrado. No se amplían los permisos del directorio privado de Cloud.
En C13 y R13, activar catálogo solo habilita navegación. El lanzamiento
nativo de `.cloud` conserva `CLOUD_RESOURCE_UNVERIFIED`.

## Gaming v1 y almacenamiento

El supervisor del laboratorio admite el transporte v1 mediante
`--gaming-cloud-addon` y `--gaming-source LOCAL|USB`. El secuenciador
registra la identidad Cloud y la instancia Kodi antes de confirmar.
Mantiene recuperación pendiente si CONFIRM fue incierto o si no se
acredita una instancia nueva. Los scripts de staging del laboratorio
preparan el overlay de archivos sin instalar unidades ni cambiar el
modo previo. Un destino físico requiere el preflight de aislamiento,
PVR, firmware y permisos del addon verificado.

`storage.py` resuelve LOCAL desde `/storage/roms` y USB desde montajes ya
observados. Selecciona fuentes por UUID o dispositivo, conserva IDs y
rechaza UUID ambiguos y rutas no válidas. Las pruebas ejercitan la
reconexión, prioridad por orden y persistencia de ubicación. El
lanzador de pruebas histórico sigue separado. El candidato incluye settings Kodi 21 en español e inglés y el adaptador
que los lee. Quedan la conexión del catálogo combinado a todos los motores,
la interfaz manual de selección de particiones y la validación USB en
el dispositivo.
