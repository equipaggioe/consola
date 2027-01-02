# 12 · Interfaz

## 1. Tres niveles

```
barra de título   pestaña ◇ CONSOLA · pestañas de REPOS · minimizar / maximizar / cerrar
barra de menú     catálogo por grupo · Ver · buscador
─────────────────────────────────────────────┬──────────────────────────────
 pestañas de EJECUCIÓN del repo activo       │ Acción
 CONSOLA (nombre de la vista) · URL         │ Seguridad
 consola | navegador; EXPLORADOR, REGISTRO… │ Parámetros
                                             │ Configuración del repo
                                             ├──────────────────────────────
                                             │ Limpiar · ⟳ · ☆ · Simulacro · Ejecutar
─────────────────────────────────────────────┴──────────────────────────────
barra de estado   candados del repo · herramientas · runners    VPS · RAM · discos
```

Un repositorio abierto es lo que una pestaña de navegador: el contexto entero de lo que se ve debajo. Por eso comparten fila con los botones de ventana, y por eso la ventana es sin marco (`Qt.FramelessWindowHint`), con agarres propios en los bordes ([ADR-0031](../adr/0031-la-ventana-como-navegador.md)).

Cada repo tiene su propio `TabPanel`, indexado por la ruta normalizada de su carpeta —no por la identidad del objeto, que CPython reusa—. Sus pestañas de ejecución nunca se mezclan con las de otro.

El `TabPanel` de un repo se construye la primera vez que se selecciona su pestaña (`MainWindow._ensure_workspace`): al arrancar solo se construye el del repo activo, con sus pestañas reabiertas. Al arrancar, además, la ventana se muestra antes de abrir los repos: el cuerpo dice «Abriendo repos…» y, tras su primer pintado, se ponen las pestañas de los repos y se selecciona la guardada (`MainWindow(defer_repos=True)`, que pide `main.py`). Medido fuera de pantalla el 2026-12-18 con los repos de este equipo: la ventana se pinta a 1.5 s del arranque y el repo activo queda listo a 2.2 s; antes, construyendo todos, la ventana salía a 3.4 s.

