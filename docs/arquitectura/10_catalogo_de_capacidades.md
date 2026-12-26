# 10 · Catálogo de capacidades

Cómo se declara un botón, de qué está hecho y cómo llega lo elegido a la función que corre. Es el documento que toca cualquier cambio en `services/catalog.py` o `services/registry.py`.

## 1. Declarar y vincular

`main.py` llama primero a `load_catalog()`, que registra las 68 `Capability` con `stub=True`, y después a `bind_all()`, que recorre los trece módulos de `services/tasks/` y llama a `Registry.bind(id, func)`. Vincular hace dos cosas: le pone `func` y baja `stub`. Lo que nadie vincule sigue siendo un stub y la interfaz lo simula ([ADR-0002](../adr/0002-catalogo-declara-tareas-implementan.md)).

Hoy están vinculadas todas. `dev_env` no se vincula: declara `stub=False` a mano porque su cuerpo no es una función, es el despachador de la interfaz ([ADR-0011](../adr/0011-compuesta-concurrente-sin-cuerpo.md)).

## 2. Qué declara una `Capability`

| Campo | Para qué |
|---|---|
| `id` | Clave del registro, de los parámetros guardados y de las reglas del seguro |
| `name`, `icon`, `description` | Lo que se lee: pestaña, menú, tooltip y cabecera. `description` es una oración, en presente: lo que dice cada texto está en [12](12_interfaz.md) §5, «Qué dice cada texto de una acción» |
| `group` | En qué menú de la barra aparece, y bajo qué encabezado en el buscador |
| `cut` | En el menú, una raya justo encima de este botón: abre un tramo. Sin nombre y sin agrupar nada |
| `kind` | `live` \| `once` \| `destructive` \| `interactive` \| `background` |
| `axes` | Los ejes: lo que se elige en cada corrida |
| `steps` | Las casillas de una compuesta. Sin `steps`, la capacidad es un paso obligatorio y no se dibuja la sección |
| `composed_of` | **Documentación**: de qué botones está hecho este botón. No deriva casillas |
| `level` | `'C'` a mano cuando una compuesta no publica sus pasos; si no, se deduce de `steps`/`composed_of` |
| `scope` | `repo` o `machine` ([ADR-0064](../adr/0064-consola-se-ignora-con-su-propio-gitignore.md)). Un botón `machine` se abre en la pestaña de la marca, y uno `repo`, en la de su repo ([12](12_interfaz.md) §1, [ADR-0107](../adr/0107-la-marca-es-la-pestana-de-los-botones-de-la-maquina.md)) |
| `hidden` | Existe como paso o como acción de la interfaz, no como botón |
| `requires_repo` | Sin esa característica del repo, el botón no existe |
| `opens_repo` | Lo que entrega es una carpeta de repo: la ventana la abre como pestaña ([ADR-0035](../adr/0035-clonar-abre-el-repo.md)) |
| `view` | Segunda vista de la pestaña: `web` (navegador), `db` (explorador) o `journal` (registro del VPS) |
| `fanout` | Nombre del eje `many` que se reparte en pestañas en vez de recorrerse en bucle |
| `concurrent` | Compuesta cuyos pasos se lanzan en paralelo, uno por pestaña |
| `live_state` | Inventario que el panel muestra como cabecera de estado, con su ✕ por fila |
| `preview` | Lo que va a hacer correrla, que el panel muestra arriba de los parámetros como casillas deshabilitadas: hoy, los paquetes de canone, marcados los que se instalan (`catalog.preview_checks`) |
| `plan` | Lo que va a hacer correrla con lo marcado ahora, una línea por cosa, en «Al ejecutar» de «Deducido». Cambia con cada clic, así que no consulta nada fuera de este equipo (`catalog.plan_lines`): hoy, qué le pasa a cada sistema en «Máquinas de runners» |

## 3. Los ejes

`AxisDef.expand` decide con qué control se dibuja y `select` si tiene sentido pedir dos valores a la vez.

| `expand` | Control | Cuándo |
|---|---|---|
| `checks` | Casillas | `select='many'`: pedir dos es legítimo (panel + backoffice) |
| `scope` / `buttons` / `menu` | Segmentado | `select='one'`: pedir dos es un absurdo (start + stop) |
| `field` | Campo de texto | El valor se escribe: una ruta, un puerto, una URL. `values[0]` es el default, que el campo vacío muestra como marca de agua y con el que corre ([12](12_interfaz.md) §5) |
| `pick` | Lista larga con búsqueda | Catálogo cerrado de cientos de valores: dispositivos, system images, AVD |
| `fields` | Un campo de texto por valor, con la etiqueta del valor | Los valores los declara el repo y se consultan (`source=`): los textos de «Construir ejecutable a medida», como «Sitio fijo» ([17](17_builds_y_artefactos.md) §9). La función recibe `{valor: texto}`, y lo escrito se guarda bajo el eje en el balde `fields` |

