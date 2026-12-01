# ADR-0099 · Un booleano es una sola casilla, nunca un segmentado de dos valores

- **Estado:** Aceptada el 2026-12-01 por el desarrollador: un parámetro booleano no se pide con
  dos valores. Los puntos marcados *(propuesta)* se eligieron al construirlo, sin preguntar. El
  punto 3 lo reemplaza el [ADR-0100](0100-el-simulacro-es-solo-el-boton-simulacro.md).
- **Fecha:** 2026-12-01
- **Alcance:** `services/registry.py`, `services/catalog.py`, `services/protection.py`,
  `widgets/params_panel.py`

## Contexto

El [ADR-0003](0003-contrato-de-nombres.md) declaró con `truthy` qué valor de un segmentado de
dos valores significa `True`, y el catálogo pidió así once booleanos: recargar el backend, un
archivo o una carpeta, consola o ventana, seguir el log, borrar los datos del emulador,
descartar los cambios al resetear, publicar con cambios sin commitear y los cinco modos de
simulacro o borrar. Dos opciones excluyentes para un sí o un no obligan a leer las dos para
saber qué se elige. El [ADR-0098](0098-cada-secreto-se-genera-si-se-elige-y-reemplazar-es-un-parametro.md)
ya había pedido «Reemplazar» con una sola casilla.

## Decisión

1. Un parámetro booleano es una sola casilla cuyo texto lo dice todo, sin etiqueta encima
   (`AxisDef.is_box`). `truthy` va solo así, y `tests/test_boxes.py` lo comprueba en todo el
   catálogo.
2. *(propuesta)* La casilla arranca sin marcar, o marcada si su `default` es su valor: recargar,
   un solo archivo y seguir en vivo arrancan marcadas, como arrancaba su primer valor.
3. *(propuesta)* Los simulacros son la casilla `apply`, «Borrar de verdad» o «Aplicar de verdad»:
   sin marcar es un simulacro, el seguro no pregunta (`Rule.applied_by`), y el botón Simulacro
   la desmarca solo en esa corrida.
4. *(propuesta)* La casilla conserva el nombre del valor que significaba `True`: una corrida
   guardada con los dos valores se lee igual.

## Consecuencias

- Un eje de dos valores queda para dos alternativas que no son un sí o un no, como el ámbito
  `local` o `remote` y la GPU `host` o `software`.

## Descartado

- **Dejar los dos valores con textos más claros:** sigue siendo elegir entre dos para decir sí o
  no.
