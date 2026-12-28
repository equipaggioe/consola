# ADR-0158 · El backend y las SPA corren una sola vez

- **Estado:** Aceptada. El 2026-12-28 el desarrollador pidió aplicar la recomendación.
- **Fecha:** 2026-12-28
- **Alcance:** desktop: `services/registry.py`, `services/catalog.py`, `services/tasks/launchers.py`, `widgets/tab_panel.py`

## Contexto

Toda acción `live` ocupada abría otra pestaña. Con dos backends del mismo repo, la sesión guarda una sola dirección: la del segundo tapa la del primero, y al cerrar cualquiera de los dos se borra. Una SPA abierta después no encuentra el backend que sigue corriendo.

## Decisión

1. «Levantar backend» y «Levantar SPA con Vite» declaran `alone`: con la acción corriendo, su botón va a esa pestaña. En las SPA vale para cada una.
2. «Levantar todo el entorno» salta los pasos que ya corren.
3. «Levantar app móvil» puede correr en varios emuladores, pero no dos veces la misma app en el mismo.
4. Los emuladores, sus logs, los del servicio, «Explorar datos» y la app de escritorio siguen abriendo otra pestaña: dos a la vez sirven y no se estorban.
5. El ▶ del buscador no corre una acción en una pestaña ocupada.

## Consecuencias

- Para levantar el backend contra la otra base hay que detener el que corre.
