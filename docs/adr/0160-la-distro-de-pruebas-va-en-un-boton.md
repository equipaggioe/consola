# ADR-0160 · La distro de pruebas va en un botón

- **Estado:** Aceptada. El 2026-12-28 el desarrollador aprobó juntar los dos botones. Reemplaza el punto 4 y la casilla «Restaurar desde la copia» del punto 5 del [ADR-0113](0113-la-distro-de-pruebas-se-prepara-y-se-borra-desde-consola.md).
- **Fecha:** 2026-12-28
- **Alcance:** desktop: `services/catalog.py`, `services/tasks/testing.py`

## Contexto

Restaurar la distro era una casilla de «Borrar distro de pruebas»: lo más usado de ese botón no estaba en su nombre.

## Decisión

«Distro de pruebas» (`manage_test_distro`) tiene una «Acción», como «Gestionar jobs»: «Preparar», «Restaurar desde la copia» y «Borrar». Abre en «Preparar», que no pierde nada, y no recuerda la elegida. Las otras dos van en rojo y piden escribir el nombre de la distro.

## Consecuencias

- El botón deja de estar entre los destructivos: lo son dos de sus acciones.
