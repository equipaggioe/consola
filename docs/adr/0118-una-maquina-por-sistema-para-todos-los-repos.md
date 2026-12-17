# ADR-0118 · Una máquina por sistema para los runners de todos los repos

- **Estado:** Aceptada. El desarrollador la pidió el 2026-12-16: la máquina se elige una vez para todos los repos, desmarcarla la desinstala y cambiarla mueve los runners, Linux y opcionalmente Windows, job por job como antes, el runner del repo sigue a sus jobs, y al quedar un sistema sin máquina sus jobs pasan a GitHub. Los puntos marcados *(propuesta)* no los confirmó. Reemplaza el [ADR-0117](0117-preparar-maquina-reemplaza-a-crear-distro-en-la-marca.md), los puntos 1 y 3 del [ADR-0109](0109-la-marca-tiene-un-boton-por-cada-boton-de-runner-del-repo.md) y los puntos 1 y 3 del [ADR-0108](0108-la-distro-y-desinstalar-la-maquina-son-botones-de-la-marca.md).
- **Fecha:** 2026-12-16
- **Alcance:** desktop: `services/catalog.py`, `services/tasks/runners.py`, `services/own_runners.py`, `services/canone.py`, `services/settings.py`, `services/registry.py`, `widgets/params_panel.py`

## Contexto

«Instalar runner propio» y «Quitar runner propio» elegían la máquina en cada repo, entre cuatro: Linux en esta PC, Linux por SSH, Windows en esta PC y Windows por SSH. Cada repo podía terminar en una máquina distinta, o en varias, y pagar un VPS para los runners además de tener uno en la PC no tiene sentido. «Jobs en el runner propio» ya elegía, job por job, qué corre en el runner propio y qué en GitHub, así que registrar el runner aparte en cada repo repetía esa decisión. En la marca, «Preparar máquina» y «Desinstalar máquina» eran dos botones para la misma máquina.

## Decisión

1. Un solo botón de la marca, «Máquinas de runners» *(nombre en propuesta)*, elige la máquina de Linux y, si se quiere, la de Windows, para los runners de todos los repos. No hay opción «Ninguna»: un sistema sin máquina marcada no tiene máquina.
2. Ese botón reemplaza a «Preparar máquina» y «Desinstalar máquina». Con la misma máquina, la prepara de nuevo y registra lo que falta. Con otra, mueve los runners: los registra en la nueva y después los quita de la anterior y la desinstala. Sin ninguna marcada, quita los runners, desinstala la máquina y pasa a GitHub los jobs de ese sistema en todos los repos.
3. El repo no tiene botón para instalar ni quitar su runner. «Jobs propios» *(nombre en propuesta)* elige job por job, como antes, y el runner del repo sigue a sus jobs: lo registra en la máquina de su sistema mientras un job lo pide, y lo quita cuando ninguno lo pide. No hay lista de repos.
4. Sin máquina de un sistema, sus jobs quedan deshabilitados en «Jobs propios» y desmarcados, y corren en GitHub: Consola pasa a GitHub los que pedían runner propio. Guarda cuáles eran, en Consola y no en GitHub, y al haber máquina de ese sistema vuelven solos al runner propio. *(propuesta)* Se ven, con el motivo en el tooltip; no se ocultan.
5. *(propuesta)* La máquina elegida de cada sistema se guarda en QSettings, como el modo de «Runners de esta PC», y no en Configuración de la máquina.
6. «Borrar distro» va bajo las máquinas de Linux, y no pregunta nada: la casilla en rojo basta. No hay casilla para crear la distro: elegir «Linux en esta PC» la crea si no existe. *(propuesta)* «Borrar distro» se habilita cuando la distro existe y Linux está en otra máquina o en ninguna.
7. Una máquina que ya no contesta, o de la que se perdió el control, se puede dejar igual. «Máquinas de runners» no pide confirmar nada: lo informa en el log. *(propuesta)* Consola guarda el nombre de sus runners al elegirla, y al dejarla, si no contesta, los borra solo en GitHub; lo instalado queda en ella.
8. *(propuesta)* Si la máquina nueva y la anterior dan el mismo nombre de runner, el cambio corta antes de tocar nada.
9. *(propuesta)* Un repo público no recibe runner. Si tiene uno, «Jobs propios» lo quita, aunque su job siga marcado.

## Consecuencias

- Todos los repos usan la misma máquina para cada sistema. Ya no hay un repo en el VPS y otro en la PC.
- «Máquinas de runners» le pregunta a GitHub las variables de cada repo de la cuenta, una llamada por repo.
- Una máquina que no contesta se deja con sus programas instalados: solo GitHub olvida sus runners.
- Los runners que ya existían, registrados desde cada repo, se borraron una vez en GitHub: Consola no los migra.
- «Borrar distro» deja de ser un botón propio y pasa a ser una casilla de un botón que no es destructivo, al revés que «Borrar distro de pruebas».
- El título de cada lista de casillas las marca o las desmarca, también en «Jobs propios», sin casilla «Todos»; bajo el cursor, su texto va en el color de acento ([12](../arquitectura/12_interfaz.md) §5). *(propuesta)* Vale para cada lista de dos o más casillas, y no cuenta las deshabilitadas.
