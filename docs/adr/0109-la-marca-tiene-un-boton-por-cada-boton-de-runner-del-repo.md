# ADR-0109 · La marca tiene un botón por cada botón de runner del repo

- **Estado:** Aceptada. El desarrollador la pidió el 2026-12-15, con los nombres sin artículos. Los puntos 1 y 3 los reemplaza el [ADR-0118](0118-una-maquina-por-sistema-para-todos-los-repos.md).
- **Fecha:** 2026-12-15
- **Alcance:** desktop: `services/catalog.py`, `services/tasks/runners.py`, `services/settings.py`

## Contexto

El [ADR-0108](0108-la-distro-y-desinstalar-la-maquina-son-botones-de-la-marca.md) dio a la pestaña de la marca tres botones sueltos: «Crear la distro», «Desinstalar la máquina» y «Borrar la distro». En el repo, las mismas acciones son casillas de dos botones: «Instalar runner propio» tiene «Crear la distro», y «Quitar runner propio» encadena «Desinstalar la máquina» y «Borrar la distro». Los dos lugares no se leían igual.

## Decisión

1. La marca tiene un botón por cada botón de runner del repo, con las mismas casillas: «Crear distro» (`create_distro`) y «Desinstalar máquina» (`uninstall_machine`), que tiene la casilla «Borrar distro» solo con «Linux en esta PC». No hay botón «Borrar distro».
2. Los nombres de los botones y las casillas de runner van sin artículo: «Crear distro», «Borrar distro», «Desinstalar máquina» y «Quitar runners de todos los repos».
3. *(propuesta)* «Desinstalar máquina» con «Borrar distro» sobre una distro sin runners la borra sin desinstalar el programa, y la pregunta de confirmación dice que también borra la distro.

## Consecuencias

- La distro solo se borra desde «Desinstalar máquina», como en el repo desde «Quitar runner propio».
- La distro sin runners se borra igual, sin correr `runner.py` en ella.
