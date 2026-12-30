# R26-N23-E1 — Coordinación EmuELEC / GamingCloud

Estado: **BASE CONSUMIDOR + INSTALADOR LOCAL / CLOUD EXECUTION HOLD**.
Candidato de fuente, no distribución ni nueva versión instalable.
**Actualización:** para la respuesta al candidato G3, la ruta de proyección
y el wire E2 propuesto, ver [R26-N23-E2-ACK-CLOUD.md](R26-N23-E2-ACK-CLOUD.md).
El contrato operativo sigue HOLD.

Fecha: 2026-12-30. Base EmuELEC: `578f96ea2281d5b5b207c1a9642a4eee0000232a`.
Cloud inspeccionado: `r26-n22-fix1` (e0a0858) y entrega G2
`r26-n23g2.zip` (sumas internas verificadas). G2 es un candidato
no publicado, no un protocolo de ejecución acreditado.

## 1. Responsabilidades y arquitectura

- Ubuntu/Gaming Manager: inventario, scraping, firma y publicación incremental
  en GitHub. OneDrive: datos, ROM, BIOS y ports. MASTER y CLIENT consumen
  el mismo catálogo; no se repite inventario ni scraping.
- Cloud: disponibilidad objetiva, identidad, montaje de solo lectura,
  transporte, integridad, reserva, proyección y recuperación de sus recursos.
  No determina si el hardware ejecuta el juego. Ningún manifiesto aporta
  comandos, variables de entorno, scripts, rutas host elegidas por el productor
  ni ejecutables que deba descargar y ejecutar EmuELEC.
- EmuELEC: registro y selección de motores, ABI, runtime privado, configuración,
  partidas, shadercache, biblioteca unificada, admisión del juego, USB, proceso
  gráfico, recuperación y regreso a frontend/Kodi.
- No se cambia el backend persistente, servicios multimedia, Tvheadend,
  montajes existentes, journal histórico, barreras de descarga, Iconic ES,
  firmware, motor Galaxy ni los modos LOCAL/USB independientes de Internet.

### Auditoría de las rutas reales

`native_registry.py` elige binario por ABI y SHA local; `native_runtime.py`
valida el runtime privado; `native_session.py` valida contenido LOCAL/USB,
proyecta mediante binds, conserva el marcador de variante, configura audio,
idioma, mando y estado, y ejecuta el mismo lanzador bajo systemd.
`NativeSession.start_native` no realiza attach Cloud. No puede usar una oferta
Cloud como si fuera el directorio USB. La variante USB es actualmente específica
de Galaxy; extender su modelo de selección por fuente sin duplicar ejecutores.

`gaming_mixed.PinnedView.selection` rechaza expresamente `ports`.
`gaming_mixed.Mixed` negocia extensiones y fija selección por
library/generation/system/game/reservation. `gaming_session.Session.attach`
autoriza al worker después de comprobar PID y cgroup, antes de permitirle
continuar. El supervisor y dispatcher conservan el aislamiento de unidades,
transición gráfica y recuperación. El rechazo no se retira hasta que exista
una oferta nativa validada y vinculada al mismo attach y journal.

`cloud_navigation.Navigation` valida el hash y longitud de la generación
recibida del controlador de confianza. No concede admisión. El nuevo método
`native_catalog(gateway)` es explícito y solo de inspección; no crea entradas
visibles ni abre el directorio remoto. `gaming_ipc.Gateway` usa las mismas
conexiones CONTROL/BULK, identidad Unix root y límites existentes.

`gaming-download/1` instala ROM y cierre óptico admitido, máximo 32 recursos
en el contrato wire. No se convierte un árbol en un ZIP ni se relajan las
validaciones de ROM. La extensión del modelo local usa el mismo Stage,
Recovery, worker y journal, y no conecta todavía el cliente nativo a la cola.

## 2. Contrato G2 de lectura que ya consume E1

Sin cambios del candidato G2. En los mismos sockets IPC de Cloud
`/run/masqelec-cloud-quiesce/gaming-ipc-v1.sock` y transporte existente,
protocolo opcional `gaming-native-catalog/1`:

| Operación | Lane | Campos de operación | Respuesta |
|---|---|---|---|
| capabilities | CONTROL | operation=capabilities | result=OK, version=gaming-native-catalog/1, launch=false, download=false |
| manifest | BULK | operation=manifest, generation=SHA256 de navegación validada | result=OK, catalog=envelope, launch=false, download=false |
| manifest sin publicación | BULK | idénticos | result=UNAVAILABLE |

Respuesta de capabilities con esos cuatro campos exactos; manifest OK con los
cuatro campos indicados. Si el transporte no anuncia el protocolo, se omite;
si anuncia un contrato incoherente, se rechaza. Los indicadores false de G2
son booleanos reales, nunca una autorización.

Sobre firmado exacto (JSON; los valores entre comillas angulares describen
tipos, no son valores literales):

```json
{
  "body": {
    "schema": "gaming-native-catalog/1",
    "navigation": {
      "schema": "gaming-navigation/1",
      "library": "11111111-2222-4333-8444-555555555555",
      "revision": "<int positivo>",
      "bytes": "<int positivo, máximo 8388608>",
      "generation": "<SHA256>"
    },
    "port": {
      "schema": "masqelec-native-port/1",
      "port_id": "<identificador persistente>",
      "title": "<titulo editorial>",
      "platform": "ports",
      "variant": "<variante de datos>",
      "revision": "<SHA256 del inventario canónico>",
      "remote_root": "ports/<folder>/revisions/<revision>",
      "engine": {
        "name": "<nombre informativo>",
        "abi": "<armhf o aarch64>",
        "adapter": "<adaptador registrado>",
        "sha256": "<SHA256 del ejecutable acreditado>"
      },
      "runtime_targets": ["<informativo, no habilita ejecución>"],
      "entries": [
        {"path": "<ruta relativa>", "kind": "directory"},
        {"path": "<ruta relativa>", "kind": "file", "bytes": 0, "sha256": "<SHA256>"}
      ],
      "data_bytes": "<suma exacta de bytes de los archivos>"
    }
  },
  "signature": "<base64 canónico Ed25519, 64 bytes>"
}
```

Canonicalización UTF-8, sin salto final, claves ordenadas, separadores
`(',', ':')`, ensure_ascii=false, no NaN ni duplicados. Firma:
`b"masqelec-native-catalog-v1\0" + ascii(hex(SHA256(canonical(body))))`.
El revision de recursos es el SHA256 de canonical(entries ordenadas por path).
El manifest_digest de E1 es el SHA256 del sobre canónico completo.
La clave Ed25519 es la misma autoridad de navegación, cuyo PEM tiene SHA256
`4c1566b8a16ffe5c29ae258b90fd45da579ef313340b726194529d8546f7d504`.
No se acepta clave desde IPC ni desde el sobre; el PEM debe ser el archivo
privado existente, propietario root, modo 0600, sin enlaces. El cliente compara
los cinco campos navigation con una vista ya verificada por el controlador;
no deriva la generación esperada del sidecar que intenta autenticar.

G2 usa `gaming/native/v1/smg-<revision-nav>-<generation>.json` en GitHub.
No es aún un índice multipuerto: para ampliar a múltiples ports, negociar
el selector/índice firmado por generación con Cloud en vez de sobrecargar
una única respuesta G2. Los recursos de OneDrive se mantienen inmutables
por revisión. Una nueva revisión no sobrescribe la anterior durante reservas.

Límites E1: sobre 2 MiB (respuesta IPC 2 MiB + 4096 bytes), hasta 10.000
entradas y 16 GiB/archivo, profundidad 32, ruta UTF-8 1024 bytes, componente
255 bytes. Total representable hasta 2^53-1. Identidad, paths, padres,
directorios explícitos, orden, colisiones casefold/NFC, tamaños y digest
obligatorios. Nada de rutas absolutas, escapes, symlinks, dispositivos,
archivos ocultos salvo marcador local registrado. Un archivo vacío exige
SHA256 e3b0c44298fc1c149afbf4c8996fb92427ae41e4649b934ca495991b7852b855.
Port desconocido: metadatos autenticados sin plan ejecutable/instalable.
El perfil de datos local permite únicamente raíces `gamedata` y `embedded`
para Galaxy. Los futuros perfiles se añaden al registro local, no al productor.

## 3. Propuesta de ejecución a acordar con Cloud (NO activa)

