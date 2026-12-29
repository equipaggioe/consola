# 13 · Configuración y persistencia

## 1. La regla de reparto

Tres archivos, más los de las marcas de las convenciones de canone (§10), y de quién es la decisión decide en cuál cae ([ADR-0064](../adr/0064-consola-se-ignora-con-su-propio-gitignore.md), [ADR-0033](../adr/0033-que-es-de-la-app-y-que-del-repo.md)):

| Dónde | Qué | Por qué ahí |
|---|---|---|
| `<repo>/.consola/config.env` | **Datos que las tareas leen**: la IP, el usuario, los argumentos de `install.py` y las credenciales | Es lo que un paso consume para hacer su trabajo |
| `<repo>/.consola/params.json` | **Decisiones de la consola sobre ese repo**: lo marcado en cada botón, los seguros, las pestañas abiertas | Ningún paso lee un `PROTECT_*` ni una casilla; son decisiones, no datos |
| `QSettings` | **Lo de este equipo**: los valores de las claves `scope='machine'` (la «configuración del equipo», como `CANONE_DIR`), qué repos están en pestañas, las favoritas, las secciones ocultas, las abiertas o plegadas, el ancho de la columna derecha, los parámetros de las acciones `scope='machine'` y las pestañas abiertas de la marca | Un repo no puede opinar sobre dónde va el SDK de Android ni sobre qué hay en tu barra |

`QSettings` es un archivo INI en los dos sistemas, `%APPDATA%\Equipaggio\Consola.ini` en Windows y `~/.config/Equipaggio/Consola.ini` en Linux, y no el registro de Windows: `main.py` fija el formato antes de crear la ventana. Las claves de máquina se editan solo en la sección «Configuración del equipo» (`widgets/machine_panel.py`): el formulario de Configuración del repo no las muestra, y no van a `config.env`. `EnvPanel.values` las suma desde `QSettings`, así que la validación de cada paso las ve. Al guardarlas, `MainWindow._on_machine_saved` vuelve a leerlas en cada repo abierto, sin tocar lo que el repo no guardó.

El archivo se pierde al formatear la máquina, así que el menú «Configuración», en la pestaña de la marca, lo lleva y lo trae (`tasks/consola.py`). «Exportar configuración» lo copia a «Carpeta destino» como `consola-<fecha>.ini`. «Importar configuración» reemplaza todas las claves por las de un archivo exportado, clave por clave con `QSettings` y no copiando el archivo encima, porque la app lo tiene abierto; pide escribir IMPORTAR, y lo importado se ve al volver a abrir Consola. La copia lleva además las marcas de las convenciones (§10), en las claves `conventions/read`, `conventions/doubtful` y `conventions/discuss`; al importar vuelven a sus archivos, y una copia sin una de esas claves deja las de este equipo. Lo de cada repo no va: vive en el repo.

`.consola/.gitignore` ignora `config.env`, `params.json`, `screenshots/` y `publishable/`; la cámara del repo, en `.consola/camera/`, se versiona ([19](19_imagenes.md) §1). Lo escribe `services/envfile.py::ensure_ignored` cada vez que se escribe en `.consola/`: agrega las líneas que falten, conserva las demás y quita un `*` de antes, que ignoraba también la cámara. Si no puede, el guardado falla: sin él, `config.env` queda listo para commitearse. Ignora también `config.previous.env` desde que se escribe: ahí quedan, con su fecha, los valores anteriores de los secretos reemplazados que habían cifrado o firmado algo (`envfile.keep_previous`, [15](15_vps_y_despliegue.md) §4). El `.gitignore` del repo no se toca ([ADR-0064](../adr/0064-consola-se-ignora-con-su-propio-gitignore.md), [ADR-0087](../adr/0087-la-camara-va-en-consola-camera-y-sus-capturas-en-consola.md)).

## 2. El esquema de claves

`services/settings.py` declara cada clave una sola vez, con dos consumidores: el formulario de Configuración y la validación previa que deja un botón en ámbar.

