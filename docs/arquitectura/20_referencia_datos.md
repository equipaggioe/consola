# 20 · Referencia de datos

Formatos, claves y archivos. Lo que **significa** cada uno está en el documento de su dominio; aquí está la forma.

## 1. Claves de `.consola/config.env`

62 claves declaradas en `services/settings.py`, 46 del repo y 16 de la máquina, más una por campo de `Settings` del repo, en el grupo «Credenciales» ([13](13_configuracion_y_persistencia.md) §2). «Exige» significa que alguna acción no puede correr sin ella (su botón queda en ámbar); «usa» que la miran pero corren igual; «—», que no la lee ninguna acción.

| Clave | Grupo | Etiqueta | Tipo | Default | |
|---|---|---|---|---|---|
| `API_URL` | Server | URL pública de la API | | | exige |
| `SERVER_DIR` | Server | Carpeta del server | | `server` | usa |
| `CF_API_TOKEN` | Cloudflare | API token | secreto | | exige |
| `CF_DOMAIN_NAME` | Cloudflare | Dominio | | | exige |
| `VPS_IP` | VPS | IP del servidor | | | exige |
| `ROOT_USER` | VPS | Usuario root | | `root` | exige |
| `ROOT_PASSWORD` | VPS | Contraseña de root | secreto | se pide si la llave no entra | usa |
| `VPS_USER` | VPS | Usuario de despliegue | | | exige |
| `SUDO_PASSWORD` | VPS | Contraseña de sudo | secreto | se pide una vez por sesión | usa |
| `VPS_KEY_NAME` | VPS | Nombre de la llave SSH | | | exige |
| `VPS_DEPLOY_DIR` | VPS | Directorio de despliegue | | | exige |
| `DOMAIN` | VPS | Dominio | | `CF_DOMAIN_NAME` | exige |
| `VALKEY_MEMORY` | VPS | Memoria de Valkey | La marca de agua es ese cálculo con la RAM que leyó la barra de estado, como `512mb`, y nada mientras no la sabe | el `VALKEY_PERCENT` de la RAM del VPS, calculado al configurar | usa |
| `VALKEY_PERCENT` | VPS | % de RAM para Valkey | | `12.5` | usa |
| `TURN_IP` | VPS | IP pública para TURN | `needs='turn_secret'` | | usa |
| `LOGS_IP` | VPS | IP del túnel de logs | | | usa |
| `VPS_SSH_PORT` | VPS | Puerto SSH | | `22` | usa |
| `VPS_PROXY` | NAT | Proxy TCP del proveedor | lista | | usa |
| `MAIL_DOMAINS` | VPS | Dominios que recibe Postfix | lista, `needs='mail_secret'` | | usa |
| `DB_USER` | Base de datos | Rol de la base | | nombre del repo | exige |
| `DB_NAME` | Base de datos | Base de datos | | `<repo>_db` | exige |
| `DB_PASSWORD` | Base de datos | Password de la base | secreto | | exige |
| `BACKUP_DIR` | Base de datos | Carpeta de respaldos | | `.backups` | usa |
| `BACKUP_KEEP` | Base de datos | Respaldos a conservar | | `7` | usa |
| `PG_SUPERUSER` | Base de datos | Superusuario Postgres | | `postgres` | exige |
| `PG_PASSWORD` | Base de datos | Password del superusuario | secreto | | exige |
| `DB_EXTENSIONS` | Base de datos | Extensiones de Postgres | lista | | usa |
| `GIT_REPO_URL` | GitHub | URL del repositorio | | | usa |
| `PRIVATE` | GitHub | Repo privado | sí/no | | usa |
| `DATABASE_URL` | Credenciales | Base de desarrollo | secreto | | usa |
| `VALKEY_URL` | Credenciales | Valkey de desarrollo | secreto | | usa |
| `TURN_SECRET` | Credenciales | Secreto TURN de desarrollo | secreto | | usa |
| `MAIL_SECRET` | Credenciales | Secreto de correo de desarrollo | secreto | | usa |
| `SETUP_CODE` | Credenciales | Código de instalación | | si está vacío, Consola genera uno al cargarlo | usa |
| `RESTIC_PASSWORD` | Credenciales | Contraseña de restic | secreto. La exige el paso «Cargar credenciales» de «Configurar VPS»; el botón la puede generar | | usa |
| `GITHUB_TOKEN` | Credenciales | Token de GitHub | secreto | | exige |
| `UPLOAD_KEYSTORE` | Firma de Android | Llave de subida | secreto; `kind='file'`: el `.jks` en base64 | | exige |
| `UPLOAD_STORE_PASSWORD` | Firma de Android | Contraseña del almacén | secreto | | exige |
| `UPLOAD_KEY_ALIAS` | Firma de Android | Alias de la llave | | | exige |
| `UPLOAD_KEY_PASSWORD` | Firma de Android | Contraseña de la llave | secreto | | exige |
| `PLAY_CERTIFICATES` | Firma de Android | Certificados de Play | `kind='files'`: un objeto JSON con el zip de Play en base64 de cada app, por su carpeta | | usa |
| `BUILD_OUT_APK` | Builds | Carpeta del build APK | Relativa a la app. La marca de agua es la carpeta del framework de las apps del repo, como `build/app/outputs/flutter-apk`, y nada si no es una sola | donde lo deja el framework | usa |
| `BUILD_OUT_AAB` | Builds | Carpeta del build AAB | ídem | ídem | usa |
| `BUILD_OUT_WEB` | Builds | Carpeta del build web | ídem | ídem | usa |
| `BUILD_OUT_WINDOWS` | Builds | Carpeta del build Windows | ídem | ídem | usa |
| `BUILD_OUT_LINUX` | Builds | Carpeta del build Linux | ídem | ídem | usa |
| `BUILD_OUT_MACOS` | Builds | Carpeta del build macOS | ídem | ídem | usa |
| `BUILD_OUT_IPA` | Builds | Carpeta del build iOS | ídem | ídem | usa |
| `BRAND_ICON` | Marca | Logo (SVG) | | | exige |
| `BRAND_ICON_FOREGROUND` | Marca | Capa frontal Android (SVG) | | | usa |
| `BRAND_ICON_MASKABLE` | Marca | Ícono maskable de PWA (SVG) | | | usa |
| `SHOTS_CMD` | Capturas | Comando para capturas | | | exige |
| `SHOTS_RAW` | Capturas | Carpeta de capturas crudas | | `.consola/screenshots` | usa |
| `SHOTS_PUBLISH` | Capturas | Carpeta de la landing | | `landing/static/screenshots` | usa |
| `SHOTS_DIST` | Capturas | Carpeta de los demás destinos | | `.consola/publishable` | usa |
| `OFFLINE_KEY` | General | Llave externa | `scope='machine'`; ruta al `.pub`, que «Configurar VPS» lee al correr (`ssh.read_public_key`) | `~/.ssh/vps_offline.pub` | usa |
| `CANONE_DIR` | General | Carpeta de canone | `scope='machine'` | | exige |
| `EQUIPAGGIO_API_KEY` | General | Clave de API de Equipaggio | `scope='machine'`, secreta; se crea en «Clientes» de su panel. Se ve con «Cargar credenciales» abierta, y la exige `equipaggio_key` marcada | | usa |
| `LOGS` | General | Destino de logs | `scope='machine'` | | usa |
| `LOGS_KEY` | General | Llave de logs | `scope='machine'` | | usa |
| `LINUX_RUNNER_HOST` | Runner de Linux | Host SSH | `scope='machine'` | | exige |
| `LINUX_RUNNER_PORT` | Runner de Linux | Puerto SSH | `scope='machine'` | `22` | usa |
| `LINUX_RUNNER_USER` | Runner de Linux | Cuenta SSH | `scope='machine'` | `root` | usa |
| `LINUX_RUNNER_KEY` | Runner de Linux | Llave SSH de ~/.ssh | `scope='machine'` | | exige |
| `LINUX_RUNNER_JOBS` | Runner de Linux | Jobs a la vez por SSH | `scope='machine'`; `runner.py --jobs` | `1` | usa |
| `LINUX_RUNNER_MEMORY` | Runner de Linux | Memoria de los jobs por SSH | `scope='machine'`; `runner.py --memory`: un tamaño (`4G`, `512M`) o un porcentaje (`50%`) | `90%` | usa |
| `WSL_RUNNER_DISTRO` | Runner de Linux | Distro local | `scope='machine'`; la distro de WSL en Windows, el contenedor en Linux | `runner` | usa |
| `WSL_RUNNER_DIR` | Runner de Linux | Carpeta de la distro | `scope='machine'`; donde se crea la distro al elegir «Linux local». La marca de agua es la carpeta real: en Windows, donde WSL tiene la distro, y nada si todavía no existe; en Linux, `/var/lib/machines/<distro>` | la de WSL; en Linux, `/var/lib/machines/<distro>` | usa |
| `WSL_RUNNER_JOBS` | Runner de Linux | Jobs locales a la vez | `scope='machine'`; `runner.py --jobs` | `1` | usa |
| `WSL_RUNNER_MEMORY` | Runner de Linux | Memoria de los jobs locales | `scope='machine'`; `runner.py --memory`. En WSL, un porcentaje es de la memoria de WSL | `90%` | usa |
| `WSL_MEMORY` | Runner de Linux | Memoria de WSL | `scope='machine'`; `memory` del `.wslconfig` de la cuenta, para todas las distros, que «Máquinas de runners» escribe con «Linux local» en Windows. Un porcentaje es de la RAM de este equipo. La marca de agua es la mitad de la RAM de este equipo como tamaño, como `16G` (`wsl_config.default`) | la mitad de la RAM | usa, solo en Windows |
| `WINDOWS_RUNNER_HOST` | Runner de Windows | Host SSH | `scope='machine'` | | exige |
| `WINDOWS_RUNNER_PORT` | Runner de Windows | Puerto SSH | `scope='machine'` | `22` | usa |
| `WINDOWS_RUNNER_USER` | Runner de Windows | Cuenta SSH | `scope='machine'`; de un administrador | | exige |
| `WINDOWS_RUNNER_KEY` | Runner de Windows | Llave SSH de ~/.ssh | `scope='machine'` | | exige |
| `WINDOWS_RUNNER_JOBS` | Runner de Windows | Jobs a la vez por SSH | `scope='machine'`; `runner.ps1 -Jobs` | `1` | usa |
| `WINDOWS_RUNNER_MEMORY` | Runner de Windows | Memoria de los jobs por SSH | `scope='machine'`; `runner.ps1 -Memory` | `90%` | usa |
| `WINDOWS_PC_RUNNER_JOBS` | Runner de Windows | Jobs locales a la vez | `scope='machine'`; `runner.ps1 -Jobs` | `1` | usa |
| `WINDOWS_PC_RUNNER_MEMORY` | Runner de Windows | Memoria de los jobs locales | `scope='machine'`; `runner.ps1 -Memory` | `90%` | usa |
| `TEST_DISTRO` | Pruebas | Distro de pruebas | `scope='machine'`; la distro de WSL en Windows, el contenedor en Linux | `testing` | exige |
| `TEST_DIR` | Pruebas | Carpeta de pruebas | `scope='machine'`; el disco en `wsl` (`machine` en Linux), y la copia para restauración si «Carpeta de la copia de pruebas» está vacía | | exige |
| `TEST_COPY_DIR` | Pruebas | Carpeta de la copia de pruebas | `scope='machine'`; donde va `clean.tar.gz`, por ejemplo en otro disco. Vacía, en «Carpeta de pruebas» | | usa |

