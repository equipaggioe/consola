# ADR-0135 · La memoria de WSL se fija en «Máquinas de runners»

- **Estado:** Aceptada. El desarrollador pidió el 2026-12-21 que «Memoria de WSL» estuviera en «Máquinas de runners» en vez de tener su botón propio, y confirmó los puntos 2 y 3 el 2026-12-22. El [ADR-0171](0171-la-memoria-de-wsl-se-fija-tambien-al-preparar-la-distro-de-pruebas.md) reemplaza del punto 2 que se fije solo ahí y el grupo de la clave.
- **Fecha:** 2026-12-21
- **Alcance:** desktop: `services/catalog.py`, `services/settings.py`, `services/tasks/runners.py`

## Contexto

El [ADR-0127](0127-la-memoria-de-los-jobs-y-la-de-wsl-se-eligen-en-consola.md) dejó «Memoria de WSL» como un botón propio del grupo «Runners», con la casilla «Reiniciar WSL (apaga todas sus distros)» (su punto 3, *(propuesta)*). El tope de WSL es el que manda sobre los jobs de «Linux local».

## Decisión

1. «Memoria de WSL» deja de ser un botón: la fija «Máquinas de runners».
2. Solo en Windows y con «Linux local» marcado. La clave `WSL_MEMORY` va en el grupo «Runner de Linux» y se muestra con las demás claves de esa máquina. La corrida escribe `.wslconfig` antes de tocar las máquinas, también si Linux sigue en la suya. Con Linux en otra máquina o en ninguna, no lo toca.
3. «Reiniciar WSL (apaga todas sus distros)» es una casilla bajo «Linux», habilitada solo con «Linux local» marcado (`catalog.LOCAL_LINUX`). Corre al final, después de mover las máquinas, y corta si el runner de la distro corre un job.
4. «Reiniciar WSL» no se recuerda entre corridas: marcada una vez, la siguiente no vuelve a apagar WSL. El desarrollador lo pidió el 2026-12-21.

## Consecuencias

- Con Linux por SSH o sin máquina no hay dónde fijar la memoria de WSL, aunque la use la distro de pruebas: se fija eligiendo «Linux local», o a mano en `.wslconfig`.
- Fijar solo la memoria es correr «Máquinas de runners» con lo que ya tiene marcado: las máquinas que no cambian no se tocan.

## Descartado

- **Escribirla en cada corrida en Windows, con cualquier máquina de Linux:** «Máquinas de runners» tocaría WSL aunque ningún runner corra en él.
