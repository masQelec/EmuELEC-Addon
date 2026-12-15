# EmuELEC masQelec

Aplicar la política del laboratorio en /home/ubuntu/GitHub/emuelec-lab/AGENTS.md.
Usar búsquedas y diffs dirigidos y herramientas deterministas. Evitar
duplicar documentación, contratos y diagnósticos. Mantener un estado
compacto y registrar evidencia reproducible con SHA, entorno, hashes,
ubicación original y condición de invalidación.
Elegir, cuando esté disponible, razonamiento bajo para cambios mecánicos,
medio para código ordinario y alto para concurrencia, seguridad, ABI
y recuperación. Reusar evidencias y compilar solo los objetivos que
haya afectado el diff. Diagnosticar un fallo antes de repetir y continuar
las tareas independientes dentro del alcance autorizado.
Preservar Cloud, KodiELEC, artefactos, datos personales y WIP. Los
despliegues, cambios de firmware y pruebas físicas requieren
autorización expresa.

## Publicación en ramas de desarrollo

- Registrar cada hito funcional o corrección acreditada mediante commit.
- Tras cada PASS LAB o PASS FÍSICO, sincronizar con GitHub los commits
  de la rama de desarrollo correspondiente. Evitar acumular fases en local.
- Actualizar STATUS y la documentación de continuidad. Conservar referencias,
  procedimientos de reproducción y hashes de cada candidato.
- Verificar el SHA completo del HEAD remoto después de cada push.
- Conservar el historial. Quedan excluidos force-push y reescrituras.
- Identificar los candidatos de desarrollo como tales. La publicación de
  código de trabajo no equivale a una versión estable.
- Revisar el historial saliente para excluir secretos, datos personales,
  ROMs, BIOS, cachés, logs sensibles y binarios voluminosos.
- Los merges a ramas estables, releases de producción, actualizaciones del
  repositorio distribuido a usuarios, intervenciones físicas y cambios en
  otros proyectos requieren autorización específica.