Una clave `kind='list'` se edita multilínea y se guarda separada por comas; al leerla, `envfile.split_list` acepta comas y saltos de línea.

Una clave que es un archivo se guarda por su contenido, como fija el README de canone («Configuración de cada despliegue»): `kind='json'`, en una línea, que es `FIREBASE_CREDENTIALS`; `kind='file'`, cualquier otro, en base64; y `kind='files'`, uno por app de Android, en un objeto JSON. `Setting.accepts` dice qué archivos ofrece su diálogo.

Un valor envuelto en comillas las pierde al leerse, pero solo si el **par** envuelve todo el valor: `strip("'")` se comía la última de `… frame-ancestors 'none'`.

## 2. Gramáticas de las claves compuestas

### `DB_EXTENSIONS`

Lista plana de nombres de extensión.

## 3. `.consola/params.json`

```json
{
  "@tabs":       { "open": ["<capability_id>", "..."], "active": "<capability_id>" },
  "@protection": { "vps": true, "db": true, "otros_repos": true,
                   "local": false, "origin": false },
  "<capability_id>": {
    "variants": { "<eje many>": ["valor", "..."] },
    "options":  { "<eje one>": "valor" },
    "fields":   { "<eje field>": "texto" },
    "picks":    { "<eje pick>": "valor" },
    "newest":   { "<eje pick>": "el primero de la lista al guardar" },
    "steps":    ["<step id>", "..."]
  }
}
```

