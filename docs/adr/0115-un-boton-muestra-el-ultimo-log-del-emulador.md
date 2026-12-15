# ADR-0115 · Un botón muestra el último log del emulador

- **Estado:** Aceptada. El desarrollador la pidió el 2026-12-15.
- **Fecha:** 2026-12-15
- **Alcance:** desktop: `services/tasks/emulators.py`, `services/catalog.py`

## Contexto

Todo emulador escribe su log en `emulators/emulator-<puerto>.log` de los datos de Consola, y queda al cerrar ([ADR-0112](0112-abrir-emulador-activa-la-aceleracion-y-siempre-escribe-su-log.md)). Cerrada la pestaña, o Consola, se leía solo abriendo el archivo a mano.

## Decisión

1. «Ver log del emulador» (`view_emulator_log`), del grupo Emuladores, elige el log por su serial y cuándo se escribió, el último primero, y lo muestra entero.
2. Si ese emulador sigue corriendo, lo sigue hasta que se cierra, como «Abrir emulador»: es `live`.

## Consecuencias

- Por qué un emulador se cerró solo se lee desde Consola, también después de volver a abrirla.
- Un log solo dura hasta que otro emulador arranca en ese puerto.