| Campo | Qué dice |
|---|---|
| `group` | En qué bloque del formulario aparece |
| `secret` | `config.env` la comenta como «secreto». El formulario la muestra en claro a propósito: el valor ya está en claro en `config.env`, y ocultarlo solo impediría revisar lo escrito. El log no la mira: lo enmascara cada tarea con `ctx.guard` ([04](04_conceptos_transversales.md) §5) |
| `default` | El mismo valor para cualquier repo (`ROOT_USER=root`). Uno que depende de este equipo, del repo o del VPS no va aquí: lo calcula el formulario que muestra la clave (`MachinePanel.refresh_defaults`, `EnvPanel._refresh_defaults`), como valor escrito como iría en el campo y nunca como una frase que lo describa ([12](12_interfaz.md) §5) |
| `kind='list'` | Campo multilínea; en el archivo se guarda separado por comas |
| `scope` | `repo` (va al archivo) o `machine` (va a `QSettings`) |
| `required_by` | Sin ella, esas acciones no pueden correr |
| `used_by` | Esas acciones la miran, pero corren igual sin ella |
| `needs` | El campo de `Settings` que el repo declara cuando la clave le corresponde. Sin él, el formulario no la muestra, salvo que ya tenga un valor, para poder borrarlo. Hoy `TURN_IP` y `TURN_SECRET`, con `turn_secret` ([ADR-0085](../adr/0085-turn-sale-de-turn-secret.md)); `MAIL_SECRET` y `MAIL_DOMAINS`, con `mail_secret`, y `VALKEY_URL`, con `valkey_url` |
| `machine` | La máquina de «Máquinas de runners» de la que es la clave (`ssh`, `wsl`, `windows_ssh`, `windows`). Las acciones de `required_by` y `used_by` la miran solo mientras esa máquina está elegida: «Estado de runners» no pide los datos de Windows por SSH si Windows corre en este equipo o no tiene máquina; tampoco «Jobs propios», que los usa para ver las Build Tools |

La distinción entre `required_by` y `used_by` es la que evita un ámbar falso: `backend` nunca lee `API_URL` —quien la lee es el build de Flutter, que la exige—, así que exigirla dejaba el Backend bloqueado por una clave que jamás iba a mirar.

Una clave puede valer para una acción solo en un estado de este equipo, y entonces esa acción no la muestra ni la exige fuera de él (`settings._ONLY_WITH`): «Carpeta de canone» la exigen «Estado de runners» solo con una máquina por SSH elegida, porque solo ahí corre los programas de runner de canone, y «Jobs propios» solo con alguna máquina elegida, para instalar o quitar el runner. Si la clave depende de una opción de la acción, la reclama la opción (`AxisDef.uses_env`): la carpeta de un build, solo con su plataforma marcada. «Carpeta de la copia de pruebas» aparece siempre en «Distro de pruebas»: dice dónde se busca la copia que habilita «Restaurar desde la copia».

### Las tres fuentes de una clave

Cada línea de `config.env` es de una de tres fuentes ([ADR-0063](../adr/0063-las-lineas-de-config-env-se-clasifican-por-fuente.md)):

| Fuente | Qué claves | Adónde van |
|---|---|---|
| Los campos de `Settings` del repo | Uno por campo de `<SERVER_DIR>/src/app/config.py`, en mayúsculas, salvo `database_url`, `turn_secret` y `valkey_url`, que escribe `install.py` y `credentials.py` rechaza, `setup_code`, que da `SETUP_CODE`, y `domain`, el RP ID de las passkeys, que da `DOMAIN`, el mismo que recibe `install.py` (`fields.FROM_CONSOLA`). Los lee `services/fields.py` con `ast`. En el formulario y en «Secretos» se leen con su etiqueta, como las demás claves: la de `fields.LABELS` para los campos de la plantilla de canone y los de Equipaggio, o el nombre del campo si el repo agrega uno que no está ahí. Con la pestaña de «Cargar credenciales» abierta, el formulario los muestra todos (`fields.READ_BY`) | A `credentials.py` |
| Nombre fijo | `RESTIC_PASSWORD`; `GITHUB_TOKEN` si `PRIVATE` dice que sí (además, «Subir token de Equipaggio a GitHub» lo pasa al secreto `EQUIPAGGIO_TOKEN` del repo, [17](17_builds_y_artefactos.md)), y `SETUP_CODE` si `Settings` declara `setup_code`. Si `SETUP_CODE` está vacío al cargar las credenciales, Consola genera uno de 6 dígitos, lo guarda en `config.env` y lo muestra en el log (`vps_setup.setup_code`) | A `credentials.py` |
| El registro de `services/settings.py` | Los argumentos de `install.py` y las claves propias de Consola | A `install.py`, o las lee Consola. `SETUP_CODE` y `DOMAIN` van además a `credentials.py` si `Settings` declara su campo |

El formulario muestra las dos primeras en el grupo «Credenciales», junto con `DATABASE_URL`, `VALKEY_URL`, `TURN_SECRET` y `MAIL_SECRET`, que son del registro y no van a `credentials.py`: son la base, el Valkey, el secreto de coturn y el de Postfix locales de las credenciales de desarrollo (§9). `VALKEY_URL`, `TURN_SECRET` y `MAIL_SECRET` aparecen solo si `Settings` declara su campo (`needs`). Los campos se leen al abrir el repo; un campo que se llame como una clave del registro corta, y un `config.py` sin la clase `Settings` se avisa arriba del formulario.

## 3. Defaults: fijos y dinámicos