Esta sección es la propuesta de contrato común para cerrar N23; Cloud debe
confirmar nombres/campos y suministrar pruebas cruzadas antes de llamarlo
definitivo. No introducir otro protocolo de sesiones. Ampliar
`gaming-mixed/1` mediante extensión negociada **native-tree/1**. Mantener
G2 como lectura de metadatos y no reinterpretar launch=false como true.
La capability operativa de admisión pertenece a mixed, no al sidecar G2.

- Solicitud `capabilities` con `extensions` según negociación existente.
  Si se concede native-tree/1, eco exacto de extensiones concedidas,
  `native_limits`: {entries:10000,manifest_bytes:2097152,
  max_file_bytes:17179869184,integrity:["FILE_SHA256"],readonly:true}.
  Mantener los límites/valores base de direct-content y arcade-cache.
  Ausencia/rechazo: seguir usando capacidades ROM existentes; no rebajar
  una oferta nativa incoherente a LOCAL_PREPARATION.
- La resolución de selección de un port exige vínculo al catálogo de
  navegación y sobre firmado G2; no basta con port_id proporcionado por ES.
  La vista futura debe enlazar el ID de navegación existente (gc-...) con
  port_id/variant y revisión. EmuELEC mantiene identity local np-... (ver §5).
  Si no hay fila verificable, no se podrá reservar. Cloud no filtra por ABI.

Campos de operación: conservar version, operation, boot, session, library,
generation, system=ports, game (identidad de selección del catálogo), reservation
(UUID), existentes en mixed. Añadir, para la misma selección,
`native`: {port_id, variant, resource_revision, manifest_digest}.
Todos los mensajes relativos a una reserva nativa repiten su identidad
completa; al recuperar históricamente se usan los campos del contrato
historical-recovery/1 y journal original, no un boot inventado. Estados:

| Operación existente | Resultado exigido | Condición adicional |
|---|---|---|
| prepare | PREPARING / PREPARED | reserva inmutable, recursos localizables, cuota de caché, no descarga completa |
| status | PREPARING / PREPARED / OFFERED / RUNNING / CANCELLING / RELEASED / BLOCKED | mismos identificadores, progreso real y deadlines finitos |
| handoff | OFFERED | proyección RO verificada y nueva evidencia de montaje |
| attach | RUNNING | proceso de la unidad acreditado por supervisor, cgroup y barrera de arranque |
| cancel/release | CANCELLING / RELEASED | ningún lector ni proyección vivo, confirmación de liberación |
| reconcile | estado verificable de la reserva | idempotente; histórico mediante historical-recovery/1 |

PREPARED/OFFERED/RUNNING llevan `strategy="REMOTE_READ"`, `bytes` igual
a data_bytes, `expires_at` monótono como mixed. OFFERED añade exactamente
un descriptor `native_projection`:
```json
{
  "root": "/run/masqelec-cloud-quiesce/native-projections/<reservation>",
  "mount_id": "<int positivo>",
  "integrity": "FILE_SHA256",
  "readonly": true,
  "noexec": true,
  "resource_revision": "<SHA256>",
  "manifest_digest": "<SHA256>"
}
```
El root es derivado localmente de reservation, nunca una ruta libre del
catálogo. Cloud debe acordar el tipo de filesystem/proveedor y documentar
qué evidencia verifica sus garantías; un mero indicador booleano no prueba
RO ni verificación. Solo recursos del inventario, sin enlaces o aliases,
bajo una proyección VFS propia de la reserva; no bind directo del montaje
rclone general ni acceso a toda la nube. EmuELEC verificaría identidad
del montaje, namespace y cierre del descriptor antes de bind RO de
gamedata/embedded; la unidad tiene noexec, rutas de datos no escribibles,
runtime ejecutable acreditado local y sin acceso a rutas de Cloud originales.

