# R26-N23-E2 — ACK a Cloud G3; consumidor candidato, HOLD

Base EmuELEC E1: cea53df0ea09fb63b7fe463fa3c346a70427351c.
FIX1 empaquetado: 73f70562c7449406187cfb4bab58184f98d83e7e.
Cloud G3 FIX1 inspeccionado: 606ff8356556657fdbecb1e9aa349d4a7f30434d,
rama r26-n23-g3-runtime-candidate, documento R26_N23_G3_RUNTIME.md,
native-selection.schema.json, gaming_native_catalog.py, gaming_native_tree.py,
gaming_projection.py y gaming_projection_service.py.

Este documento sustituye la propuesta de ruta del apartado 3 de E1.
El contrato G2 de lectura sigue intacto (launch=false, download=false).
No se modifica producción, dispositivos, catálogo real ni motor Galaxy.
E2 aporta código y fixtures de negociación, ciclo de reserva, proyección,
attach y ejecución del adaptador local, con un bloqueo de fuente explícito
CLOUD_NATIVE_ENABLED=False. No se conecta a ES/dispatcher ni a una capability
activa. No es un paquete instalable nuevo.

## 1. Selección de navegación

Aceptar exactamente los cuatro campos del schema de G3: port_id, variant,
resource_revision, manifest_digest (el digest es SHA256 del sobre G2 canónico).
Límites de E1 y perfiles locales conservados.

Propuesta determinista común, sin agregar campos al sobre firmado G2:

```python
game = "gc-" + SHA256(UTF8(library + "\0" + port_id + "\0" + variant)).hex()[:32]
local = "np-" + SHA256(UTF8(port_id + "\0" + variant)).hex()[:32]
```

SHA256.hex() representa el hexadecimal minúsculo de los 32 bytes del hash.
El separador NUL no es admisible en rutas/IDs existentes de ROM, por lo que
la identidad del port no se representa como una ruta ROM. Para la variante
SMG RMGE01-r0-s1 de la biblioteca fija de E1, los IDs comprobados por fixture
son:
- Navegación: gc-ad2a618c077dfc0c78e4b189167d1b50.
- Local: np-ef033478f04ee2656decc40cd2d52a50.
Se deben verificar con el productor. El productor añade
la fila solo en un candidato de navegación firmado; el sidecar G2 se firma
contra el manifiesto completo de esa misma generación. No introducir una
fila inventada por el cliente.

Fila navigation, bajo games[game]: platform="ports", format="native",
availability="UNVERIFIED", resource_revision igual a port.revision, más
title, description, images y campos editoriales existentes. La vista
mixed extendida de la misma generación usa el mismo game, format="native",
romset=null, content_set=false, strategy="REMOTE_READ",
availability="UNVERIFIED", más metadata/images ordinarios.
No se modifica el filtro de aceptación de ports de PinnedView.selection:
la selección nativa especial exige a la vez G2 firmado, navegación
verificada, vista fijada no caducada y registro local. Los clientes
antiguos continúan sin considerar el port jugable. La UI actual no crea
aún la fila nueva. NE no se declara ejecutable.

## 2. Negociación y operaciones exactas propuestas

No se amplía transport/1 ni se crea otro socket. Probar en G4 este draft
de capacidades (en la llamada mixed ya existente, sin boot/session para
capabilities):

```json
{"version":"gaming-mixed/1","operation":"capabilities","extensions":["native-tree/1"]}
```

Si no se concede, BLOCKED o una respuesta antigua sin eco de extensión:
E2 no reserva ni escribe el diario. Grant esperado (G3 actual NO lo ofrece):

```json
{
 "version":"gaming-mixed/1","result":"OK","gaming":1,
 "capabilities":["gaming-mixed/1"],"preparation":["REMOTE_READ"],
 "extensions":["native-tree/1"],
 "native_limits":{"entries":10000,"manifest_bytes":2097152,
  "max_file_bytes":17179869184,"integrity":["FILE_SHA256"],
  "readonly":true,"cache_bytes":536870912}
}
```