Modificadores que resuelven casos concretos:

| Campo | Qué resuelve |
|---|---|
| `labels` | El valor es un id feo (`system-images;android-36;google_apis;x86_64`) y lo que se elige es una frase |
| `defaults` / `checked_by_default` | Cuáles arrancan marcadas. Declarar el default como dato evita partir un eje en dos secciones |
| `allow_empty` | No elegir nada es una elección válida, no un olvido. En un eje exclusivo, un clic en la opción marcada la desmarca, y la función recibe vacío: la máquina de cada sistema de «Máquinas de runners» |
| `remembered` | Con `False`, lo marcado o lo escrito no se guarda para la próxima corrida: los secretos a generar y si se reemplazan, la carpeta de un esqueleto y «Reiniciar WSL» |
| `marks` | Lo llena el panel desde la fuente consultada (`catalog.queried_marks`): qué está marcado hoy y qué no se puede cambiar, con su motivo en el tooltip (`registry.Marks`). Un aviso de una casilla va después de su texto, en el color de aviso (`Marks.warnings`). Gana sobre los defaults y sobre lo marcado antes. Lo usan «Jobs propios», en sus casillas, «Runners locales», en el modo en que está cada sistema, y «Máquinas de runners», en la máquina de cada sistema. Solo las casillas lo deshabilitan |
| `absent_reason` | Solo en un eje excluyente con `source`: la fuente no da valores porque el eje no aplica aquí, y el eje se oculta en vez de decir «no hay ninguno» ([12](12_interfaz.md) §5). No bloquea nada, salvo que se oculten todos los ejes del botón: entonces Ejecutar se deshabilita con este motivo. «Runners locales» oculta el sistema cuya máquina no es este equipo |
| `under` | Una casilla va en la sección de ese eje de opciones, bajo sus opciones, y no en «Opciones»: «Reiniciar WSL» y «Borrar distro» bajo «Linux» |
| `enabled_if` | Una casilla se habilita solo si lo dice una comprobación de `catalog.box_check`, que el panel corre en un hilo (`BoxCheck`) con las demás opciones elegidas y vuelve a correr cuando cambian; si no, queda desmarcada y su tooltip dice por qué: «Borrar distro» cuando la distro existe y Linux está en otra máquina o en ninguna, «Preparar de nuevo» cuando un sistema sigue en su máquina, «Reiniciar WSL» cuando Linux es «Linux local», y «Restaurar desde la copia» cuando la copia está (`testing.copy_missing`). Mientras pregunta, y cada vez que cambian las demás opciones, la casilla queda desmarcada. Se vuelve a preguntar también cuando el panel relee lo consultado: después de correr, las máquinas son otras. El hilo no es hijo del panel y vive hasta terminar: cerrar la pestaña mientras pregunta no destruye un hilo que corre, cosa que Qt corta cerrando el proceso |
| `needs_step` | El paso del que el eje es parámetro: una opción, una casilla, una lista de casillas, una lista larga o un campo. Sin ese paso marcado, queda deshabilitado; una casilla, además, desmarcada hasta que vuelve el paso, con lo que tenía, y un campo o una lista larga llegan vacíos a la función ([12](12_interfaz.md) §5): «Sube» y las dos casillas de «Publicar versión» siguen a «Crear tag», y «Destinos» de «Capturar y publicar», a «Revelar capturas» |
| `needs_option` | `(eje, valor)`: la opción del panel de la que el eje es parámetro, con el mismo efecto que `needs_step`. Sin valor, cualquiera marcada en ese eje: «Otra IP» sigue a «Otra»; «Reemplazar los que ya tienen valor», a un secreto marcado. En una lista por partes (`facets`) se apagan todas sus listas: «Repositorio» y «Conversación» de «Recuperar conversación de Claude Code», en la marca, siguen a «De la lista» |
| `off_with` | La casilla del panel que ocupa el lugar del eje: con ella marcada, el eje queda deshabilitado, con el mismo efecto que `needs_step`. «Secretos a generar» y «Reemplazar los que ya tienen valor», con «Renovar todos los secretos» |
| `value_needs` | Solo en un eje con `source`: valor → (eje del panel, sus valores con los que va), como lo dice la fuente (`catalog.queried_needs`, que el panel recibe en `NEEDS`). Con otro elegido, ese valor se deshabilita: cada función de «Construir ejecutable a medida» sigue a los sistemas que la ofrecen |
| `value_requires` | Valor → característica del repo sin la que ese valor no existe (`services/targets.py`), como `Step.requires_repo`: `catalog.for_project` lo saca de la copia del panel. «Remoto» de «Levantar backend» pide `URL_SERVER`, un servidor FastAPI sin el `config.py` de canone |
| `Step.needs` | Otro paso del botón sin el que este no hace nada: desmarcado aquel, este queda deshabilitado y desmarcado, con lo que tenía, y no corre. «Subir número de versión» de «Compilar ejecutable» sigue a «Compilar binario» |
| `Capability.any_of` | Listas de casillas que pueden quedar vacías de a una, pero no todas: Ejecutar espera un valor marcado en cualquiera. «Corriendo» y «En espera» de «Cancelar jobs» |
| `required` | Solo en `field`: vacío **no** es una elección (la URL a clonar) |
| `source` en un `field` | El default del campo se consulta: su `values[0]` llega con lo consultado y se muestra como marca de agua. Con `default_from` y sin mapa, el mapa son las etiquetas consultadas, una por valor de la otra opción: «Nombre del archivo» de «Construir ejecutable a medida», con `.exe` solo en Windows. Vacío, la función recibe vacío y calcula el mismo default: «Nombre del archivo» de «Construir ejecutable a medida» es el nombre del repo |
| `default_from` | Solo en `field`: `(eje, valor → default)`. El default del campo sigue al valor elegido en ese eje y se muestra como marca de agua, en el tono tenue de los defaults de la configuración (`EnvRow`): el campo queda vacío y, vacío, la función toma ese default. Lo que el usuario escribió se queda. «Carpeta» de «Crear esqueleto» sigue al «Tipo» (`canone.SKELETON_FOLDERS`) |
| `cast='int'` | El campo devuelve texto y la función hace aritmética |
| `combine` + `truthy` | Un booleano: una sola casilla, sin etiqueta encima, cuyo texto lo dice todo, como «Reemplazar los que ya tienen valor» (`AxisDef.is_box`). Un booleano nunca es un segmentado de dos valores, y `truthy` va solo así ([ADR-0099](../adr/0099-un-booleano-es-una-sola-casilla.md)); `tests/test_boxes.py` lo comprueba en todo el catálogo. Arranca sin marcar, o marcada con `default` igual a su valor. Se declara con `catalog._box` |
| `Capability.dry_run` | No es un eje: la función recibe `dry_run`, y el pie muestra el botón Simulacro, que la corre con `True`; Ejecutar la corre con `False`. El simulacro no tiene casilla ([ADR-0100](../adr/0100-el-simulacro-es-solo-el-boton-simulacro.md)) |
| `Capability.tools` | Las herramientas de este equipo que corre el botón, claves de `toolstatus.KEYS`. La barra de estado muestra las de los botones de la pestaña activa ([12](12_interfaz.md) §8), y `tests/test_toolstatus.py` falla si un botón nombra una que no tiene indicador, o si no declara ninguna y no está en `NO_TOOLS`, la lista de los que no usan ninguna: un botón nuevo no se olvida de declararlas. No detecta una que falte en un botón que declara otras |
| `combine` + `join` | Un valor que se suma al excluyente: `patch` + `build` → `patch+build` |
| `requires_env` / `uses_env` | Claves que ese valor exige, o que solo hacen que aparezcan en el formulario filtrado |
| `facets` + `facet_sep` | El valor se compone de partes que se eligen por separado ([ADR-0027](../adr/0027-emuladores-tres-actividades.md)) |

