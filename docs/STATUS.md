# Estado de EmuELEC masQelec

La rama de trabajo es `feature/r13-c13`. El candidato R18-FIX4 fija
EmuELEC-Addon `3410486b26a69f4a50900fb29203fd5f69c5e673`,
EmulationStation `b8bab00f44b18f3ddc8681a71fc9f8cd5bd0d793` y
Cloud 2.3.36.3 `8573d6ec654a8dafccc42694d0841948e010c6b3`.
El contrato Gaming v1 sigue fijado a
`2ebff0c03f72b4db86480283e52c54ee202aa9da`.

| Área | Estado |
| --- | --- |
| C13 | Exportador MASTER y activación local CLIENT integrados en laboratorio. Recarga y cierre editorial gráficos pendientes. |
| LOCAL | PASS físico en NG para DynamicUser, catálogo, lanzamiento y juego de 2048 con mando Bluetooth. |
| Salida y partidas | La salida por mando no quedó acreditada. El temporizador recuperó Kodi y systemd escaló a SIGKILL al vencer el plazo de SIGTERM. Guardado y reapertura físicos pendientes. |
| USB | PASS LAB para catálogo y lectura con fixture. En NG, sysfs y udev ven el Kingston y su UUID. La comprobación de disco del sistema se detiene dentro del sandbox al quedar oculto el respaldo de `/flash`. |
| Libretro | Catálogo NG disponible. FCEUmm y PCSX quedan pendientes desde el catálogo del piloto FIX4. |
| Recuperación | Kodi, HDMI, montajes, journals y servicios verificados tras el rollback. R09 se mantiene en 5/8. |
| Kodi / R19 | Pendientes categoría Juegos, conexión de Settings al perfil del dispatcher y recorrido gráfico con el operador. |
| NE | Artefacto de laboratorio verificado. Validación física pendiente. |

La ventana física terminó con Cloud 2.3.36.1 y el addon previo
restaurados. R18-FIX4 permanece congelado para un próximo piloto
expresamente autorizado. [Reproducción y evidencias](R18-REPRODUCTION.md).
