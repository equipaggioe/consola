# ADR-0153 · «Gestionar jobs», y un solo botón para recuperar conversaciones

- **Estado:** Aceptada. El 2026-12-27 el desarrollador pidió un nombre más genérico para «Ordenar o cancelar jobs», y quitar «Recuperar conversación de Claude Code» de la pestaña de la marca, con su campo de archivo en el botón del repo. El nombre «Gestionar jobs» se eligió al construirlo *(propuesta)*.
- **Fecha:** 2026-12-27
- **Alcance:** desktop: `services/catalog.py`, `services/tasks/claude.py`

## Contexto

El botón de los jobs puede sumar acciones, y su nombre enumeraba las dos que tenía. Recuperar una conversación estaba en dos botones: uno en el repo y otro en la marca.

## Decisión

1. `manage_runs` se llama «Gestionar jobs». Reemplaza el nombre de [ADR-0149](0149-ordenar-y-cancelar-jobs-van-en-un-boton.md).
2. Queda solo `recover_session`, el del repo. Con un archivo, recupera la última compactación de ese `.jsonl`, aunque sea de otro repo.

## Consecuencias

- La conversación de un repo sin abrir se recupera dando su archivo: ya no hay una lista de todos los repos.