Las claves con `@` no chocan con ningún `capability_id`. Escritura atómica (archivo temporal y `os.replace`), agrupada cada 500 ms.

## 4. `QSettings` (organización `Equipaggio`, aplicación `Consola`)

Archivo INI: `%APPDATA%\Equipaggio\Consola.ini` en Windows y `~/.config/Equipaggio/Consola.ini` en Linux.

| Clave | Qué |
|---|---|
| `projects/list` | JSON con los repos abiertos: ruta y nombre, en orden |
| `projects/active` | Ruta normalizada (`project_store.identity`) del repo seleccionado, o vacío si era la pestaña de la marca |
| `favorites/ids` | Ids de las acciones favoritas |
| `favorites/only` | «Solo favoritos», del menú Ver |
| `ui/console_share`, `ui/console_share_journal`, `ui/console_share_conventions`, `ui/console_share_compliance` | Parte del alto que toma la consola, de 0 a 1, junto al explorador, al registro, a las convenciones y al cumplimiento |
| `ui/hidden_sections` | Secciones ocultas de la columna derecha. Sin nada guardado, «Configuración del equipo» |
| `params/machine/<capability_id>` | Parámetros de las acciones `scope='machine'` |
| `params/tabs` | JSON con las pestañas abiertas de la marca, como `@tabs` de `params.json` |
| `machine/<CLAVE>` | Valores de las claves `scope='machine'` de `services/settings.py` |
| `machine/runners/<sistema>` | Modo de los runners de este equipo de ese sistema: `always`, `consola` u `off` (`own_runners.saved_mode`) |
| `machine/runner-machine/<sistema>` | Máquina de los runners de `linux` o `windows` en «Máquinas de runners», o vacío (`own_runners.machine`) |
| `machine/runner-name/<sistema>` | Nombre de los runners de esa máquina, guardado al elegirla (`own_runners.runner`) |
| `machine/runner-wish/<repo>` | JSON con las variables `RUNNER_` del repo que esperan máquina de su sistema (`own_runners.wished`) |
| `main_window/geometry` | Tamaño y posición de la ventana al cerrarse; se restaura al abrir |
| `main_window/state` | Estado de las barras de la ventana al cerrarse; se restaura al abrir |

