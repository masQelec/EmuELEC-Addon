# R23-FIX1 · Arranque desde Kodi

En MASTER NG, Kodi registró la instalación del ZIP `0.0.7~r23`.
El manifiesto y los archivos declarados coincidieron después de
instalar. Carlos observó la ventana «...» y el error de recuperación.
El supervisor quedó en `RECOVERY_SETUP_FAILED` con Kodi activo.

La comprobación exacta que falló fue `TrustedTree` sobre
`/storage/.config/system.d`. KodiELEC tenía ese directorio en
modo 0775 con propietario y grupo root. Las cuatro unidades
instaladas coincidían con el paquete. El temporizador estaba habilitado
y activo. El árbol de unidades no tenía discrepancias que migrar.
Kodi instaló `seccomp-launch`, `retro-kodi-launch` y `frontend.sh`
con modo 0644 a partir de entradas ZIP en 0755.

FIX1 retira la escritura de grupo del directorio root:root en
modo 0775 mediante un descriptor verificado. Después aplica las
comprobaciones de propietario, modo y montaje existentes. Solo
restablece los bits de ejecución de los tres archivos previstos si
coinciden con el manifiesto. La pantalla EmuELEC se abre antes
de entregar a Kodi el resultado del plugin de Juegos. El temporizador
y la prueba de aislamiento siguen siendo requisitos para detener Kodi.

Pasaron 11 pruebas dirigidas de integridad, idempotencia, presentación
y recuperación. Los motores, EmulationStation y el iniciador seccomp
son idénticos a los de R23. La validación física de FIX1 usa una
actualización de `0.0.7~r23` a `0.0.7~r23.1` seguida de un ciclo
USB y retorno a Kodi dentro de la ventana coordinada.
[Coordinación Cloud](https://github.com/masQelec/service.cloud.masqelec/issues/8#issuecomment-7867449000).

Una VM ext4 reprodujo el directorio 0775 y los iniciadores 0644 con
los archivos del ZIP NG. Pasaron el aprovisionamiento limpio y una
segunda ejecución conservando las unidades. La VM comprobó las
llamadas al gestor mediante un doble de pruebas. Evidencia local
en `audit/r23-fix1-vm.ZlIQavv5/checked.log`.

Artefactos en `audit/r23-fix1-candidates.ru5Q1lgj/`.

| ABI | SHA-256 de `SHA256SUMS` | SHA-256 del ZIP |
|---|---|---|
| NG | `709d4be9e02452f30d2fe6d3c74696919f9584e172542fa595212c26a0d5d849` | `e06ae6e64c55893cc16f69e3ea2c25c154fd8afcd619ca35f4618c6f2f92c435` |
| NE | `2b978964e9300ae2fb7c768ee3bb388ab9634621df1c1719b1211e51e65fc870` | `ceaa6d815ad34205b33058c03912f3ef495cc66f7ef70c67dbaed3e4d8453ac5` |
