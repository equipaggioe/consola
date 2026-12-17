# ADR-0108 · Crear y borrar la distro, y desinstalar la máquina, son también botones de la marca

- **Estado:** Aceptada. El desarrollador pidió el 2026-12-14 botones que solo se vean en la pestaña de la marca, sin separar las casillas de los botones de runner. Los puntos 3 y 4 son *(propuesta)*. Los puntos 2 y 4 los reemplaza el [ADR-0109](0109-la-marca-tiene-un-boton-por-cada-boton-de-runner-del-repo.md), y los puntos 1 y 3, el [ADR-0118](0118-una-maquina-por-sistema-para-todos-los-repos.md).
- **Fecha:** 2026-12-14
- **Alcance:** desktop: `services/catalog.py`, `services/tasks/runners.py`, `services/settings.py`

## Contexto

«Crear la distro», «Desinstalar la máquina» y «Borrar la distro» actúan sobre la máquina, pero eran solo casillas de «Instalar runner propio» y «Quitar runner propio», que son del repo abierto ([ADR-0107](0107-la-marca-es-la-pestana-de-los-botones-de-la-maquina.md)).

## Decisión

1. Las casillas siguen en los botones del repo.
2. «Crear la distro» (`create_distro`), «Desinstalar la máquina» (`uninstall_machine`) y «Borrar la distro» (`drop_distro`) son además botones `scope='machine'` del grupo Runners: se ven solo en la pestaña de la marca.
3. *(propuesta)* «Desinstalar la máquina» quita los runners de todos los repos de la cuenta de `gh` que tienen uno con el nombre de la máquina, y se confirma escribiendo ese nombre.
4. *(propuesta)* «Borrar la distro» se confirma escribiendo el nombre de la distro, y avisa que los runners que tenga quedan en GitHub sin conexión.

## Consecuencias

- La distro se crea o se borra, y una máquina se desinstala, sin un repo abierto.
- Lo mismo se hace por dos caminos: la casilla, junto con el runner del repo, y el botón, solo.
