# ADR-0171 · La memoria de WSL se fija también al preparar la distro de pruebas

- **Estado:** Aceptada. El desarrollador la aprobó el 2027-01-02. Reemplaza la parte del punto 2 del [ADR-0135](0135-la-memoria-de-wsl-se-fija-en-maquinas-de-runners.md) que la dejaba solo en «Máquinas de runners» y en el grupo «Runner de Linux». Se eligió al construirlo *(propuesta)*: el punto 2
- **Fecha:** 2027-01-02
- **Alcance:** desktop: `services/catalog.py`, `services/settings.py`, `services/tasks/runners.py`, `services/tasks/testing.py`

## Contexto

Con el ADR-0135, «Memoria de WSL» se escribía solo con «Linux local» como máquina de runners. Un equipo cuya única distro es la de pruebas no tenía dónde fijarla desde Consola, y ahí WSL tomó hasta 7,8 de 16 GB mientras Windows agotaba la memoria.

## Decisión

1. «Distro de pruebas», con «Preparar» y en Windows, escribe «Memoria de WSL» en `.wslconfig` antes de tocar la distro, como «Máquinas de runners».
2. *(propuesta)* La clave va en el grupo «General»: vale para todas las distros, no solo para la de los runners.

## Consecuencias

- Con el campo vacío, «Preparar» quita un `memory` escrito a mano en `.wslconfig`, como ya hacía «Máquinas de runners».
- WSL toma el tope cuando se apagan todas sus distros, o en la misma corrida con «Compactar disco».