`Config.get` resuelve en orden: el valor escrito, el `default` del esquema, y el default dinámico que depende de **este** repo. Una clave con cualquiera de los dos nunca cuenta como faltante, porque igual se va a resolver sola.

| Clave | Default dinámico |
|---|---|
| `DB_USER` | El nombre de la carpeta del repo |
| `DB_NAME` | `<repo>_db` |
| `DOMAIN` | `CF_DOMAIN_NAME` |

`VPS_USER` no tiene default: es la cuenta que administra el VPS, y canone no deja que se llame como la app.

`Config` además tipa: `port()` valida el rango, `flag()` acepta las formas usuales de sí/no, `rel_path()` resuelve contra la raíz del repo y `missing()` es lo que alimenta el ámbar.

Un default fijo tiene un efecto que conviene tener presente: **una clave con default nunca queda en ámbar**, así que declararla `required_by` no agrega nada. Es el caso de `BACKUP_DIR` (`.backups`) y `BACKUP_KEEP` (`7`), que van con `used_by` por eso ([ADR-0045](../adr/0045-la-carpeta-y-el-conteo-de-respaldos-son-configuracion.md)). Que no bloqueen no las vuelve inofensivas: `BACKUP_KEEP` decide cuántos archivos se borran, y por eso la tarea corta con error si lo escrito no es un entero de 1 o más, en vez de caer en el default.

## 4. El archivo `config.env`

No hay plantilla: la forma del archivo es el esquema de `services/settings.py` más los campos de `Settings` del repo, y `services/envfile.py::render_config` la escribe. Se **regenera** entero al guardar: encabezado, un bloque por grupo, y un comentario por clave que dice para qué sirve y cuál es su default. Solo se escriben las claves de `scope='repo'` y los campos; cualquier otra que hubiera en el archivo, ajena o de máquina, se borra.

El botón del pie, «Crear archivo» o «Actualizar archivo», escribe lo mismo que «Guardar» y está a la vista mientras el archivo no tenga esa forma (`envfile.is_current`), así que un cambio del esquema lo hace aparecer en cada repo. Ocupa el lugar de «Importar desde archivo…», que solo aparece cuando el archivo ya tiene la forma del esquema: no se importan valores a un archivo que no existe o está desactualizado. El estado del archivo va en la cabecera de la sección: «listo» en gris, y «no existe», «desactualizado», «ilegible» o «no se puede guardar» en color de advertencia, con el detalle al pasar el cursor; el de «desactualizado» nombra las claves que se van a borrar. Guardar e importar se comportan como el botón de una acción: abren la pestaña «Configuración del repo», o la traen al frente, y dejan ahí lo que hicieron: el archivo guardado, las claves que se borraron, las importadas, o por qué no se guardó ([12](12_interfaz.md) §4).

Un archivo que existe y no se puede leer no se trata como vacío: la cabecera muestra el error y el panel no deja guardar, porque escribir dejaría en blanco lo que no se leyó. Tampoco deja guardar mientras `config.py` tenga un error, porque sin los campos se borrarían las credenciales.

Leerlo nunca toca `os.environ`: una tarea no puede pisarle el entorno a las otras pestañas que corren a la vez.


## 5. Los repos en pestañas

`QSettings` guarda en `projects/list` la lista de repos abiertos, en orden: ruta y nombre (`services/project_store.py`). Añadir, quitar y reordenar sobreviven al reinicio. En `projects/active` guarda el repo de la pestaña seleccionada, o nada si era la de la marca, y esa pestaña se vuelve a seleccionar al arrancar. Si el repo ya no está abierto, o no hay nada guardado, se selecciona el primero; sin repos, la marca (`ProjectTabBar.load_projects`). Va aquí y no en un repo porque un repo no puede saber que está en tu barra.

El **color no está en esa lista**: es una decisión sobre ese repo, así que vive en su `params.json` bajo `@theme` y viaja con él. Se guarda la clave del tema de `brand/tokens/` (`services/palettes.py`, [ADR-0092](../adr/0092-el-tema-de-color-se-elige-por-repo-y-viaja-con-el.md)), no un hex, para poder cambiar un tono sin repintar a mano lo ya guardado. Un repo sin tema guardado —recién clonado, o abierto antes de que hubiera temas— recibe al cargar el primer tema libre y se le escribe en el acto.

La identidad de un repo es su ruta normalizada (`identity`): la misma carpeta escrita con otras barras o con otra caja es un solo repo, y con esa clave se indexan también su espacio de trabajo y su caché de parámetros.

## 6. `params.json`

Un solo archivo por repo, con tres clases de entrada:

```json
{
  "@theme":     { "key": "blue" },
  "@tabs":      { "open": ["build_vite", "backend"], "active": "backend" },
  "@protection":{ "vps": true, "db": true, "local": false },
  "build_vite": { "variants": {...}, "options": {...},
                     "fields": {...}, "picks": {...}, "newest": {...}, "steps": [...] }
}
```