### 3.1 Ejes que no se enumeran

Dos familias se declaran vacías y se llenan más tarde, porque el catálogo se arma una sola vez al arrancar y lo que listan cambia ([ADR-0006](../adr/0006-ejes-descubiertos-y-consultados.md)):

- **Descubiertos** (`discover=`): sus valores salen de mirar el repo abierto (`services/targets.py`). Los llena `catalog.for_project(cap, root)` justo antes de dibujar el panel, sobre una **copia** de la capacidad.
- **Consultados** (`source=`): salen de preguntarle al SDK (dispositivos, imágenes publicadas, imágenes instaladas, AVD, emuladores vivos) o al VPS del repo (servicios systemd que existen), o de leer el `Settings` del repo y `config.env` (secretos a generar). Los resuelve `catalog.queried_values()` en el hilo de `AxesLoader`, y casi todos se cachean.

`ANDROID_RUNNING` es el único que nunca se cachea: es estado, no catálogo, y una respuesta vieja ofrecería apagar un emulador que ya no existe.

## 4. Los pasos

Un `Step` es una casilla de una compuesta, y su `id` es el nombre del booleano de la función. `optional=False` se dibuja marcado y deshabilitado, con el tooltip «Siempre corre.»: el Backend de «Levantar todo el entorno» corre siempre, porque los demás esperan su endpoint.

