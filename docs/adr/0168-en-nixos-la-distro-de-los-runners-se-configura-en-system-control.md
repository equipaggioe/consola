# ADR-0168 · En NixOS, la distro de los runners se configura en `system.control`

- **Estado:** Propuesta. Se eligió al construirlo, el 2026-12-31.
- **Fecha:** 2026-12-31
- **Alcance:** desktop: `services/own_runners.py`, `services/tasks/runners.py`, `services/host.py`

## Contexto

La distro de los runners y la de pruebas son, en Linux, un contenedor de `systemd-nspawn`. Consola escribe un drop-in de su unidad y la enciende con `systemctl enable`, y las dos cosas van a `/etc/systemd/system`. En NixOS esa carpeta es de su configuración y de solo lectura.

## Decisión

1. En NixOS, el drop-in y el enlace que enciende la unidad van en `/etc/systemd/system.control`, que systemd también lee y NixOS no toca.
2. El enlace apunta a la plantilla de `/run/current-system`, que sigue en su lugar cuando NixOS cambia de versión de systemd.
3. Si la distro se enciende con el equipo se sabe por ese enlace: `systemctl is-enabled` contesta `static` con él y sin él.
4. En los demás Linux sigue `systemctl enable`.

## Consecuencias

- El mismo botón crea, enciende, apaga y borra la distro en los dos, y nada de ella está en la configuración de NixOS.
- `/etc/systemd/system.control` es donde systemd guarda lo que cambia `systemctl set-property`. Consola solo escribe ahí los archivos de sus unidades.

## Descartado

- **Declarar la distro en la configuración de NixOS:** crearla o cambiar cuándo corre pediría un `nixos-rebuild`.
- **`/run/systemd/system`:** se vacía al reiniciar el equipo.
- **`boot.extraSystemdUnitPaths`, la opción de NixOS para esto:** pide otra carpeta en la configuración y reiniciar el equipo antes de usarla.