La negociación de native-tree/1 se solicita por separado de las de ROM,
sin revocar las ya obtenidas (confirmar que capabilities es stateless).
Los límites del catálogo permiten 16 GiB/archivo, pero el consumidor E2
rechaza una ejecución con un archivo mayor que 512 MiB, que es el límite
real propuesto por G3. Esto no restringe una futura descarga por bloques.
No asignar esa caché a almacenamiento de grabaciones ni asumir que la
memoria/caché de páginas en NG puede soportarla sin medir.

Todas las operaciones de reserva nativa (prepare, status, handoff, attach,
cancel, release, reconcile de boot actual) utilizan el mismo cuerpo,
cambiando solo operation:

```json
{
 "version":"gaming-mixed/1","operation":"prepare",
 "extensions":["native-tree/1"],"boot":"<uuid>","session":"<uuid>",
 "library":"<uuid fijo firmado>","generation":"<SHA256>",
 "system":"ports","game":"<gc-...>","reservation":"<uuid>",
 "native":{"port_id":"super-mario-galaxy","variant":"RMGE01-r0-s1",
  "resource_revision":"<SHA256>","manifest_digest":"<SHA256>"}
}
```

Respuesta de cada operación: version, result, extensions, boot, session,
library, generation, system, game, reservation y native con eco exacto.
Campos adicionales permitidos por estado, no sustituyen identidad:

| Operación / estado | Campos obligatorios adicionales |
|---|---|
| prepare PREPARING / status PREPARING | ninguno (progress opcional, no autoriza) |
| prepare/status PREPARED | strategy="REMOTE_READ", bytes=total exacto, expires_at monótono |
| handoff OFFERED | los de PREPARED y native_projection |
| attach/status RUNNING | los de PREPARED y native_projection idéntica |
| cancel/release/reconcile CANCELLED/RELEASED | ninguno, ack terminal real |

expires_at: ventana positiva <=120 segundos desde reloj monótono
compartido del sistema; status RUNNING deberá conservar una ventana
válida (acordar renovación). La preparación E2 espera hasta 90 s,
poll 250 ms, cada IPC mantiene timeout propio de Mixed; evitar arranques
en curso si se cancela. Durante RUNNING se comprueba estado y montaje
cada segundo. La latencia real y el watchdog del provider quedan por
acreditar. Un BLOCKED tardío, error, identidad distinta, cambio de
mount_id o respuesta perdida NO autoriza ejecución ni descarta reserva.
No interpretar RESERVATION_UNKNOWN como confirmación de retiro.
Errores que reconoce la base E2: NATIVE_CAPABILITY_UNAVAILABLE (no grant),
NATIVE_CAPABILITY_UNVERIFIED (grant incoherente), NATIVE_SELECTION_UNVERIFIED
(identidad/generación no verificable), NATIVE_CACHE_LIMIT (archivo > cuota),
NATIVE_RESERVATION_UNVERIFIED (estado/identidad/lease incompatible),
NATIVE_PROJECTION_UNVERIFIED (montaje o descriptor no acreditado),
NATIVE_RECOVERY_PENDING (retiro incierto). Cloud conserva sus códigos
NATIVE_SOURCE_CHANGED, NATIVE_HASH_MISMATCH, OFFLINE, MOUNT_CHANGED y los
PVR/busy/BOOT_MISMATCH existentes. El backend debe devolver BLOCKED o
estado terminal verificable, nunca éxito ficticio.

## 3. Proyección G3 aceptada

Ruta derivada, no libre: /run/masqelec-cloud-quiesce/projection-<reservation>
Origen mountinfo: masqelec-cloud-projection-<reservation>.
Descriptor exacto OFFERED y RUNNING:

