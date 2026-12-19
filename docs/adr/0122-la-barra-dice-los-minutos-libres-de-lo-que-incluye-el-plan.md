# ADR-0122 · La barra dice los minutos libres de lo que incluye el plan

- **Estado:** Aceptada. El desarrollador la pidió el 2026-12-17: «0 libres de 2000», con «min»
  abreviado. Reemplaza el punto 4 del
  [ADR-0120](0120-la-barra-de-estado-dice-donde-corren-los-jobs-del-repo.md). El punto 1 lo
  reemplaza el [ADR-0124](0124-la-barra-dice-en-dolares-lo-que-queda-de-actions.md).
- **Fecha:** 2026-12-17
- **Alcance:** desktop: `services/runner_status.py`, `widgets/workspace_status_bar.py`

## Contexto

«Actions: 2566 min» decía cuánto se usó, no cuánto queda. La API de facturación de GitHub no da
lo que incluye el plan ni lo que queda: `users/<login>/settings/billing/actions`, que lo daba,
responde 410 desde que GitHub pasó a la facturación por montos. Según su documentación, el plan
Free incluye 12 USD al mes y Pro 18 USD; cada minuto gasta lo que cuesta su sistema (Linux 0.006
USD, Windows 0.010, macOS 0.062), y los repos públicos no gastan lo incluido
([GitHub Actions billing](https://docs.github.com/en/billing/concepts/product-billing/github-actions),
leído el 2026-12-17). Comprobado con la cuenta el 2026-12-17: los repos privados gastaron 12.00
USD (1553 min de Linux y 268 de Windows), los públicos 4.48 USD, y la facturación dice 16.48 USD
de descuento y 0.00 a pagar.

## Decisión

1. La barra dice «Actions: N libres de M min»: M es lo que incluye el plan y N lo que queda, los
   dos en minutos de Linux. «min» es el símbolo de minuto: sin punto y sin plural.
2. Lo que incluye cada plan va fijo en Consola (`runner_status.INCLUDED_USD`), sacado de la
   documentación de GitHub. Un plan que no está ahí se dice: «No se sabe cuánto incluye el plan…».
3. Lo que queda es lo incluido menos lo que costaron este mes los minutos de los repos privados,
   que salen de la lista de repos de la cuenta con su visibilidad.

## Consecuencias

- Si GitHub cambia lo que incluye un plan, hay que cambiarlo a mano en `INCLUDED_USD`.
- Un minuto de Windows gasta como 1.7 de Linux: con jobs de Windows, los minutos libres bajan más
  rápido que los minutos que corren. El tooltip lo dice.
