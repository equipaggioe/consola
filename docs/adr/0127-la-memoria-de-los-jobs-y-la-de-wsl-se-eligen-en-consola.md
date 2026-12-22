# ADR-0127 · La memoria de los jobs y la de WSL se eligen en Consola

- **Estado:** Aceptada. El punto 3 lo reemplaza el [ADR-0135](0135-la-memoria-de-wsl-se-fija-en-maquinas-de-runners.md). El desarrollador la pidió el 2026-12-18: elegir desde Consola la memoria máxima de los runners de cada máquina, como 4 GB o un porcentaje, en todas las máquinas, también Windows; controlar también el tope de WSL, y que WSL devuelva la memoria a Windows (`autoMemoryReclaim`).
- **Fecha:** 2026-12-18
- **Alcance:** desktop: `services/memory.py`, `services/wsl_config.py`, `services/settings.py`, `services/catalog.py`, `services/tasks/runners.py`, `services/tasks/testing.py`

## Contexto

canone pone el tope de memoria de los jobs de una máquina con `--memory` de `runner.py` y `-Memory` de `runner.ps1` ([ADR-0307 de canone](https://github.com/equipaggioe/canone/blob/main/adr/0307-el-tope-de-memoria-de-los-runners-lo-elige-cada-maquina.md)). En esta PC hay además el tope de WSL, el `memory` del `.wslconfig` de la cuenta, que vale para todas las distros y sin el archivo es la mitad de la RAM. El tope de los jobs de «Linux en esta PC» actúa dentro del de WSL.

Medido con WSL 3.0.5 sin `.wslconfig`, WSL ya devolvía a Windows en un minuto la memoria que se liberaba y la caché de archivos.

## Decisión

1. Cada máquina de «Máquinas de runners» tiene «Memoria de los jobs», junto a «Jobs a la vez», y preparar la máquina se la pasa a canone. Vacía, el 90 %.
2. «Memoria de WSL» escribe `memory` en el `.wslconfig` de la cuenta, y `autoMemoryReclaim=dropCache`.
3. *(propuesta)* «Memoria de WSL» es un botón del grupo «Runners», solo en Windows, con la casilla «Reiniciar WSL (apaga todas sus distros)», que corta si el runner de la distro de esta PC corre un job.
4. *(propuesta)* Si el tope de los jobs de esta PC, en tamaño, pasa el de WSL, preparar la máquina lo avisa en el log y sigue.
5. *(propuesta)* `memory` se escribe en MB enteros, y un porcentaje de «Memoria de WSL» es de la RAM de la PC.

## Consecuencias

- Un tope nuevo de los jobs vale al preparar la máquina: en Linux en el momento, sin cortar el job que corre; en Windows, desde el siguiente job.
- El tope de WSL vale cuando WSL arranca de nuevo. Reiniciarlo apaga también la distro de pruebas.
- `testing._busy` pasó a `runners.busy`: lo usan «Compactar disco» y «Memoria de WSL».
