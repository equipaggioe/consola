# ADR-0107 · La marca es la pestaña de los botones de la máquina

- **Estado:** Aceptada. El desarrollador confirmó el 2026-12-14 los puntos 1, 2, 4, 5, 6, 8 y 10. Los puntos 3, 7 y 9 son *(propuesta)*.
- **Fecha:** 2026-12-14
- **Alcance:** desktop: `widgets/brand_tab.py`, `widgets/project_tab_bar.py`, `widgets/title_bar.py`, `widgets/tab_panel.py`, `windows/main_window.py`, `services/params_store.py`, `services/readiness.py`

## Contexto

Los botones `scope='machine'` (clonar, runners de esta PC, emuladores y SDKs) no son de ningún repo, pero se abrían en el espacio de trabajo del repo activo:

- Sin un repo abierto no se podía correr ninguno, ni siquiera «Clonar repositorio de GitHub», que es el que trae un repo: `MainWindow._on_action_requested` no hacía nada sin espacio de trabajo.
- La pestaña de una tarea de la máquina quedaba en el repo que estaba activo, y al cambiar de repo su log se iba con él.
- Los menús de la máquina se filtraban con las características del repo activo.

## Decisión

1. La marca («◇ CONSOLA») es una pestaña de la barra de título, la primera, antes de las de repo (`BrandTab`). No se cierra, no se mueve y no cambia de color.
2. Seleccionada se pinta como una pestaña de repo seleccionada (`theme.REPO_TAB_SELECTED`). Sin seleccionar no lleva contorno: su tinta va sobre la barra y el cursor levanta debajo una capa de la tinta, la misma de los botones de ventana (`theme.BRAND_TAB`).
3. *(propuesta)* Seleccionarla deja sin repo activo: la ventana toma el tema sin repo (`NEUTRAL`), la barra de estado no muestra candados ni VPS, y el título es «Consola».
4. Con la marca seleccionada, los menús y el buscador ofrecen solo los botones de la máquina. Con un repo seleccionado, los menús no los muestran.
5. El buscador de una pestaña de repo los encuentra también, y elegir uno selecciona la marca y lo abre ahí (`MainWindow._workspace_for`).
6. «Configuración de la máquina» sigue disponible desde Ver en las pestañas de repo.
7. *(propuesta)* La marca tiene su propio espacio de trabajo, un `TabPanel` sin proyecto, donde se abren y corren los botones de la máquina. No tiene «Configuración del repo» ni «Seguridad»: ningún objetivo del seguro es de la máquina. Sus pestañas abiertas se guardan en `QSettings` (`params/tabs`). Una pestaña de un botón de la máquina guardada en un repo no se reabre ahí.
8. En el espacio de la marca, «Configuración de la máquina» se muestra y se oculta desde Ver, como las demás secciones.
9. *(propuesta)* La ventana abre en la marca cuando no hay repos o cuando era la seleccionada al cerrar. Su bienvenida ofrece «Añadir repositorio». Ctrl+Tab la recorre como la primera de la fila.
10. El menú de la ventana (`WindowMenu`) se abre con el clic derecho o la tecla de menú sobre la marca. Espacio y Enter la seleccionan, y el arrastre y el doble clic siguen moviendo y maximizando la ventana. Ctrl+0 la selecciona.

## Consecuencias

- Los botones de la máquina corren sin ningún repo abierto, y su log no depende del repo activo.
- Un botón de la máquina tiene un solo lugar donde abrirse: no hay dos pestañas del mismo emulador en dos repos.
- Abrir o apagar un emulador mientras se trabaja en un repo pide pasar por la marca, aunque el buscador lo hace de un paso.
- «Clonar repositorio de GitHub» corre sin repo activo, así que su carpeta destino ya no se deduce de un repo: hay que escribirla.
- Ya no hay una pantalla «sin repositorios»: la bienvenida de la marca ocupa su lugar.

## Descartado

- **Dejar los botones de la máquina en los menús de cada repo.** Es lo que había: sin repo no corrían y su pestaña quedaba en el repo activo.
- **Pintar la marca sin seleccionar como una pestaña de repo, con contorno.** El desarrollador pidió que no lleve borde: se leería como un repo más.
