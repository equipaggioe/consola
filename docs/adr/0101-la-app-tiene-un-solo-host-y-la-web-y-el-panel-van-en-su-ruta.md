# ADR-0101 · La app tiene un solo host, y la web y el panel van en su ruta

- **Estado:** Aceptada el 2026-12-01 por el desarrollador, que pidió adaptar Consola al
  ADR-0262 de canone. Los puntos marcados *(propuesta)* se eligieron al construirlo, sin
  preguntar. Reemplaza el punto 1 del
  [ADR-0088](0088-actualizar-cloudflare-apunta-cada-host-de-la-app-sin-proxy.md) y el punto 2 del
  [ADR-0065](0065-cada-spa-va-en-la-raiz-de-su-host.md).
- **Fecha:** 2026-12-01
- **Alcance:** `services/canone.py`, `services/tasks/utils.py`, `services/tasks/launchers.py`,
  `services/tasks/builders.py` y `services/command_docs.py`

## Contexto

Canone servía cada pieza web en su host: la landing en `<dominio>`, la web en `app.<dominio>` y
el panel en `panel.<dominio>`. Con el ADR-0262 de canone, las tres van en rutas del dominio: la
landing en `/`, la web en `/web/` y el panel en `/panel/`, y la web y el panel se compilan con
ese `paths.base` («Entrega» de `sveltekit.md` de canone). `canone.hosts` armaba un host por
pieza para «Actualizar Cloudflare», y cortaba en un repo sin piezas web, aunque su API también se
sirve en el dominio.

## Decisión

1. «Actualizar Cloudflare» apunta solo el registro A de `DOMAIN`, también en un repo sin piezas
   web. `canone.hosts` sale.
2. *(propuesta)* `canone.BASES` da la ruta de cada pieza: `/web` y `/panel`. La landing no tiene.
3. *(propuesta)* «SPA nueva» fija ese `paths.base` en el `vite.config.ts` de la plantilla cuando
   la carpeta se llama `web` o `panel`, y corta si la plantilla no trae `paths: { relative: false }`.
4. *(propuesta)* «SPA dev» anuncia `http://localhost:<puerto>/web/` o `/panel/` para la web y el
   panel: en la raíz, `vite dev` solo dice dónde están.

## Consecuencias

- Un despliegue tiene un solo registro DNS, y los de `app.` y `panel.` que ya existen en
  Cloudflare quedan sin uso: Consola no los borra.
- Un repo que todavía no migró a las rutas abre su web y su panel en una ruta que su `vite dev` no
  sirve, hasta que fije su `paths.base`.

## Descartado

- **Leer `paths.base` del `vite.config.ts` de cada SPA.** Sigue a lo que el repo tiene, pero
  canone fija las rutas y `verificar.py` las comprueba: leerlas sería un segundo lugar de donde
  saldría el mismo dato.