G2 acredita hashes por archivo, no por rangos. Propuesta inicial verificable:
en primera apertura admitir un archivo individual solo tras verificar
tamaño/SHA256 completo en caché acotada, con coalescencia de lectores,
evicción segura y timeout. No iniciar con la descarga de todo el árbol.
Lectura aleatoria/seek del archivo verificado, con modificación de revisión
o discrepancia: EIO y cierre seguro, sin fallback opaco. Si un archivo no
cabe bajo la cuota, bloquear con error antes de entregar bytes; acordar
la cuota en admisión considerando el mayor archivo firmado. Si la latencia
por archivo no es aceptable o no cabe, extender con mapa de rangos firmado
y validación por bloque, no afirmar verificación de rangos hoy.
Los datos pueden viajar 3,39 GB acumulados si el juego los llega a leer;
la prohibición es descargar necesariamente el árbol entero antes del inicio.
Cloud valida la disponibilidad mediante su montaje/VFS y conserva la
reserva aunque cambie la generación publicada.

Attach: autorizar la unidad nativa mediante el mismo socket/gate de Session
y comprobación de PID/cgroup antes de conceder lectura y ejecución. El
lanzador privado y el SHA local no cambian. Evitar que el hash local de
todo gamedata en NativeSession sustituya leer el árbol bajo demanda.
No comenzar si Kodi/PVR/grabación/descarga en curso, GPU o unidad previa
no están admitidos. Pausa/retorno mantienen semántica existente. Liberación
solo tras fin confirmado de los procesos y lectores, desmontaje y ack.
En caso de reinicio: journal duradero, boot de origen, reserva, generación,
revision, digest, proyección. Si el propietario no acredita cierre, no
limpiar ni arrancar otra sesión por suposición. Conservar reconciliación
histórica y recursos existentes (mixed_reservation, mixed_view,
technical_pins, editorial_pins, projection); la nueva proyección queda
cubierta por projection, no por una recuperación paralela.

Errores propuestos: NATIVE_CATALOG_UNVERIFIED, NATIVE_MANIFEST_MISMATCH,
NATIVE_TREE_UNAVAILABLE, NATIVE_LEASE_EXPIRED, NATIVE_PROJECTION_UNVERIFIED,
NATIVE_INTEGRITY_MISMATCH, NATIVE_CACHE_LIMIT, NATIVE_RECOVERY_PENDING.
Conservar códigos existentes para PVR/busy/boot mismatch/admisión, no
simular éxito ante conexión perdida. Los errores locales de motor/runtime
no son decisiones del backend Cloud.

## 4. Propuesta de descarga (NO activa) y base local ya implementada

Extensión negociada `native-tree-download/1` de `gaming-download/1`.
No crear segundo gestor ni relajar ni modificar el contrato ROM firmado.
Capacidades: production=false, mismos controles navigation-admission/1,
una transferencia y una lectura concurrente, destino/progreso EMUELEC,
block_bytes=1048576, manifest_page_bytes=32768, manifest_max_bytes=8388608,
max_native_entries=10000, rangos SHA256 firmados. Para cada port la
capability requiere una publicación de catálogo válida y una tabla de
rangos firmada; si no existe NO habilitar descarga hasta acordarla.
No recalcular las sumas del inventario ya acreditado; para el mapa nuevo,
si no existe, calcular exclusivamente los hashes por bloque necesarios
en Ubuntu, reutilizar por identidad/revisión. No es requisito para jugar
directamente mediante FILE_SHA256. No introducir un acceso RW en dispositivos.

Manifest paginado exacto propuesto, sobre con campos `body`, `signature`,
cuerpo:
```json
{
  "schema": "native-tree-download/1",
  "library": "11111111-2222-4333-8444-555555555555",
  "generation": "<SHA256>",
  "game_id": "<game del catálogo>",
  "port_id": "<port_id>",
  "variant": "<variante>",
  "resource_revision": "<SHA256 de entries>",
  "catalog_digest": "<SHA256 del sobre G2>",
  "total_bytes": "<int>",
  "resources": [
    {
      "id": "<r- + 32 hex>",
      "path": "<ruta relativa del inventario>",
      "bytes": 0,
      "sha256": "<SHA256>",
      "range_integrity": {"chunk_bytes": 1048576, "digests": []}
    }
  ]
}
```
Misma canonicalización y raíz de confianza, dominio propuesto
`b"masqelec-native-tree-download-v1\0" + ascii(hex(SHA256(canonical(body))))`.
El digest de manifest de transferencia es SHA256 del nuevo sobre canónico.
resources: exactamente un elemento por archivo, orden de path, sin
directorios; éstos se obtienen del G2 firmado e incluidos en su cierre.
id = "r-" + primeros 32 hex de SHA256(path UTF-8), unicidad obligatoria
en cada manifest. size/hash/path coinciden uno a uno con G2; hashes de
rango, exactamente ceil(bytes/1048576), vacío para tamaño cero. Ningún
destino, script, ejecutable o ruta multimedia se acepta del proveedor.