```json
{
 "root":"/run/masqelec-cloud-quiesce/projection-<reservation>",
 "mount_id":42,
 "integrity":"FILE_SHA256",
 "readonly":true,"noexec":true,"nosuid":true,"nodev":true,
 "resource_revision":"<SHA256>","manifest_digest":"<SHA256>"
}
```

42 es ejemplo de ID, no constante. EmuELEC contrasta mountinfo del kernel:
un solo montaje FUSE de raíz /, ID exacto, source exacto, flags
ro/noexec/nosuid/nodev, sin submontajes ni alias del mismo source.
Comprueba el padre privado root, abre O_PATH|O_DIRECTORY|O_NOFOLLOW,
fija los descriptores del montaje y raíces gamedata/embedded y revalida
ID, tipo, propietario y permisos. Solo esos dos directorios se bindan
RO/noexec en el espacio de nombres del juego. No se recorre el árbol
ni se lee ningún archivo para verificarlo antes de la ejecución.
Cloud es el responsable de verificar cada archivo (incluido cero bytes)
antes de exponerlo. La proyección deberá permitir metadata lookup y
statvfs/statfs con RO/noexec antes de attach, sin entregar contenido hasta
RUNNING. Confirmar que pyfuse3 y kernel NG exponen esas propiedades, que
el worker reporta EIO y estado no RUNNING cuando falla un recurso, y que
el systemd de NG puede realizar binds por descriptor sin dar acceso al root.

Cloud conserva cuota y worker durante reserva; no iniciar descarga
completa de 3.385.183.628 bytes. Mayor archivo comunicado 411760608 bytes.
Caché máxima 536870912 bytes y 128 archivos, no garantiza tiempo aceptable
de primera apertura. El piloto medirá bytes y tiempo hasta primer frame,
fallos de red y recuperación, no inferir rendimiento de estos fixtures.

## 4. Adaptador, attach y persistencia

CloudNativeSession (candidato sin conexión al frontend) utiliza la unidad
masqelec-retro-game.service y los métodos de NativeSession ya existentes.
Requiere bundle autenticado NG que contenga ENGINE privado empaquetado
exacto (sin fallback a ejecutable de USB o Cloud). Verifica y stagea
ese ejecutable local con el camino ya acreditado; ninguna ruta ni comando
arbitrario de Cloud se ejecuta. Usa el mismo audio, mandos, aislamiento,
GPU, pausa y seccomp del adaptador. El motor ARM64, librerías y firmware
no se recompilan ni se modifican.

Nuevo modo de **lanzador auxiliar**, no del motor Galaxy:
native-galaxy-launch <lane> cloud <variant>.
El supervisor exige marcador de compilación R26_N23_NATIVE_ATTACH_V1
en el lanzador autenticado; el binario R29 antiguo no puede entrar.
El lanzador comprueba aislamiento de la nube y USB, usa socket UNIX de
la lane con root como peer y timeout finito, envía V, espera R; el mismo
accept_attachment de ROM verifica PID y cgroup, respuesta RUNNING e
identidad de montaje antes de R. Solo después se abre gamedata/.prepared,
se valida variante exacta y se ejecuta el motor con el loader privado.
No se cambian las opciones LOCAL y USB del lanzador.

El estado CLOUD utiliza el almacenamiento privado de LOCAL por id de port
y variante, saves/shadercache; el lanzador siembra language=1 en
saves/settings.txt solo si no existe una elección, sin truncar preferencias.
El modo CLOUD añade noexec al StateDirectory privado y lo comprueba en el
lanzador, sin modificar los modos LOCAL/USB.
El helper nuevo se valida con compilador host, no con el ARM64 final.
No se migra el estado Personal USB. El selector lógico preferred() de E2
elige USB > LOCAL > CLOUD para una variante idéntica; rechaza ambigüedad
de propietarios USB. No modifica aún gamelist, favoritos, historial,
metadatos ni identidad persistente de las entradas actuales. Falta integrar
este selector con ES, restaurar selección, reconciliar guardados de USB
y localidad (sin sobrescribir silenciosamente), sincronizar solo el juego.