Las dos claves con `@` no chocan con ningún `capability_id`, porque un id es un identificador de Python. Comparten archivo porque comparten naturaleza —decisiones de la consola sobre este repo— y así comparten también la caché, la escritura atómica y el temporizador.

Dos accesos dominan el rendimiento y los dos son calientes: `readiness` lee los pasos guardados de cada capacidad al cambiar de repo, y el panel guarda en cada tecla de un campo. Por eso el archivo se lee entero una vez por repo a una caché en memoria, y las escrituras se juntan en 500 ms. `flush()` las baja; la llama el cierre de la ventana. La escritura es atómica: se arma al lado y se renombra encima.

Un archivo roto a mano se trata como si no hubiera nada, y el primer guardado lo rehace.

## 7. Reponer lo guardado

`ParamsPanel.apply_state` tolera un catálogo que cambió: los valores que ya no existen se ignoran y los ejes nuevos se quedan con su default. Un AVD borrado no fuerza una selección imposible; una cadena vacía guardada en un campo **sí** es una elección válida (significa «el default de la función»), y por eso se distingue de un eje que nunca existió.

Con `follows_newest` ([10](10_catalogo_de_capacidades.md)), lo elegido se guarda junto con el primer valor que tenía la lista (`newest`). Si al leerla el primero es otro, salió uno más nuevo y se elige ese; si es el mismo, se repone lo elegido.

## 8. Cachés

`services/cache.py` guarda en `%LOCALAPPDATA%\Consola\cache` (o `~/.cache/consola`) solo lo que es **catálogo** —listas que publica una herramienta y que cambian cuando se actualiza— y nunca lo que es **estado** ([ADR-0121](../adr/0121-el-estado-se-pregunta-cada-vez-y-solo-se-cachea-el-catalogo.md)):

| Entrada | Edad máxima | Se renueva |
|---|---|---|
| `android-devices`, `android-images` | Un mes (el default) | Con ⟳ «Actualizar» y al terminar un botón del grupo SDKs que usa el SDK de Android (`android.forget_catalogs`) |

El estado se pregunta cada vez que se muestra. Los ejes de una misma consulta que preguntan lo mismo —las casillas de CI y de release de «Jobs propios», los tres ejes de la cámara— lo leen una sola vez (`catalog._once`, por hilo). Una entrada que no existe o que venció se vuelve a pedir. Una que no se puede leer o escribir corta la tarea con `TaskError`, nombrando el archivo (`services/cache.py`).

## 9. El `.env` del servidor

Consola **no escribe** el `.env` de la aplicación administrada. En un repo de canone escribe, en cambio, `<servidor>/credentials/` y `credentials/migrate/` desde `config.env`, y corta si git no las ignora ([ADR-0069](../adr/0069-un-repo-de-canone-corre-en-desarrollo-con-sus-credenciales.md), [ADR-0070](../adr/0070-las-credenciales-del-dueno-van-dentro-de-credentials.md)): `app_<campo>` por campo de `Settings`, con los valores de producción salvo `database_url`, que es `DATABASE_URL` (como `<rol>_owner` en `credentials/migrate/`), `valkey_url`, que es `VALKEY_URL`, `turn_secret`, que es `TURN_SECRET`, y `mail_secret`, que es `MAIL_SECRET`. El launcher `backend` lee el `.env` para su entorno.

La otra lectura permitida es `database.server_url`, que lee `DATABASE_URL` de `server/.env` para precargar el explorador.

## 10. Las marcas de las convenciones

`services/readings.py` guarda qué convenciones de canone ya leyó el usuario en `conventions_read.json`, junto a `Consola.ini` ([ADR-0144](../adr/0144-la-marca-leida-es-del-lector-y-se-guarda-fuera-de-canone.md)). Va fuera de canone y de todo repo, y ninguna tarea decide nada con él.

Una convención no tiene id: se guarda su página, su sección y el texto leído.

| Al comparar | Estado |
|---|---|
| Están la página, la sección y el texto | Leída |
| El mismo texto, una sola vez en cada lado, está en otro lugar | Leída: se movió |
| En su sección hay un texto leído que se le parece en la mitad de sus palabras o más | Releer, con el texto de antes |
| Nada de lo anterior | Sin leer |

«Dudosa» y «Por discutir» se guardan igual, en `conventions_doubtful.json` y `conventions_discuss.json`. Una que cambió conserva las dos. Al editar o mover una convención desde Consola, sus marcas pasan al texto y al lugar nuevos (`readings.carry`).

Cada marca relee el archivo antes de escribirlo, y lo reemplaza entero de una vez. Uno que no se puede leer detiene la tarea y la marca, sin sobrescribirlo.
