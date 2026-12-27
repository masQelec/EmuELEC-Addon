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
