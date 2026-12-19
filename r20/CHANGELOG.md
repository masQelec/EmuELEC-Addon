# Changelog

## 0.0.7~r24.2

- Permite abrir una ROM GBA admitida cuyo permiso en el USB deniega
  la lectura al emulador. El broker entrega el archivo al espacio
  temporal del juego y conserva intactos la ROM y sus permisos.

## 0.0.7~r24.1

- Candidato NG de laboratorio para el catálogo mixto con Gaming v1.
  Las partidas GBA Cloud se autorizan individualmente y conservan sus
  guardados internos. Los juegos USB conservan su almacenamiento y su
  funcionamiento sin conexión.

## 0.0.7~r23.3

- Presenta una transición de marca al abrir EmulationStation y al volver a Kodi.
- Conserva el catálogo tras un fallo de juego con la solicitud ya consumida y
  registra por separado la escritura de metadatos y la ejecución del juego.

## 0.0.7~r23.2

- Restablece el traspaso de selección USB a los motores y el regreso al catálogo.
- Mantiene el fondo durante el traspaso gráfico en modos Amlogic compatibles.

## 0.0.7~r23.1

- Restablece los permisos de ejecución del iniciador tras instalar el ZIP
  desde Kodi, previa comprobación de integridad.
- Corrige el modo del directorio de unidades KodiELEC antes de validar
  la recuperación y muestra la preparación antes de cerrar la vista de Juegos.

## 0.0.7~r23

- Scraping USB desde EmulationStation por un servicio Unix restringido.
- Conservación de metadatos y fechas de scraping en el volumen propietario.
- Inicio directo desde Juegos y preparación cancelable con comprobación
  de reproducción y grabaciones. Detección automática de bibliotecas USB.

## 0.0.7~lab2.1

- Colecciones personalizadas USB con miembros por identidad estable.
- El editor nativo puede restablecer campos de metadatos USB a su valor por defecto.

## 0.0.7~lab2

- Partidas, estados, capturas y configuración particular en el USB propietario.
- Traspaso de ediciones de EmulationStation al gamelist USB y conservación de
  sus rutas de imágenes relativas.

## 0.0.7~lab1

- Identidad EmuELEC y arte original declarado en Kodi.
- Idioma español inicial y temas ligero y contraste en el selector nativo
  de EmulationStation. Conservación de la selección previa.
- Lectura de gamelists relativos, carátulas y metadatos de USB en el
  catálogo de juegos, con identidades independientes por volumen.

## 0.0.6

- Migración del addon previo, lanzamiento USB y recuperación externa de Kodi.
- Piloto NG con preparación Cloud de Advance Wars 2 mediante RetroArch y mGBA.
