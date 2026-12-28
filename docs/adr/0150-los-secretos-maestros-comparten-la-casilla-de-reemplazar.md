# ADR-0150 · Los secretos maestros comparten la casilla de reemplazar

- **Estado:** Aceptada el 2026-12-27 por el desarrollador, que eligió el nombre, pidió una sola casilla, al final, y aprobó deshabilitar los que tienen valor
- **Fecha:** 2026-12-27
- **Alcance:** `services/catalog.py`, `services/registry.py`, `services/tasks/vps_setup.py`, `widgets/params_panel.py`. Reemplaza el nombre del punto 2 y el punto 3 del [ADR-0142](0142-todo-secreto-se-puede-renovar-y-dice-que-rompe.md)

## Contexto

«Cargar credenciales» tenía dos casillas de reemplazar, una bajo cada lista. «Secretos delicados» no decía por qué lo eran.

## Decisión

1. La segunda lista se llama «Secretos maestros»: de su valor depende algo más, como en una clave maestra.
2. «Reemplazar los que ya tienen valor» vale para las dos listas.
3. Va al final, en «Opciones», donde van las casillas que no son de un solo eje.
4. Sin marcarla, un secreto con valor en `config.env` sale deshabilitado: marcarlo no hacía nada. La llave de webhooks que da Equipaggio no, porque se copia también sobre un valor.
5. La casilla está siempre habilitada: si dependiera de un secreto marcado y todos tuvieran valor, no se podría marcar nada.

## Consecuencias

- Renovar unos secretos y, en la misma corrida, generar solo los maestros que faltan pide no marcar los maestros con valor.
- Con la casilla marcada, un maestro vacío en `config.env` que el VPS ya tiene se reemplaza, en vez de cortar la carga.
- El título de una lista marca solo los que faltan, salvo que se vaya a reemplazar.
- Uno que tiene solo el VPS sale habilitado, porque su valor no se conoce sin entrar: la carga se detiene, como antes.

## Descartado

- **«Primarios» y «base»:** el primero dice que importan más, y «base» en Consola es la base de datos.
