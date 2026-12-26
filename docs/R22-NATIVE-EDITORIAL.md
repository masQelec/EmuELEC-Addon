# R22 — presentación de ports nativos en EmulationStation (1.0.25)

El candidato 1.0.24 continúa siendo la prueba de audio e idioma; esta
mejora no modifica su ZIP ni acredita su resultado físico.

Un port acreditado por el supervisor puede tener, en el mismo directorio
que sus recursos (Galaxy: emulators/roms/ports/smg del USB admitido):

- gameinfo.xml: gameList/game con name igual al título del registro.
- cover.jpg (o .jpeg/.png/.webp): imagen principal.
- screenshot.jpg (o .jpeg/.png/.webp): imagen secundaria thumbnail.
  Si no hay carátula, la captura puede servir como imagen principal.

Se leen exclusivamente campos editoriales conocidos: desc, releasedate,
developer, publisher, genre, players, region y lang. No se inventan los
campos ausentes. Para Galaxy se usa la traducción española del texto
original facilitado, solo si coincide exactamente; una descripción
editada se conserva. Platformer se presenta como Plataformas.

La proyección no lee rutas, órdenes ni scripts del XML ni necesita
port.json. El marcador, título registrado, token, UUID, variante,
motor y snapshot de partidas no cambian. Las rutas de lectura se
derivan únicamente del registro y de la fuente admitida. Se rechazan
enlaces, saltos de montaje, archivos especiales, XML con DTD/entidades
y ficheros que rebasen límites de presentación (64 KiB XML, 2 MiB por
imagen). Se comprueba la firma de formato de imagen; no es una
validación completa del decodificador.

Las imágenes válidas se proyectan temporalmente en el runtime privado
del frontend, en RAM, con nombres derivados del token. No se duplican
en almacenamiento interno, no se incorporan al ZIP del addon y no
se modifica la fuente. La preparación editorial solo ocurre al
construir el catálogo, no durante el lanzamiento. Si falta o falla
algún recurso editorial, el juego sigue disponible.

La implementación sirve de base para otros ports registrados, pero no
activa NextOS ni el contrato native-ports/1. Sin cambios Cloud, firmware,
sandbox, perfil audiovisual ni permisos. El tema Iconic deberá
confirmar físicamente la representación de image/thumbnail.

Validación: selección con y sin editorial mantiene su token; la
proyección ES recibe los campos y las imágenes, desc en español,
rechazo de archivos adversos y campos ausentes. La regresión y prueba
física se realizan por separado. Sin distribución a clientes.
