# ADR-0117 · «Preparar máquina» reemplaza a «Crear distro» en la marca

- **Estado:** Reemplazada por [ADR-0118](0118-una-maquina-por-sistema-para-todos-los-repos.md). El desarrollador la pidió el 2026-12-16. Reemplaza el punto 1 del [ADR-0109](0109-la-marca-tiene-un-boton-por-cada-boton-de-runner-del-repo.md) en «Crear distro».
- **Fecha:** 2026-12-16
- **Alcance:** desktop: `services/catalog.py`, `services/tasks/runners.py`, `services/settings.py`

## Contexto

«Preparar máquina» prepara la máquina de los runners sin registrar ninguno, y trae la casilla «Crear distro», como «Instalar runner propio». La marca tenía además el botón suelto «Crear distro», que creaba la distro sin prepararla: el par de «Desinstalar máquina», con su casilla «Borrar distro», quedaba repartido en dos botones.

## Decisión

1. La marca no tiene botón «Crear distro»: la distro se crea con la casilla «Crear distro» de «Preparar máquina».
2. La marca y el repo se leen igual: «Preparar máquina» y «Desinstalar máquina», con «Crear distro» y «Borrar distro», como «Instalar runner propio» y «Quitar runner propio».

## Consecuencias

- La distro ya no se crea sin prepararla para los runners.
