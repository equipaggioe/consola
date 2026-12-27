# ADR-0146 · El mapa abre cada sección en sus convenciones

- **Estado:** Aceptada. El 2026-12-26 el desarrollador pidió el detalle por convención. Se eligió al construirlo *(propuesta)*: que el número de una casilla sea de las convenciones que tienen su marca, y que una sección se abra en la misma tabla.
- **Fecha:** 2026-12-27
- **Alcance:** desktop: `services/compliance.py`, `models/compliance_model.py`, `widgets/compliance_view.py`, `widgets/conventions_view.py`

## Contexto

El mapa daba una marca por sección. Una sección puede tener 54 convenciones y una sola comprobada, así que un ✓ decía muy poco. Canone cita ahora, en cada detalle de `verificar.py --json`, las convenciones de las que habla (ADR-0338 de canone).

## Decisión

1. Cada convención toma el estado de los detalles que la citan: si son varios, el primero de le falta, se aparta, la sigue y sin comprobar.
2. Una convención que ningún detalle cita queda sin comprobar, salvo que un ADR se aparte de la sección entera o que la sección no aplique.
3. El mapa sigue por sección. Cada casilla dice cuántas convenciones tienen su marca, y el nombre de la sección, cuántas hay.
4. Una sección se abre en sus convenciones, en la misma tabla, con los mismos filtros.

## Consecuencias

- Al leer una convención se ve qué repos la siguen a ella, y no a su sección.
- La mayoría de las convenciones queda «sin comprobar»: solo 676 de 2.258 tienen una herramienta.
- Un ✓ puede ser de una parte de la convención: el detalle dice qué se comprobó.

## Descartado

- **Una fila por convención desde el comienzo:** son más de dos mil filas, casi todas con «?».