## 5. Archivos que Consola escribe

### En el repo abierto

| Ruta | Quién | Qué |
|---|---|---|
| `.consola/config.env` | `envfile.save_config` | Regenerado desde el esquema |
| `.consola/params.json` | `services/params_store.py` | Parámetros, seguros y pestañas |
| `.consola/config.previous.env` | `envfile.keep_previous` | Los valores anteriores de los secretos que rompen algo al reemplazarse, con su fecha, el más nuevo al final |
| `.consola/.gitignore` | `envfile.ensure_ignored` | Ignora `config.env`, `params.json`, `screenshots/` y `publishable/`; `camera/` se versiona |
| `releases/<app>/<plataforma>.json` | `build_binary` | Manifiesto de release |
| `<app>/pyproject.toml` | `build_binary` | Solo si no había manifiesto: se crea en `0.0.0` |
| `<BACKUP_DIR>/<base>-<sello>.dump` | `backup_db` | Volcado `pg_dump -Fc`, rotado. `BACKUP_DIR` por omisión `.backups`, y puede ser absoluta: entonces no está en el repo |
| El manifiesto de versión | `bump_version` | Solo la línea de la versión |
| La carpeta de una pieza nueva, entera | `create_skeleton` | El esqueleto de una pieza |

### En el VPS

| Ruta | Quién |
|---|---|
| `<VPS_DEPLOY_DIR>/<repo>/…` | `build_binary`: el ejecutable, su manifiesto, su checksum y su manifiesto de release |
| Los paquetes de `packages.py` y `/usr/local/bin/uv` | `install_software` |
| `/swapfile` y su línea de `/etc/fstab`, de `swap.py` | `create_swap` |
| Lo que instalan `install.py` y `credentials.py` | `install_infra`, `load_credentials`, `load_setup_code`, `load_min_version` |
| `/tmp/consola-canone/` | `install_software`, `create_swap`, `install_infra`, `load_credentials`, `load_setup_code` y `load_min_version`; se borra al terminar |
| Lo que instala `runner.py` de canone, en la máquina de un runner | `runner_machines` y `runner_jobs`, que suben `/tmp/consola-runner.py` y lo borran al terminar |

### En este equipo

