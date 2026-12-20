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

NG consume la vista autenticada de Cloud tras la admisión Gaming v1. Proyecta localmente la generación fijada y combina por plataforma las entradas de la vista, incluidos juegos con estrategia o motor pendientes. El estado muestra si falta verificación o conexión. La portada, el logo y la captura proceden de los medios locales que devuelve Cloud y se cotejan con los descriptores de la generación. Los medios se materializan en segundo plano. Su actualización visual queda por comprobar en EmulationStation real.

La ejecución Cloud inicial sigue limitada a GBA de un archivo de hasta 64 MiB por `LOCAL_PREPARATION`. Solo una identidad admisible en el catálogo C12 puede solicitar reserva. La navegación no lee ROMs ni recorre el montaje remoto. USB conserva sus guardados y su independencia. NE conserva su catálogo USB.

La vista de navegación local no necesita una firma adicional y carece de autoridad de ejecución. La incorporación automática de ROMs visibles que todavía no figuren en C12 requiere el inventario y el contrato de navegación de Cloud. La interfaz actual reúne USB y Cloud en un catálogo común. El proceso de EmulationStation vuelve a abrirse al retornar de un juego mediante el mecanismo R15. Conservar un único proceso durante el juego requiere acreditar la cesión y recuperación de GPU, framebuffer y audio sin relanzar el frontend.

La activación en MASTER NG y la comparación entre el inventario del slot 3 y la generación publicada siguen en coordinación. [Cloud #8](https://github.com/masQelec/service.cloud.masqelec/issues/8#issuecomment-7874947213)

## Historial

Los procedimientos R09–R24 describen sus snapshots originales. La referencia `archive/pre-1.0.0-feature-r13-c13` conserva la estructura anterior. [Continuidad de pruebas físicas](CONTINUITY_2026-12-14.md) · [Herramientas vigentes](DEVELOPMENT.md)

## 2026-12-20 — 1.0.2 NG, prueba física USB GBA

Operador Carlos: PASS 7/7 (instalación, EmulationStation, mismo GBA USB, audio audible sin cortes durante 60 segundos, velocidad correcta, regreso a ES y Kodi). Empaquetado: ZIP verificado y 32/32 entradas del registro R15 coincidentes. Candidato de código `07dae027a8e85e8c2a215e1a9f4b075730d2854a`. Se conserva alsathread sin cambios HDMI. Pendiente de captura PCM y confirmación del driver efectivo, recuperación técnica de Cloud/servicios, otros núcleos y NE. No implica homologación general ni ausencia demostrada de XRUN.

## 1.0.3 — persistencia USB

En 1.0.2 Carlos confirmó pérdida de SRAM y savestate. MASTER: ext4 /dev/sda1 (8:1) RW en PID 1 y RO en el frontend con ProtectSystem=strict; superblock RW en ambos. El broker publica las identidades y rutas admitidas para escritura en la credencial de sesión; el dispatcher aplica esa capacidad antes de construir el catálogo y ejecutar/guardar. Sin autorización permanece RO. El broker mantiene sus comprobaciones de montaje y escritura. Regresiones añadidas, ejecución y prueba física pendientes. Audio sin cambios. No reorganizar módulos históricos hasta estabilizar funcionalidades.
