# ADR-0131 · Un control que depende de otro del panel se deshabilita

- **Estado:** Aceptada. El desarrollador eligió el 2026-12-21 la regla según quién puede cambiar lo
  que deja sin efecto al control, y pidió que toda la app quedara alineada. Antes, el mismo día,
  pidió aplicarla a las opciones de «Crear tag». Los puntos marcados *(propuesta)* se eligieron al
  construirlo, sin preguntar.
- **Fecha:** 2026-12-21
- **Alcance:** desktop: `widgets/params_panel.py`, `services/registry.py` (`AxisDef.needs_step`,
  `Step.scopes`), `services/catalog.py`

## Contexto

El panel hacía las dos cosas sin una regla: los pasos de otro ámbito se ocultaban
(«Borrar tablas» con «Remoto»), y una casilla que depende de las demás opciones se deshabilitaba
(`enabled_if`). Las opciones de «Crear tag» de «Publicar versión» seguían habilitadas sin ese paso.

## Decisión

1. Un control que depende de otro **del mismo panel** se deshabilita y queda a la vista, con el
   tooltip «Solo con «…».».
2. Un control que frena algo de fuera, que no se elige ahí, se deshabilita, con el motivo en el
   tooltip.
3. Lo que no aplica y no se puede hacer aplicar desde ahí se oculta, como lo que el repo no tiene
   ([ADR-0007](0007-lo-inaplicable-desaparece.md)).
4. Una opción de un solo valor pasa a «Deducido».
5. `AxisDef.needs_step` nombra el paso del que una opción es parámetro: «Sube», «Ignorar cambios sin
   commitear» e «Ignorar commits sin empujar» siguen a «Crear tag».
6. *(propuesta)* Una casilla deshabilitada por otro control se ve desmarcada, guarda lo que tenía y
   lo recupera al volver a habilitarse; lo que se guarda es lo que tenía. Un eje exclusivo queda en
   gris con su marca. La función no recibe lo deshabilitado.
7. *(propuesta)* Un paso obligatorio (`Step.optional=False`) se ve marcado y deshabilitado, con el
   tooltip «Siempre corre.».
8. *(propuesta)* Los pasos de otro ámbito se ocultan si el ámbito tiene un solo valor: no se puede
   elegir el otro desde ahí.
9. *(propuesta)* La configuración del repo y la del equipo se siguen filtrando a lo que la acción
   puede mirar, y una lista en cascada no muestra las combinaciones que no existen: no son
   controles de la corrida.

## Consecuencias

- Se ve qué opciones tiene la acción y qué control las habilita, sin que la pantalla salte.
- Una casilla deshabilitada y marcada significa «siempre», y una deshabilitada y desmarcada,
  «ahora no».
- Un eje que dependa de un paso nuevo se declara con `needs_step`, sin código en el panel.

## Descartado

- **Ocultar siempre:** no se ve qué existe, y la pantalla salta al marcar.
- **Deshabilitar siempre:** llena el panel de lo que no se puede usar desde ahí.
