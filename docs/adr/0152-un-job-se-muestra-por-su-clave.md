# ADR-0152 · Un job se muestra por su clave

- **Estado:** Aceptada el 2026-12-28 por el desarrollador
- **Fecha:** 2026-12-28
- **Alcance:** `services/canone.py`, `services/job_progress.py`, `services/tasks/runners.py`

## Contexto

Los jobs de la plantilla se leían traducidos, «Servidor», y los que agrega un repo, por su `name:`, en un solo idioma. GitHub muestra otra cosa: `server`.

## Decisión

Un job se lee por su clave, sin traducir. Canone deja de pedir `name:`, y lo prohíbe ([ADR-0342 de canone](https://github.com/equipaggioe/canone/blob/main/adr/0342-el-nombre-de-un-job-es-su-clave.md)).

## Consecuencias

- Un job nuevo, de la plantilla o de un repo, no obliga a cambiar Consola.
- `systems` dice menos que «Sistemas que se publican».
- El avance de un job que tenía `name:` empieza sin historia: se busca por el nombre que da GitHub.

## Descartado

- **Traducir todos:** Consola tendría que conocer los jobs de cada repo.
