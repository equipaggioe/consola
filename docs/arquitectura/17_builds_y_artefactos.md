# 17 · Builds y artefactos

## 1. Dos builders

| Builder | Paso propio | Eje del objetivo |
|---|---|---|
| `build_flutter` | `flutter build` o `flet build`, una vez por plataforma marcada | `directory`: una app móvil |
| `build_vite` | `pnpm install` + `pnpm run build` | `directories`: varias SPA, en bucle |

Los dos compilan y nada más: no suben la versión del manifiesto ni publican en el VPS ([ADR-0059](../adr/0059-desplegar-con-los-programas-de-canone.md)). La versión la sube «Publicar versión», y al VPS llega lo que trae el release. El ejecutable de `desktop/` lo empaqueta solo el CI (§4).

## 2. Flutter y Flet son el mismo botón

El framework es una propiedad de la carpeta, no una elección de quien aprieta: `toolchain.detect_app_kind` lo lee del `pubspec.yaml` o del `pyproject.toml` con `flet`. El eje nombra **cuál** app del repo, no con qué está escrita.

`toolchain.BUILD_PLATFORMS` declara las siete plataformas con su subcomando en cada framework y dónde deja cada uno su salida. El eje solo ofrece las que **este equipo** puede compilar (`host_platforms`): ofrecer Windows en Linux sería ofrecer una casilla que siempre termina en error.

La URL de la API se inyecta por `--dart-define` desde la configuración, la misma fuente que usa el launcher de debug, para que release y debug no apunten a servidores distintos por descuido. Flet no tiene `--dart-define` propio: se lo pasa a su `flutter build` de abajo con `--flutter-build-args`.

`BUILD_OUT_<PLATAFORMA>` mueve el build a una carpeta elegida, relativa a la de la app. Se **copia** y no se le pide al framework que compile ahí: Flutter solo acepta `--output` en web, y así las demás funcionan igual en los dos frameworks. La web no tiene clave: queda siempre en `build/web`, y la que se publica la construye el CI. Vacía, el build queda donde lo deja el framework, y esa carpeta es su marca de agua (`BuildPlatform.folder`): `build/app/outputs/flutter-apk` en Flutter y `build/apk` en Flet. Es la del framework de las apps del repo; con apps de los dos, la de la app elegida en «Compilar app Flutter», y vacía con la pestaña de Configuración (`EnvPanel._build_folder`).

La llave de subida de Android vive en `config.env`, con los demás secretos del repo: `UPLOAD_KEYSTORE`, el `.jks` en base64, que se carga desde su campo ([12 §5](12_interfaz.md)), `UPLOAD_STORE_PASSWORD`, `UPLOAD_KEY_ALIAS` y `UPLOAD_KEY_PASSWORD`, los mismos nombres que los secretos de GitHub con que firma `release.yml` ([ADR-0103](../adr/0103-la-llave-de-subida-de-android-vive-en-config-env-y-consola-la-sube-a-github.md)). En APK y AAB, `builders._signing` firma con ella: a Flutter le escribe un `android/key.properties` que borra al terminar, salvo que la app ya tenga uno, y a Flet le pasa sus variables `FLET_ANDROID_SIGNING_*`. Sin `UPLOAD_KEYSTORE`, el build sale como lo configure la app. «Subir firma a GitHub» (`vps_release.upload_signing`) pasa las cuatro a los secretos del repo con `gh secret set`, por la entrada y fuera del log.

Un repo cuyo CI instala un paquete de Equipaggio, como `packages/licenses/`, lo baja de su repo privado con el secreto `EQUIPAGGIO_TOKEN`. «Subir token de Equipaggio a GitHub» (`vps_release.upload_token`) le pasa `GITHUB_TOKEN` de `config.env`, también con `gh secret set`, por la entrada y fuera del log, y corta sin tocar GitHub si ningún workflow de `.github/workflows/` lee `secrets.EQUIPAGGIO_TOKEN` ([ADR-0105](../adr/0105-consola-sube-el-token-de-github-como-equipaggio-token.md)).

## 3. La web y el panel van en su ruta

`compile_spa` corre `pnpm run build` y no le deja nada adentro al repo: en un VPS de canone la landing va en la raíz del dominio, y la web y el panel en `/web/` y `/panel/`, con ese `paths.base` en su `vite.config.ts` («Entrega» de `sveltekit.md` de canone). `canone.BASES` da esas rutas: «Crear esqueleto» las escribe y «SPA dev» abre la pestaña en ellas. `compile_flutter` no pasa ninguna base ([ADR-0065](../adr/0065-cada-spa-va-en-la-raiz-de-su-host.md), [ADR-0101](../adr/0101-la-app-tiene-un-solo-host-y-la-web-y-el-panel-van-en-su-ruta.md)).

## 4. El ejecutable de escritorio

