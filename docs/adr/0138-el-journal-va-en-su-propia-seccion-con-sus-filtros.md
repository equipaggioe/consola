# ADR-0138 · El journal va en su propia sección, con sus filtros

- **Estado:** Aceptada. El 2026-12-24 el desarrollador pidió que el log salga en otra sección debajo de la consola, con los filtros en su barra de título, y aceptó «Todos», PostgreSQL, el nivel, el período, el filtro de texto y pausar. Decidió que «Servicio» y «Seguir en vivo» sigan por ahora en Parámetros. Se eligió al construirlo *(propuesta)*: que Parámetros diga solo cómo empieza; «Hoy» como período inicial; el tope de 2000 líneas por consulta y de 5000 en la sección, y que el nivel salga también del texto.
- **Fecha:** 2026-12-24
- **Alcance:** desktop: `services/journal.py`, `widgets/journal_view.py`, `widgets/tab_view.py`, `services/tasks/vps_server.py`, `services/vps.py`

## Contexto

«Ver logs del servicio» volcaba las últimas 200 líneas de un servicio en la consola, mezcladas con los comandos de la tarea, y cambiar de servicio era detener y volver a ejecutar. No había forma de ver la máquina entera, PostgreSQL ni un período.

El nivel no puede ser `journalctl -p`: systemd da prioridad `info` a lo que un servicio escribe en stderr, y el servidor de la plantilla de canone escribe ahí todo su log. Con `-p err` no saldría ningún error de la app.

## Decisión

1. El journal va en la sección «REGISTRO», debajo de la consola. La consola lleva los comandos y sus errores.
2. Los filtros van en la cabecera de la sección. Servicio, nivel y período vuelven a consultar el VPS, porque un error más viejo que las líneas traídas no está en este equipo; el texto filtra lo que ya está.
3. La tarea sigue viva hasta que se detiene, aunque no siga el journal, para que los filtros respondan. Pausar corta la lectura, y seguir la retoma desde la última línea leída.
4. En el VPS corre un programa de Python que lee `journalctl -o json`, decide el nivel de cada línea con su prioridad y su texto, y termina cuando se corta la conexión.

## Consecuencias

- Elegir un nivel lee el período entero: con 358.000 líneas en 7 días tardó 10 s en la distro de pruebas. Con «Todo» se piden solo las más nuevas.
- Un programa que declare su nivel de otra forma sale con el de su prioridad. De un traceback que no pasa por el log de la app, solo la primera línea es un error.
- El VPS necesita `python3`, que `install.py` ya asegura.

## Descartado

- **Filtrar el nivel en este equipo, sobre lo traído:** un error más viejo que esas líneas no aparecería, y nada lo diría.
- **Guardar el registro en un archivo:** copiar alcanza por ahora.
- **Elegir varios servicios a la vez:** «Todos» con el filtro de texto cubre casi todo.
