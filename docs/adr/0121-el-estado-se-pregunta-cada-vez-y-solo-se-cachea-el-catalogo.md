# ADR-0121 · El estado se pregunta cada vez, y solo se cachea el catálogo

- **Estado:** Aceptada. El desarrollador la confirmó el 2026-12-17: dos reglas de caché en lugar de
  plazos de 60 s y 10 s, y un botón ⟳ «Actualizar» sin texto, como la estrella, después de
  Limpiar. Reemplaza los puntos 2, 4 y 7 del
  [ADR-0030](0030-cache-de-catalogo-no-de-estado.md) y los puntos 2, 3 y 4 del
  [ADR-0034](0034-refrescar-al-abrir.md).
- **Fecha:** 2026-12-17
- **Alcance:** desktop: `services/catalog.py`, `services/axes_loader.py`,
  `services/tasks/emulators.py`, `widgets/params_panel.py`, `widgets/tab_panel.py`

## Contexto

Había cuatro plazos: un mes para los catálogos del SDK, 60 s para las imágenes instaladas, los AVD,
los servicios del VPS y lo que sabe capturar la cámara, 10 s para los jobs de GitHub y ninguno para
los emuladores vivos. Los 60 s no salían de ninguna fuente: el ADR-0030 los eligió para no repetir
la consulta al abrir tres pestañas seguidas. Una respuesta de hasta un minuto se mostraba como
actual, y mientras se volvía a preguntar, Ejecutar quedaba bloqueado en «leyendo el catálogo…».

*Stale-while-revalidate* (RFC 5861) es mostrar lo último que se tiene y preguntar de nuevo
mientras tanto. Es lo que hacen por defecto bibliotecas como TanStack Query y SWR; no se verificó
en su documentación al decidirlo.

## Decisión

1. Se cachea solo el **catálogo**, lo que publica una herramienta y cambia al actualizarla: los
   dispositivos y las imágenes del SDK, un mes. Se renueva con ⟳ y al terminar un botón del grupo
   SDKs que usa el SDK de Android.
2. El **estado** no se cachea: se pregunta cada vez que el panel se muestra. Mientras tanto, el
   panel sigue mostrando la última respuesta y Ejecutar sigue habilitado. Los ejes de una misma
   consulta que preguntan lo mismo lo leen una sola vez.
3. ⟳ «Actualizar», en el pie después de Limpiar, en las acciones que consultan algo, vuelve a
   preguntar todo sin usar la caché.
4. Una consulta pedida mientras otra corre se hace al terminar esa.

## Consecuencias

- Volver a una pestaña con datos del VPS o de GitHub siempre los pregunta: una conexión SSH o
  llamadas a `gh` por cada vez que se muestra.
- Una pestaña nueva, sin respuesta todavía, sigue mostrando «leyendo el catálogo…» hasta la
  primera.

## Descartado

- **Guardar también el estado en disco para mostrarlo al abrir una pestaña nueva:** cada fuente
  tendría que pasar por la caché para poder leerse sin preguntar, y el síntoma que evita es una
  espera de segundos la primera vez.
