# R24 · Consumidor gaming-mixed/1

Cloud publicó el contrato y los fixtures en `ee348cc16dbe7c54d922195a8b863e5bc832d558`.
La instalación de MASTER NG sigue en Cloud R48. La negociación exige
la capability `gaming-mixed/1` de Cloud y mantiene Gaming v1 para
admitir la interfaz. El supervisor abre la vista después de CONFIRM,
verifica su digest canónico y conserva biblioteca y generación por
sesión. Entrega al frontend una proyección estática de solo lectura y
combina las fuentes con `combine()`. El catálogo muestra metadatos de
texto y distingue los juegos Cloud. La entrega de imágenes Cloud
queda pendiente de integración. [Contrato Cloud #8](https://github.com/masQelec/service.cloud.masqelec/issues/8#issuecomment-7867381841).

La selección GBA se valida mediante la identidad de biblioteca,
plataforma e ID, una reserva nueva y el catálogo fijado. El bind RO
entrega un archivo de caché Cloud a la unidad de juego dedicada. El
consumidor vuelve a verificar el montaje, tamaño y SHA-256. El
supervisor comprueba el PID y cgroup del consumidor antes de
`attach`; RetroArch se inicia tras la confirmación de Cloud. La
reserva se libera una vez cerrada la unidad y comprobado su cgroup.
La interfaz sigue admitida para la siguiente selección. Ante un cierre
incierto el diario conserva la reserva hasta acreditar la nueva
instancia de Kodi y la reconciliación con Cloud.

El primer candidato admite una ROM GBA de hasta 64 MiB mediante
`LOCAL_PREPARATION`. Las entradas con `REMOTE_READ`, dependencias
multifichero y otros sistemas Cloud quedan visibles con ejecución
pendiente. El contrato de oferta entrega el objeto por digest y carece
de un formato de ROM para elegir de forma genérica entre formatos de
una plataforma. Las partidas Cloud usan el espacio privado interno
partido por biblioteca, plataforma e ID. USB mantiene la ruta
portátil y la admisión existente aunque la vista Cloud falle o no
esté presente. NE conserva USB y queda fuera de la activación del
contrato Cloud NG actual.

## Evidencia

- 21 pruebas dirigidas de protocolo, proyección, retorno y regresión.
  Los fixtures oficiales se leen con `R24_CLOUD_FIXTURES`. La prueba
  de unidad usa un socket real y un gestor de unidades simulado.
- Interoperabilidad con el controlador `ee348cc` para dos reservas
  consecutivas, sobre un catálogo sintético firmado. El controlador
  verificó la caché y respetó Gaming v1 hasta la liberación final.
- Una VM ext4 verificó con `DynamicUser` y `BindReadOnlyPaths`
  que el consumidor puede leer el archivo acreditado. La prueba
  rechazó escritura, sustitución y lectura del objeto vecino de
  caché. Evidencia en `audit/r24-mixed-bind-vm.EzjrmVKx/verified.log`.
- Los ZIP conservan los hashes de EmulationStation, motores, sus
  bibliotecas y el iniciador seccomp de FIX2.

## Candidatos de desarrollo

ZIP en `audit/r24-mixed-candidates.GBrMRnkX/`. La verificación física
empieza con FIX3, mantiene separado R22 y requiere un ACK para
activar Cloud mixto en MASTER NG. La instalación y actualización
reales de estos ZIP siguen pendientes.

| ABI | SHA-256 de `SHA256SUMS` | SHA-256 del ZIP `0.0.7~r24.1` |
|---|---|---|
| NG | `c0188fe0a23d106aa016c227d57f6cb09c2a8edfbdc9ae50e2d1e714cf1b18a1` | `6942088584e1197c57fb9d69a7c74b0bdc6452c61b5a3a1b0d3d2dbaa3e0fb61` |
| NE | `dc2bc41c5624fafa491c00595df5061d86c02832fd8b561c7b7d8c399f07b5cf` | `55c608d288032e7d271be835675c4d4589bc94f69b61887f20832b4e5fbb6cda` |
