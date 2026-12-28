# ADR-0156 · «Gestionar jobs» vuelve a correr y muestra lo que falló

- **Estado:** Aceptada. El 2026-12-27 el desarrollador pidió las dos acciones. Se eligió al construirlo *(propuesta)*: sus nombres, el de la lista «Con fallas», los 14 días y qué run cuenta como fallido.
- **Fecha:** 2026-12-27
- **Alcance:** desktop: `services/catalog.py`, `services/tasks/runners.py`, `widgets/params_panel.py`

## Contexto

Saber por qué falló un job, y repetirlo, pedía entrar a GitHub. La lista de todos los fallidos no sirve: casi todos tienen después una corrida que pasó.

## Decisión

1. Una tercera lista, «Con fallas», con los runs de los últimos 14 días que fallaron y no tienen otro después en su workflow y su rama. Uno cancelado no cuenta, y los tags de versión son una sola rama.
2. «Volver a correr lo que falló» repite solo los jobs fallidos y los que dependen de ellos.
3. «Ver el log de lo que falló» muestra el paso que falló y no el job entero, que es lo que GitHub da cuando no reconoce el paso.
4. Cada lista se habilita con las acciones que la admiten, y «Acción» va arriba de las listas.
5. Las tres listas salen de una sola consulta por repo, hasta ocho a la vez.

## Consecuencias

- Un run fallido hace más de 14 días no aparece.