| Ruta | Quién |
|---|---|
| `~/.ssh/<VPS_KEY_NAME>` y su `.pub` | `ensure_local_keypair` |
| `~/.ssh/consola_backups` y su `.pub` | `install_infra`, con los respaldos encendidos |
| `<carpeta de los respaldos>/<app>`, un repositorio de restic | `vps_backups`, con `backup.ps1` o `backup.sh` de canone |
| `~/.ssh/known_hosts` | `refresh_known_host` (solo borra la entrada vieja) |
| Las herramientas de este equipo, `HKCU\Environment` y `~/.local/bin` | `prepare_machine`, con `setup.ps1` de canone |
| `conventions_read.json`, `conventions_doubtful.json` y `conventions_discuss.json`, junto a `Consola.ini` | `services/readings.py`: lista de `[página, sección, texto marcado]` |
| Las páginas de «Carpeta de canone» | `services/editing.py`: la convención que el usuario edita o mueve |
| `%LOCALAPPDATA%\Consola\cache` o `~/.cache/consola` | `services/cache.py` |
| `%TEMP%/consola_ssh/` | Sockets de multiplexado y el helper de contraseña |

## 6. Formato del manifiesto de release

```json
{
  "app": "app",
  "platform": "apk",
  "version": "1.4.23",
  "build": 319,
  "artifact": "app-release.apk",
  "sha256": "…",
  "published_at": "2026-09-21T12:00:00Z"
}
```

`build` solo aparece si el manifiesto del subproyecto usa `+N`. `sha256` solo si el artefacto es un archivo: el ejecutable empaquetado en carpeta es un árbol.

## 7. El catálogo, de un vistazo

72 capacidades. `C` = compuesta, `A` = atómica; `⌂` = `scope='machine'`.

