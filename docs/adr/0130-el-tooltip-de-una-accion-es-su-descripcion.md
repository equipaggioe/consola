# ADR-0130 · El tooltip de una acción es su descripción

- **Estado:** Aceptada. El desarrollador eligió el 2026-12-21 la opción en que el tooltip lleva la
  descripción y «Acción» empieza con la misma descripción y sigue con el detalle y los pasos, y
  pidió documentar lo que va en cada uno. Los puntos marcados *(propuesta)* se eligieron al
  construirlo, sin preguntar.
- **Fecha:** 2026-12-21
- **Alcance:** desktop: `services/catalog.py`, `services/command_docs.py`,
  `widgets/action_menu_bar.py`, `widgets/action_row.py`, `widgets/command_info_panel.py`

## Contexto

El tooltip del menú y del buscador llevaba el nombre, la descripción de una línea, el nivel y
«Clic para abrir». «Acción» mostraba el texto largo de `command_docs.py`, que se escribía aparte.
En 8 acciones los dos decían cosas distintas: la descripción no se había puesto al día con lo que
hacía el botón. 14 acciones no tenían texto largo.

## Decisión

1. La descripción (`Capability.description`) es una oración, con verbo en presente al principio y
   punto al final, de 100 caracteres a lo sumo. Dice qué deja hecho la acción.
2. El tooltip del menú y del buscador lleva solo la descripción, y lo que el ítem no muestra: en el
   menú, «Del equipo, no del repo.» si lo es; en el buscador, «Clic en el filete: favorita.».
3. «Acción» muestra la descripción, después el detalle (`CommandDoc.details`) y después los pasos
   (`CommandDoc.steps`).
4. El detalle dice lo que la descripción no dice, sin repetirla, y puede faltar.
5. Toda acción visible tiene sus pasos en `command_docs.py`.
6. *(propuesta)* Dos nombres de botón no difieren solo por un sinónimo: «Construir ejecutable»
   pasó a «Construir ejecutable a medida», junto a «Compilar ejecutable».
7. *(propuesta)* `tests/test_command_docs.py` comprueba los puntos 1, 2, 3, 5 y 6.

## Consecuencias

- La descripción se escribe una vez: el tooltip y «Acción» no pueden contradecirse.
- Un botón nuevo no pasa las pruebas sin su descripción corta y sus pasos.
- El nivel y el alcance siguen en las marcas del buscador, con su propio tooltip.

## Descartado

- **Quitar el tooltip:** abrir la acción no la ejecuta, pero entre nombres parecidos hace falta
  saber cuál abrir.
- **Dos textos aparte, como antes:** se separaban con el tiempo.