Reusar operaciones `manifest` (selección, desplazamiento y páginas),
`start` (request_id idempotente, game_id, revision y digest de transferencia),
`read` (transfer_id, epoch, resource_id, offset, count; bloque alineado,
último parcial, nunca lectura de tamaño cero), `status`, `pause`, `resume`,
`cancel`, `reconcile`, `complete` (ack solamente tras publicación local
verificada). Añadir extensions=[native-tree-download/1] en selección,
manifest y operaciones nativas, acordar con proveedor antes de implementarlas
en cliente activo. Los campos y estados actuales de transferencia conservan
su semántica; read requiere echo exacto, tamaño y SHA iguales al bloque
firmado. Cloud no recibe USB destino ni accede a él. El adaptador enlaza
manifest de descarga al plan G2 y persiste ambos digests en el journal.
Mantener monotonía de epoch, recuperación idempotente y rechazo de replay.
No equiparar pausa local con source_quiescent. No quitar transferencia
cancelada de la UI hasta confirmación de ambos lados; después desaparece.

La implementación local E1 amplía Plan con NativePlan, Resource con
NativeResource (cero bytes), Stage y Recovery. No toca el transporte ROM
ni activa la ruta de descarga nativa. El instalador conserva el mismo
descriptor USB y write lease, reserva, checkpoints por bloque, integridad
del archivo completo, directorios explícitos incluso vacíos y receipt
`emuelec-native-install/1`. Revalida el marcador y cierre íntegro antes
de rename atómico sin reemplazo. El journal conserva SHA del receipt
en vez de duplicar el inventario en cada checkpoint. La recuperación de
prefijos vuelve a verificar hashes, y la cancelación elimina únicamente
el staging de la transferencia autorizada. Capacidad conservadora ext4
con bloques, inodos, metadatos y reserva; siempre revalidar el USB real y
no consumir almacenamiento de grabaciones ni interna. Esta comprobación
es auxiliar, falta conectarla al owner/ledger y a las barreras del host.
El destino nativo actual es roms/ports/smg (o raíz local admitida por
storage), no un directorio ROM gc-...; no reemplazar una instalación
manual ni una variante diferente. Las actualizaciones futuras requieren
un intercambio atómico y reconciliable que preserve partidas: E1 hace
instalación sin sobrescritura, no actualización destructiva. Tras commit,
aplicar delta solo a este juego y continuar con la generación del frontend
sin reconstruir toda la biblioteca. Si falta ACK Cloud, reconciliar antes
de marcar descarga completada o permitir otro trabajo.

## 5. Identidad unificada y guardados (diseño, integración pendiente)

`native_identity(port_id,variant)` implementado para perfiles autorizados:
"np-" + primeros 32 hex SHA256(UTF8(port_id + NUL + variant)).
Independiente de revisión, origen, UUID USB y montaje. No confundir con
game_id usado en Cloud para reserva. Una fila por identidad validada:
USB > LOCAL > CLOUD (si existen); USB prefiere variante exacta acreditada,
no una carpeta de nombre coincidente. Si desaparece USB volver a resolver
en CLOUD sin perder la fila lógica, y mostrar disponibilidad real; offline
LOCAL/USB siguen sin requerir Cloud. Variantes distintas no se fusionan
sin una política de equivalencia local explícita.

La integración de entradas y tokens de NativeSession/ES debe mapear
identidades de origen anteriores mediante evidencia de variante, conservar
favoritos, historial, metadatos e imágenes y evitar sobrescritura silenciosa
de XML o partidas. Migración idempotente y reversible; para conflictos
de partidas conservar ambas versiones y pedir elección. No cambiar el
backend USB Personal existente. En CLOUD: estado local duradero separado
de caché de datos, directorios saves, shadercache, configuración y
controladores bajo identidad de port/variante; bind RW solo a esos
directorios. Conservar seed_galaxy_language (language=1 en
saves/settings.txt únicamente si falta configuración existente).
Al instalar a USB, conservar identidad y partidas, sincronizar desde el
estado admitido con la lógica USB existente, sin borrar archivos por
desaparición de un origen. E1 no migra estado real ni altera el frontend.