| Grupo | Id | Botón | Tipo | |
|---|---|---|---|---|
| Ejecutar | `backend` | Levantar backend | A | `live`, vista web |
|  | `serve_vite` | Levantar SPA con Vite | A | `live`, vista web, `fanout` |
|  | `run_mobile` | Levantar app móvil | A | `live` |
|  | `run_python` | Levantar app de escritorio | C | `live`, `fanout` |
|  | `dev_env` | Levantar todo el entorno | C | `live`, concurrente, sin cuerpo |
| Compilar | `create_skeleton` | Crear esqueleto | A |  |
|  | `build_flutter` | Compilar app Flutter | A |  |
|  | `build_vite` | Compilar SPA | A |  |
|  | `build_binary` | Compilar ejecutable | C |  |
|  | `build_tailored` | Construir ejecutable a medida | A | `requires_repo: tailored` |
|  | `bump_version` | Subir número de versión | A | oculta |
|  | `clean_artifacts` | Borrar artefactos de build | A | destructiva |
| Imágenes | `generate_icons` | Generar íconos | A |  |
|  | `shoot_screens` | Sacar capturas | A |  |
|  | `render_shots` | Revelar capturas | A |  |
|  | `screenshots` | Capturar y publicar | C |  |
| Repositorio | `clone_repo` | Clonar repositorio de GitHub | A | `opens_repo`, ⌂ |
|  | `verify_canone` | Verificar con canone | A |  |
|  | `read_conventions` | Leer convenciones | A | ⌂, vista de convenciones |
|  | `verify_repos` | Verificar repos abiertos | A | ⌂, vista de cumplimiento |
|  | `update_copies` | Actualizar copias de canone | A | destructiva |
|  | `sync_common_files` | Copiar archivos comunes a otros repos | A | destructiva |
|  | `git_force_push` | Force push | A | destructiva |
|  | `git_force_reset` | Force reset | A | destructiva |
| Base de datos | `bootstrap_db` | Configurar base de datos | C |  |
|  | `enable_extensions` | Habilitar extensiones | A |  |
|  | `migrate_db` | Correr migraciones | C | `requires_repo: migrations` |
|  | `run_seeders` | Correr seeders | A |  |
|  | `run_mock_seeders` | Correr mock seeders | A |  |
|  | `explore_db` | Explorar datos | A | `live`, vista db |
|  | `ssh_tunnel` | Abrir túnel a Postgres | A | `background` |
|  | `backup_db` | Respaldar base de datos | A |  |
|  | `restore_db` | Restaurar base de datos | A | destructiva |
|  | `rebuild_db` | Reconstruir base | C | destructiva |
|  | `reinit_migrations` | Reiniciar historial de migraciones | C | destructiva, `requires_repo: migrations` |
|  | `teardown_db` | Borrar base y rol | C | destructiva |
| Despliegue | `publish_release` | Publicar versión | C |  |
|  | `deploy_version` | Desplegar versión | A |  |
|  | `systemd_action` | Control del servicio | A |  |
|  | `view_logs` | Ver logs del servicio | A | `live` |
|  | `upload_to_vps` | Subir artefacto al VPS | A | oculta |
|  | `upload_signing` | Subir firma a GitHub | A |  |
|  | `upload_token` | Subir token de Equipaggio a GitHub | A |  |
| VPS | `bootstrap_vps` | Configurar VPS | C | `writes_config` |
|  | `install_software` | Instalar paquetes base | A |  |
|  | `load_credentials` | Cargar credenciales | A | `writes_config` |
|  | `load_setup_code` | Código de instalación | A | `writes_config` |
|  | `load_min_version` | Versión mínima | A | `writes_config` |
|  | `reset_passkeys` | Restablecer passkeys | A | destructiva |
|  | `refresh_known_host` | Refrescar known_hosts | A |  |
|  | `update_cloudflare` | Actualizar Cloudflare | A |  |
|  | `health_check` | Health check | A |  |
|  | `view_events` | Ver eventos | A |  |
|  | `vps_backups` | Respaldos del VPS | A |  |
|  | `run_command` | Ejecutar comando | A |  |
|  | `ssh_login` | Abrir sesión SSH | A | interactiva |
|  | `revoke_ssh` | Quitar acceso SSH | C | destructiva |
|  | `clean_vps` | Vaciar VPS | A | destructiva |
| Runners | `runner_jobs` | Jobs propios | A |  |
|  | `runner_machines` | Máquinas de runners | A | ⌂ |
|  | `runners_status` | Estado de runners | A | ⌂ |
|  | `manage_runs` | Gestionar jobs | A | ⌂ |
| Pruebas | `manage_test_distro` | Distro de pruebas | A | ⌂ |
| Emuladores | `install_system_image` | Instalar imagen de sistema | A | ⌂ |
|  | `create_avd` | Crear AVD | A | ⌂ |
|  | `launch_emulator` | Abrir emulador | A | `live`, ⌂ |
|  | `view_emulator_log` | Ver log del emulador | A | `live`, ⌂ |
|  | `stop_emulator` | Apagar emulador | A | oculta, ⌂ |
|  | `purge_emulators` | Borrar AVDs e imágenes | A | destructiva, ⌂ |
| Equipo | `prepare_machine` | Preparar este equipo | A | ⌂ |
| Configuración | `export_settings` | Exportar configuración | A | ⌂ |
|  | `import_settings` | Importar configuración | A | destructiva, ⌂ |

## 8. Características y tipos de subproyecto

`services/targets.py` reconoce, hasta dos niveles de profundidad y salteando `node_modules`, `.git`, `.venv`, `build`, `dist`, `.consola`, `__pycache__` y `.dart_tool`, y dentro de una app Flutter también `android`, `ios` y `web`:

| Tipo | Marcador |
|---|---|
| `spa-vite` | `package.json` + un `vite.config.*` |
| `flutter-app` | `pubspec.yaml` |
| `flet-app` | `pyproject.toml` que menciona `flet`, más `src/main.py` o `main.py` |
| `fastapi-server` | `FastAPI(` en `app/main.py` o `main.py`, o `alembic.ini` + `app/main.py` |
| `python-app` | Manifiesto o `.venv`, más `src/main.py` o `main.py`, y que no sea servidor |

| Característica | Marcador |
|---|---|
| `migrations` | `alembic.ini` o `alembic/versions/` |

`MOBILE_APP` = Flutter + Flet; `DESKTOP_APP` = `python-app` + Flet. Una app Flet es móvil para los builds y de escritorio para el launcher, y eso es una propiedad de la carpeta, no una elección.

## 9. Estado de sesión (memoria)

| Clave | Ámbito | Quién la deja |
|---|---|---|
| `SERVER_PORT` | Proyecto | `resolve_server_port` |
| `@endpoints` → `backend`, `spa:<nombre>`, `explore_db:<scope>` | Proyecto | `ctx.serve` |
| La URL con contraseña del explorador | Proyecto | `ctx.publish` |
| `EMULATOR_SERIAL` | `@machine` | `launch_emulator` |

Estados de un endpoint: `starting`, `ready`, `down`.
