# ADR-0124 · La barra dice en dólares lo que queda de Actions

- **Estado:** Aceptada. El desarrollador la pidió el 2026-12-18: la barra en dinero y no en
  minutos, y en el tooltip cuánto se gastó en Linux y cuánto en Windows, en dinero, sin los repos
  públicos ni el total de los privados. Reemplaza el punto 1 del
  [ADR-0122](0122-la-barra-dice-los-minutos-libres-de-lo-que-incluye-el-plan.md).
- **Fecha:** 2026-12-18
- **Alcance:** desktop: `services/runner_status.py`, `widgets/workspace_status_bar.py`

## Contexto

«Actions: N libres de M min» convertía en minutos de Linux lo que GitHub da en dinero: lo que
incluye el plan es un monto, y un minuto de Windows gasta como 1.67 de Linux, así que los minutos
libres no decían cuánto se podía correr. La facturación da cada ítem con su SKU («Actions Linux»,
«Actions Windows») y su costo de lista (`grossAmount`), comprobado con la cuenta el 2026-12-18.

## Decisión

1. La barra dice «Actions: N libres de M USD», con dos decimales: M es lo que incluye el plan y N
   lo que queda.
2. El tooltip da en USD lo que gastó cada sistema, el que dice el SKU tras «Actions », en los
   repos privados y en este repo: un minuto de Windows gasta 1.67 de Linux, y en minutos los
   sistemas no sumarían lo que queda. No da los repos públicos, que no gastan lo incluido, ni el
   total de los privados.
3. *(propuesta)* Si este repo es público, el tooltip lo dice en vez de sus montos.
4. *(propuesta)* «A pagar» sale solo cuando hay algo a pagar.

## Consecuencias

- Ya no hace falta el precio del minuto de Linux en Consola (`LINUX_USD` se fue): los montos salen
  de la facturación.
