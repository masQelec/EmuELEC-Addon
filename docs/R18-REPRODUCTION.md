# R18-FIX4 · Reproducción del candidato y pruebas

El árbol parte de los artefactos acreditados de R16 o R18-FIX3. Los
binarios de EmulationStation, RetroArch, núcleos y ports se conservan
byte a byte. El laboratorio mantiene esos insumos fuera del repositorio.
La publicación aporta los módulos, el código del launcher y supervisor,
las recetas de preparación y las pruebas.

Para generar FIX4, usar la versión de estas recetas en
`09fc6aec5ce425513c8e91a2098a57a73e6287d3`. El árbol actual contiene
FIX5, cuya receta parte del FIX4 congelado.

| Arquitectura | R16, SHA-256 de SHA256SUMS | FIX4, SHA-256 de SHA256SUMS |
| --- | --- | --- |
| NG | `13b7c8230e8919cbafc6e71f66fe9de36f7f4e1f8a62a5e7fd4d6faad78e02ea` | `093127f49d14f5379b988062510d3798f897944d2e4437e283c9b8c714b878c0` |
| NE | `66a458e4ebd9b7b853b3ff7911399ff1404f20780507a7464a1e608eae35cce9` | `100950cdc8a907fd2e5cd6448634b48a8533c167847128e07fc72dbd073420ff` |

La receta acepta el directorio `script.masqelec.retro.prototype` de la
arquitectura indicada y valida todos sus miembros. Sin `--out` comprueba
la reproducción sin escribir un candidato.

```sh
python3 -B lab/stage-fix4.py ng /ruta/al/arbol/FIX3
python3 -B lab/stage-fix4.py ng /ruta/al/arbol/FIX3 --out /ruta/nueva/FIX4
python3 -B lab/stage-fix4.py ne /ruta/al/arbol/R16 --launcher /ruta/seccomp-launch-ne
```

Para reconstruir exclusivamente el launcher original se requieren
libseccomp 2.6.2 y el SDK KodiELEC 21 original. Configura `CC`,
`STRIP` y `R18_SECCOMP_PREFIX`, con tuplas
`armv8a-libreelec-linux-gnueabihf` para NG y
`aarch64-libreelec-linux-gnu` para NE. `lab/build-launcher-r18.sh`
comprueba el SHA-256 de salida antes de guardar el binario. El árbol
FIX3 ya incluye el launcher acreditado.

## Validación reproducible

```sh
PYTHONPATH="$PWD:$PWD/lab/runtime" \
  python3 -B -m unittest discover -s lab/tests -v
```

Para los casos de traspaso FIX3 se requiere systemd de usuario en
ejecución y se aportan `R18_SECCOMP_PREFIX` y `R18_LIBSECCOMP` de la
arquitectura host. Para la invocación del controlador en FIX2 se aporta
`R18_CLOUD_ZIP` con SHA-256
`0506d49a589ce0d6072dd596149c79df53e11b5c1236c674003aa79247b80db9`.

`lab/vm/run.sh /ruta/nueva/de/evidencias` recrea la VM aislada con
systemd real y DynamicUser. El entorno acreditado fue Ubuntu x86-64
con systemd 259, Python 3.14 y kernel 7.0.0-48. Aporta un kernel
legible con virtio y ext4 integrados en `R18_VM_KERNEL`, las dos
variables libseccomp host y una ROM NES autorizada en
`R18_FIXTURE_NES`. La ROM de laboratorio tenía SHA-256
`5ce6329f14bafde120a4e68865fe5ebb39298f81a8098db3ab27e978393b76e7`.
La receta usa fixtures para gráficos, aplicación de entrada,
motor, observación USB y señales de Kodi/PVR. Valida creación del
catálogo, lectura, persistencia y retorno de la unidad.

## Evidencias y límites

Las capturas completas permanecen en el laboratorio EmuELEC. Los
directorios de referencia son `audit/r18-fix4` para VM, manifiestos y
regresiones, y `audit/r18/fix4-physical` para el piloto NG. Cada
directorio dispone de `SHA256SUMS`. El procedimiento físico controlado,
la recuperación independiente y el rollback están en
`docs/R17-JOINT-PILOT.md` del laboratorio. El ejercicio físico requiere
autorización y exclusividad Cloud. [Resultados resumidos](STATUS.md).

## Candidato de salida

Usar el worktree de EmulationStation fijado a
`3097bf6bcc08e25a24cc1f9067d9e04df801d96f`. La receta relinka R15
con los objetos nuevos de GuiMenu y Platform sobre las dependencias
acreditadas. Usar un directorio de salida nuevo.

```sh
python3 -B lab/build-es-r18-exit.py ng /ruta/nueva/relink
python3 -B lab/stage-r18-exit.py ng /ruta/al/arbol/FIX5 /ruta/nueva/relink/ng/emulationstation --out /ruta/nueva/candidato
PYTHONPATH=lab/tests python3 -B -m unittest -v test_r18_es_exit
```

Para NE, usar `ne` en la arquitectura y ruta del binario.
SHA-256 de `SHA256SUMS`:

| Candidato | Manifiesto |
| --- | --- |
| NG | `cd2aff6ccec752769a0514f35e6c5ebcb48c20270213c0fb16934edea53a92ca` |
| NE | `7ddac61f29d0cf844941cf28865d811142c04cfe58c1e08758d33780aa6471c4` |

En NG, volver del juego al catálogo y confirmar «Volver a Kodi» en
EmulationStation. Acreditar salida normal, recuperación del supervisor,
HDMI y sesión reconciliada antes de iniciar los escenarios R09.
Mantener FIX5 como respaldo y la precondición de exclusividad Cloud.
