# ADR-0161 · El mapa de repos tiene su botón

- **Estado:** Aceptada. El 2026-12-28 el desarrollador pidió evaluarlo y hacerlo si convenía. El nombre se eligió al construirlo *(propuesta)*. Reemplaza, del [ADR-0145](0145-el-mapa-de-repos-lo-da-verificar-y-se-pregunta-al-mostrarlo.md), que el mapa tome el lugar del lector.
- **Fecha:** 2026-12-28
- **Alcance:** desktop: `services/catalog.py`, `services/compliance.py`, `services/tasks/utils.py`, `widgets/compliance_view.py`, `widgets/conventions_view.py`, `widgets/tab_view.py`

## Contexto

El mapa estaba dentro de «Leer convenciones», detrás de un botón de la cabecera: no se encontraba en el menú ni en el buscador, y tapaba lo que se leía. Leer una convención y ver quién la sigue son tareas distintas.

## Decisión

1. «Verificar repos abiertos» es «Verificar con canone» de todos los repos en pestañas, con la misma tabla. Es de la máquina.
2. «Leer», en la tabla, abre la convención en la pestaña de «Leer convenciones».
3. El lector usa el último resultado de cada repo, que queda en memoria mientras Consola está abierta (`compliance.latest`). Sin ninguno, ofrece un enlace que lo corre.
4. «Por leer, las más usadas primero» verifica por su cuenta, una vez, sin cambiar de pestaña.

## Consecuencias

- El lector y el mapa se ven a la vez en dos pestañas.
- La consola dice de cada repo si le falta algo, también con `consola run`.
