# EmuELEC masQelec

Aplicar la política del laboratorio en /home/ubuntu/GitHub/emuelec-lab/AGENTS.md.
Preservar Cloud, KodiELEC, artefactos, datos personales y WIP. Los
despliegues, cambios de firmware y pruebas físicas requieren
autorización expresa.

## Eficiencia y continuidad

- Usar un único agente por defecto. Cuando el entorno permita elegir,
  usar un modelo económico y razonamiento bajo o medio para tareas
  ordinarias. Reservar el razonamiento alto para problemas complejos.
- Consultar únicamente los archivos relevantes. Reutilizar la
  documentación y evidencias acreditadas. Evitar auditorías generales
  y diagnósticos duplicados.
- Agrupar cambios relacionados antes de validar. Repetir pruebas PASS
  solo ante una regresión justificada. Compilar solo componentes afectados.
- Mantener un único estado compacto en `docs/STATUS.md` del addon.
  Limitar los informes finales a resultados, HEAD, bloqueos y siguiente paso.
- Publicar hitos acreditados en sus ramas de desarrollo sin acumular
  commits locales. Continuar las tareas independientes autorizadas.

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
