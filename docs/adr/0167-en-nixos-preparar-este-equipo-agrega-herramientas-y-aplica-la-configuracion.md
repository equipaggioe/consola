# ADR-0167 · En NixOS, «Preparar este equipo» agrega las herramientas elegidas y aplica la configuración

- **Estado:** Aceptada. El desarrollador confirmó el 2026-12-31 los puntos 1 y 2. Se eligieron al construirlo *(propuesta)* los puntos 3 a 6.
- **Fecha:** 2026-12-31
- **Alcance:** desktop: `services/workstation.py`, `services/tasks/workstation.py`, `services/elevation.py`, `services/catalog.py`, `services/command_docs.py`. En NixOS, precisa el punto 3 del [ADR-0163](0163-un-solo-boton-prepara-este-equipo-con-el-programa-de-canone.md)

## Contexto

En Windows, `setup.ps1` de canone instala las herramientas que se le nombran, una por una. En NixOS, `setup.sh` escribe la lista de las que tiene el equipo y aplica la configuración completa del sistema, con lo que cambió en la del desarrollador (ADR-0354 y ADR-0355 de canone).

## Decisión

1. Es el mismo botón, con las mismas casillas y carpetas. Consola corre el programa de canone de cada sistema.
2. Lo que falta se elige en los dos sistemas.
3. En NixOS, lo que ya está con otra versión se actualiza siempre, y su casilla no se quita: todas las herramientas salen de la misma copia de canone.
4. En NixOS se puede ejecutar sin nada marcado: aplica un cambio de la configuración.
5. La primera vez se corre a mano: hace falta la carpeta de la configuración, y Consola necesita esas herramientas para abrir. El panel dice el comando.
6. La contraseña de `sudo` se pide una vez por sesión, y no se pide si las reglas de `sudo` no la exigen. Vale para todo lo de Consola que pide `root`.

## Consecuencias

- `consola run prepare_machine` se detiene en NixOS si `sudo` necesita la contraseña.
- Una variable que cambia llega a Consola al volver a iniciar la sesión del equipo. En Windows se vuelve a leer del registro.

## Descartado

- **Casillas que solo informan:** fue la primera versión. NixOS aplica todo junto, pero qué herramientas van en ese todo sí se puede elegir.
- **Correr sin contraseña, con una regla de `sudo` puesta por Consola:** `setup.sh` está en una carpeta del usuario, y cualquier programa de su cuenta podría cambiarlo y quedar como `root`.
- **Un campo con la carpeta de la configuración:** solo sirve la primera vez, cuando Consola todavía no abre.
