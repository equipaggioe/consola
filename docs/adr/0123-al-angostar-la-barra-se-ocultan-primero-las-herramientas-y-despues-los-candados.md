# ADR-0123 · Al angostar la barra se ocultan primero las herramientas y después los candados

- **Estado:** Aceptada. El [ADR-0133](0133-la-barra-dice-que-puertos-usa-el-vps-y-cuales-estan-abiertos.md)
  agrega los puertos del VPS entre los puntos 1 y 2. El desarrollador la pidió el 2026-12-18: «todos juntos, después se deben
  ocultar los candados, pero asegúrate de que eso pase aunque cambien de lugar; al último queda lo
  de GitHub y la RAM y discos».
- **Fecha:** 2026-12-18
- **Alcance:** desktop: `widgets/workspace_status_bar.py`

## Contexto

La barra de estado fijaba el ancho mínimo de la ventana: cada parte pedía su ancho entero, salvo
los discos, que ya se ocultaban si no cabían. Medido con la ventana de las pruebas y las fuentes de
Windows, la ventana no bajaba de 951 px de ancho; ocultando las herramientas y los candados, baja a
857 px.

## Decisión

1. Cuando la barra no cabe entera, se ocultan primero las herramientas, todas a la vez.
2. Si sigue sin caber, se ocultan los candados.
3. Los runners, los minutos de Actions, la RAM y los discos quedan; los discos que no caben se
   ocultan al final, como antes.
4. El orden va por las partes, no por su lugar en la barra: moverlas no lo cambia
   (`WorkspaceStatusBar._fit`).
5. Las herramientas y los candados no fijan el ancho mínimo de la ventana, y vuelven al ensancharla.
6. *(propuesta)* Cada parte se oculta con la raya que la separa de la anterior: las herramientas con
   la suya y los candados con la que los separa de los runners.

## Consecuencias

- Con la ventana angosta no se ve que una herramienta está en rojo ni que un objetivo está
  desprotegido hasta ensancharla.
- Una parte nueva de la barra que pueda ocultarse entra en la lista de `_fit` con su lugar en el
  orden; si no entra, fija el ancho mínimo de la ventana.

## Descartado

- **Ocultar las herramientas de a una, desde la derecha:** el desarrollador eligió ocultarlas todas
  a la vez.
- **Ocultar por posición, de derecha a izquierda:** el orden dependería de dónde está cada parte, y
  se pidió que no cambie al moverlas.
