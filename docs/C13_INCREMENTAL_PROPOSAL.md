# C13 incremental · agreement requested (not an implemented wire format)

Cloud ACK in #8: 7b61f2c1a1dc0f4260dd5f4cb50ec90cca1654fa; editorial
field ACK 64cae197e062c2457c2908ef99c6d33b50be5be9. MASTER-only provider
access, including USB. CLIENT USB imports native gamelist.xml offline.

## Existing code and incompatibility
`runtime/editorial.py` invokes the pinned C13 exporter and already stages
closed XML, deduplicates artwork by SHA-256, verifies the inventory proof and
checks the atomic ready marker. It is not a consumer of the public
gaming-navigation/1 inventory: delta() requires the old resource path,
size, hash and confirmed operation sequence, and stage_scrape() expects a
complete native .cloud-marker gamelist. Do not feed gc IDs into this legacy
plan or expose the private index just to satisfy it.

## Proposed handoff for Cloud review
Reuse the existing inbox transport, SHA-addressed immutable directories and
atomic ready marker only after Cloud agrees on version negotiation and the
exporter's exact schema. No new daemon or publisher. For example, proposed
editorial.json (not an accepted IPC request):

```json
{
  "schema": 2,
  "library": "11111111-2222-4333-8444-555555555555",
  "inventory_generation": "<public-generation-sha256>",
  "games": {
    "gc-00000000000000000000000000000000": {
      "resource_revision": "<exact opaque revision from public inventory>",
      "metadata": {"title": "Example", "genre": "Strategy", "players": 2},
      "images": {"cover": {"sha256": "<image-sha256>", "bytes": 1000, "type": "image/png"}}
    }
  }
}
```

The example hashes and UUID are illustrative, not fixtures. Unknown fields
are absent; missing entries do not mean deletion. No private paths, provider
credentials, favorites, play statistics or saves. The image object is
content-addressed; confirm its directory and limits with Cloud. Cloud should
merge only matching gc-id/resource_revision, preserve other current fields,
reject stale rows, authenticate the complete new generation, and acknowledge
consumed editorial SHA. Provider publication rights must be confirmed before
redistribution. The old schema-1 reader must not consume schema-2 output;
agree on capability and marker routing before writing anything.

## MASTER job scheduling
Reuse the existing provider transport and native scraping UI. Queue by
library/gc-id/resource_revision in addon userdata, only for inventory
entries with missing metadata or explicit refresh. Persist attempts,
retry time, terminal/no-match state, and manual overrides independently.
Do not start a provider request during navigation, launch or an active
game. Use the existing maintenance boundary, not a second resident daemon.
Only mark an editorial job complete after durable export and Cloud ACK.
Cloud inventory and gameplay must remain independent of provider results.

Open items: exact resource_revision type and presence guarantee, safe search
label (public title currently often contains filename-derived information),
incremental image layout, partial field merge/manual override, Cloud ACK
and role authorization interface. Current code uses existing standalone
role check; request a supported public role query rather than depending
on further private modules. Confirm ScreenScraper redistribution rights.

## Contrato aceptado (actualización)

La contrapropuesta Cloud fijada en
[18b7dd7 / C13_INCREMENTAL.md](https://github.com/masQelec/service.cloud.masqelec/blob/18b7dd732e664c851a9761eae27308b5bf613b0c/service.cloud.masqelec/docs/gaming-mixed/C13_INCREMENTAL.md)
sustituye los detalles abiertos de esta propuesta. ACK del consumidor:
[#8](https://github.com/masQelec/service.cloud.masqelec/issues/8#issuecomment-7895363329).

El transporte v2 y el mantenimiento explícito de la cola se han implementado
como módulos separados del productor antiguo. El marcador es ready-v2.json,
la revisión opaca consta de 64 hex, y el ACK incluye resultado por juego.
La capability es obligatoria. No hay un worker automático operativo todavía
ni autorización para redistribuir ScreenScraper.

## Decisión definitiva: scraping manual (20-12-2026)

La sección de planificación de trabajos anterior queda sustituida: no habrá
cola editorial, reintentos ni búsquedas automáticas de proveedor. El operador
usa el scraper nativo de EmulationStation en MASTER. Cloud automatiza solo
inventario, validación, firma, publicación y activación del catálogo.
El transporte C13 v2 permanece; la edición manual de entradas GamingCloud
y el enlace al exportador siguen pendientes. No se redistribuirán resultados
de ScreenScraper sin derechos acreditados. Contrato operativo:
[200f6e20](https://github.com/masQelec/service.cloud.masqelec/blob/200f6e20e5c886f09b0eb926d2fcad81bd28aca6/service.cloud.masqelec/docs/gaming-mixed/C13_INCREMENTAL.md).