Consola no empaqueta ejecutables ([ADR-0166](../adr/0166-consola-no-empaqueta-ejecutables-los-construye-el-ci.md)). Con cada tag de «Publicar versión», el `release.yml` del repo construye con `pyside6-deploy`, o con Flet, el de cada sistema cuya variable `RELEASE_DESKTOP_<SISTEMA>` vale `true`, y lo adjunta al release (`qt.md` y `flet.md` de canone). Para probar la app sin publicarla está «Levantar app de escritorio», y para uno con funciones elegidas, §6.

## 5. Esqueleto de una pieza

«Crear esqueleto» (`create_skeleton`) crea en el repo el esqueleto de una pieza desde la plantilla de canone: abre y pasa sus pruebas, y lo que hace lo escribe el producto. Su eje «Tipo» dice la plataforma: una SPA de SvelteKit o una app de Qt, de Flet o de Flutter. El campo «Carpeta» muestra en tono tenue, como marca de agua, la carpeta del tipo elegido, que cambia con el tipo: `web`, `desktop` o `mobile` (`canone.SKELETON_FOLDERS`). Vacío, usa esa; lo escrito se queda al cambiar de tipo. No se recuerda: cada pieza nueva tiene otra, y la anterior haría arrancar la corrida siguiente con una carpeta que existe.

La carpeta sigue `repositorio.md` de canone: dice dónde corre la pieza, y si hay dos en el mismo lugar, una palabra del dominio después de un guion. SvelteKit va en `web` o `panel`; Flet, en `mobile` o `desktop`; Flutter, en `mobile`, y Qt, solo en `desktop`, donde lo buscan el CI y `verificar.py` de canone (que tomaría también por Qt una app de Flutter en `desktop`). Corta con otro nombre o con una carpeta que ya existe. De cada carpeta de la plantilla copia los archivos que canone guarda en git: lo que deja un editor que abre canone, como un `pubspec.lock`, `android/local.properties` o `build/`, no es plantilla.

Con SvelteKit copia `plantilla/sveltekit/` de `CANONE_DIR`, con la carpeta en lugar de `PIEZA` y el nombre del repo en lugar de `PRODUCTO`: `package.json` con las versiones de `stack.md` de canone y el pnpm que corre CI, los archivos canónicos, la configuración, los idiomas de Paraglide, el layout raíz, que llama a `reloadOnNewVersion()`, la primera página y sus pruebas. En `web` o `panel` fija el `paths.base` de su ruta (§3), y corta si `vite.config.ts` no trae `paths: { relative: false }`. Después corre `scripts/tokens.py`, que genera `src/lib/colors.ts`, y si el repo no lo tiene, copia antes ese archivo y `brand/tokens/` de la plantilla ([ADR-0072](../adr/0072-las-spa-usan-pnpm-y-la-plantilla-de-canone.md)); `pnpm install` y Prettier. La landing todavía no: le faltan en canone su aviso de privacidad y la baja de la cuenta.

Con Qt copia `plantilla/qt/` de `CANONE_DIR`, con `theme.py` en `src/app/` y el nombre del repo en lugar de `PRODUCTO`, y `plantilla/python/.gitignore`; escribe un `icon.png` provisional de 1024 px de un solo color y lo avisa; corre `scripts/tokens.py` como con SvelteKit, y después lo que hace el CI de canone antes de las pruebas: `uv lock`, `uv sync --locked`, `datamodel-codegen` si el repo tiene `server/openapi.json`, `pyside6-lupdate` y `pyside6-lrelease` de cada `.ts`, la copia del `qtbase_<idioma>.qm` de PySide6 y `pyside6-rcc`. Termina con `ruff format`.

Con Flet copia `plantilla/flet/`, con `theme.py` en `src/`, el nombre del repo en lugar de `PRODUCTO` y la carpeta en lugar de `PIEZA`, también en la ruta del catálogo `.po`. Con `DOMAIN` en la configuración del repo, el `bundle_id` es ese dominio al revés seguido de la carpeta, con `_` en lugar de cada guion. Después, como con Qt: el `.gitignore`, el icono provisional en `src/assets/`, `scripts/tokens.py`, `uv lock`, `uv sync --locked`, `datamodel-codegen` si hay servidor, `pybabel compile` de los catálogos y `ruff format`. Avisa los datos que la plantilla deja para el producto y siguen sin llenar: `EMPRESA`, `EQUIPO`, `PERFIL` y, sin `DOMAIN`, `DOMINIO-INVERSO`.

Con Flutter corre `flutter create` para Android e iOS, con la carpeta como nombre del paquete (con `_` en lugar de cada guion) y, con `DOMAIN`, ese dominio al revés como organización; sin él queda `com.example` y lo avisa. Borra la prueba del contador y el `README.md` que deja `flutter create`, copia encima `plantilla/flutter/`, con el bundle id de iOS que escribió `flutter create` en `ios/ExportOptions.plist`, y el `gradle-wrapper.properties` de `plantilla/android/`, y corre `scripts/tokens.py`, que genera `lib/ui/core/themes/colors.dart`. Después hace lo que hace el CI antes de analizar: `flutter pub get`, `swagger_parser` si hay servidor, `build_runner`, `flutter gen-l10n` y `dart format`. Avisa que `EQUIPO` y `PERFIL`, de `ios/ExportOptions.plist`, son del producto.

