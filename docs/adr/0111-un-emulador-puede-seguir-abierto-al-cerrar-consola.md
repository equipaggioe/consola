# ADR-0111 · Un emulador puede seguir abierto al cerrar Consola

- **Estado:** Aceptada. El desarrollador pidió el 2026-12-15 una casilla de «Abrir emulador». El punto 4 es *(propuesta)*. La salida en un archivo de los puntos 2 y 3 la reemplaza el [ADR-0112](0112-abrir-emulador-activa-la-aceleracion-y-siempre-escribe-su-log.md), que la extiende a todo emulador.
- **Fecha:** 2026-12-15
- **Alcance:** desktop: `services/context.py`, `services/process.py`, `services/android.py`, `services/tasks/emulators.py`, `services/task_runner.py`, `widgets/tab_panel.py`, `services/catalog.py`

## Contexto

Cerrar Consola cancela cada pestaña como si se cerrara ([ADR-0028](0028-apagar-es-cerrar-la-pestana.md)), y a un emulador eso le pide `adb emu kill`. Además, el emulador escribe en una tubería que Consola lee: cerrada con Consola, en Linux lo termina.

Comprobado el 2026-12-15 en Windows 10 22H2: un proceso arrancado con `process.detach` sigue vivo, y escribiendo en su archivo, después de que el proceso que lo arrancó termina.

## Decisión

1. «Abrir emulador» tiene la casilla «Seguir abierto al cerrar Consola». Cerrar su pestaña o Detener lo apagan igual que sin ella.
2. Marcada, el emulador arranca en su propio grupo de procesos, sin entrar en el Job Object de Consola, y con la salida en un archivo que la pestaña sigue (`TaskContext.follow`). Al cerrar Consola no se le pide `adb emu kill` (`on_cancel(..., on_quit=False)`).
3. *(propuesta)* El archivo es `emulators/emulator-<puerto>.log` en la carpeta de datos de Consola, uno por puerto, y se vacía en cada arranque.
4. *(propuesta)* Al volver a abrir Consola no se recuperan la pestaña ni el log: el emulador aparece en la cabecera de estado, con su ✕.

## Consecuencias

- Un emulador olvidado sigue ocupando memoria y CPU con Consola cerrada.
- Si el sistema se apaga con el emulador abierto, lo termina sin apagado limpio, como hoy un cierre forzado de Consola.
- Sin probar: Consola arrancada dentro de un Job Object ajeno que mata a sus procesos al cerrarse, y Linux.
