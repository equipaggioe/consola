# ADR-0100 · El simulacro es solo el botón Simulacro

- **Estado:** Aceptada el 2026-12-01 por el desarrollador: el simulacro se pide con el botón
  Simulacro del pie, sin una opción en Parámetros.
- **Fecha:** 2026-12-01
- **Alcance:** `services/registry.py`, `services/catalog.py`, `services/protection.py`,
  `widgets/params_panel.py` y las cinco funciones con simulacro

## Contexto

Las acciones con simulacro tenían el botón Simulacro y, además, un eje «Simulacro / Borrar», que
el [ADR-0099](0099-un-booleano-es-una-sola-casilla.md) volvió una casilla: dos controles para lo
mismo.

## Decisión

1. Una acción con simulacro lo declara con `Capability.dry_run`: el pie muestra Simulacro, que
   corre la función con `dry_run=True`, y Ejecutar la corre con `False`. Parámetros no tiene una
   opción de simulacro.
2. Una corrida de Simulacro no pregunta nada al seguro, y no cambia lo guardado.

## Consecuencias

- Ejecutar borra o aplica de verdad, y el ▶ del buscador también; el seguro sigue pidiendo su
  confirmación en las acciones que cubre.