## 6. Port acreditado y compatibilidad

Dato comunicado por el propietario, no verificado descargando los recursos:
`super-mario-galaxy`, RMGE01-r0-s1, `galaxy-0.1.15`,
`galaxy.aarch64` SHA256
`50d70cc8d3a9588b24475bb102485960160b1712bffa28131f8e4d90760394bf`.
Raíz remota `ports/smg/revisions/6302d6ab76848111b40352672a1530a6511d5eee944dfb920b7d56c45d68d9ce/`.
Inventario original SHA256
`3fc50e81c9ca4e02c8ec6347cb2b6884eddb1d4dc1320ca5fb112334dcad4ed3`.
2.376 archivos, 79 directorios, 3.385.183.628 bytes. No confundir el SHA
del fichero de inventario original con revision de entries ni manifest_digest.
G2 firmado real pendiente, no se copiaron ni descargaron datos de juego.

NG: userspace ARM32, kernel ARM64, runtime ARM64 privado local acreditado
por USB y selección por pin/ABI. NE: compila/consume fuentes compatibles,
sin declarar Galaxy ejecutable hasta acreditar runtime y gráficos
físicamente. El registro E1 anuncia únicamente Amlogic-ng.arm como candidato
local; no altera el motor ni añade Dolphin ni scripts.

## 7. Gates y prueba reproducible

1. E1: pruebas sintéticas de firma, generación, límites, identidad, rechazo
   de caminos, instalación de árbol, abortos, reanudación, directorios
   explícitos, archivos vacíos, SHA y espacio/inodos. Sin tocar dispositivos.
2. Cloud G3: aceptar/revisar contrato de §3 y §4 en su proyecto, probar
   publicación nativa incremental y recuperar candidato firmado real;
   fixtures compartidos, negociación y bloqueo de versiones antiguas.
   Priorizar **solo ejecución directa**; el mapa firmado de rangos y
   conexión a descargas pueden esperar la homologación física.
3. EmuELEC E2: integrar reserva/attach/proyección/journal, identidad de
   biblioteca y estado, gates reales, pruebas de fallos y recuperación;
   construir candidato NG y NE con fuentes y binarios acreditados.
4. MASTER NG: instalación candidata explícita; juego desde Cloud, comprobar
   hashes/volumen de VFS sin prefetch del árbol, audio, mando, español,
   persistencia, pausa, salida a ES y Kodi, caída de red y recuperación.
   Medir bytes hasta entrada al juego; sin presuposición de rendimiento.
   Verificar PVR/grabaciones y backend/montajes. Luego probar desconexión USB
   y prioridad, descarga USB consciente de espacio/inodos y reinicio durante
   transferencia; verificar exactamente un juego y partidas conservadas.
5. NE: conservar funciones previas y sin prometer que el port funciona.
   Sin producción de catálogo/descargas ni actualizaciones a clientes
   hasta aceptación física y autorización expresa.

En Ubuntu, con checkout limpio y fuentes acreditadas:
```bash
cd "$HOME/GitHub/EmuELEC-Addon"
git pull --ff-only origin master
export PYTHONPATH="$PWD/addon:$PWD/addon/runtime:$PWD/tools:$PWD/tests"
export PYTHONDONTWRITEBYTECODE=1
python3 -m unittest discover -s tests -p 'test_r26_n23*.py'
python3 -m unittest discover -s tests -p 'test_download*.py'
# Para toda la batería, con el checkout ES completo acreditado:
# export EMUELEC_ES_SOURCE=/ruta/al/checkout/pinned
python3 -m unittest discover -s tests
```
La fuente E1 mantiene addon.xml 1.0.44 porque no es una versión instalable
nueva. No regenerar firmware ni recompilar Galaxy. El candidato R29 anterior
se prepara con tools/prepare-r29.sh usando base NG/NE y checkout/tema
acreditados; necesita los prefijos SDK r04-ng y r04-ne reales. No producir
un ZIP indistinguible 1.0.44 para enviar esta integración parcial; asignar
versión siguiente en E2 tras la conexión real de admisión. Producción HOLD.