- `scopes` lo deja solo en esos valores del eje `scope`: con otro, se ve deshabilitado y desmarcado, y no corre; si el eje tiene un solo valor, se oculta ([12](12_interfaz.md) §5).

- `requires_env` deja la casilla a la vista, en ámbar, porque lo que falta se puede cargar.
- `requires_repo` la hace **desaparecer**: no falta un dato, falta el objeto sobre el que actuar ([ADR-0007](../adr/0007-lo-inaplicable-desaparece.md)).

`composed_of` no deriva pasos. Sus entradas son ids de capacidad (`generate_remote_keypair`) y jamás coinciden con el nombre de un parámetro (`generate`); derivar de ahí producía casillas cuyo id no le correspondía a nada y funciones que corrían siempre con sus defaults.

## 5. De lo marcado a los kwargs

`ParamsPanel.payload()` agrupa por tipo de control, no por significado:

```
{'capability_id', 'project',
 'variants': {eje: [valores]},     # casillas
 'options':  {eje: valor|[valores]},# excluyentes
 'fields':   {eje: texto | {valor: texto}},  # escritos
 'picks':    {eje: valor},          # listas largas
 'steps':    [ids marcados],
 'missing_env': [claves]}
```

`Capability.kwargs_from(payload)` sabe en qué balde cayó cada eje por su `expand` y su `select`, aplica `multiline`, `cast`, `truthy`, `combine`/`join`, y suma un booleano por paso. Un paso con `scopes` vale `False` si el eje `scope` elegido no está entre ellos, aunque su casilla siga marcada: «Borrar tablas» solo existe en local y «Vaciar la base» solo en el VPS ([16](16_base_de_datos.md) §6). Un eje ausente vale su default declarado, que es lo que el panel habría mostrado.

## 6. Qué se ve en cada repo

| Pregunta | Quién la contesta |
|---|---|
| ¿Este botón existe aquí? | `catalog.applicable_ids(root)` → `Capability.applies_to(features)`. Hoy la única característica es `migrations` |
| ¿Qué valores tiene su eje? | `catalog.for_project` con `targets.names_of` |
| ¿Qué pasos quedan? | `Capability.steps_for(features)`, sobre la copia que mira el panel; de esos, el panel oculta los de otro ámbito (`Step.applies`) |
| ¿Puede correr ya? | `widgets/params_panel.py::_blockers` y, sin abrir la pestaña, `services/readiness.py` |

Un paso que el panel no dibujó no viene marcado en el payload, así que llega a la función en `False`: queda apagado, no «sin decidir».

## 7. Reglas al agregar o cambiar un botón

1. El `name` del eje y el `id` del paso son el nombre del parámetro. Sin excepciones.
2. Una variación que solo cambia una constante es un eje, no un botón nuevo ([ADR-0004](../adr/0004-un-boton-por-capacidad.md)).
3. Un dato que la tarea lee y que no cambia entre dos corridas es configuración, no eje ([ADR-0064](../adr/0064-consola-se-ignora-con-su-propio-gitignore.md)).
4. Un dato distinto en cada corrida y sin default posible se pregunta al correr con `ctx.ask`, no se guarda.
5. Una compuesta reusa otra solo si quiere todos sus pasos: la llama y le reenvía sus banderas. Si quiere una parte, esa parte se extrae a una compuesta propia y las dos la usan (`populate_db`). Un parámetro que la externa no reenvía queda en su default: al agregar un eje, se revisa quién lo reenvía.
6. Si la capacidad es destructiva, hay que declarar qué rompe en `services/protection.py::RULES` ([14](14_seguro_de_destructivos.md)).
7. Un botón nuevo entra en la tabla de [20](20_referencia_datos.md) y en `services/command_docs.py`, con su detalle, si lo tiene, y sus pasos, como dice [12](12_interfaz.md) §5, «Qué dice cada texto de una acción».