La marca, «◇ CONSOLA», es la primera pestaña de la fila: la de los botones `scope='machine'`, que no son de ningún repo ([ADR-0107](../adr/0107-la-marca-es-la-pestana-de-los-botones-de-la-maquina.md)). No se cierra, no se mueve y no cambia de color (`widgets/brand_tab.py`). Tiene su propio `TabPanel`, sin proyecto (`MainWindow.brand_workspace`), donde se abren y corren esos botones; un botón de la máquina no se abre en el espacio de un repo, y uno de repo no se abre en el de la marca. Seleccionada no hay repo activo: la ventana toma el tema sin repo ([§2](#2-el-color-del-repo)) y el título dice «Consola». La ventana abre en ella cuando no hay repos o cuando era la seleccionada al cerrar (`ProjectTabBar.load_projects`), y su bienvenida, sin pestañas de ejecución, ofrece «Añadir repositorio» (`TabPanel._build_brand_welcome`).

| | Pestaña de la marca | Pestaña de un repo |
|---|---|---|
| Menús | Solo los botones de la máquina | Los del repo que aplican, sin los de la máquina |
| Buscador | Solo los botones de la máquina | Los del repo que aplican y los de la máquina; elegir uno de la máquina selecciona la marca y lo abre ahí (`MainWindow._workspace_for`) |
| Columna derecha | Acción, Parámetros, Deducido y Configuración del equipo | Todas |
| Barra de estado | Sin candados ni VPS | Los candados y el VPS del repo |

## 2. El color del repo

Cada repo tiene un **tema** y un **logo**. El tema es una clave (`blue`, `indigo`, `violet`, `pink`, `coral`, `amber`, `green`, `cyan`) y nombra uno de los temas de `brand/tokens/`, del que toma sus colores todo su espacio de trabajo (`services/palettes.py`, [ADR-0092](../adr/0092-el-tema-de-color-se-elige-por-repo-y-viaja-con-el.md)). Se elige con el clic derecho sobre la pestaña del repo, donde los ocho colores van sueltos en el menú, cada uno con su muestra: un cuadro del tamaño y el radio de una casilla, pintado con el acento del tema, y el del tema elegido lleva la palomita dentro (`project_tabs.swatch`); al añadir un repo se le da el primer tema libre. El tema se guarda **en el repo** (`.consola/params.json`), así que el color viaja con él a cualquier máquina.

Los colores están en `brand/tokens/`, con los roles del `ColorScheme` de Material, y `scripts/tokens.py` los genera en `colors.py`: el enum `ColorTheme`, con un esquema por tema, solo en modo oscuro ([ADR-0093](../adr/0093-los-colores-son-los-roles-de-material-en-brand-tokens-solo-en-modo-oscuro.md)). Un tema cambia solo el tono: el acento (`primary`), la banda de las cabeceras (`primary_container`) y la de la fila del menú (`secondary_container`), estas dos con la luminancia de las del tema sin repo, así que el color dice de qué repo es la pantalla y la luminosidad dice qué panel se mira. Las superficies, el texto y los estados son iguales en todos los temas.

**La distribución de colores no está definida por el momento.** Qué rol pinta cada parte se ajusta a prueba en la sección «The parts of the window» de `theme.py`, que es la única fuente. Los roles que nombra este documento pueden no estar al día: manda `theme.py`.

Los ocho acentos son claros: el acento va **encima** de los fondos —la barra de título, el rombo de la marca, los filetes, el texto de enlace— y tiene que despegarse de ellos.

Los **roles** que toman las partes son los de `colors.py` (`Role` en `theme.py`):

| Rol | Qué es |
|---|---|
| `primary` | El acento del repo |
| `on_primary` | La tinta sobre el acento (`#0a0b10`) |
| `primary_container`, `on_primary_container` | La banda de las cabeceras, teñida, y su texto |
| `secondary_container`, `on_secondary_container` | La banda de la fila del menú, teñida y más clara, y su texto |
| `surface`, `surface_container_low`, `surface_container`, `surface_container_high`, `surface_container_highest` | Los fondos grises, de más oscuro a más claro: lienzo, cuerpo de sección y menús, barras y pies, barra de estado, campos |
| `on_surface`, `on_surface_variant` | El texto corrido y los rótulos; los resúmenes, las pistas y las rutas |
| `outline`, `outline_variant` | El contorno de un control, que cumple 3:1, y la línea que divide |

Un `Layer` es un rol puesto sobre otro con una opacidad, como Material pinta una capa de estado: el hover es el color del contenido al 8 % sobre su fondo, y el texto de Ejecutar apagado, `on_surface` al 38 %.

Las **partes** son las zonas de la ventana: barra de título, fila del menú, menú desplegado, cabecera y cuerpo de sección, campo, pie, barra de estado… Qué rol pinta cada una lo dice **una sola tabla**, `theme.py`: cada parte es un `Look` que da un `Role` a cada ranura que pinta —`bg` (fondo), `fg` (texto), `border` (contorno), `hover` (fondo bajo el cursor o fila elegida) y `focus` (borde con el foco)—. Ningún widget nombra un rol: pide su parte (`theme.SECTION_HEADER.on(pal)`) y lee la ranura, y pedir una ranura que la parte no declara lanza `LookupError`. Para cambiar el tono de una parte se cambia su rol en esa tabla; al escribir `Role.` el editor lista los roles. `scripts/tokens.py --check` comprueba el contraste de cada rol en los nueve temas, y `tests/test_palettes.py`, que un tema cambia solo el tono, que cada parte resuelve en todos y que su texto se lee sobre su fondo a 4.5:1 (salvo Ejecutar apagado: WCAG no le pide contraste a un control deshabilitado).

Los roles que nombra el resto de esta sección son los que hoy tiene `theme.py`.

La app no tiene ninguna hoja de estilo: usa Fusion a través de `Style`, el `QProxyStyle` de `theme.py`, con la paleta que genera `colors.py` para el tema inicial (`theme.apply`, desde `main.py`). Cada espacio de trabajo aplica la paleta de su tema (`theme.workspace`), y cada parte da sus colores como una `QPalette` que su widget aplica (`Paint.dress`), y que heredan sus hijos ([ADR-0094](../adr/0094-cada-parte-da-sus-colores-en-una-qpalette-y-style-dibuja-lo-demas.md)):

| Ranura | Rol de la paleta |
|---|---|
| `bg` | `Window`, `Base` y `Button`; transparente si la parte no lo declara |
| `fg` | `WindowText`, `Text` y `ButtonText`; el texto inactivo sigue siendo el del tema |
| `border` | `Dark`, que dibuja `Style` |
| `hover` | `Midlight` |
| `focus` | `Highlight` |

Un texto que cambia de color con su estado, o que no pinta ninguna parte, toma un rol fijo de `theme.Colors` (`on_surface_variant`, `error`, `warning`…) con `theme.ink`. Un botón que es solo un glifo o una palabra, sin relleno ni contorno, se pinta con `theme.glyph`, que también le da el color bajo el cursor (`BrightText`, propiedad `hoverInk`). Un botón con relleno de acento lleva la propiedad `variant` en `primary`, y el que destruye, en `danger`. Una banda con líneas en algunos lados, como una barra con la línea de abajo, es un `QFrame` con la propiedad `edges` (`Paint.band`).

Fusion saca sus marcos del color de la ventana oscurecido, y en el modo oscuro no se ven, así que `Style` dibuja:

| Qué | Cómo |
|---|---|
| Marco de un campo, un spin box, un panel o un menú | 1 px de `Dark`; con el foco, 2 px de `Highlight` |
| Lista cerrada | Plana, como un campo, con el fondo en `Button` y un chevron en `ButtonText` |
| Botón | Fondo `Button`, `Midlight` bajo el cursor; el contorno en `Dark` solo si su parte lo tiene, y con el foco del teclado, 2 px de `Highlight` |
| Casilla | 15 × 15: el fondo de los campos (`Light`) con el contorno en `Dark`, o rellena de `Highlight` con la palomita en `HighlightedText`, y con el foco, el contorno en 2 px de `Highlight`. Inactiva, en el texto inactivo |
| Barra de desplazamiento | 8 px, sin flechas ni canal: solo el asa, en `Dark` y en `PlaceholderText` bajo el cursor |
| Separador de un `QSplitter` | Una línea de 1 px de `Dark`: el handle (`setHandleWidth(1)`), inactivo, que no recibe el ratón ni el foco. Se agarra en una franja transparente de 5 px centrada en la línea (`Metrics.GRIP`), que recibe el arrastre, Tab y las flechas y solo dibuja el foco (`widgets/splitter.py`). Lo que queda debajo le deja libre la mitad de la franja: la consola deja 2 px a la derecha de su barra de desplazamiento. Así son el de la columna derecha, el del árbol del explorador y la barra entre la consola y el explorador |
| Separador de un menú | 1 px de `Mid` |
| «»» de la barra de menú | Dos chevrones en el `ButtonText` de la barra (`Style.standardIcon`), en un botón de 24 px de ancho: el de Fusion es oscuro y no se veía sobre la banda |
| Casilla, botón de un campo | 24 px de alto como mínimo: la casilla por `sizeFromContents`, y el botón de borrar de un campo por el tamaño de su icono (`Metrics.FIELD_ICON`) |
| Alto de los controles | Un campo y una lista cerrada, 24 px (`Metrics.FIELD`); la estrella y el ▶ de una fila del buscador, 24 × 24 (`Metrics.TARGET`); Ejecutar, Simulacro y Limpiar, y los botones de un aviso del seguro, 28 px. Un botón con texto lleva 12 px a cada lado, y uno de una cabecera, 8 (`Metrics.CHIP_PADDING`, propiedad `chip`) |
| Área con desplazamiento sin marco | Sin marco, salvo con el foco: 2 px de `Highlight` (`theme.focus_frame`, propiedad `focusFrame`) |
| Menú | Fondo `AlternateBase` (`surface_container_low`), ítems de 24 px de alto (`Metrics.MENU_ITEM`) y el ítem bajo el cursor con la capa de estado del texto y el texto en `Highlight` |
| Barra de menú | Los títulos sobre `Window`, y el del menú abierto en `Midlight` |
| Títulos de columna | Planos en `Button`, con líneas de `Dark` a la derecha y abajo |
| Pestañas del explorador | Sin fondo; la abierta con una línea de 2 px de `Accent` abajo, y las demás con el texto en `PlaceholderText` |
| Grilla de una tabla | `Mid` |

Los tamaños de `Style` están en `theme.Metrics`. La fuente de la app es Inter, con Segoe UI y Helvetica Neue detrás, a 15 px, y a 13 px en las casillas y las tooltips. Las tooltips toman la paleta generada: `inverseSurface`, clara, con el texto en `onInverseSurface`.

Una casilla marcada de Parámetros o de Seguridad se rellena con el acento del repo, el `Highlight` de su paleta. Las de la vista previa de Parámetros están inactivas y llevan el relleno de `CHECK`, porque muestran lo que la corrida va a tomar, no una opción apagada: su texto inactivo de la paleta es ese color. El texto de una casilla va en `on_surface` y a 13 px, como el rótulo de un campo y lo que se escribe en él, en Parámetros, en Configuración del repo, en Máquina y en Seguridad. En Acción, la descripción y los pasos, con su número, van al mismo tamaño, y el título «Pasos», como los de Parámetros.

Lo que **no** se tiñe: el texto y los colores de estado (`error` y los custom colors `success` y `warning`, también en los LED; el LED apagado va en `outline`). Un error tiene que verse igual en los ocho temas, y un gris de texto corrido hacia el tono de su fondo pierde contraste en vez de ganarlo.

La pestaña de ejecución activa (`RUN_TAB_ACTIVE`) toma el fondo de la cabecera «CONSOLA», que tiene debajo, con el nombre en negrita: rompe la línea de la barra, y esa abertura es lo que la une a su contenido. Las demás (`RUN_TAB`) llevan el gris de la barra y el contorno en `outline`, que es lo que las separa de ella; su relleno se detiene una fila antes del borde inferior, así que la línea de la barra sigue de largo debajo de ellas.

Debajo de las pestañas de ejecución, la columna izquierda tiene secciones como las de la derecha (`AccordionSection`): misma cabecera, mismas medidas, y se pliegan con un clic, Espacio o Enter. La primera es la consola: su cabecera dice «CONSOLA», o «NAVEGADOR» cuando se ve el navegador, y después del nombre lleva el endpoint que publicó la tarea —LED, estado y URL— y, a la derecha, Copiar, «Abrir ↗», el botón que cambia entre consola y navegador y, al final, los filtros del log; lo del endpoint aparece y desaparece con la URL (`TabView._build_header`). El estado y la URL se acortan con «…» cuando no caben, con el texto entero en su tooltip (`ElidedLabel`), y Copiar copia la URL entera. Los filtros son un botón por nivel —«Errores N», «Avisos N» y «Comandos N» (nivel `cmd`)— que aparece con la primera línea de su nivel y la cuenta; el de errores va en rojo. Encendidos, en `primary`, la consola muestra solo las líneas de sus niveles, y pueden ir varios a la vez; otro clic apaga uno, y sin ninguno encendido se ve todo. La consola guarda todas las líneas y se rehace al cambiar el filtro (`ConsoleView.set_filter`). Una línea que no cabe sigue debajo de su nivel, no debajo de la fecha: la fecha queda sola a la izquierda, con sangría francesa de su ancho; por eso `ConsoleView` es un `QTextEdit` y no un `QPlainTextEdit`, que no respeta los márgenes de un párrafo. Limpiar, volver a la pestaña o mostrar el navegador quitan el filtro o los esconden (`TabView._sync_filters`). En «Explorar base», el explorador va en una segunda sección, «EXPLORADOR», debajo de la consola, mientras vive la conexión. Las dos van en un separador vertical (`widgets/splitter.py`): al abrir o plegar una, las abiertas se reparten el alto en partes iguales, y la barra entre ellas lo cambia a mano, con el ratón o con las flechas; la parte que le deja a la consola se guarda y vale para la próxima vez que estén las dos abiertas (`layout_store.console_share`). La barra mide 1 px, Qt la agarra en 5, y se pinta del color de la cabecera de abajo: no se ve, solo cambia el cursor; plegada, queda solo su cabecera (`TabView.fit_sections`). El clic derecho en una cabecera abre «Secciones visibles», como en la columna derecha, y se guarda en la misma lista que Ver (`section_visibility.CONSOLE_SECTIONS`).

Las pestañas de repo **no seleccionadas** llevan de fondo el acento del repo activo —el color con el que queda pintada la barra de título— y el contorno de `on_primary`, el mismo del «+», que es lo único que las recorta; el hover lo sube de 90 a 150 de alfa. La **seleccionada** se pinta de `secondary_container`, la banda de la fila del menú (`MENU_BAR`), que es la que va justo debajo: la pestaña queda conectada con el contenido que abre, como en un navegador, con el nombre en el acento del repo y sin contorno. El «+» es una pestaña más, la que todavía no tiene repo. Cambiar el color del repo activo repinta la fila entera.

La pestaña de la marca seleccionada se pinta igual que una de repo seleccionada (`REPO_TAB_SELECTED`). Sin seleccionar **no lleva contorno**, para no leerse como un repo más: el rombo y el nombre van en la tinta de la barra, y bajo el cursor se levanta una capa de esa tinta al 16 %, la misma de los botones de ventana (`BRAND_TAB`).

El menú del clic derecho sobre una pestaña es la ruta y los ocho colores: quitar el repo es la × de la pestaña, y repetirlo en el menú no agregaba un camino, agregaba una lista más larga.

«Roles y partes» no se abre desde la aplicación: es `desktop/scripts/swatches.py`, que se corre aparte desde `desktop/` con `uv run python scripts/swatches.py <tema>`. Solo muestra: una grilla con cada `Role` en los ocho temas (muestra y hex, con el tema dado en negrita) y una fila por parte de `theme.py`, con una muestra «Aa» pintada como la pinta la parte y cada ranura con su rol, en el tema dado. Lo lee del código al abrirse; lo que cambia un color sigue siendo editar `theme.py`.

El **logo** es `BRAND_ICON`, el mismo SVG del que salen los íconos de las apps del repo ([19](19_imagenes.md)), leído de su `config.env` (`services/repo_logo.py`, [ADR-0058](../adr/0058-el-logo-del-repo-en-la-interfaz.md)). Un repo sin `BRAND_ICON` lleva la marca de Equipaggio (`assets/equipaggio.png`); uno cuyo `BRAND_ICON` no existe, no es SVG o Qt no lo lee muestra ⚠, con el error en el tooltip.

| Dónde | Lado |
|---|---|
| Pestaña del repo, a la izquierda del nombre | 18 px |
| Bienvenida del repo, sin pestañas de ejecución | 64 px |
| Tarjeta del repo en los avisos del seguro ([14](14_seguro_de_destructivos.md)) | 18 px |

El logo se recorta a lo que dibuja y llena el cuadrado por su lado largo: el margen transparente es del diseño del logo (el de vettore deja 4 de 64 unidades por lado para los íconos de app), y sin recortarlo ese logo y la marca de Equipaggio salían más chicos que los demás. Se rasteriza a 256 px, se recorta donde el alfa pasa de 8 y se escala con `SmoothTransformation` a la densidad del monitor. Se relee al guardar o recargar `config.env` en Configuración del repo; la pestaña lo recibe de su `TabPanel` por `logo_changed`.

**Ningún fondo es negro.** La marca sin seleccionar se apoya directamente en la barra de título, en `on_primary`, sin placa: su rombo se **pinta** con trazo de 2.2 px y el nombre va en negro de imprenta, que es lo que la sostiene sin una placa debajo. El casi negro `#0a0b10` sobrevive solo como tinta (`on_primary` y `on_error`), nunca como fondo. El contorno de la ventana sin foco es `outline_variant`.

Los tres botones de ventana se **pintan** —trazo de 1.6 px en `on_primary`—, no se escriben: como caracteres («─», «□», «✕») eran trazos de un píxel que se perdían contra el acento, y la negrita no engorda un carácter de dibujo de caja. El fondo del hover sale del mismo `on_primary` al 16 %, salvo el de cerrar, que es `error` con el glifo en `on_error`.

El campo del buscador tiene las medidas de un campo de «Configuración del repo»: contorno (`outline`), alto (24 px), radio, cuerpo de letra (13 px) y foco (`primary`). El fondo es otro: los campos (`FIELD`) van en `surface_container_highest` y el buscador (`SEARCH_FIELD`), que está en la fila del menú, en `secondary_container`, el color del repo. El contorno de un campo vacío de «Configuración del repo» (`FIELD_EMPTY`) va en `on_surface_variant`, más claro. Los campos de «Parámetros» miden lo mismo. La flecha de una lista cerrada la dibuja `Style`. La lista abierta tiene el ancho del campo y cae alineada bajo él, con el texto de cada entrada a la misma x que el del campo; una entrada más larga que el campo se corta con «…».

Los menús desplegados de la barra y la lista del buscador van en `surface_container_low` —por debajo de la fila de la que cuelgan, para que el popup se recorte contra ella—, con contorno `outline`, el ítem bajo el cursor en la capa de estado de `on_surface` con el nombre en el acento del repo, y el título del menú abierto en la barra del mismo `surface_container_low` que el popup, para que se lean como una sola pieza. En Ver, la palomita de cada casilla va a 13 px del borde y el texto a 33, en vez de los 5 y 41 que Qt pone por defecto.

Con la pestaña de la marca seleccionada no hay repo de quién tomar el tono: la ventana se pinta con `neutral`, el tema inicial de `brand/tokens/`, que no se elige, con el acento y las dos bandas en gris (`palettes.NEUTRAL`): la barra de título, que es el acento, no se confunde con la de un repo azul.

## 3. Encontrar una acción

| Superficie | Qué hace |
|---|---|
| Barra de menú | El catálogo por grupo, a un recorrido de hover: los botones del repo en su pestaña y los de la máquina en la de la marca ([§1](#1-tres-niveles)). Un clic **abre** la pestaña |
| Buscador | Filtra sobre las acciones de la pestaña activa y, en la de un repo, también sobre las de la máquina, con teclado (Ctrl+L lo enfoca; flechas, Enter, Ctrl+Enter). Cada fila trae su filete de favorita, la marca de nivel (`◈` compuesta, `◦` atómica), la de alcance (`⌂` es de la máquina) y un **▶** que corre de una |
| «Solo favoritos», en el menú Ver | Poda los menús. **No** poda el buscador: buscar es ir por algo puntual, y esconder justo lo que se busca sería un chiste cruel |

Los menús de acciones son los grupos del catálogo, en el orden en que `services/catalog.py` los declara, y dentro las acciones en ese mismo orden: el del uso real, de preparar a usar a mirar. Cada acción va por su nombre, sin el emoji; una destructiva lleva `⚠` al final. Una favorita se marca con el filete de su fila en el buscador o con la estrella del pie, junto a Ejecutar ([§5](#5-la-columna-derecha)).

**Un nombre lleva artículo solo si nombra una cosa única.** Vale para botones, rótulos de opciones y títulos de sección:

| Caso | Artículo | Ejemplos |
|---|---|---|
| Al principio | Nunca | «Estado de runners», no «El estado de runners» |
| Lo que sigue al verbo | No | «Borrar distro», «Subir artefacto al VPS» |
| Tras una preposición, un tipo de cosa | No | «Máquinas de runners», «Estado de runners», «Distro de pruebas» |
| Tras una preposición, una cosa única | Sí: «del», «al», «de la», «a la», «desde la» | «Ver log del emulador», «Control del servicio», «Otorgar permisos al rol», «Restaurar desde la copia» |
| Con «todo», «cada» o «ambos» | Como suena natural | «Levantar todo el entorno», «Toda la red» |

**Este equipo se nombra «local» o «este equipo»**, nunca «esta PC» ni «esta máquina» ([ADR-0132](../adr/0132-este-equipo-se-nombra-local-o-este-equipo.md)). Vale para todo texto de la interfaz: botones, opciones, secciones, tooltips y lo que dicen las tareas.

| Caso | Cómo | Ejemplos |
|---|---|---|
| Tiene un opuesto remoto: el VPS, origin, una máquina por SSH | El adjetivo «local» | «Linux local», «Runners de Linux local», «Distro local», «Borrar clave local», «Commits locales que se pierden», «la base local» |
| No tiene opuesto, o es el nivel frente al repo | «este equipo», «del equipo» | «Configuración del equipo», «Del equipo, no del repo», «RAM de este equipo», «Solo este equipo» |
| Lo que corre algo para Consola, sea este equipo u otro | «máquina» | «Máquinas de runners», «la máquina de Linux», el VPS |

- La IP pública es «IP pública de este equipo»: «IP local» se lee como la de la red interna.
- «PC» no se usa: es «la PC» en América y «el PC» en España.
- Los nombres del código (`scope='machine'`, `is_machine_wide`, la sección `maquina`) no cambian; los textos sí.

**Un job se muestra por su clave**, `server` o `packages-mobile`, en todos los idiomas: es parte del código, como el nombre de una rama, y es como lo nombra GitHub (`repositorio.md` de canone, «CI»). Vale para todo lo que lo nombra: las casillas de «Jobs propios», el avance y el tooltip de los runners de la barra de estado y lo que dicen las tareas en la consola ([ADR-0152](../adr/0152-un-job-se-muestra-por-su-clave.md)).

- Sin el workflow a mano, en los repos de la cuenta que no son el abierto, la clave sale de su variable `RUNNER_` (`canone.job_name`).
- La variable se nombra solo cuando el texto habla de ella: que falta en GitHub, que no vale un runs-on de canone o que no es de ningún job.

Después va **Ver**, que tiene «Solo favoritos», una casilla por sección de la columna derecha y, tras un separador, una por sección de la izquierda y, tras un separador, una opción por idioma ([04](04_conceptos_transversales.md) §10), sin submenú ni encabezado: todas son preferencias de la aplicación, no del repo.

Dentro de un menú **no hay encabezados de sección**: los tramos se cortan con rayas. Una raya sale de `Capability.cut` —el catálogo declara que ese botón abre un tramo— o de ser el primer destructivo del grupo, que va siempre al fondo detrás de una raya sin que nadie lo declare ([ADR-0043](../adr/0043-un-menu-sin-secciones.md)). Un menú que se quedó sin acciones aplicables desaparece de la barra, y cada raya se dibuja solo si quedó algo visible de los dos lados.

Abrir una pestaña no ejecuta nada. Ejecutar es apretar Ejecutar, o el ▶ del buscador, que corre con los parámetros guardados para ese botón en ese repo ([ADR-0032](../adr/0032-abrir-no-es-ejecutar.md)).

El ▶ solo aparece en lo que puede correr ya: `services/readiness.py` mira exactamente lo que esos parámetros guardados van a correr, así que un paso apagado no reclama sus claves.

El recuento se **pide**, no se hace en el acto: `windows/main_window.py::_refresh_readiness` arranca un temporizador de 200 ms y la pasada corre una sola vez cuando se detiene la ráfaga. Quien lo dispara es, entre otros, cada tecla de un campo de texto —del panel de parámetros y del de configuración—, y la pasada resuelve las 77 acciones contra el repo. Esa pasada comparte además un único recorrido del repo entre todas (`services/targets.py::one_scan`) en vez de recorrerlo una vez por acción; el recorrido se suelta al terminar, así que cada pasada sigue mirando el disco de nuevo.

## 4. La pestaña de ejecución

Las pestañas de ejecución son de carpeta, como las de repo en la barra de título: la activa se pinta del fondo de la cabecera «CONSOLA», llega hasta la línea de abajo de la barra y la tapa, así que se abre hacia la consola y la columna derecha, que se leen como su contenido. Lleva el nombre en negrita. Las demás llevan contorno, que el hover sube de 110 a 200 de alfa ([§2](#2-el-color-del-repo)). Llevan el nombre de la acción, sin el emoji.

Cada una tiene el ancho de su nombre. Si no caben todas, se ocultan las que no caben y al final aparece «N más», del tamaño de los nombres, con ◂ y ▸, más grandes, que traen la anterior o la siguiente; la rueda del mouse sobre la barra hace lo mismo, y al ensanchar la ventana vuelven las que ya caben. Activar una pestaña oculta la trae a la vista (`TabPanel._fit_tabs`). Las pestañas van en una caja sin ancho mínimo, así que nunca impiden achicar la ventana.

Una pestaña se abre aunque sus parámetros no se puedan leer: la consola dice por qué, y elegir otra vez la acción en el menú lo vuelve a intentar (`TabPanel._add_params`). Un archivo del repo que desaparece mientras se lee, como con un build o un cambio de rama, se mira hasta cinco veces antes de fallar (`targets._look`).

`TabView` tiene la consola y, si la capacidad lo declara, una segunda vista: el navegador embebido (`view='web'`), que ocupa el lugar de la consola, o el explorador de base (`view='db'`) o el registro del VPS (`view='journal'`) o las convenciones de canone (`view='conventions'`, §10) o lo que el repo sigue de ellas (`view='compliance'`, §10), en su propia sección debajo. La del registro lleva sus filtros en la cabecera ([15 §8](15_vps_y_despliegue.md)); se crea con la primera corrida y al terminar la tarea queda con lo leído. Junto a él la consola toma un cuarto del alto, hasta que se mueve la barra. La cabecera de la vista muestra la URL que publicó la tarea con su estado ([ADR-0008](../adr/0008-un-launcher-entrega-un-endpoint.md)).

La pestaña **«Configuración del repo»** no es del catálogo: la abren Guardar e importar en esa sección, sin traerla al frente (el formulario no se mueve), y guarda lo que hicieron. No tiene parámetros; mostrándola, la sección Configuración enseña el archivo entero, sin filtrar. No se reabre al arrancar (`TabPanel._open_config_tab`).

El clic derecho o la tecla de menú sobre una pestaña abre «Cerrar», «Cerrar las demás» y «Cerrar todas»; sobre la barra, fuera de las pestañas, solo «Cerrar todas» (`TabPanel._show_tab_menu`). Las dos que cierran varias dejan abiertas las que tienen una tarea corriendo, y entonces lo dicen en su texto («Cerrar todas las que no corren»): la × de una pestaña la detiene, pero cerrar varias de una vez no corta un emulador o un despliegue sin verlo. Cerrar una pestaña mientras su panel todavía consulta un catálogo (las imágenes del SDK, los AVD, el estado de los runners) no cierra Consola: la consulta sigue hasta terminar fuera del panel (`params_panel._keep`).

Las pestañas se reordenan arrastrando (`widgets/reorderable_tab.py`) y **se reabren al arrancar**, con la que estaba activa al cerrar al frente (`TabPanel._restore_tabs`): qué botones quedaron a mano es una decisión sobre ese repo, y va a su `params.json` ([ADR-0033](../adr/0033-que-es-de-la-app-y-que-del-repo.md)). Reabrirlas no corre nada.

## 5. La columna derecha

Un acordeón de seis secciones («Acción», «Seguridad», «Parámetros», «Deducido», «Configuración del repo», «Configuración del equipo»), no pestañas: se leen juntas —un bloqueo de Parámetros puede decir «faltan claves» y la respuesta está en Configuración, debajo—.

El ancho mínimo de la columna es el que piden sus secciones (`_ColumnScroll.minimumSizeHint`, que suma la barra de desplazamiento): el divisor no la deja más angosta que sus campos, así que ninguno sale cortado, ni al abrir la ventana ni al arrastrar. El ancho que se le da con el divisor se guarda y es el de la próxima sesión (`services/layout_store.py`).

| Sección | Qué muestra |
|---|---|
| Acción | La ficha de la acción abierta: su descripción, el detalle y los pasos (ver «Qué dice cada texto de una acción», abajo) |
| Seguridad | Los seis interruptores del seguro del repo ([14](14_seguro_de_destructivos.md)) |
| Parámetros | Los ejes y los pasos de la acción abierta. Una opción con un solo valor no sale aquí, sino en Deducido |
| Deducido | Lo que la acción va a usar sin que se elija, en bloques que se ocultan vacíos (`ParamsPanel.deduced`): lo que hará al correr con lo marcado ahora («Al ejecutar», `Capability.plan`), como qué le pasa a cada máquina de runners, lo que instala («Paquetes») y las opciones de un solo valor («Fijas»). Una clave vacía que corre con su valor por defecto no sale aquí: su campo lo muestra como marca de agua. Solo informa: no se edita nada |
| Configuración del repo | `.consola/config.env` del repo, **filtrado** a lo que la acción puede llegar a mirar con lo que está marcado ahora. Sin las claves de máquina |
| Configuración del equipo | Las claves `scope='machine'` filtradas con la misma regla que Configuración del repo (`MachinePanel.filter_for`): las que la acción puede llegar a mirar con lo que está marcado ahora. En «Máquinas de runners», las de las máquinas elegidas en «Linux» y «Windows» (`requires_env` y `uses_env` de cada eje), más «Carpeta de canone». Sin pestaña abierta, todas. Van bajo el título de su grupo, que se oculta si no le queda ninguna («General», «Runner de Linux», «Runner de Windows»), con Recargar y Guardar (`widgets/machine_panel.py`): el único lugar donde se editan. Un campo vacío muestra como marca de agua el `default` de la clave, como en Configuración del repo. Empieza oculta: se muestra desde el menú Ver. Abierta, se le reserva el alto de las filas que muestra |

### Qué dice cada texto de una acción

Cada acción se explica en tres textos, y cada uno dice algo distinto ([ADR-0130](../adr/0130-el-tooltip-de-una-accion-es-su-descripcion.md)). Se escriben al crear el botón y se cambian juntos cuando cambia lo que hace (`tests/test_command_docs.py`).

| Texto | Dónde se ve | Qué dice | Cómo se escribe |
| :--- | :--- | :--- | :--- |
| Descripción (`Capability.description`) | El tooltip del menú y del buscador, y la primera línea de «Acción» | Qué deja hecho la acción, para elegir cuál abrir | Una oración, con verbo en presente al principio y punto al final, de 100 caracteres a lo sumo. Dice el qué, no el cómo. Nunca dice algo que el detalle o los pasos contradigan |
| Detalle (`CommandDoc.details`) | «Acción», bajo la descripción | Lo que hay que saber antes de correrla y la descripción no dice: el ámbito, qué reemplaza o borra, de dónde saca los datos, qué hace cada casilla que cambia el resultado, qué no toca | Sin repetir la descripción. Puede faltar |
| Pasos (`CommandDoc.steps`) | «Acción», bajo «Pasos» | El rastro exacto de la corrida, en su orden: una operación por línea y una línea por rama que toma el código. Leída de arriba abajo, alcanza para ver si falta, sobra o está fuera de orden un paso | Toda acción visible los tiene |

El tooltip lleva solo la descripción. El nombre ya se ve en el ítem, el nivel y el alcance tienen su marca en el buscador, y un clic en un menú siempre abre. Solo se agrega lo que el ítem no muestra: en el menú, «Del equipo, no del repo.» si lo es, porque el menú no tiene esa marca; en el buscador, «Clic en el filete: favorita.», porque el filete no lo dice. El nivel y el alcance tienen su propio tooltip en la marca.

Dos nombres no difieren solo por un sinónimo: «Compilar app Flutter» y «Compilar SPA», no «Construir SPA».

La columna no tiene cabecera propia: empieza por la primera sección visible. La cabecera de cada sección se ve siempre, esté abierta o cerrada. Toda la columna va en un solo scroll (`TabPanel.right_scroll`): una sección abierta se ve entera, con el alto que pide su contenido, y las largas se recorren bajando la columna; ninguna sección tiene barra propia ni barra para arrastrar su alto. El pie con Recargar y Guardar de las dos configuraciones se ve al final de su sección. Los dos se habilitan juntos, solo mientras algún campo difiere de lo guardado, y se deshabilitan al guardar, al recargar o al volver a escribir lo que había (`EnvPanel._sync_buttons`, `MachinePanel._sync_buttons`); Guardar de «Configuración del repo» sigue deshabilitado, además, mientras el archivo no se lee o el repo no declara sus campos. Qué secciones se ocultan es preferencia global de la aplicación, no del repo: se elige en el menú Ver o con el clic derecho sobre la cabecera de una sección. Mientras no hay nada guardado, la única oculta es «Configuración del equipo» (`section_visibility.HIDDEN_BY_DEFAULT`). La pestaña de la marca no tiene «Seguridad» ni «Configuración del repo».

Qué secciones quedan abiertas o plegadas también se guarda, en las dos columnas, como preferencia global (`services/layout_store.py`): se guarda solo lo que el usuario abre o pliega. Sin nada guardado, «Acción» y «Seguridad» empiezan plegadas y las demás, abiertas. Parámetros se abre igual con cada acción, y el explorador, con «Explorar base».

Ninguna columna deja un espacio vacío debajo de sus cabeceras. En la derecha, lo que sobra del alto va justo debajo de la última sección abierta, que tiene el mismo fondo, y las plegadas que siguen bajan al fondo de la columna: plegar la de abajo la lleva hacia abajo y deja más alta a la última abierta (`TabPanel._fit_column`). En la izquierda, las abiertas se reparten todo el alto. En las dos, la única sección abierta no se pliega: su clic, Espacio o Enter no hace nada (`AccordionSection.may_fold`). Si quedan todas plegadas sin un clic —porque Ver oculta la única abierta o porque así se guardaron—, se abre la última visible, sin guardarlo.


En todo campo —de texto, de varias líneas o una lista, cerrada o con búsqueda— el texto y la marca de agua empiezan a 8 px del borde izquierdo (`Metrics.FIELD_PADDING`), y en una lista, cerrada o con búsqueda, la punta derecha del chevron queda a 8 px del borde derecho. Lo pone `Style` para los campos de texto y las listas, y `GrowField` para los de varias líneas: ningún widget fija sus márgenes de texto.

En Parámetros, un campo de texto o una lista va a la derecha de su rótulo, como en Configuración del repo: la columna de rótulos tiene el ancho de la de Configuración (`EnvPanel.label_width`) y los dos cuerpos tienen los mismos márgenes, así que los campos de las dos secciones empiezan en la misma x y tienen el mismo ancho. Un rótulo más largo que la columna se parte en dos líneas. Las casillas (componentes, pasos, opciones) siguen en columna bajo su título, y los campos de texto van al final, debajo de ellas: «Otra IP» de Cloudflare queda bajo la opción que la pide. Las listas largas van arriba. En los campos de texto y en las listas con búsqueda de la columna derecha, lo que no cabe en el ancho es el final: vuelven al comienzo al llenarse, al salir de ellos y al cambiar el ancho (`widgets/line_field.py`).

**Un grupo de opciones se titula con el título de sección, nunca con un rótulo.** Cada eje de opciones que no es una casilla va en una sección propia, con su nombre como título gris en mayúsculas, el mismo de «Opciones» (`_SectionLabel`): «LINUX» y «WINDOWS» en «Máquinas de runners», «GPU» en «Abrir emulador». El nombre del eje no se dibuja como un rótulo blanco en minúsculas encima de sus opciones, porque se lee como otro tipo de encabezado. «Opciones» queda solo para las casillas sueltas, y no aparece si el botón no tiene ninguna. Van ahí también las que dependen de un eje, como «Reiniciar WSL» de «LINUX»: bajo las opciones de ese eje, que se dibujan igual, se leerían como otra máquina más.

**Cuándo un control se deshabilita, se oculta o pasa a Deducido.** Según quién puede cambiar lo que lo deja sin efecto ([ADR-0131](../adr/0131-un-control-que-depende-de-otro-del-panel-se-deshabilita.md)):

| Caso | Qué pasa | Ejemplos |
| :--- | :--- | :--- |
| Depende de otro control **del mismo panel** | Se deshabilita y queda a la vista. Su tooltip dice de qué depende: «Solo con «…».» | Las opciones de un paso (`AxisDef.needs_step`), sean casillas, opciones, listas o campos: «Sube», «Ignorar cambios sin commitear» e «Ignorar commits sin empujar» siguen a «Crear tag»; las listas de la cámara a «Sacar capturas» y «Destinos» a «Revelar capturas», en «Capturar y publicar». Los pasos de otro ámbito (`Step.scopes`): «Borrar tablas» con «Remoto». Lo que lee una opción (`AxisDef.needs_option`): «Otra IP» sigue a «Otra», y «Reemplazar los que ya tienen valor», a un secreto marcado en «Secretos»; «Runners de Linux local», a «Linux local», y las casillas de preparar, a «Preparar», en «Distro de pruebas». Un valor que va con otras opciones, según la fuente (`AxisDef.value_needs`): una función de «Construir ejecutable a medida» sigue a los sistemas que la ofrecen, con el tooltip «Solo con «Windows».», y los jobs de «Gestionar jobs», a la acción que los admite. En una lista desplegable, el valor no se ofrece: «Log» muestra solo los del AVD marcado. Una casilla que depende de las demás opciones (`AxisDef.enabled_if`): «Reiniciar WSL» con «Linux local» |
| Lo frena algo de fuera que no se elige aquí | Se deshabilita, con el motivo en el tooltip | Lo que la fuente consultada dice que no se puede cambiar (`AxisDef.marks`): el job de «Jobs propios» que no puede ir al runner propio porque el repo es público o su sistema no tiene máquina. El job existe y se ve dónde corre. La acción «Restaurar desde la copia» de «Distro de pruebas» sin la copia, con dónde la buscó. Lo que comprueba `AxisDef.enabled_if` fuera del panel: «Borrar distro de runners» si no existe |
| No aplica y desde aquí no se puede hacer que aplique | Se oculta | Lo que el repo no tiene (`requires_repo`, [ADR-0007](../adr/0007-lo-inaplicable-desaparece.md)). Los pasos del otro ámbito cuando el ámbito tiene un solo valor. Un valor que el repo no tiene (`AxisDef.value_requires`): «Remoto» de «Levantar backend» en un repo de canone, que corre solo contra la base local, y el ámbito, con un valor, pasa a «Deducido». Lo que no es de la pestaña activa. |
| Tiene un solo valor | Pasa a «Deducido» | El único destino, la única app |

Una casilla deshabilitada por otro control se ve **desmarcada**, porque una deshabilitada y marcada se lee «siempre»: es lo que dibuja un paso obligatorio (`Step.optional=False`, «Siempre corre.»). Guarda lo que tenía y lo recupera al volver a habilitarse, y eso es lo que se guarda (`ParamsPanel._hold`); una lista de casillas, igual, casilla por casilla. Un eje exclusivo deshabilitado queda en gris con su marca, porque no tiene una forma de no elegir. Un campo y una lista larga deshabilitados conservan lo que tienen. La función no recibe lo deshabilitado: una casilla llega desmarcada, un campo o una lista larga, vacíos, y un paso no corre (`ParamsPanel.payload`, `active_steps`). Ejecutar tampoco pide nada de lo deshabilitado: no dice «selecciona» ni «no hay» por una lista que no corre. Todo se recalcula con cada cambio del panel (`ParamsPanel._sync_needs`).

Quedan fuera de la regla dos casos que no son controles de la corrida. La configuración del repo y la de la máquina se filtran a lo que la acción puede mirar con lo marcado (§5, tabla): son claves que se editan, y en gris parecerían bloqueadas. Y en las listas en cascada, una entrada que no existe para lo elegido arriba no se muestra (`AxisDef.facet_values`): no es una opción apagada, es una combinación que no existe.

**El título de una lista de casillas las marca o las desmarca.** El título de cada eje de casillas, sin casilla propia, es clicable cuando el eje tiene dos o más y alguna habilitada (`params_panel._GroupTitle`): un clic marca todas las habilitadas, o las desmarca si ya estaban todas. Una casilla deshabilitada no cuenta ni cambia. Bajo el cursor, el título pasa del gris al color de `Highlight`, como el ítem de un menú, y el cursor es la mano; no se subraya. Con menos de dos casillas, o ninguna habilitada, es un título común.

**Una clave que es un archivo lo carga desde su campo** ([ADR-0162](../adr/0162-los-datos-de-play-salen-de-sus-certificados-al-cargar-las-credenciales.md)). El campo lleva adentro, a la derecha, una carpeta que abre el diálogo de archivos (`widgets/load_row.py`): a un lado haría ese campo más corto que los demás. El de un archivo en base64 no se escribe: dice «falta», «cargado» o «no se puede leer», Enter o Espacio eligen un archivo y Supr lo quita. El de un JSON, como «Cuenta de Firebase», también se puede escribir. «Certificados de Play» tiene una fila por app de Android del repo (`play.apps`: las carpetas `mobile*` con un `applicationId` en su Gradle) y cada una carga el suyo: muestra el comienzo de su huella, y su tooltip las tres, para compararlas con las de Play, porque el certificado no dice de qué app es. Un zip que no es de certificados, o que ya es el de otra app, no se toma, y el motivo sale en la pestaña «Configuración del repo». Como todo campo, se escribe con Guardar. «Firma de Android» se ve solo en un repo con apps de Android.

**Un default se pone como texto de ayuda de Qt (`setPlaceholderText`), nunca escrito en el campo.** El campo queda vacío, y Qt muestra el texto de ayuda como marca de agua en el color de `PlaceholderText`, que el tema hace tenue: no hay que pintarlo aparte. Vacío, corre con ese default; lo escrito lo reemplaza. Así lo hacen las claves de configuración (`EnvRow`, con el `default` de la clave o el que calcula el formulario), los campos de Parámetros (`ParamsPanel._build_fields`, con `values[0]` del eje, y `Capability._axis_value` le da ese default a la función si el campo está vacío) y el default que sigue a otra opción (`AxisDef.default_from`). Un default guardado de cuando se escribía en el campo vuelve a ser marca de agua al abrir la acción.

**La marca de agua es el valor que queda con el campo vacío, escrito como se escribiría en el campo.** Nunca una frase que lo describa ni la regla con que se calcula: «Memoria de WSL» muestra `16G`, no «la mitad de la RAM». Si el valor depende de este equipo o del repo, se calcula donde se muestra el campo: `MachinePanel.refresh_defaults` pone la mitad de la RAM de este equipo en «Memoria de WSL» y la carpeta real de la distro en «Carpeta de la distro»; `EnvPanel._refresh_defaults` resuelve los del repo, como `DB_USER`, que sale del nombre de la carpeta, `DOMAIN`, de `CF_DOMAIN_NAME`, o las carpetas de los builds, donde deja el build el framework de las apps del repo. Si depende de otra opción, la sigue: «Nombre del archivo» de «Construir ejecutable a medida» lleva `.exe` solo con Windows (`AxisDef.default_from`), y en un repo con apps de Flutter y de Flet, las carpetas de los builds siguen a la app elegida en la acción abierta (`EnvPanel.set_apps`). Si depende de otra máquina, se toma lo que ya preguntó la barra de estado: «Memoria de Valkey» muestra el `VALKEY_PERCENT` de la RAM del VPS que leyó la barra, como `512mb` (`EnvPanel.set_vps_memory`, que le pasa `MainWindow` desde `WorkspaceStatusBar.vps_memory`). Mientras no se sabe, o si no es un solo valor, la marca de agua queda vacía. Lo que explica el campo va en su rótulo o en su tooltip.

**Las opciones de un eje son exclusivas.** Se marca una sola, y marcar otra desmarca la anterior. Por eso un eje exclusivo siempre tiene una marcada, salvo que no elegir sea una elección (`AxisDef.allow_empty`): ahí un clic en la marcada la desmarca, en vez de agregar una opción «Ninguna».

**No elegir nada depende del control.** En casillas, exclusivas o no, ninguna marcada es ninguna: no hay una casilla «Ninguna», que solo serviría para apagar las otras. Una lista desplegable no se desmarca, así que no elegir es su primera entrada, con el nombre de lo que pasa (`AxisDef.labels[""]`, como «Ninguno» del emulador, o «automático» si el eje no dice otro), y la función recibe vacío. Donde no elegir no vale, la casilla marcada no se desmarca y la lista no tiene esa entrada.

Una opción se muestra por lo que significa para quien elige, nunca solo por su clave: un job es «Pruebas del servidor» y no `RUNNER_SERVER`, y un destino es «GitHub, Linux» y no `"ubuntu-latest"`. La clave va en el tooltip, o detrás del nombre si hace falta para reconocerla, como los rótulos de Configuración del repo, que dicen «IP del servidor» y no `VPS_IP`.

El pie con **Limpiar · ⟳ · ☆ · Simulacro · Ejecutar** vive fuera del acordeón, fijo al fondo: el botón no se pliega con su sección ni hay que bajar hasta él. ⟳ «Actualizar», un ícono sin texto como la estrella, aparece en las acciones que consultan algo y vuelve a preguntar todo sin usar la caché (§6). Un clic atenúa ⟳ y las listas que pregunta hasta que llega la respuesta (`widgets/dimmer.py`). La estrella marca o desmarca como favorita la acción abierta, y se pone al día cuando se marca desde el buscador. «Simulacro» aparece en las acciones que lo declaran (`Capability.dry_run`) y corre esa vez en simulacro, sin tocar lo guardado; es la única forma de pedirlo ([ADR-0100](../adr/0100-el-simulacro-es-solo-el-boton-simulacro.md)).

## 6. Cuándo se relee lo consultado

Los ejes que salen de preguntarle al SDK, al VPS o a GitHub se releen **cada vez que se muestran**: al abrir o volver a la pestaña de la acción, y al volver a su repo o a la marca, la acción que quedó abierta (`reload_catalogs`, `TabPanel.reload_active`). Lo que es estado —las imágenes instaladas, los AVD, los emuladores vivos, los servicios del VPS, los jobs de GitHub, lo que la cámara sabe capturar— se pregunta siempre; solo los dos catálogos del SDK salen de la caché ([13](13_configuracion_y_persistencia.md) §8, [ADR-0121](../adr/0121-el-estado-se-pregunta-cada-vez-y-solo-se-cachea-el-catalogo.md)).

Mientras la consulta corre, el panel sigue mostrando la última respuesta y Ejecutar sigue habilitado. Solo la primera vez, sin respuesta todavía, las listas están vacías y Ejecutar dice «leyendo el catálogo…». Una consulta pedida mientras otra corre se hace al terminar esa, no se pierde.

El camino forzado, que tampoco usa la caché del SDK, lo usan ⟳ «Actualizar» del pie, el botón Recargar de Configuración, que solo se habilita con cambios sin guardar (§5) y que además puede haber cambiado **a qué VPS** se pregunta, y el final de una tarea del mismo grupo.

## 7. Cuando un eje queda vacío

Un eje descubierto sin valores no es «olvidaste elegir»: es que el repo —o la máquina, o el VPS— no tiene eso. El panel lo dice con esas palabras («no hay AVD en este equipo», «no hay servicio en este VPS») y el botón se bloquea con ese motivo, salvo que el eje admita estar vacío.

Un eje consultado cuya fuente falla —el SDK, el VPS, la cámara o GitHub— no se dibuja vacío: el panel muestra lo que dijo la fuente en su lugar (`AxisDef.query_error`) y el botón se bloquea con ese mensaje.

## 8. La barra de estado

Una sola, de borde a borde, fuera de los `TabPanel` ([ADR-0129](../adr/0129-la-barra-va-de-los-candados-a-las-herramientas-los-runners-y-el-vps.md)). Va de lo del repo, a la izquierda, a lo de este equipo, al final: los candados | las herramientas | los runners ⟷ el VPS, sus puertos, su RAM y sus discos. A la izquierda, lo del repo activo: sus candados, uno por objetivo del seguro; cada candado es un botón que protege o desprotege ese objetivo. Los candados van a la misma distancia que los indicadores de herramientas: 10 px más 3 px de margen a cada lado (`_PadlockChip` es un `_TextButton`). Tras los candados y una raya que solo se ve si están los candados, las herramientas de este equipo que usan los botones de la pestaña activa: los del repo en la pestaña de un repo y los de la máquina en la de la marca. Cada botón las declara en `Capability.tools`, y la barra muestra la unión (`MainWindow._tools_of`, `WorkspaceStatusBar.show_tools`). Van en el orden de `toolstatus.KEYS`, de lo general a lo particular y cada una antes de las que la necesitan: Git, GitHub CLI, Python, pnpm, SSH, PostgreSQL, WSL (solo en Windows), Java, SDK Android y Flutter. Cada una mira el disco: verde si el binario está, apagado si no. Al entrar a una pestaña, cada herramienta que muestra y que está en el disco se corre una vez en segundo plano (`git --version`, `ssh -V`, `pg_dump --version`, `java -version`, `sdkmanager --version`, que corre sobre Java, `flutter --version`…; `toolstatus.ToolCheck`), y queda verde si contestó o rojo si no, con su primera línea en el tooltip; solo se anuncia al lector la que falla. No se repite al volver a la pestaña: la respuesta vale mientras la ruta sea la misma. El clic en un indicador la vuelve a correr y anuncia el resultado. Lo pide `main.py` (`MainWindow(check_tools=True)`), así que las pruebas no las corren. No corre `flutter doctor`, que falla por lo que les falta a otras herramientas. A la derecha, el VPS del repo activo, no este equipo (en la pestaña de la marca, este equipo; ver más abajo): un rótulo con su estado mientras no hay cifras y, si contesta, su RAM libre y total y, tras otra raya, el espacio libre y total de cada uno de sus discos, con el nombre de su dispositivo (los de `/dev/` salvo los `loop` y `/boot`, sin sistemas de archivos virtuales) cada uno con su nombre y dos puntos, como «RAM: ▕████░░░░▏ 1.9 libres de 3.8 GB» y «vda1: ▕████░░░░▏ 19.6 libres de 39.2 GB», donde una barrita del color del texto muestra la parte usada: con un decimal y punto en cualquier idioma, en GB, o las dos cifras en TB desde un total de 1000 GB, y en color de aviso la RAM con menos de un 15 % libre y el disco con menos de un 10 %. El tooltip de un disco lleva un dato por línea: su nombre, el sistema de archivos, dónde está montado, el total, y lo usado y lo libre, cada uno con su porcentaje; el de la RAM, lo mismo sin sistema de archivos ni montaje. Los discos no fijan el ancho mínimo de la ventana: los que no caben a la derecha se ocultan y vuelven al ensancharla.

Antes de los candados, y solo cuando falló, «Falló el respaldo: <repo>», en rojo y en todas las pestañas: es de los respaldos que Consola pide sola ([ADR-0165](../adr/0165-consola-abierta-respalda-una-vez-al-dia-y-restaura-en-el-vps.md)). Un clic abre «Respaldos del VPS» de ese repo con el registro, y se va cuando ese repo se respalda. No se oculta.

Cuando la barra no cabe entera, se oculta primero lo que menos dice mientras se trabaja en el repo, sin importar dónde esté: primero las herramientas, todas a la vez, con su raya; después los puertos del VPS; después los candados, con la raya que los separa de los runners. Los runners, los minutos, la RAM y los discos quedan, y al final se ocultan los discos que no caben. Ni las herramientas, ni los puertos, ni los candados fijan el ancho mínimo de la ventana, y vuelven al ensancharla (`WorkspaceStatusBar._fit`, [ADR-0123](../adr/0123-al-angostar-la-barra-se-ocultan-primero-las-herramientas-y-despues-los-candados.md)).

Tras las herramientas (o los candados, si no hay herramientas) y una raya, dónde corren los jobs del repo activo ([ADR-0120](../adr/0120-la-barra-de-estado-dice-donde-corren-los-jobs-del-repo.md)): un botón por sistema con jobs, Linux y Windows, que cuenta los jobs de ese sistema cuyo `RUNNER_<JOB>` pide el runner propio (`services/runner_status.py`).

| Botón | Cuándo | LED |
| :--- | :--- | :--- |
| «Linux: SSH 3/5», «Windows: Local 2/2» | Algún job del sistema va al runner propio. «SSH» o «Local» sale de «Máquinas de runners»; los números se ven aunque vayan todos | Lo que GitHub dice del runner del repo con la etiqueta del sistema: pulsa mientras corre un job, encendido si está conectado y libre, rojo si está desconectado o el repo no tiene |
| «Linux: Sin máquina 3/5», en color de aviso | Hay jobs en el runner propio y el sistema no tiene máquina | Rojo |
| «Linux: SSH 9/9 · no responde» o «· runner detenido», en color de aviso | GitHub dice que el runner no está conectado, la máquina es por SSH y `ssh` no entra, o entra y el servicio del runner del repo no corre ([ADR-0126](../adr/0126-un-runner-desconectado-se-le-pregunta-a-su-maquina.md)). El tooltip da lo último que dijo `ssh`, o el estado del servicio con la RAM libre, la carga y los procesadores. Si la máquina responde y el servicio corre, el texto no cambia y el tooltip dice que el runner todavía no se conectó | Rojo |
| «Linux: GitHub» | Todos los jobs del sistema van a GitHub | Ninguno |
| «server 62 % · ~1 min», o «server · paso 4 de 9» | Un job del repo está corriendo, en cualquier runner; con más de uno, el primero y «(+N)» ([ADR-0125](../adr/0125-el-avance-de-un-job-sale-de-sus-corridas-anteriores-en-el-mismo-runner.md)). El porcentaje y lo que falta salen de la mediana de cada paso en las últimas 10 corridas exitosas del workflow con el mismo job en el mismo runner; sin ninguna, solo el paso. El tooltip da, por job, el runner, el paso, cuánto lleva y cuánto suele tardar, y si el paso ya tarda más de lo usual | Verde que pulsa |
| «Sin jobs» | Los runners contestaron y ningún job del repo corre, en ningún runner | Ninguno |
| «Jobs: error», en color de aviso | La consulta del avance falló; el tooltip da el motivo. Lo demás de los runners queda | Ninguno |
| «En cola: N», en color de aviso | Hay runs del repo esperando un runner en GitHub | Ninguno |
| «Actions: 4.80 libres de 12.00 USD» | Siempre: lo que queda del mes de lo que incluye el plan de la cuenta, en USD ([ADR-0124](../adr/0124-la-barra-dice-en-dolares-lo-que-queda-de-actions.md)). El tooltip da, todo en USD, lo incluido y lo que queda; lo que gastaron los repos privados y este repo, cada uno por sistema (Linux, Windows), o que este repo es público y no gasta lo incluido, y lo que hay a pagar, solo si hay algo. En color de aviso si no queda nada o hay algo a pagar | Ninguno |
| «Minutos sin respuesta», en color de aviso | La facturación de GitHub no contesta, como cuando el token de `gh` no tiene el permiso `user`; el tooltip dice el motivo y el comando que lo agrega | Ninguno |

El tooltip lleva la máquina, el nombre y el estado del runner, los jobs de cada lado, por su clave como en «Jobs propios» ([15](15_vps_y_despliegue.md#7-runners)) y, si el runner es de este equipo y no está conectado, el modo de sus runners, que explica por qué. Se pregunta con seis consultas a la API de GitHub, en un hilo —las variables, los runners y la cola del repo; la cuenta del token con su plan, sus repos con su visibilidad y el detalle de facturación del mes (`users/<login>/settings/billing/usage`)— ([ADR-0134](../adr/0134-lo-de-github-se-pregunta-cada-10-s-con-la-ventana-activa-sin-gastar-cuota.md)). Van por la red de la app con el token de `gh` (`api/github.py`), que se pide una vez por sesión: cada respuesta guarda su `ETag` y la consulta siguiente la manda en `If-None-Match`, así que lo que no cambió vuelve como 304 y no gasta cuota (comprobado el 2026-12-21: tres vueltas seguidas dejaron igual `resources.core.used` de `rate_limit`). Se pregunta al entrar al repo, al volver a la ventana, con un clic en cualquiera de esos botones, al terminar un botón del grupo Runners, 5 s después de terminar bien una acción que sube a GitHub, «Publicar versión» o «Force push» —los workflows que lanzan pueden dejar runs en «En cola», y GitHub tarda un momento en encolarlos (`Capability.starts_runs`, `TabPanel.RUNS_DELAY`)—, y cada 10 s mientras la ventana está activa (`runner_status.POLL_MS`, `WorkspaceStatusBar.poll_github`); no con la ventana minimizada o detrás de otra, ni mientras corre una consulta. Solo la primera vez, sin respuesta todavía, se lee «Consultando runners»; después la respuesta anterior queda hasta que llega la nueva. Si GitHub falla, «Runners sin respuesta» en color de aviso, con el motivo en el tooltip. Una máquina por SSH cuyo runner GitHub da por desconectado se vuelve a preguntar a lo sumo cada 60 s (`runner_status.CHECK_AGAIN`). Un repo cuyos workflows no leen ninguna variable `RUNNER_` y la pestaña de la marca no muestran nada.

El avance de los jobs se pregunta aparte, en otro hilo, tras cada respuesta de los runners (`services/job_progress.py`, `ProgressProbe`): los runs del repo en curso y los jobs de cada uno; y, por job, los últimos runs exitosos de su workflow, cuyos jobs se guardan en memoria por run porque no cambian. Cuando ya no corre ninguno pregunta los runners en el momento: el runner quedó libre y gastó minutos. Los runners y el avance son lo único de la barra que se pregunta solo.

| Rótulo | Cuándo | Tooltip |
| :--- | :--- | :--- |
| «Sin VPS» | La configuración del repo no tiene `VPS_IP` | Que le falta esa clave |
| «Consultando el VPS» | Mientras la consulta no contesta; si es el mismo VPS, quedan las cifras anteriores | `VPS_USER@VPS_IP` |
| Ninguno: solo los puertos, la RAM y los discos | El VPS contesta | El de cada cifra |
| «Puertos: 7/7», «· 2 sin usar», «· sin firewall» | El VPS contesta y `ss` también ([ADR-0133](../adr/0133-la-barra-dice-que-puertos-usa-el-vps-y-cuales-estan-abiertos.md)). Los puertos que se usan son los que deja entrar el firewall de canone según sus archivos, `/etc/nftables.conf` y `/etc/nftables.d/*.nft`, que se leen sin root; un VPS sin ellos usa los que el repo despliega: SSH, HTTP, HTTPS y HTTP/3, TURN si su `Settings` declara `turn_secret`, correo si declara `mail_secret`, y el túnel y el receptor del journal si es Equipaggio (`vps_ports.used`). Un puerto está abierto si algo escucha en él fuera del loopback. «7/7» son los abiertos de los que se usan; «sin usar», los que escuchan y no se usan, sin el cliente DHCP; «sin firewall», que el VPS no tiene el de canone o no corre (`systemctl is-active nftables`). Un rango del firewall, como los relés de Coturn, no se cuenta: se abre al usarse. En color de aviso si un puerto usado está cerrado, si algo escucha sin usarse o si no hay firewall. No sale en la pestaña de la marca | Cada puerto usado con lo que es y si está abierto, los rangos, cada uno abierto sin usar con si el firewall lo frena, y el cliente DHCP aparte |
| «VPS sin respuesta», en color de aviso | No se entra o no contesta en 30 s: no quedan cifras viejas | Lo último que dijo `ssh`, o la clave o la llave que falta |

Las cifras no se refrescan solas: se piden al entrar al repo y al hacer clic en el rótulo, los puertos, la RAM o un disco, que son botones con aspecto de texto: Tab los alcanza y Espacio los pulsa. Cada consulta es un `ssh` como `VPS_USER` con `VPS_KEY_NAME` que lee las dos líneas de `/proc/meminfo`, la tabla de `df`, los puertos que escuchan (`ss -Htuln`) y el estado y los archivos del firewall, todo sin root, y termina (`services/sysinfo.py`). Es el `ssh` de las tareas (`Remote.argv`): en Linux va por la conexión multiplexada que dejó abierta una tarea, sin login nuevo, y la que abre la aprovecha la tarea siguiente; en Windows, sin multiplexado, cada consulta es una conexión. Comprobado contra un sshd local en la distro Testing el 2026-12-11, con OpenSSH 10.0: la consulta termina igual si arranca el maestro con `ControlPersist`, y con el maestro vivo tarda 0.01 s en vez de 0.09 s. Guardar la configuración del repo consulta solo si ahora nombra otro VPS. Con la pestaña de la marca, la izquierda queda vacía y la derecha muestra lo mismo de **este equipo** (`WorkspaceStatusBar.set_local`, `Host.machine_sample`): en Windows, la RAM de `GlobalMemoryStatusEx` y cada unidad fija («C:», «D:»…, sin memorias USB, unidades de red ni CD) con su sistema de archivos; en Linux, `/proc/meminfo` y `df` leídos aquí, con el mismo filtro que en el VPS. La lectura no tiene rótulo mientras dura, porque tarda milisegundos; si no trae ni RAM ni discos, el rótulo dice «Sin datos de este equipo» en color de aviso. Se lee al entrar a la pestaña y al hacer clic, como el VPS, y el tooltip de la RAM dice «RAM de este equipo».

En Windows, después de la RAM de este equipo va su paginación sola: «Paginación: 21.4 libres de 23.3 GB» (`Sample.paging`, de `EnumPageFilesW`). Se lee y se muestra como la RAM. Va en color de aviso cuando a los programas les queda por pedir el 15 % o menos de la RAM más la paginación (`Sample.commit`), y el tooltip lo dice: Windows la reserva antes de usarla, así que se agota con una paginación que parece libre, y entonces se cierran programas.

El LED verde **pulsa** solo cuando algo está vivo ahora mismo; un hecho estático —una herramienta instalada— es el mismo verde sin animación. El pulso no se detiene, y la RAM y los discos del VPS, o de este equipo, se muestran siempre ([ADR-0119](../adr/0119-ver-no-detiene-las-animaciones-ni-oculta-la-ram-ni-los-discos.md)).

**Un clic en la barra se nota.** Mientras se pulsa un botón, su fondo toma el color de su texto al 24 % (`theme.PRESS_INK`). Lo que el clic vuelve a preguntar, los runners o las cifras del VPS o de este equipo, se atenúa hasta que llega la respuesta, y al menos 300 ms, porque este equipo contesta en milisegundos (`widgets/dimmer.py`). Lo que la barra pregunta sola no se atenúa.

## 9. El explorador de base

Árbol de esquemas y relaciones a la izquierda, y a la derecha Datos o Estructura. Corre sobre su propio `DbWorker`, así que una consulta lenta no congela el árbol; las páginas se piden al desplazar y entran cuando la respuesta llega. Detalle en [16](16_base_de_datos.md).

## 10. Las convenciones de canone

«Leer convenciones» es un botón de la máquina: está en la pestaña de la marca, y en el buscador de cualquier repo. Las convenciones rigen en todos los repos y las marcas son de este equipo, así que no depende de cuál está abierto. Lee canone de «Carpeta de canone» (`CANONE_DIR`), abre la sección «CONVENCIONES» debajo de la consola (`widgets/conventions_view.py`). De canone cambia solo lo que se edita o se mueve. Al volver a la pestaña se releen las páginas si alguna cambió.

| Parte | Qué hace |
|---|---|
| Árbol | Páginas, secciones y convenciones, con cuántas quedan por leer y cuántas hay. Abrir una sección pliega las demás. «●» es sin leer y «◆», releer |
| Filtros | Texto, objetivo, estado de lectura, dudosas, por discutir, parecidas a otra o seleccionadas, origen (propias, adoptadas o una fuente) y «Solo secciones con contrato». Se suman |
| Lectura | Una convención sola, con su texto. Un nombre en código es un enlace que filtra las que lo nombran; un enlace a otra página lleva a su sección |
| Fuente y relaciones | Debajo: lo que cambió desde que se leyó, el estándar, el contrato y la plantilla de la sección, los ADR que la nombran y el fragmento de la fuente que cita |
| «Leída» (Ctrl+M) | La marca y pasa a la siguiente; en una leída, quita la marca. «Sección leída» hace lo mismo con toda la sección. Alt+← y Alt+→ pasan de una a otra sin marcar |
| «Repositorios» | En lo que rodea a la convención: qué repos la siguen, a cuáles les falta y cuáles se apartan, con el último resultado de «Verificar repos abiertos» mientras Consola está abierta. Sin ninguno, un enlace lo corre |
| «Por leer, las más usadas primero» | En los filtros: lo que falta leer, con las secciones que rigen en más repos primero. Sin resultado todavía, verifica |
| Objetivo | Deja lo que canone manda leer para algo, como «FastAPI: Un servidor en FastAPI»: la página, las de su «Se lee con», las que toma toda pieza y su bloque de `stack.md`. Sale de las tablas «Aplicación» y «Páginas» de canone (`services/goals.py`) |
| «¿?» y «¡!» | «Dudosa» y «Por discutir»: marcas del lector, aparte de «Leída». Siguen puestas si el texto cambia, y el árbol las muestra con el mismo signo |
| «Parecidas, por sus palabras» | Debajo de la convención: hasta cinco de otras secciones que comparten sus palabras menos comunes, con un enlace a cada una y otro a verlas lado a lado. Compara palabras y se equivoca a veces. Dos que ya se enlazan no salen (`services/overlaps.py`) |
| «Comparar» | Dos secciones lado a lado (`widgets/compare_view.py`). Abre con la que más se le parece o con la misma sección de otra página, y cada lado se cambia con sus listas. «≈» marca lo que se parece a algo del otro lado |
| «Cambiar ▾» | «Editar…», «Mover…» y abrir la página en su línea, en VS Code, por su dirección `vscode://` |
| «Copiar» | Las de las casillas marcadas, o la que se lee, como Markdown con su página y su sección, sin la marca |

Se lee todo lo de una página menos «Cumplimiento»: cada viñeta, ítem numerado, tabla, estructura o párrafo es una convención, y los párrafos «Estándar:», «Contrato:», «Plantilla:» y «Página:» son notas de su sección (`services/conventions.py`).

**«Leída» es del lector y no de la convención** ([ADR-0144](../adr/0144-la-marca-leida-es-del-lector-y-se-guarda-fuera-de-canone.md)): una sin leer rige igual. Dónde se guarda y cómo se reconoce está en [13](13_configuracion_y_persistencia.md) §10.

### Cambiar una convención

«Editar…» abre su texto en Markdown, y «Mover…», su página, su sección y su lugar en ella ([ADR-0148](../adr/0148-una-convencion-se-cambia-desde-consola-y-el-commit-es-del-usuario.md)). Los dos diálogos comparten `dialogs/change_dialog.py`, y escribe `services/editing.py`:

- Cambia solo las líneas de esa convención. No escribe nada si el texto nuevo deja de ser una sola convención, si cambiaría otra, si es la única de su lista o si la página cambió desde que se leyó.
- Solo se mueve una viñeta. En otra página, sus enlaces se escriben de nuevo.
- Al guardar corre `verificar.py --canone`. Si pasa, el diálogo se cierra; si no, dice por qué y ofrece «Deshacer». El commit lo hace el usuario.
- Sus marcas pasan al texto nuevo.

### Qué repos las siguen

«Verificar repos abiertos» (`verify_repos`), también de la máquina, abre la sección «CUMPLIMIENTO» con una tabla ([ADR-0161](../adr/0161-el-mapa-de-repos-tiene-su-boton.md)): una fila por sección de canone y una columna por repo abierto, sin canone (`widgets/compliance_view.py`). Una sección se abre en sus convenciones, una por fila, en la misma tabla ([ADR-0146](../adr/0146-el-mapa-abre-cada-seccion-en-sus-convenciones.md)). El estado lo da `verificar.py --json` de canone (README de canone, «Verificación»); Consola no decide ninguno.

| Marca | Estado |
|---|---|
| ✓ | La sigue, en lo que se comprueba |
| ✕ | Le falta: hay un incumplimiento y ningún ADR lo explica |
| ≠ | Se aparta: lo dice un ADR aceptado del repo |
| (✕) | Le falta, según una revisión |
| (✓) | La sigue, según una revisión, y ninguna herramienta lo comprueba |
| ↻ | Por revisar de nuevo: cambió la convención o un archivo que se miró |
| ? | Le aplica y nadie la mira |
| Vacía | No aplica. Una sección que no aplica a ningún repo no tiene fila |

- **Cuándo verifica:** al correrlo, con una línea por repo en la consola, y al volver a la pestaña, con los repos abiertos en ese momento. Mientras corre queda el resultado anterior, y cada repo se actualiza al contestar. No corre por tiempo ni se guarda ([ADR-0145](../adr/0145-el-mapa-de-repos-lo-da-verificar-y-se-pregunta-al-mostrarlo.md)).
- **El número de una casilla** es de cuántas convenciones de la sección tienen esa marca, comprobadas o revisadas, y el nombre de la sección dice cuántas hay: «✓ 12» en una de 54 son 12 que sigue; la descripción dice cuántas las comprueba una herramienta y cuántas una revisión.
- **Una sección se abre** con un clic en su nombre, con Enter o con «Ver sus convenciones», y «← Secciones» vuelve.
- **Una casilla** dice debajo qué da su estado, con el ADR o el motivo de lo que quedó sin comprobar. «Leer» lleva a la sección o a la convención en la pestaña de «Leer convenciones», y la abre si falta.
- **El nombre de un repo** muestra todo lo que le falta, y «Copiar lo que falta» lo copia como Markdown.
- **«Revisar…»**, con una convención elegida, abre `dialogs/review_dialog.py`: si el repo la sigue, el archivo donde se ve, el fragmento y la nota. Se lo pasa a `revisar.py` de canone (`services/reviews.py`), que lo valida y lo guarda en `.canone/revisiones.json` del repo; lo que rechaza se muestra en el diálogo. Una IA registra lo suyo con el mismo script ([ADR-0147](../adr/0147-una-revision-se-registra-con-el-script-de-canone.md)).
- **Los filtros** dejan una página, o las secciones o convenciones que le faltan a algún repo, a tres o más, que nadie mira o que hay que revisar de nuevo.
- **Un repo que no se pudo verificar** se dice en la cabecera, con el motivo, y no muestra su resultado anterior.

«Verificar con canone», en un repo, abre la misma tabla con ese repo solo, en la sección «CUMPLIMIENTO», y se verifica otra vez al volver a la pestaña.

## 11. Accesibilidad

Lo que recibe un lector de pantalla, comprobado con UI Automation en Windows el 2026-11-19:

| Qué | Cómo |
|---|---|
| Widgets de Qt | Su propia interfaz accesible. Un botón que muestra un glifo (`×`, `▶`, `‹`, `☆`) lleva un `accessibleName` en palabras, y el `×` de una pestaña nombra la que cierra («Cerrar Configurar VPS», `_SubTabButton.rename`; «Cerrar <repo>» en `ProjectTab`). Los campos de varias líneas, que guardan un valor por línea (`EnvRow` y `ParamsPanel`), pasan el foco con Tab, como un `QLineEdit` (`setTabChangesFocus`); un campo lo toma de su etiqueta con `setBuddy` (`EnvRow`, `ParamsPanel._labeled`) o de su propósito (el buscador, el filtro del explorador, la búsqueda de la consola). La consola se llama «Consola», y el botón de borrar de un `QLineEdit` lleva texto en la acción `_q_qlineeditclearaction` de Qt, que no lo trae |
| Widgets que se dibujan | Cada módulo trae su `QAccessibleWidget` y lo instala con `QAccessible.installFactory`: las pestañas de los dos niveles (`ReorderableTab`) son `PageTab`, seleccionadas si están activas y con la acción de pulsar; el «+» y cada fila del buscador (`ActionRow`) son `Button`; la cabecera de una sección es `Button`, con el nombre de la sección y el estado abierta o cerrada; la franja de un separador es `Grip`, con el nombre de lo que cambia («Ancho de la columna derecha»); el LED es `Indicator`, y el logo, `Graphic`. La pestaña de la marca (`BrandTab`) es `PageTab`, con las acciones de pulsar y de abrir su menú; su rombo queda invisible: `CONSOLA`, a su lado, ya la nombra |
| Lo que solo se ve | El LED dice su estado en palabras («encendido», «activo», «con error»…) y quien lo pone le da el nombre; una fila del buscador dice en su descripción si es compuesta, de la máquina, destructiva o favorita; el logo que no se pudo leer se llama «Logo no válido» y describe el error |
| Cambios | `setAccessibleName` y `setAccessibleDescription` avisan solos; una pestaña que se activa o se deja manda su `QAccessibleStateChangeEvent` |
| Modelos | `RowsModel`, `TablesModel`, `StructureModel`, `ConventionsModel` y `ComplianceModel` responden `ToolTipRole`, `AccessibleTextRole` y `AccessibleDescriptionRole`. El texto accesible va sin las marcas `✕ ≠ +` ni los glifos, y la descripción dice en palabras el tipo, las particiones y el estado contra los modelos |
| Atajos | Ctrl+T añade un repo, Ctrl+L enfoca el buscador, Ctrl+Tab y Ctrl+Shift+Tab pasan de pestaña en la barra de título, la de la marca la primera, Ctrl+0 elige la de la marca y Ctrl+1 a Ctrl+9 un repo, Ctrl+PgDown y Ctrl+PgUp pasan de pestaña de acción, Ctrl+Enter pulsa Ejecutar y Ctrl+Shift+Enter, Simulacro, en la pestaña activa (con las dos teclas Enter; un botón desactivado no hace nada), y Ctrl+F abre y cierra la búsqueda de la consola. Todos son `QShortcut`. Con la lista del buscador abierta, Ctrl+Enter es de la lista: corre la fila marcada |
| Páginas con enlaces | `LinkBrowser`: Tab sale de la página de una vez, izquierda y derecha pasan por sus enlaces y Enter abre el que tiene el foco. La de una convención puede tener decenas |
| Teclado | Todo lo que responde al ratón recibe el foco de Tab, y un clic no se lo da (`Qt.FocusPolicy.TabFocus`): las pestañas de los dos niveles, el «+», los tres botones de ventana, la estrella, las cabeceras de sección, la barra entre secciones y los separadores de `widgets/splitter.py` (columna derecha y árbol del explorador). Space o Enter pulsan una pestaña, el «+» o una cabecera; Ctrl+Shift+PgUp y Ctrl+Shift+PgDown mueven un lugar la pestaña con el foco; la tecla de menú abre el menú de una pestaña o de una cabecera; las flechas mueven 16 px la barra o el separador (`Metrics.KEY_STEP`), y Enter devuelve la barra al reparto automático. El botón de borrar de un campo no recibe el foco: Ctrl+A y Supr hacen lo mismo. La pestaña de la marca («◇ CONSOLA») está donde Windows pone el icono de una ventana, y su menú es el de la ventana: la tecla de menú o el clic derecho abren `WindowMenu` (Restaurar, Mover, Tamaño, Minimizar, Maximizar, Cerrar), y en «Mover» o «Tamaño» las flechas mueven la ventana o su esquina de abajo a la derecha 16 px, Enter termina y Escape la devuelve. Space o Enter la seleccionan, como a cualquier pestaña; con el ratón, la selecciona el clic, y arrastrarla mueve la ventana y el doble clic la maximiza, como en el resto de la barra. Su anillo de foco sale solo con el foco del teclado: el que le da la ventana al abrirse no la enmarca. Alt+Espacio abre el menú del sistema que Qt muestra en Windows, cuyo «Mover» no mueve esta ventana sin marco. Comprobado con teclas reales enviadas desde otro proceso en Windows el 2026-11-21: la tecla de menú abre los colores de la pestaña de repo, y «Mover» y «Tamaño» mueven 48 px con tres flechas y agrandan 64 px con cuatro. Bajo Wayland el sistema no deja que una ventana se ubique sola: «Mover» no hace nada ([ADR-0095](../adr/0095-tab-sigue-el-orden-de-lectura-ver-detiene-lo-que-se-mueve-y-los-cambios-se-anuncian.md)) |
| Foco visible | `Style` dibuja el foco del teclado en campos, listas, casillas y botones, y en la consola y las áreas con desplazamiento sin marco (`theme.focus_frame`); lo que se pinta solo lo dibuja con `theme.ring`, 2 px, y un botón de glifo, en el color de su glifo (`theme.glyph` lo pone en `Highlight`). La franja de un separador con el foco dibuja su contorno con `theme.ring` |
| Orden del foco | `MainWindow.focusNextPrevChild` lleva Tab en orden de lectura: por bandas, de arriba abajo (barra de título, barra de menú, pestañas de acción, consola, columna derecha, pie, barra de estado), y en cada banda por líneas, de izquierda a derecha, cada widget antes que sus hijos. Un panel nuevo entra solo por su lugar en pantalla |
| Movimiento | El cursor de la consola parpadea y el LED verde pulsa siempre: no hay forma de detenerlos ([ADR-0305 de canone](../../../canone/adr/0305-lo-que-se-mueve-solo-no-tiene-que-poder-detenerse.md)) |
| Mensajes de estado | `services/announce.py` manda un `QAccessibleAnnouncementEvent` desde la ventana: «Ejecutando <pestaña>», «<pestaña>: hecho» o «<pestaña>: terminó con errores», el estado de un endpoint («<nombre> · listo») y lo que hicieron Guardar e importar en «Configuración del repo». Un error y un endpoint caído interrumpen al lector. Comprobado en Windows el 2026-11-21 con un cliente de UI Automation en otro proceso: llegan como notificaciones, las normales con `All` y las urgentes con `ImportantAll`. Sin escuchar un lector concreto (NVDA o Narrador) |
| Texto al 200 % | El texto crece con la escala de pantalla del sistema, que en Qt agranda todo. La ventana no fija un tamaño mínimo: lo dan los layouts. La barra de menú se achica y pasa los últimos menús a «»», que también se recorren con las flechas, y la barra de estado oculta las herramientas y los candados ([§8](#8-la-barra-de-estado)). Cabe en 960 × 500 px de Qt, lo que deja una pantalla de 1920 × 1080 al 200 % sin la barra de tareas. Un rótulo de «Configuración del repo» más largo que su columna se parte en dos líneas, y el nombre de una pestaña de acción que no cabe se acorta con «…», con el nombre entero en su tooltip (`ElidedLabel`), y lo mismo el estado y la URL del endpoint junto a los filtros de la consola: con DejaVu Sans, en Linux, cinco pestañas pedían 1011 px. El «Tamaño del texto» de Windows no agranda la app: Qt no lo lee |
| Medición | `tests/test_accessibility.py`, canónico de canone ([ADR-0216 de canone](../../../canone/adr/0216-un-cliente-de-qt-mide-su-accesibilidad-con-una-prueba-canonica.md)), mide en CI 1.4.3, 1.4.4, 1.4.11, 2.1.1, 2.1.2, 2.4.3, 2.4.7, 2.5.8 (también a 960 × 500) y 4.1.3, en Windows y en Linux. `tests/conftest.py` le da la ventana (`screen`), una vez en español y otra en inglés: con un repo en una carpeta temporal, cuatro pestañas de acción y un endpoint que sirve; sus bandas, y los cambios de estado (Guardar, un endpoint que arranca y que se cae, una tarea que termina bien y otra que falla) |
| Lo que flota | La búsqueda de la consola, la lista del buscador y los bordes de la ventana flotan sobre otros widgets y van con `setGeometry`: un layout no puede superponerlos. La búsqueda toma su alto de `sizeHint()` |
| Búsqueda de la consola | Busca mientras se escribe; Enter va a la coincidencia siguiente y Shift+Enter a la anterior, las dos vuelven al principio al llegar al final, y Escape la cierra y devuelve el foco al log. Sin coincidencia, el texto se pone rojo y la descripción accesible dice «Sin resultados» |