## 6. Ejecutable a medida

«Construir ejecutable a medida» (`build_tailored`) construye en GitHub un ejecutable con las funciones que se eligen en el panel y lo baja a una carpeta ([ADR-0169](../adr/0169-un-ejecutable-a-medida-se-elige-en-consola-y-su-codigo-dice-que-lleva.md)). Quien construye lo entrega por su cuenta: Consola no guarda un historial ni da un enlace. Consola no conoce ninguna función: las lee del repo (`services/tailor.py`). Este botón y «Leer código de un ejecutable» existen en un repo con una carpeta de primer nivel que tenga `funciones.toml` (`targets.TAILORED`), y con dos cortan.

El contrato con el repo lo documenta Consola mientras lo use uno solo, percorso; su lado está en `docs/arquitectura/desktop/03_ejecucion.md` de percorso.

| Parte | Qué es |
|---|---|
| `<pieza>/funciones.toml` | Una tabla por función: `name` (lo que muestra Consola), `kind` (`checkbox` o `text`), `number` (potencia de 2, solo en `checkbox`) y `systems` (dónde se ofrece). Lo demás es del repo |
| `<pieza>-build.yml` | Workflow con `workflow_dispatch` y tres entradas: `ref` (un tag `v*`), `system` y `options` |
| `options` | Objeto JSON con una clave por función que el catálogo del tag ofrece en ese sistema, ni más ni menos: `true` o `false` en un `checkbox`, el texto en un `text` |
| Artefacto `<pieza>-<sistema>` | Lo deja la corrida, con un solo archivo: el ejecutable |
| Código de «Acerca de» | La suma, en hexadecimal de dos dígitos, de los `number` de las casillas que quedaron fuera |

| Eje | De dónde sale |
|---|---|
| «Versión» | Los tags `v*` cuyo árbol tiene `<pieza>/funciones.toml`, el más nuevo primero |
| «Sistema» | Los `systems` del catálogo. Con uno solo no se dibuja y lo dice «Deducido» |
| «Funciones» | Una casilla por `checkbox`, con su `name`, todas marcadas al empezar. La que no se ofrece en el sistema elegido queda deshabilitada y desmarcada, con «Solo con «Windows».» en el tooltip (`catalog.queried_needs`) |
| Un campo por `text` | Con su `name`: «Sitio fijo» (`expand='fields'`, [10](10_catalogo_de_capacidades.md) §3). El que no se ofrece en el sistema elegido queda deshabilitado y no se manda |
| «Nombre del archivo» | Vacío, el del repo, con `.exe` en Windows: la marca de agua sigue al sistema elegido, `percorso.exe` o `percorso` |
| «Carpeta de salida» | La escribe quien construye: es obligatoria y no tiene valor por omisión |

El panel dibuja el catálogo del disco, pero la corrida arma las opciones con el del tag, que es contra el que comprueba el workflow: una casilla que el disco ofrece en ese sistema y el tag no, y se desmarcó, o un texto así escrito, no cambia el ejecutable y se avisa; una casilla del tag que el disco ya no tiene va marcada.

Para saber cuál es su corrida, lista con `gh run list` las de `workflow_dispatch` de ese workflow antes de dispararlo, y después espera la que no estaba. La sigue como «Publicar versión» a `release.yml` (`vps_release.follow_run`); si no termina bien, muestra los pasos fallidos y corta. Baja el artefacto con `gh run download` a una carpeta temporal y copia su archivo a la de salida; si ya hay uno con ese nombre, lo reemplaza y lo avisa. Al final dice el código que mostrará «Acerca de».

Consola no sabe si un tag construye: lo ofrece si tiene `funciones.toml`. Un tag que no construye se borra en el repo; mientras exista, el workflow lo dice al fallar.

### Qué lleva un ejecutable

«Leer código de un ejecutable» (`read_tailored`) dice qué funciones lleva uno ya entregado. «Acerca de» muestra `<versión>+<código>`, como `0.1.11+02`: se elige la versión, de la misma lista que al construir, y se escribe el código, que no se recuerda para la próxima vez.

Lee con `git show` el catálogo del tag, no el del disco, y separa el código en los `number` de las casillas que quedaron fuera (`tailor.left_out`). Con el catálogo de percorso, donde «Licencia» es 1 y «Captcha» es 2, `02` lleva «Licencia» y no «Captcha». Corta si lo escrito no son dígitos hexadecimales, o si trae un número que ninguna función de esa versión tiene: el código o la versión están mal. El valor de un `text`, como «Sitio fijo», no está en el código, y lo dice.
