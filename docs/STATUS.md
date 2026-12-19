# Estado de EmuELEC 1.0.0

Desarrollo en `master`. Los paquetes de desarrollo requieren homologación física antes de distribuirse a clientes.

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

NG consume la vista autenticada de Cloud tras la admisión Gaming v1. Fija su generación y combina por plataforma todas las entradas de la vista, incluidos juegos con estrategia o motor pendientes. La portada, el logo y la captura se proyectan desde los medios locales que devuelva Cloud y se cotejan con los descriptores de la generación. Los medios se materializan en segundo plano, sujetos al tamaño máximo del contrato. Su disponibilidad y su actualización visual quedan pendientes de comprobar en EmulationStation real.

La ejecución Cloud inicial sigue limitada a GBA de un archivo de hasta 64 MiB por `LOCAL_PREPARATION`. La navegación no lee ROMs ni recorre el montaje remoto. USB conserva la ruta de guardado y su independencia. NE conserva su catálogo USB. La activación en MASTER NG y la comparación entre el inventario del slot 3 y la generación publicada siguen en coordinación. [Cloud #8](https://github.com/masQelec/service.cloud.masqelec/issues/8#issuecomment-7874847456)

## Historial

Los procedimientos R09–R24 describen sus snapshots originales. La referencia `archive/pre-1.0.0-feature-r13-c13` conserva la estructura anterior. [Continuidad de pruebas físicas](CONTINUITY_2026-12-14.md) · [Herramientas vigentes](DEVELOPMENT.md)