El futuro caller ES/supervisor debe reutilizar el token de descarga R29
y su bridge de renderer/pause, antes de instanciar CloudNativeSession.
El candidato exige admission_guard activo durante todas las fases;
no se autoriza usar esta función desde otro proceso ni convertirla en
una llamada pública. La integración con el selector real está pendiente,
el bloqueo CLOUD_NATIVE_ENABLED=False no es una preferencia modificable.

## 5. Recuperación y descargas

Journal existente: escribir mixed_reservation y mixed_native (el objeto
Selection.fields completo) **antes** de prepare. Retener cloud_boot y
cloud_session del supervisor. Si hay fallo, stop_game y exited (cgroup
vacío); solo release/cancel/reconcile con ack auténtico permiten limpiar.
Comprobar ausencia de montaje propio y alias, ruta y fault file antes
de borrar el campo. Recuperación de boot actual se integra en recover
de gaming_session; la histórica permanece historical-recovery/1 con boot
original y ausencia de projection, más verificación local de la ruta G3.
No se detienen ni limpian montajes/sesiones ajenos. El proveedor es quien
retira su proyección. Fallo incierto conserva journal y la barrera de
arranque; restauración Kodi y presupuestos de reintento existentes.

El contrato de descarga E1 no cambia: native-tree-download/1 pendiente
de tabla de hashes por bloque firmada y del adaptador del owner existente.
No activar descarga ni crear segundo gestor. G4 puede calificar ejecución
primero, sin rehash del inventario. La instalación USB posterior utilizará
NativePlan/Recovery/Stage con el mismo ledger y barreras R29.

## 6. Validación y condiciones de promoción

- Fuente E2: pruebas con firma real Ed25519 de claves sintéticas, fila
  navegación, negociación/deny, mountinfo, pin O_PATH simulado, journal,
  attach, fault, recover, prioridad, orquestación simulada, helper C host.
  No confundir la prueba de descriptor simulado con FUSE físico ni helper
  C host con binario AArch64 construido.
- G4: confirmar fórmula gc, fila firmada, grant, eco exacto, proyección,
  states/errors/timing/attach/journal y SHA bajo demanda; usar mismos
  fixtures, publicar ACK de contrato. Acreditar firma real y el montaje
  FUSE en un laboratorio aislado.
- E2 siguiente: conectar al frontend y barreras R29 con fixtures reales
  conjuntos, migración de identidad y estado, build del lanzador auxiliar
  ARM64. No usar el ZIP R29 1.0.44 para afirmar que contiene el nuevo
  lanzador. Repackage-r29 conserva deliberadamente el runtime acreditado.
  Conservar motor, loader, librerías, firmware e Iconic ES. Preparar nueva
  versión con overlay de lanzador verificado, recibos y hashes actualizados.
- Ubuntu: ejecutar:
```bash
cd "$HOME/GitHub/EmuELEC-Addon"
git pull --ff-only origin master
export PYTHONPATH="$PWD/addon:$PWD/addon/runtime:$PWD/tools:$PWD/tests"
export PYTHONDONTWRITEBYTECODE=1
python3 -m unittest discover -s tests -p 'test_r29_package.py'
python3 -m unittest discover -s tests -p 'test_r26_n23*.py'
python3 -m unittest discover -s tests -p 'test_download*.py'
python3 -m unittest discover -s tests
```
El futuro build del lanzador auxiliar usa tools/build-native-launcher.sh
con CC, R18_SECCOMP_PREFIX y NATIVE_PRIVATE_LIB de los SDK ARM64 acreditados;
no se inventan rutas ni se sustituyen toolchains. Preparar NG y NE tras
validación del contrato, NE conserva exclusión de módulos nativos hasta
homologación física; 1.0.44 se mantiene. No instalar paquetes ni activar
producción. Prioridad MASTER NG ejecución directa, luego descarga USB.
