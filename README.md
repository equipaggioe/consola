# Consola

Aplicación de escritorio para operar repositorios: levanta sus piezas, compila, administra la base local, y prepara y despliega un VPS con los programas de [canone](https://github.com/equipaggioe/canone).

Estado: en desarrollo

## Piezas

| Pieza | Qué es | Cómo se levanta |
|---|---|---|
| [`desktop/`](desktop/) | La aplicación, con Qt Widgets y PySide6 | `uv sync` y `uv run python -m app.main`, desde `desktop/` |

Una IA corre sus acciones sin ventana con [`consola find` y `consola run`](docs/arquitectura/11_ejecucion_de_tareas.md#9-la-línea-de-comandos).

## Preparar un equipo nuevo

Las herramientas las instala el [programa de canone](https://github.com/equipaggioe/canone/tree/main/plantilla/equipo), que se corre a mano una sola vez. Después las actualiza «Preparar este equipo», en Consola.

1. Desde la carpeta de canone:

   | Sistema | Comando |
   |---|---|
   | Windows | `powershell -ExecutionPolicy Bypass -File plantilla\equipo\setup.ps1 install` |
   | NixOS | `sudo bash plantilla/equipo/setup.sh install <carpeta de la configuración de NixOS>` |

2. Cerrar la sesión y volver a entrar.
3. Abrir Consola como dice «Piezas», y agregar en ella los repos y la carpeta de canone.

## Documentación

- [`docs/`](docs/README.md): arquitectura, decisiones y planes.
- [canone](https://github.com/equipaggioe/canone): las convenciones que sigue este repositorio.
