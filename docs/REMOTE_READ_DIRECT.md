# REMOTE_READ DIRECT — candidato de desarrollo
Base EmuELEC 000eb936a019201c67dbd063d4c0c6b6932c179a; ACK Cloud 2.3.39 (desarrollo 1e1dda60).
GBA/NES/SNES, inventario de navegación fijado, reserva y bind RO del archivo FUSE original mediante descriptor del supervisor. No copia ni hash completo de ROM. Se mantiene la vía antigua LOCAL_PREPARATION para compatibilidad. El registro de motores conserva sus hashes.
Pendiente: verificar esquemas reales de open/attach/status/release/reconcile, permisos DynamicUser, resolución del bind /proc/PID/fd/N por systemd en NG, persistencia de identificadores antiguos y regresiones. No instalar hasta validar. No se ha ejecutado ninguna prueba en este cambio.

## Failure recovery

PREPARING/PREPARED failures may return to the catalogue only after confirmed cancellation or authoritative RESERVATION_UNKNOWN. OFFERED failures preserve the journal for reconciliation after Kodi restoration. RUNNING failures require proven unit exit and confirmed RELEASED before clearing the journal. No physical or regression validation is claimed by this change.

## Persistent saves and compatibility

The existing workspace key is SHA-256 of UTF-8 `library:system:game`, independent of generation, mount path and reservation. A legacy private game identifier and a public gc identifier may therefore select different workspaces. Preserve existing saves; do not infer aliases from titles or automatically overwrite either workspace. Migration requires a verified legacy-to-public identity mapping and an explicit conflict policy. Physical save/reload remains pending. PBP is excluded from direct admission pending multidisc and format validation; this does not remove local engine support.

## Catalogue scaling

Projection groups entries once by platform rather than scanning the entire list per platform. This preserves order within each platform. Existing 8 MiB canonical navigation index, 32 MiB mixed response and 85,000 entry limits remain unchanged pending representative device memory measurements and Cloud coordination. The IPC subprocess currently buffers stdout before validation; the projection creates one local marker per entry. These are outstanding scaling constraints, not evidence of large-library qualification.
