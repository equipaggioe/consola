# ADR-0154 · Sale «Recuperar conversación de Claude Code»

- **Estado:** Aceptada. El 2026-12-27 el desarrollador pidió quitar el botón si la versión actual de Claude Code ya lo hace.
- **Fecha:** 2026-12-27
- **Alcance:** desktop: `services/catalog.py`, `services/tasks/claude.py`

## Contexto

El botón copiaba una conversación hasta antes de compactarse. La extensión de Claude Code para VS Code, en la 2.1.357, ofrece en «Rewind to…» los mensajes anteriores a una compactación («Show older messages»), y bifurca desde ellos.

## Decisión

Sale `recover_session`. Reemplaza el punto 2 de [ADR-0153](0153-gestionar-jobs-y-un-solo-boton-para-recuperar-conversaciones.md).

## Consecuencias

- La conversación anterior a una compactación se recupera desde Claude Code.
- No se comprobó si `/rewind` de la terminal ofrece esos mensajes.
