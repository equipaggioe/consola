# ADR-0148 · Una convención se cambia desde Consola, y el commit es del usuario

- **Estado:** Aceptada. El desarrollador aprobó que Consola edite y ordene convenciones, y el 2026-12-27 pidió construirlo. Se eligió al construirlo *(propuesta)*: que solo se mueva una viñeta, que un cambio que canone no pasa quede guardado con «Deshacer», y que las marcas pasen al texto nuevo.
- **Fecha:** 2026-12-27
- **Alcance:** desktop: `services/editing.py`, `services/readings.py`, `dialogs/change_dialog.py`, `dialogs/edit_dialog.py`, `dialogs/move_dialog.py`, `widgets/conventions_view.py`

## Contexto

El lector de convenciones solo leía. Para corregir una había que abrir su página o pedírselo al asistente. Consola no edita el código de los repos que administra.

## Decisión

1. Canone es la excepción: Consola escribe en sus páginas, y solo las líneas de la convención que se cambia.
2. Antes de escribir, la página se lee como quedaría. Si cambia otra convención, o el texto nuevo es más de una, no se escribe nada. Tampoco si la página cambió desde que se leyó.
3. Solo se mueve una viñeta, junto a otra. El orden de una lista numerada es parte de lo que dice, y una tabla o un párrafo van con lo que los rodea.
4. En otra página, los enlaces se escriben de nuevo para que lleven al mismo lugar.
5. Después de escribir corre `verificar.py --canone`. Si no pasa, el diálogo dice por qué y ofrece deshacerlo; cerrarlo lo deja como está.
6. Las marcas del lector pasan a la convención cambiada: quien la escribió no tiene que releerla.
7. Consola no hace el commit.

## Consecuencias

- Una convención que cita «Cumplimiento» puede dejar de coincidir con su cita: lo dice la verificación, y la tabla se corrige en la página.
- Lo que se revisó de esa convención en cada repo vence, como con cualquier cambio.
- Crear y borrar una convención sigue siendo en la página.

## Descartado

- **Deshacer solo cuando canone no pasa:** cambiar una convención y su cita son dos pasos, y el primero nunca pasaría.
- **Editar la página entera en Consola:** para eso está el editor, a un clic.
