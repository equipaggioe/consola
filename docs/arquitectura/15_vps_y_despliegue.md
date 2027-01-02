# 15 · VPS y despliegue

## 1. Cómo se llega

`services/ssh.py::resolve_remote(config)` arma un `Remote` (host, usuario, llave y puerto) desde `VPS_IP`, `VPS_USER`, `VPS_KEY_NAME` y `VPS_SSH_PORT`.

| Detalle | Por qué |
|---|---|
| `-n` salvo que se pida TTY | Estos comandos no leen teclado; sin cerrar el stdin, `ssh` lo reenvía y el comando remoto puede esperar un EOF que nunca llega |
| `ConnectTimeout=15` y `BatchMode` en las consultas | Una consulta corta no debe colgar la interfaz |
| `ServerAliveInterval=15` y `ServerAliveCountMax=4` | Un VPS que deja de responder a mitad de un comando lo termina con error en un minuto a lo más, y en Windows en unos 30 s, porque su TCP se rinde antes; sin esto, `ssh` espera sin límite y la tarea también. Un comando que tarda sin escribir nada no se corta: su VPS sigue respondiendo |
| `StrictHostKeyChecking=accept-new` | La primera conexión a un VPS anota su huella: con `BatchMode`, sin esto, un VPS nuevo o recién olvidado da «No se entra». Una huella que cambió sigue cortando |
| Multiplexado (`ControlMaster`) en POSIX | Cinco `scp` seguidos abren una sola conexión TCP. **Desactivado en Windows**: el ControlMaster de Win32-OpenSSH emula sockets Unix con pipes y falla al reusarlos |
| `ExitOnForwardFailure` en los túneles | Sin él, un puerto local ocupado deja a `ssh` vivo sin reenviar nada y la conexión cae en lo que ya escuchaba ahí |
| `-p` en `ssh` y `-P` en `scp` con `VPS_SSH_PORT` | Detrás del NAT del proveedor, el SSH entra por el puerto que reenvía a su 22 (`nat.md` de canone). Va en cada `ssh` y `scp`, en los túneles, en la terminal externa y en la entrada con contraseña de «Poner llave»; con el 22 no va nada. «Refrescar known_hosts» borra `[host]:puerto`: con otro puerto, `ssh-keygen -R host` no encuentra la entrada ([ADR-0106](../adr/0106-una-vps-detras-de-nat-se-describe-con-su-puerto-ssh-y-su-proxy.md)) |
| `scp -r` al **padre** del destino | `scp -r origen destino` copia dentro del destino cuando este ya existe: apuntar a la ruta final deja `.../dist/dist` a partir de la segunda vez |

### Root, la cuenta y `sudo`

`vps_setup.access` entra por la cuenta de `VPS_USER` si la llave ya la deja entrar, y si no, por root con la misma llave: root entra solo hasta que `install.py` lo deja afuera ([ADR-0066](../adr/0066-configurar-vps-prepara-la-maquina-y-corre-install-py.md)). Con la cuenta, lo que pide root va por `sudo -S`, con la contraseña por stdin (`ssh.run(..., stdin_text=...)`): sale de `SUDO_PASSWORD` o se pide una vez por sesión y queda en memoria (`services/session.py`).

Lo que va por stdin no pasa por el log. Un comando que lee stdin se lanza sin `-n`; los demás lo llevan, porque `ssh` reenviaría el stdin y el comando remoto podría esperar un EOF que no llega.

## 2. El despliegue

El despliegue lo hacen los programas de canone ([ADR-0059](../adr/0059-desplegar-con-los-programas-de-canone.md)). Consola prepara la máquina y corre `install.py` y `credentials.py` (§4), y publica, firma y despliega versiones (§4b). No clona el repo en el VPS ni escribe configuración de servicios: eso lo instala `install.py`.

**Regla:** lo que deja un cambio permanente en un VPS lo hace un programa de canone. Si canone no lo trae, se agrega primero a canone. No alcanza a lo que corre en este equipo (compilar, crear el tag, firmar), a correr lo que canone ya instaló (`deploy.py`, `credentials.py`, `systemctl`, los registros, la salud). Hoy la incumplen «Quitar acceso SSH» y el ámbito remoto de los botones de base (30).

Este documento describe los botones que siguen alcanzando el VPS.

## 4. Configurar VPS

«Configurar VPS» (`bootstrap_vps`) encadena siete pasos, que se pueden volver a correr porque cada uno detecta lo que ya está ([ADR-0066](../adr/0066-configurar-vps-prepara-la-maquina-y-corre-install-py.md)):

| Paso | Qué hace |
|---|---|
| Poner llave (`install_key`) | Crea la llave `VPS_KEY_NAME` en `~/.ssh` si falta. Si no entra ni como la cuenta ni como root, entra una vez como root con su contraseña, la del proveedor, de `ROOT_PASSWORD` o pedida: sube `authorize.py` de canone y lo corre con la llave, que queda en el `authorized_keys` de root ([ADR-0084](../adr/0084-configurar-vps-pone-la-llave-con-la-contrasena-de-root.md)). Si root no entra con la contraseña, el error trae la llave pública para agregarla a mano desde la consola web del proveedor: OpenSSH, por defecto, no deja entrar a root con contraseña (`PermitRootLogin prohibit-password`), y `ssh` lo dice igual que una contraseña mal escrita. Visto el 2026-12-11 en el Debian 13 de TierHive. `scp` y `ssh` leen una contraseña solo de una terminal, así que la toman de `SSH_ASKPASS`: un script de `HOST.askpass` que la imprime desde el entorno, sin que pase por un argumento, un archivo ni el log |
| Paquetes y uv (`install_software`) | Corre `packages.py` de canone, que tiene la lista («Máquina» de [`despliegue.md` de canone](https://github.com/equipaggioe/canone/blob/main/plataformas/despliegue.md#máquina)), con las opciones de `install.py` que agregan un paquete y las que pide el código: `--extension` por cada una de `DB_EXTENSIONS`, `--turn` si `Settings` declara `turn_secret` (`canone.calls`, [ADR-0085](../adr/0085-turn-sale-de-turn-secret.md)), `--mail <EMAIL_BOUNCE_DOMAIN>` si declara `mail_secret` (`canone.mail_host`), `--central` si el repo es equipaggio o, si no, `--logs` con `LOGS`, `--java` por cada pieza en Java que el `release.yml` del repo compila con `scripts/java.py` de canone (`canone.package_args`, `canone.java_pieces`), y `--browser` por cada tarea de `BROWSER_TIMERS`, que instala Chromium (`canone.browsers`, ADR-0172 de canone). Si la máquina no tiene `python3`, lo instala con apt antes, porque `packages.py` corre con él. Después corre `uv.py`, y `goatcounter.py` si el repo tiene landing: `install.py` no sigue sin GoatCounter, que cuenta las visitas de la landing («Estadísticas» de `despliegue.md` de canone) |
| Swap (`create_swap`) | Corre `swap.py` de canone, que crea `/swapfile` con lo que le falta al swap para llegar a la memoria y lo agrega a `/etc/fstab`; con eso, no cambia nada. Sin swap, `install.py` falla |
| Proxy del proveedor (`measure_proxy`) | Corre `proxies.py` de canone («Caddy» de [`nat.md` de canone](https://github.com/equipaggioe/canone/blob/main/plataformas/nat.md#caddy)), que durante unos segundos da la dirección de cada conexión al 80 o al 443 que abre con un encabezado PROXY: los chequeos de salud del proxy del proveedor llegan solos, cada pocos segundos y uno por región, sin DNS ni visitas. Con el 443 libre, antes de `install.py`, escucha ahí; con Caddy en el 443, lee los paquetes. Si lo que da difiere de `VPS_PROXY`, la reemplaza en `config.env`: una región nueva entra y una quitada sale, y el paso siguiente reinstala con ellas. Sin nada, `VPS_PROXY` queda como está, y avisa si tenía valor (`canone.proxies`) |
| Infraestructura (`install_infra`) | Corre `install.py` con `canone.install_args`. La memoria de Valkey es `VALKEY_MEMORY`; vacía, lee `/proc/meminfo` del VPS y toma el `VALKEY_PERCENT` de `MemTotal` (`canone.valkey_memory`, [ADR-0086](../adr/0086-la-memoria-de-valkey-sale-de-un-valor-o-de-un-porcentaje.md)), y lo dice en el log. Van solo los datos de la máquina. Lo que declara cada versión, como sus tareas, sus piezas, `permissions` y `UPLOAD_MB`, viaja en el `release.json` del release, y lo aplica `deploy.py` (ADR-0336 de canone). Sin la carpeta `landing/` va `--without landing`, que deja fuera las estadísticas (`canone.has_landing`). Va con `--mail <EMAIL_BOUNCE_DOMAIN>` si `Settings` declara `mail_secret`, el secreto con que la app recibe el correo de Postfix y que escribe `install.py`, no «Cargar credenciales»: Postfix se presenta con ese host y recibe para él (`canone.mail_host`, «Correo» de `despliegue.md` de canone). Cada dominio de `MAIL_DOMAINS` va como `--mail-domain`, y Postfix recibe también para él; cada corrida pasa la lista entera, así que un dominio que se borra de la clave deja de recibirse. `MAIL_DOMAINS` sin `mail_secret` corta, nombrando la clave que hay que borrar. Va con `--central` si el repo es equipaggio, por el `<app>` de su `origin`, y entonces sin `--logs`: la máquina de equipaggio recibe el journal de las demás y no se envía a sí misma (`canone.central`, «Registros» de `despliegue.md` de canone). No es una clave de `config.env`: no se elige, lo decide qué repo es. Cada dirección de `VPS_PROXY` va como `--proxy`, la del proxy TCP del proveedor que pone el encabezado PROXY (`nat.md` de canone). Con `--proxy` y llamadas, avisa en el log que detrás de NAT TURN no tiene por dónde entrar, y sigue ([ADR-0106](../adr/0106-una-vps-detras-de-nat-se-describe-con-su-puerto-ssh-y-su-proxy.md)). Va con `--development` si el `README.md` dice `Estado: en desarrollo` ([16](16_base_de_datos.md) §6). La primera vez, como root por `ssh -tt`, y escribe la contraseña de la cuenta recién cuando aparece cada pregunta (`process.converse`); después, con `sudo` |
| Credenciales (`load_credentials`) | Pasa a `credentials.py`, por stdin, una línea `campo=valor` por credencial (`canone.credential_lines`, [13](13_configuracion_y_persistencia.md) §2). Corta antes de enviar si falta un valor, si `config.env` tiene una clave sin fuente o si una mínima de `MIN_CLIENT_VERSIONS` no es un release publicado (`vps_setup.check_minimums`, abajo). «Cargar credenciales» ofrece una casilla por cada secreto que `Settings` declara, y una para `RESTIC_PASSWORD` (`canone.renewable_secrets`), ninguna marcada, en dos listas: «Secretos» y «Secretos maestros», aquellos de los que depende algo más: al reemplazarse pierden algo guardado o dejan un paso a mano (`canone.replacing`, [ADR-0142](../adr/0142-todo-secreto-se-puede-renovar-y-dice-que-rompe.md)). El tooltip dice si `config.env` lo tiene y, de los maestros, qué rompe. Uno que `config.env` ya tiene sale deshabilitado hasta marcar «Reemplazar los que ya tienen valor», que siempre está habilitada; la llave de webhooks que da Equipaggio no, porque se copia también sobre un valor (`catalog.queried_needs`). Consigue los marcados sin valor, y corta si uno está vacío en `config.env` y el VPS ya lo tiene en `/etc/credstore.encrypted/<app>/` (`canone.stored_command`); con esa casilla, que va al final, en «Opciones», renueva todos los marcados de las dos (`vps_setup.wanted_secrets`, [ADR-0150](../adr/0150-los-secretos-maestros-comparten-la-casilla-de-reemplazar.md)). Un clic en el título de una lista los marca todos ([ADR-0141](../adr/0141-renovar-todos-los-secretos-es-marcar-la-lista-y-reemplazar.md)). Los guarda en `config.env` justo antes de cargarlos, y el log dice sus nombres. Lo elegido no se guarda para la próxima corrida (`AxisDef.remembered`). El paso de «Configurar VPS» siempre los exige ([ADR-0098](../adr/0098-cada-secreto-se-genera-si-se-elige-y-reemplazar-es-un-parametro.md)). De dónde sale cada uno está en «Secretos que da Equipaggio», abajo |
| Último release (`vps_release.deploy_latest`) | Despliega el release que GitHub da como `latest`, si tiene su firma, con la misma comprobación de la llave que «Desplegar» de «Publicar versión». Si `/srv/<app>/current` ya es ese release, no hace nada ([ADR-0067](../adr/0067-publicar-version-sube-el-ultimo-tag-de-origin.md)) |

«Código de instalación» (`load_setup_code`) carga en el VPS el código con que se registra el primer superadministrador (`autenticacion.md` de canone, «Superadministrador»): el de `SETUP_CODE`, o, si está vacío, uno de 6 dígitos que genera, guarda en `config.env` y muestra en el log (`vps_setup.setup_code`). «Cargar credenciales» hace lo mismo cuando `Settings` declara `setup_code`. Le pasa a `credentials.py` solo la línea `setup_code=…`: `credentials.py` escribe solo los campos que recibe y reinicia el servidor. Al terminar bien, «Código de instalación», «Cargar credenciales» y «Configurar VPS» hacen que el formulario de la configuración del repo vuelva a leer `config.env` (`Capability.writes_config`), para que «Guardar» no escriba encima el valor viejo. Si fallan, el formulario toma del archivo los campos sin cambios por guardar (`EnvPanel.take_written`): pudieron escribir algo antes de fallar.

«Versión mínima» (`load_min_version`) fija la versión mínima de una pieza, que el servidor lee de `min_client_versions` (`transversal.md` de canone, «Versión mínima de cliente», [ADR-0136](../adr/0136-la-version-minima-se-elige-entre-los-releases-publicados.md)). El eje «Pieza» lista las piezas que el repo publica, las de sus variables `RELEASE_<PIEZA>_<PLATAFORMA>` en `true` (`catalog.PUBLISHED_PIECES`, `canone.published_pieces`), y el eje «Versión», los releases firmados, como «Desplegar versión». Pone la versión elegida, sin la `v`, como mínima de esa pieza en `MIN_CLIENT_VERSIONS` y conserva las demás. Antes de guardar y de cargar, corta si alguna mínima de una pieza publicada no es la versión de un release firmado (`canone.unpublished_minimums`): una mínima mayor que todas las publicadas deja fuera a toda la app, sin versión a la que actualizar. Una clave que no es una pieza publicada, como el `Dart` de las apps de antes del `User-Agent` de pieza, no se compara. Guarda la clave en `config.env` y le pasa a `credentials.py` solo la línea `min_client_versions=…`, que reinicia el servidor. «Cargar credenciales» hace la misma comprobación con lo que tenga `config.env`, y con `{}` no le pregunta nada a GitHub.

«Restablecer passkeys» (`reset_passkeys`) es el último recurso de una cuenta que perdió sus passkeys, como un superadministrador al que le robaron la única (`autenticacion.md` de canone, «Recuperación»). Pregunta el correo o el teléfono de la cuenta, entra como `VPS_USER` y corre con `sudo` `python -m app.tasks reset-passkeys <dirección>` en la línea de `systemd-run` de «Procesos» de `despliegue.md` de canone (`vps.command_task`). El servidor borra las passkeys y las sesiones de la cuenta, avisa a sus direcciones y escribe un código de recuperación de 10 minutos, que Consola muestra en el log. El titular lo escribe en «Tengo un código de recuperación» del panel y crea una passkey nueva. Es destructiva sobre el VPS y su base: borra filas de producción.

Antes de correr, «Instalar paquetes base» y «Configurar VPS» muestran arriba de sus parámetros, como casillas deshabilitadas, todos los paquetes que `packages.py` puede instalar (`--list --all`, `canone.installable`), marcados los que va a instalar con las opciones de `config.env` y del repo (`--list`, `canone.packages`). No se eligen ahí: los deciden `config.env` y el repo. Corre `packages.py` de `CANONE_DIR` con el Python de este equipo, sobre el `config.env` guardado, y se vuelve a preguntar al guardarlo (`Capability.preview`, `catalog.preview_checks`). Si no se puede preguntar, en su lugar va el motivo.

Una tarea, una pieza o un permiso nuevos no piden volver a «Configurar VPS»: los aplica la versión que los trae, al desplegarse, y volver a una versión anterior devuelve los suyos. Solo lo pide lo que cambia en la máquina. Si la versión necesita un paquete que falta, como Chromium por una tarea de `BROWSER_TIMERS` o el JRE por una pieza en Java, `deploy.py` no la despliega y lo dice. «Configurar VPS» instala el paquete y, con «Último release», la despliega: las opciones `--browser` y `--java` de `packages.py` salen de la copia del repo. `install.py` falla sin cambiar nada si la versión activa no tiene `release.json`: primero se despliega una que lo tenga.

El DNS tiene que apuntar al VPS antes de correrla: «Actualizar Cloudflare» deja el registro A de `DOMAIN`, el único host de la app —la landing, la web y el panel van en rutas de él, también la API de un repo sin piezas web—, en la IP, sin el proxy de Cloudflare, y lo crea si falta en la zona `CF_DOMAIN_NAME` ([ADR-0088](../adr/0088-actualizar-cloudflare-apunta-cada-host-de-la-app-sin-proxy.md), [ADR-0101](../adr/0101-la-app-tiene-un-solo-host-y-la-web-y-el-panel-van-en-su-ruta.md)). Si no, Caddy se queda sin certificado y sus reintentos se espacian: el 2026-11-02 esperaba 20 minutos, y hubo que reiniciarlo para que lo pidiera al crear los registros. Let's Encrypt es el único emisor que responde: el Caddy 2.6.2 de Debian prueba ZeroSSL después, y ZeroSSL lo rechaza con `caddy_legacy_user_removed`.

Los programas salen de `plantilla/infra/` de la copia local de canone (`CANONE_DIR`), que se sube a `/tmp/consola-canone` y se borra al terminar. `<app>` y `--owner` salen de `git remote get-url origin`.

### Datos que salen de los certificados de Play

Play firma cada app con tres llaves suyas: una para Android 16 o anterior, y dos para la firma híbrida de Android 17. «Cargar credenciales» calcula de `PLAY_CERTIFICATES` lo que declare `Settings`, siempre y sin una casilla, porque del mismo certificado sale siempre lo mismo (`services/tasks/play.py`, [ADR-0162](../adr/0162-los-datos-de-play-salen-de-sus-certificados-al-cargar-las-credenciales.md)):

| Dato | De dónde sale |
|---|---|
| `app_origins` | La llave de subida, y los tres certificados de cada app |
| `sms_hashes` | El primer certificado de cada app, `deployment_cert.der`. El SMS lleva un solo hash: una app que no se instaló desde Play no completa el código sola |
| `landing/static/.well-known/assetlinks.json`, si existe | Las mismas huellas que `app_origins`, por app. Va con la web: si cambia, el log pide hacer commit y publicar una versión |

El certificado de la llave de subida lo lee `keytool` de `UPLOAD_KEYSTORE`. Una app sin certificados usa la llave de subida, con un aviso; si tampoco la hay, corta antes de cambiar nada. Sin certificados de ninguna app, los campos van como están escritos.

### Secretos que da Equipaggio

En un producto, los tres que Equipaggio también tiene que conocer los da él ([ADR-0139](../adr/0139-consola-pide-a-equipaggio-las-credenciales-que-el-da-y-renueva-todas-con-una-casilla.md)). Los demás son bytes al azar que genera Consola (`canone.GENERATED`), y en el repo de Equipaggio, que no declara `equipaggio_key`, también esos.

| Campo | Sin «Reemplazar» | Con «Reemplazar» |
|---|---|---|
| `equipaggio_key` | La primera clave del cliente. Si Equipaggio ya le dio una, corta: solo guarda su SHA-256 | Una nueva, y la anterior deja de servir |
| `equipaggio_webhook_key` | La llave pública en uso, aunque `config.env` ya tenga otra | La de un par nuevo |
| `health_token` | El que manda el monitor de Equipaggio | Uno nuevo, también en el monitor. Si Equipaggio no vigila `/api/health/events` del producto, se genera aquí |

`vps_setup.ask_equipaggio` se los pide a la API de Equipaggio, `POST /api/credentials` (`api/equipaggio.py`), con `EQUIPAGGIO_API_KEY`: una clave que se crea en «Clientes» de su panel y se escribe una vez en «Configuración del equipo», donde se ve con «Cargar credenciales» abierta, marque lo que marque ([ADR-0140](../adr/0140-consola-pide-las-credenciales-a-la-api-de-equipaggio-con-una-clave-de-api.md)). Manda el nombre del repo, `DOMAIN`, los campos y si se renuevan, y Equipaggio registra el cliente con ese nombre si no existe (`17_webhooks.md` de equipaggio, «Las credenciales de un producto»). Se consulta después de comprobar todo lo demás y de subir los programas: si algo falta, Equipaggio no cambia.

### Secretos maestros

Generar uno vacío no rompe nada. Al reemplazar uno con valor, el anterior queda en `.consola/config.previous.env`: si se vuelve a poner en `config.env` y se carga, se lee otra vez lo que cifró. Si solo lo tenía el VPS, no queda copia, y el log lo dice.

| Campo | Qué pasa al reemplazarlo |
|---|---|
| `RESTIC_PASSWORD` | Los respaldos fallan hasta agregarla al repositorio con `restic key add`, y los viejos se abren solo con la anterior |
| `biometric_key` de presenze | No se leen las imágenes guardadas |
| `webhook_key`, `probe_token_key` y `dkim_domains_key` de Equipaggio | No se lee lo cifrado en la base: hay que renovar la llave de webhooks de cada cliente, el token de salud de cada producto o registrar otra vez los dominios propios |
| `dkim_private_key` de Equipaggio, sin `CF_API_TOKEN` | Los correos no pasan DKIM hasta publicar la otra mitad en el DNS. Con él, la publica Consola y no es maestro |
| `license_signing_key` de Equipaggio | Las apps publicadas rechazan las licencias hasta publicarlas con la otra mitad |
| `jwt_key` de servizio | Las terminales se vuelven a vincular |
| `secret_key` de Concordia | Se dejan de reconocer los correos vetados. En Navetta y Vettore solo cierra sesiones, y no avisa (`canone.SIGNS_ONLY`) |

`dkim_private_key` y `license_signing_key` los genera `generate-credentials` del servidor de Equipaggio, y el log muestra su mitad pública (`vps_setup._pairs`).

### Secretos que dan otros proveedores

`services/tasks/issue.py` los pide por su API ([ADR-0143](../adr/0143-consola-pide-a-stripe-google-y-cloudflare-los-secretos-que-dan.md)). Crea el nuevo, lo guarda en `config.env`, lo carga en el VPS y después borra el anterior. Si algo falla antes de guardarlo, borra el nuevo; si falla el VPS, quedan los dos y el log lo dice. Si falta con qué pedirlo, la casilla va deshabilitada y su tooltip dice qué (`issued.unavailable`).

| Campo | A quién | Cómo | Qué necesita |
|---|---|---|---|
| `stripe_webhook_key` y `stripe_webhook_secret` | Stripe (`api/stripe.py`) | Otro webhook para `https://<DOMAIN>/api/webhooks/stripe`, con los eventos y la versión del que hay; el primero, con `issued.STRIPE_EVENTS` | `stripe_key` o `stripe_secret_key`, y `DOMAIN` |
| `firebase_credentials` | Google, con `gcloud` | Otra clave de la misma cuenta de servicio; la primera, de la cuenta `firebase-adminsdk` del proyecto que dice `google-services.json` | `gcloud` con una sesión que pueda crear claves de la cuenta |
| `google_maps_api_key` | Google, con `gcloud` | Otra clave del mismo proyecto, con las mismas restricciones. La borrada se recupera durante 30 días | `gcloud`, y que ya haya una |
| `dkim_private_key` y `dkim_selector` | Cloudflare | La genera Equipaggio, y Consola publica su mitad con un selector nuevo y espera hasta 3 minutos a que la dé el DNS público (`api/dns.py`). El registro anterior queda, y el log pide borrarlo en unos días | `CF_API_TOKEN` con la zona de `EMAIL_FROM` |

Una clave nueva de Google puede tardar 60 segundos o más en servir, según su documentación: Consola espera 60 antes de cargarla.

No se ofrecen:

| Qué | Por qué |
|---|---|
| `stripe_key`, `stripe_secret_key`, `GITHUB_TOKEN`, `google_play` y `apple_store` | Se cambian en el panel de su proveedor |
| `turn_secret` y `mail_secret` | Los escribe `install.py`, que conserva los que hay |

## 4b. Versiones

Un tag `vX.Y.Z` hace que el `release.yml` del repo publique el artefacto y su `.sha256`; Consola firma el `.sha256` y el VPS lo instala con `deploy.py`, que `install.py` dejó como `/usr/local/sbin/<app>-deploy` ([ADR-0067](../adr/0067-publicar-version-sube-el-ultimo-tag-de-origin.md)). Lo de GitHub va por `gh`, con `--repo <dueño>/<app>` de `git remote get-url origin`.

«Publicar versión» (`publish_release`):

| Paso | Qué hace |
|---|---|
| Crear tag (`create_tag`) | Con cambios sin commitear, el tag no los lleva: corta y los nombra, salvo que esté marcada «Ignorar cambios sin commitear» (`ignore_changes`): entonces solo avisa. No pregunta. Con commits que origin no tiene, corta y dice cuántos, salvo que esté marcada «Ignorar commits sin empujar» (`ignore_unpushed`): entonces avisa, y salen con el tag, que empuja `HEAD`. Sin rama en origin, corta siempre. ([ADR-0128](../adr/0128-los-commits-sin-empujar-avisan-si-se-marca-ignorarlos.md)) Sube el tag `v*` más alto de origin según el eje `part` (`canone.next_tag`). Antes del tag, `raise_version` escribe esa versión en el manifiesto de cada pieza (`versioning.piece_manifests`: cada carpeta del raíz salvo `brand/`, `docs/`, `packages/` y `scripts/`), con `uv version <versión> --no-sync` en una pieza de Python con `uv.lock`, sube en uno el número de build de cada app (el `+N` de `pubspec.yaml`, `build_number` de Flet y `versionCode` de Android) y lo commitea como «Sube la versión a X.Y.Z» («Versiones» de `despliegue.md` de canone). Si las piezas ya declaran esa versión, como al retomar un tag cuyo commit salió, no toca nada; si un manifiesto tiene cambios sin commitear, corta. Crea el tag anotado sobre ese commit y empuja los dos juntos, con `--atomic`. Busca la corrida de `release.yml` del tag por la ruta de su workflow, en `GET /repos/{dueño}/{app}/actions/runs` (`vps_release.release_run`): `gh run list --workflow` solo encuentra el archivo en la rama por omisión, y el repo puede traer `release.yml` en la rama que etiqueta. Además tiene que ser del commit del tag (`head_sha`): un tag borrado y vuelto a crear deja las corridas del viejo con el mismo nombre, y hasta que GitHub crea la nueva, la vieja pasaba por ella. Visto el 2026-11-24 con `v0.1.3` de equipaggio, que tenía una corrida terminada del 2026-11-02. Pregunta su estado con `gh run view` cada 15 s; si no termina bien, muestra `--log-failed` y corta |
| Firmar release (`sign_release`) | Baja `<app>-<tag>.sha256`, lo firma con `ssh-keygen -Y sign -n deploy` y `VPS_KEY_NAME`, y sube la `.sig` con `--clobber`. Si ya hay una `.sig` hecha con `VPS_KEY_NAME`, no firma; si la hizo otra llave, avisa y firma de nuevo. La llave que firmó se lee de la propia firma (`canone.signer`) |
| Desplegar (`deploy_release`) | Si `/srv/<app>/current` ya es esa versión, dice que ya está desplegada y no corre `deploy.py`, que cortaría con «is already live»: pasa al retomar sin «Crear tag» una publicación que ya llegó al VPS. Corta si la llave que firmó el release no está en `/etc/<app>/allowed_signers` del VPS (`canone.signers`, `canone.public_keys`): si es la de `VPS_KEY_NAME`, dice que se agrega con «Instalar infraestructura»; si no, que se firme de nuevo. `deploy.py` solo diría «No principal matched». Después, `sudo /usr/local/sbin/<app>-deploy <tag>` desde la cuenta que administra (`canone.deploy_command`) |

Antes de crear el tag, «Crear tag» avisa por cada job de `ci.yml` o `release.yml` cuyo `RUNNER_<JOB>` pide un runner propio que no está conectado: el job esperaría en la cola de GitHub. De la matriz de escritorio cuentan solo los sistemas que el repo publica. Pregunta a `GET /repos/{dueño}/{app}/actions/runners` (`runners.runners_ready`, `canone.waiting`). Avisa y sigue.

Sin «Crear tag», firma y despliega el último release publicado.

«Desplegar versión» (`deploy_version`) corre `deploy_release` con un tag del eje `version`, que lista los releases publicados con su firma (`catalog.RELEASES`, `canone.signed`), sin cache. Una versión que sigue en `/srv/<app>/releases/`, donde quedan las cinco más nuevas, `deploy.py` la vuelve a poner activa sin instalarla, si sus migraciones son las de la activa; si no, corta. Pedir la que ya está activa corta con `already live`, y el botón termina con error. Probado el 2026-11-26 en el VPS de prueba con `v0.1.5` y `v0.1.6`, sin migraciones entre las dos: de `v0.1.6` a `v0.1.5` y de vuelta, `current` cambia, el servidor sigue activo y `/api/health` responde 204. El corte por migraciones distintas está sin probar.

Lo que hace `deploy.py` en cada caso, comprobado el 2026-11-02 con versiones de prueba. En todos los que fallan, el botón termina con error:

| Caso | `current` | Servidor |
|---|---|---|
| Migra y arranca | La nueva | Arriba |
| No migra y no arranca | Vuelve a la anterior | Arriba. La carpeta nueva queda en `releases/` |
| La migración falla | Sigue la anterior, y la carpeta nueva se borra | Arriba, con la base sin cambios |
| Migra y no arranca | Se queda en la nueva | **Caído hasta publicar otra versión.** `systemctl is-active` puede decir `active` mientras reinicia: «Health check» es lo que lo detecta |
| Versión ya podada, con la base más nueva | No cambia, porque la migración falla | Arriba |
| Release sin firma | No cambia | Arriba. «Desplegar versión» no lo lista |

Desde entonces, `deploy.py` de canone cambió en un caso (leído el 2026-11-25, sin probar): cuando
no migra y no arranca, borra la carpeta nueva de `releases/`, para que el tag entre otra vez cuando
se arregle.

## 5. Los servicios del VPS

`systemd_action` y `view_logs` operan las unidades que instala `install.py`, más Caddy y coturn. Todas se reinician, se paran y se leen igual, así que `service` es **un eje**, no un botón por servicio ([ADR-0077](../adr/0077-el-eje-de-servicios-pregunta-al-vps-que-unidades-existen.md), [ADR-0068](../adr/0068-el-eje-de-servicios-sale-de-las-unidades-de-canone.md)).

| Valor del eje | Unidad |
|---|---|
| `server` | `<app>` |
| `valkey` | `valkey-server@<app>` |
| `sweep`, `purge`, `dump`, `backup` | `<app>-<valor>` |
| `caddy`, `coturn` | Con ese nombre |
| `java:<pieza>` | `<app>-java@<pieza>`, por cada instancia que el VPS tiene cargada |
| `task:<tarea>` | `<app>-task@<tarea>`, por cada timer que el VPS tiene cargado (ADR-0151 de canone). Arrancarla corre una vuelta, y su journal es el de sus vueltas |
| `browser:<tarea>` | `<app>-browser@<tarea>`, por cada timer que el VPS tiene cargado (ADR-0172 de canone), como `task:<tarea>` |
| `worker:<tarea>` | `<app>-worker@<tarea>`, por cada instancia que el VPS tiene cargada (ADR-0251 de canone). Corre sin timer, y su journal es el de sus vueltas |

`<app>` sale de `git remote get-url origin`, y `vps.resolve_service` traduce el valor a la unidad. Los valores que se ofrecen no se enumeran: `vps.installed_services` pregunta cuáles existen en **este** VPS, piezas en Java y tareas incluidas, en una sola consulta, y el resultado se cachea por host. Si no se puede preguntar, el panel muestra el motivo en lugar del eje y el botón queda bloqueado ([ADR-0076](../adr/0076-un-fallo-al-consultar-o-al-guardar-en-cache-se-dice.md)).

Las piezas en Java no se preguntan una por una: `systemctl cat` responde que existe cualquier instancia de `<app>-java@` en cuanto la plantilla está instalada (comprobado el 2026-11-14 con `presenze-java@noexiste`). Se listan con `systemctl list-units --all '<app>-java@*'`, en la misma consulta, y así el eje ofrece las que `install.py` habilitó, no las que el repo declara. Los workers, igual, con `'<app>-worker@*.service'`. Las tareas, igual, por sus timers `'<app>-task@*.timer'` y `'<app>-browser@*.timer'`: la instancia del servicio solo aparece después de su primera vuelta. Probado el 2026-11-16 contra el VPS de concordia: el eje ofrece `task:compliance` y `task:safety`.

`vps.unit_installed` pregunta con `systemctl cat`, que encuentra la unidad esté donde esté su archivo: las de un paquete apt viven en `/lib/systemd/system`.

`start` y `restart` sobre `backup` cortan: el respaldo lo pide la receptora ([ADR-0073](../adr/0073-el-respaldo-no-se-arranca-desde-control-del-servicio.md)).

Actuar sobre una unidad y leer su journal piden root: van por `vps_setup.Access`, con `sudo -S` y la contraseña por stdin (§1).

## 6. Deshacer

«Vaciar VPS» (`vps_setup.clean_vps`) sube `plantilla/infra/` de canone y corre `uninstall.py <app> <nivel>` desde la cuenta que administra, con `sudo` ([ADR-0083](../adr/0083-vaciar-vps-corre-uninstall-py-de-canone.md)). Cada nivel incluye al anterior:

| Nivel | Qué borra `uninstall.py` |
|---|---|
| Base (`database`) | Detiene el servidor y sus timers, y borra la base, sus tres roles, sus credenciales, su línea de `pg_hba.conf` y `pg_ident.conf`, los archivos de los usuarios y el dump. «Configurar VPS» los vuelve a crear |
| App (`app`) | Cada unidad, sitio, credencial, cuenta y carpeta de la app |
| Máquina (`machine`) | El swap, uv, el túnel del journal y los archivos que `install.py` escribe para toda la máquina y ningún paquete trae. Los paquetes quedan, con lo que `install.py` sobrescribió en ellos, como el `Caddyfile`: dejar el VPS como lo entrega el proveedor es reinstalarlo desde su panel, y después «Configurar VPS» |

Ningún nivel toca la cuenta que administra, sus llaves ni `00-<app>.conf`, y root sigue bloqueado: después se vuelve a entrar por la misma cuenta. El simulacro corre `uninstall.py --dry-run`, que lista lo que haría; lo demás pasa por el seguro de los objetivos `vps` y `db` ([14](14_seguro_de_destructivos.md)).

Probado el 2026-11-25 contra el VPS de prueba de `equipaggio`, sin la UI: el simulacro en los tres
niveles, y después el nivel `machine` de verdad. Dejó la máquina sin `/srv/<app>`, `/etc/<app>`,
`<app>-deploy`, swap, uv ni la cuenta `<app>`, con la cuenta que administra entrando por su llave.
Sin túnel de registros, `systemctl disable` avisa que `wg-quick@logs.service` no existe y
`uninstall.py` termina bien igual. Después, «Configurar VPS» volvió a instalar todo hasta
«Cargar credenciales» (18 credenciales).

`revoke_ssh` muestra la huella exacta que va a sacar antes de tocar nada: revocar la llave equivocada deja el servidor inalcanzable. Sus dos lados son desmarcables por separado. Si no se puede sacar la llave del VPS —no entra, la línea no está o es la última—, corta y deja el par local.

## 7. Runners

Los runners propios de GitHub Actions los instala canone: `runner.py` en un Debian 13 y `runner.ps1` en Windows (`runner.md` de canone). Consola los corre desde `plantilla/runner/` de `CANONE_DIR`, y le da a cada uno, por stdin, un token de GitHub por repositorio, que pide con `gh api -X POST repos/<dueño>/<repo>/actions/runners/registration-token` o `remove-token` (`runners._tokens`). El dueño es la cuenta de `gh`.

Los runners de todos los repos corren en una máquina de Linux y una de Windows, y un sistema puede no tener ninguna. Se eligen en la marca con «Máquinas de runners». Cada repo elige sus jobs con «Jobs propios», y su runner los sigue: un repo tiene el runner de un sistema mientras uno de sus jobs lo pide. Con una cuenta personal, cada repositorio registra su propio runner en la máquina ([ADR-0118](../adr/0118-una-maquina-por-sistema-para-todos-los-repos.md)).

La máquina de cada sistema se guarda en QSettings (`own_runners.machine`), no en Configuración del equipo: es lo que la tarea dejó hecho, y no un dato que se escribe a mano.

| Máquina | Cómo corre el programa |
|---|---|
| Linux local | En Windows, corre `runner.py` como root en la distro de WSL «Distro local» (`runner` si está vacía), con `--jobs` de «Jobs locales a la vez» y `--memory` de «Memoria de los jobs locales». Si la distro arranca sin systemd, lo enciende en `wsl.conf` y la reinicia. El programa entra por stdin y no por `/mnt`: `runner.py` deja los discos de Windows sin montar, desde el siguiente arranque, y Consola reinicia la distro al terminar. En Linux, lo corre como root en un contenedor de `systemd-nspawn` con ese nombre (abajo), con `sudo` y la contraseña que pide una vez por sesión |
| Linux por SSH | Entra con «Runner de Linux por SSH: host», «cuenta» (`root` si está vacía), «llave de ~/.ssh» y «puerto» (22); con una cuenta que no es root, `sudo -S` con la contraseña que pide. Instala `python3` si falta, sube `runner.py` a `/tmp/consola-runner.py`, lo corre con `--jobs` de «Runner de Linux por SSH: jobs a la vez» y `--memory` de «memoria de los jobs», y lo borra |
| Windows local | Solo en Windows. Corre `runner.ps1` elevado: Windows pide el administrador. Un proceso elevado no toma el stdin de Consola, así que `cmd` le da los tokens desde un archivo temporal de la cuenta y deja su salida en otro, que Consola muestra al terminar; los dos se borran. Con `-Jobs` de «Jobs locales a la vez», `-Memory` de «Memoria de los jobs locales», y con `-Manual`, salvo que los runners de Windows de este equipo estén en «Siempre» (abajo) |
| Windows por SSH | Entra con «Runner de Windows por SSH: host», «cuenta», «llave de ~/.ssh» y «puerto», a una PC con OpenSSH y con una cuenta de administrador, cuya sesión OpenSSH da elevada. Sube `runner.ps1` a la carpeta de la cuenta, lo corre con `powershell`, `-Jobs` de «Jobs a la vez por SSH», `-Memory` de «Memoria de los jobs por SSH» y los tokens por stdin, y lo borra. El servicio arranca con Windows |

«Máquinas de runners» (`runner_machines`) tiene un eje por sistema, «Linux» y «Windows», marcado en la máquina que tiene hoy (`catalog.RUNNER_LINUX`, `catalog.RUNNER_WINDOWS`). Se marca una máquina por sistema, y ninguna marcada es ninguna máquina: un clic en la marcada la desmarca (`AxisDef.allow_empty`). Debajo de cada uno va cuándo corren sus runners en este equipo (abajo). «Preparar de nuevo», «Reiniciar WSL (apaga todas sus distros)», solo en Windows, y «Borrar distro de runners» van en «Opciones» ([ADR-0159](../adr/0159-el-modo-de-los-runners-va-en-maquinas-de-runners.md)). «Deducido» dice, en «Al ejecutar», qué le pasará a cada sistema con lo marcado ahora (`catalog.plan_lines`). Al correr, para cada sistema (`runners._move`):

| Cambio | Qué hace |
|---|---|
| La misma máquina | No la toca, y el log lo dice: prepararla tarda, en este equipo Windows pide el administrador, y si no contesta corta el cambio del otro sistema. Una distro de «Linux local» que ya no existe se crea y se prepara igual |
| La misma, con «Preparar de nuevo» | La prepara de nuevo y registra lo que falta, en una sola corrida (`install --prepare`): los repos que GitHub no tiene con el nombre de su runner (`runners.repositories_on`), como uno cuyos jobs se marcaron después, y lo que cambió en los programas de canone. Sin ninguno, solo `prepare` |
| Otra máquina | Primero vuelve al runner propio los jobs que esperaban máquina (`runners._back`). Registra los runners en la nueva y después los da de baja en la anterior y la desinstala (`--uninstall`, `-Uninstall`): ningún job queda sin runner. Si las dos máquinas dan el mismo nombre de runner, corta antes de tocar nada: GitHub no distinguiría sus runners |
| Ninguna marcada | Primero pasa a GitHub los jobs de ese sistema que piden runner propio, en todos los repos de la cuenta, también los públicos, y los guarda como en espera (`runners._to_github`). Después da de baja los runners de la anterior y la desinstala. Sin máquina anterior, solo pasa los jobs: es el caso de los que quedaron pidiendo runner sin máquina |

Un job en espera es una variable `RUNNER_` que pedía el runner propio cuando su sistema se quedó sin máquina. Consola la guarda por repo en QSettings (`own_runners.wished`), no en GitHub: el job corre en GitHub mientras tanto. Al elegir una máquina de ese sistema, la misma u otra, vuelve al runner propio en los repos privados y deja de esperar; en un repo público solo deja de esperar

Los repos que reciben runner son los privados cuyas variables `RUNNER_` piden un runner propio de ese sistema, que pregunta a GitHub repo por repo (`runners._account`). Sin ninguno, solo prepara la máquina (`prepare`). Los que la anterior pierde son los que GitHub lista con su nombre de runner, `<host>-linux` o `<PC>-windows` (`runners.repositories_on`). Ese nombre Consola se lo pide a la máquina al elegirla (`runners.runner_name`) y lo guarda con ella (`own_runners.runner`): para dejarla no le pregunta nada. «Máquinas de runners» no pide confirmar nada: el log dice qué runners se dejaron, qué jobs pasaron a GitHub y cuáles volvieron.

Una máquina que no contesta, que perdió sus datos o cuyo programa falla se deja igual, también una de la que se perdió el control (`runners._unregister`): Consola dice el error en el log y borra sus runners solo en GitHub, sin preguntar: repo por repo con `gh api -X DELETE repos/<dueño>/<repo>/actions/runners/<id>`, por el nombre guardado (`runners._forget`). Lo instalado queda en la máquina. Lo mismo pasa cuando «Jobs propios» le quita el runner a un repo.

Si esa máquina vuelve a contestar, sus runners arrancan, GitHub les dice que su registro ya no existe y se detienen solos: no toman jobs. Elegirla de nuevo, o con «Preparar de nuevo» si sigue siendo la elegida, le da a `install` los repos que GitHub no tiene con su nombre, y el programa borra el runner que quedó y lo registra otra vez; dejarla de nuevo le da a `remove --uninstall` los que GitHub tiene, y el programa borra también los que quedaron ([ADR-0302 de canone](https://github.com/equipaggioe/canone/blob/main/adr/0302-instalar-registra-de-nuevo-y-desinstalar-borra-lo-que-github-olvido.md)).

La distro de «Linux local» es un Debian 13 solo de los runners (`runner.md` de canone, «WSL»): `runner.py` cambia la máquina donde se instala, y así no toca la del desarrollador. Elegir «Linux local» crea la distro si no existe (`runners.create_machine`), y el log lo dice: no hay casilla para crearla. «Borrar distro de runners», en rojo, se habilita cuando la distro existe y Linux está en otra máquina o en ninguna (`catalog.DISTRO_LEFT`): al final, borra la distro con todo lo que tiene (`runners.drop_machine`), sin preguntar: la casilla en rojo basta. El nombre es letras, números, `.`, `_` y `-`.

| | Windows | Linux |
|---|---|---|
| Qué es | Una distro de WSL | Un contenedor de `systemd-nspawn` en `/var/lib/machines/<distro>`, que arranca la unidad `systemd-nspawn@<distro>.service` |
| Crear la distro | `wsl --install Debian --name <distro> --no-launch`, que es Debian 13 y no pide administrador ni crear un usuario: Consola entra como root. Con «Carpeta de la distro», `--location <carpeta>`; vacía, donde la deja WSL | `debootstrap` de Debian 13 (`trixie`) con systemd, dbus y python3, en «Carpeta de la distro» (una ruta completa, vacía o que no existe), a la que apunta `/var/lib/machines/<distro>`; vacía, en `/var/lib/machines/<distro>`. Pide `debootstrap` y `systemd-container`. Escribe `/etc/systemd/nspawn/<distro>.nspawn` (arranca con systemd, sin usuarios propios, con la red y el nombre de este equipo: el runner es `<PC>-linux`, como el de WSL), un drop-in que deja escribir `/proc/sys` para el `sysctl` de `runner.py`, y una regla de polkit que deja a la cuenta arrancar y detener la unidad sin `sudo` (`runners._container_files`) |
| Borrar distro | `wsl --unregister <distro>`, que borra también su carpeta | Deshabilita y detiene la unidad, y borra el contenedor en su carpeta, el enlace y esos tres archivos |

En NixOS es igual, salvo dónde va la unidad ([ADR-0168](../adr/0168-en-nixos-la-distro-de-los-runners-se-configura-en-system-control.md)): el drop-in y el enlace que la enciende con el equipo van en `/etc/systemd/system.control`, porque `/etc/systemd/system` es de solo lectura (`own_runners.units`). `debootstrap` lo instala «Preparar este equipo».

`vm.overcommit_memory = 1` que pone `runner.py` no es de un namespace: en Linux queda puesto en este equipo.

Los datos de cada máquina son de Configuración del equipo, bajo «Runner de Linux» y «Runner de Windows», y se guardan los de todas: «Máquinas de runners» elige cuáles se usan, y queda en ámbar si a una elegida le faltan los suyos (`AxisDef.requires_env`). «Jobs a la vez» es de la máquina y no un parámetro: vale para todos los repositorios, depende de sus núcleos y su memoria, y cada instalación lo vuelve a poner. Cada máquina de Linux tiene el suyo; vale 1 si está vacío.

«Memoria de los jobs» también es de la máquina: lo que toman a lo sumo, entre todos, los jobs de esa máquina, un tamaño (`4G`, `512M`) o un porcentaje (`50%`); vacío, el 90 % (`runner.md` de canone, «Memoria»). `4 GB` y `4gb` valen `4G`, y un valor que no es un tope corta antes de tocar la máquina (`services/memory.py`). Lo aplica preparar la máquina: «Máquinas de runners» al elegirla o con «Preparar de nuevo». En Linux vale en el momento y no corta el job que corre; en Windows, desde el siguiente job. Si el de «Linux local», en tamaño, pasa lo que toma WSL, el log lo avisa: manda el de WSL (`runners._over_wsl`).

La memoria de WSL la fijan «Máquinas de runners», solo en Windows y con «Linux local» marcado, y «Distro de pruebas», al preparar (§7b): «Memoria de WSL» se edita en Configuración del equipo, bajo «General», y se muestra con las claves de las dos ([ADR-0135](../adr/0135-la-memoria-de-wsl-se-fija-en-maquinas-de-runners.md)). Al correr, antes de tocar las máquinas y aunque Linux siga en la suya, escribe en el `.wslconfig` de la cuenta `memory`, en MB enteros (un porcentaje es de la RAM de este equipo; vacía, quita `memory` y WSL toma la mitad de la RAM), y `autoMemoryReclaim=dropCache` en `[experimental]`, o dice que el archivo ya lo tenía; un valor que no es un tope corta antes de tocar nada (`runners.settle_wsl`, [ADR-0171](../adr/0171-la-memoria-de-wsl-se-fija-tambien-al-preparar-la-distro-de-pruebas.md)). El resto del archivo, comentarios incluidos, queda (`services/wsl_config.py`). Vale para todas las distros: la de los runners, la de pruebas y cualquier otra. WSL lo lee al arrancar: cuando se apagan todas sus distros, y el log lo dice si el archivo cambió, o al final de la corrida con «Reiniciar WSL (apaga todas sus distros)», que corta si el runner de «Distro local» corre un job, apaga WSL con `wsl --shutdown` y vuelve a encender los runners como pide su modo (`runners._restart_wsl`, `own_runners.start_now`). La casilla se habilita solo con «Linux local» marcado (`catalog.LOCAL_LINUX`), y la tarea corta si llega sin él. No se recuerda (`AxisDef.remembered`): marcada una vez, la corrida siguiente no vuelve a apagar WSL. Con Linux en otra máquina o en ninguna, «Máquinas de runners» no toca `.wslconfig`.

Medido con WSL 3.0.5 sin `.wslconfig` (2026-12-18), WSL ya devolvía la memoria a Windows: 3 GB de un proceso que terminó, en unos 70 s, y 3 GB de caché de un archivo que seguía en el disco, en unos 36 s en la distro y 70 s en Windows. `autoMemoryReclaim=dropCache` se escribe para que un WSL que cambie lo que hace sin el archivo no lo cambie aquí.

Dos botones más, también de la marca, miran las máquinas por SSH y los runs de GitHub:

| Botón | Qué hace |
|---|---|
| «Estado de runners» (`runners_status`) | Para cada máquina por SSH elegida en «Máquinas de runners» y con sus datos, «Linux por SSH» y «Windows por SSH», corre `status` de canone y dice cuántos de sus lugares están ocupados y cuántos jobs esperan uno (solo Linux). Junta el servicio de cada runner con lo que GitHub dice de los runners con el nombre de la máquina en cada repo de la cuenta: y los agrupa: primero los que tienen un problema, cada uno en su línea, en ámbar, con su servicio y lo que ve GitHub; después los que corren un job, y al final los libres, en una línea. Un runner está bien si su servicio corre y GitHub lo ve conectado. Al final, los runs de la cuenta que esperan en la cola de GitHub y desde hace cuánto (`runners.run_age`); se abren con «Gestionar jobs». Una máquina que no contesta se avisa y las demás siguen. En Linux el script entra por la entrada estándar, tras la contraseña de `sudo` si la cuenta no es root; en Windows se sube y se borra al terminar. Un run con algún job corriendo no cuenta como en espera |
| «Gestionar jobs» (`manage_runs`) | Ofrece, sin marcar, los runs de la cuenta en tres listas: «Corriendo», los que tienen algún job corriendo, en un runner propio o de GitHub (`catalog.RUNNING_RUNS`): GitHub da por en espera el run entero mientras le quede un job en la cola, así que de cada uno en espera se miran sus jobs (`runners.account_runs`); «En espera», en la cola de GitHub (`catalog.QUEUED_RUNS`), y «Con fallas» (`catalog.FAILED_RUNS`), los que fallaron y no tienen después otra corrida de su workflow en su rama, sin contar las canceladas; los tags de versión cuentan como una sola rama. Se consultan al abrir el panel, con un `gh run list` por repo de los últimos 14 días, hasta ocho a la vez, y nunca se guardan; cada run dice su repo, su workflow, su rama y el id que le da GitHub (`databaseId`), y su tooltip, desde cuándo corre o espera (`startedAt`). Mientras se consulta, cada lista dice «consultando GitHub…», también sobre la respuesta anterior. Una lista vacía dice «no hay ninguno en GitHub» y no bloquea las otras. «Acción», arriba, elige qué se hace con los marcados, y nunca se guarda; las dos primeras listas van con «Correr antes que los demás» y «Cancelar»; «Con fallas», con «Volver a correr lo que falló» y «Ver el log de lo que falló», y las tres, con «Abrir en GitHub», que abre la página de cada run en el navegador: con una que no la admite, la lista queda deshabilitada (`AxisDef.value_needs`). «Correr antes que los demás», con el que abre, corre `first` de canone en cada máquina elegida en «Máquinas de runners», porque GitHub no dice en cuál espera un job: los marcados toman el próximo lugar libre en el orden de la lista, el más antiguo primero, y otra ejecución pone los suyos delante. No detiene ninguno que corre. Un job que espera lugar en su máquina ya corre para GitHub, y sale en «Corriendo». Ordena entre repos: los de un mismo repo, y los que corren en runners de GitHub, siguen en el orden de GitHub. Al final dice los que esperan en cada máquina, en su orden; en la de Windows de este equipo pide el administrador. Una máquina que no contesta, o preparada antes de que canone tuviera `first`, se avisa, las demás siguen y la tarea falla: «Máquinas de runners» la prepara de nuevo. «Cancelar», en rojo, usa `gh run cancel`, primero con los que corren: se cancela el run entero, con todos sus jobs. GitHub rechaza cancelar uno que ya terminó: se salta y se dice, y si otro falla, se cancelan los demás y la tarea falla al final. «Volver a correr lo que falló» usa `gh run rerun --failed`: solo los jobs fallidos y los que dependen de ellos. «Ver el log de lo que falló» lee `gh run view --log-failed` y muestra, de cada job fallido, el paso que falló, hasta su último error (`runners.failed_steps`): GitHub suele dar el job entero, con el paso como `UNKNOWN STEP` ([ADR-0156](../adr/0156-gestionar-jobs-vuelve-a-correr-y-muestra-lo-que-fallo.md)). Ejecutar se habilita con uno marcado en cualquiera de las tres (`Capability.any_of`); sin ninguno, su tooltip lo pide, y sin runs en ninguna, dice «No hay ninguno en GitHub» |

«Runners de Linux local» y «Runners de Windows local», en «Máquinas de runners», eligen cuándo corren los runners de este equipo, de todos los repos (`services/own_runners.py`), en este orden: «Solo con Consola abierta», que es el de un sistema sin modo guardado, «Siempre» y «Apagados». Cada sistema sale marcado en el modo en que está, también sin runners; el de Windows, solo en Windows. Cada uno se habilita con su máquina local marcada (`AxisDef.needs_option`). Con el sistema en otra máquina muestra el modo guardado, sin preguntar el de ahora, porque saberlo puede arrancar la distro (`own_runners.here`), y la tarea no lo toca. Un sistema que pasa a este equipo guarda el modo antes de instalar. Correr sin cambiar el modo no toca nada (`runners._put_mode`), y cambiar solo el modo no prepara la máquina ni pregunta a GitHub. Un sistema sin runner solo guarda el modo, y el primer runner que se instala lo toma: el de Windows, con o sin `-Manual`; el de Linux, que cada instalación vuelve a poner en la distro o el contenedor. El modo se guarda en QSettings; «Siempre» es lo que dice la PC, salvo sin runners, donde es lo elegido. Con runners y sin la tarea o la unidad, «Siempre» se perdió y siguen a Consola. Saber si hay runners en WSL arranca la distro, y en Linux basta que exista el contenedor.

| Modo | Windows | Linux en WSL | Linux en un contenedor |
|---|---|---|---|
| Solo con Consola abierta | Los servicios no arrancan con Windows: Consola los arranca al abrirse y los detiene al cerrarse, también uno arrancado a mano | Consola deja abierta una sesión (`sleep infinity`) mientras está abierta | Consola arranca la unidad al abrirse y la detiene al cerrarse, sin `sudo`, por la regla de polkit |
| Siempre | Los servicios arrancan con Windows | Una tarea programada de la cuenta, `consola-runner-wsl`, abre al iniciar sesión una sesión de la distro (`conhost --headless wsl.exe … --exec sleep infinity`), sin ventana y sin administrador | La unidad del contenedor, habilitada con `machines.target`, arranca con el sistema. Habilitarla y deshabilitarla pide `sudo` |
| Apagados | Los servicios quedan detenidos, y Consola no los arranca | Consola quita la tarea, cierra su sesión y apaga la distro (`wsl --terminate`) | La unidad queda detenida, y Consola la detiene si la encuentra arrancada |

Detenido mientras arrancaba, `systemd-nspawn` deja unos segundos un punto de montaje que no lo deja arrancar de nuevo: Consola reintenta arrancarlo (`own_runners._start_container`).

WSL apaga una distro cuando termina su última sesión, aunque el runner corra como servicio: por eso hace falta la tarea o la sesión. La distro es solo de los runners (`runner.md` de canone, «WSL»). Pasar los de Windows a «Siempre» o sacarlos de ahí corre `runner.ps1 mode` elevado, sin o con `-Manual`, y Windows pide el administrador; entre «Solo con Consola abierta» y «Apagados» solo se arrancan o detienen. Detener corta un job que está corriendo. Registrar un runner lo arranca según su modo al terminar, y si la tarea de WSL perdió su sesión porque la instalación reinició la distro, la vuelve a arrancar. Desinstalar la máquina de WSL quita la tarea y la sesión.

«Jobs propios» (`runner_jobs`) es una casilla por cada `RUNNER_` de los workflows (`canone.runner_variables`), bajo «CI» o «Release» (`canone.job_workflow`). Se lee por la clave de su job y su sistema («android · Linux», `canone.job_label`), con la variable en el tooltip; una variable de los dos workflows va bajo «CI» y dice «también el del release». La casilla abre como está hoy en GitHub: marcada si el job corre en un runner propio. Al correr, cada casilla marcada pone el runner propio de su sistema y cada desmarcada, la máquina de GitHub de ese sistema, con `gh variable set`, y solo en las que cambian. Un job no puede ir al runner propio, y su tooltip dice por qué (`canone.job_marks`), cuando el repo es público, el job es de macOS, no hay máquina de ese sistema en «Máquinas de runners», o es el instalador de Windows y la PC de los runners de Windows no tiene las Build Tools con MSVC x64 (`runners._windows_build_tools`). Esa PC es la máquina de Windows elegida: si es esta, se busca aquí con `vswhere`; si es otra, en la de «Runner de Windows por SSH», por SSH. Si no se sabe, no se mira. Si está en GitHub, su casilla queda deshabilitada; si está en el runner propio, queda habilitada y solo se desmarca, porque volver a GitHub siempre se puede: es el caso del job que espera en la cola. Sin máquina de su sistema es distinto: la casilla queda deshabilitada y desmarcada, y si la variable todavía pide el runner propio, la tarea la pasa a GitHub y la guarda en espera, como «Máquinas de runners». Una casilla cuya variable no es un `runs-on` de canone no se puede cambiar. Una cuya variable falta en GitHub abre desmarcada, y la tarea la crea al correr, esté marcada o no ([ADR-0137](../adr/0137-jobs-propios-crea-la-variable-que-falta.md)). Lo dice después de su texto, en el color de aviso: «falta su variable, se crea al ejecutar» (`Marks.warnings`). Sin su valor, el sistema sale del workflow: macOS si el job construye para iOS o macOS, el de la matriz de escritorio si es de ella, y Linux en los demás (`canone.job_systems`). De la matriz de escritorio solo crea la del sistema que el repo publica, con `RELEASE_DESKTOP_<SISTEMA>` en `true`, porque `verificar.py` de canone rechaza la otra: su casilla queda deshabilitada (`canone.published_job`). El panel y la tarea leen lo mismo (`runners.job_state`), y la tarea no lleva al runner propio un job que no puede ir.

Cada job se lee por su clave, como pide [12 §3](12_interfaz.md#3-encontrar-una-acción) (`canone.job_name`).

Después de las variables, el runner del repo sigue a sus jobs, por sistema y en la máquina elegida (`runners._follow`): si un job de ese sistema pide el runner propio y el repo no tiene un runner de ese sistema, lo registra; si ninguno lo pide y lo tiene, lo da de baja. Solo registra o da de baja: no prepara la máquina, que es de «Máquinas de runners» (`install` sin `--prepare`, [ADR-0304 de canone](https://github.com/equipaggioe/canone/blob/main/adr/0304-instalar-solo-registra-y-preparar-es-aparte.md)). En una máquina sin preparar, el programa de canone se detiene y lo dice. Un sistema sin máquina no se toca. Un repo público solo da de baja: su job marcado se queda, pero no conserva el runner. Que el repo tenga un runner de un sistema lo dice GitHub por sus etiquetas, `self-hosted` y el sistema (`canone.own_systems`).

Sin probar contra GitHub: el registro y la baja, en las cuatro máquinas, el cambio de máquina y el paso de los jobs a GitHub, y el arranque y la parada de los runners, con Consola y con el botón.

## 7b. Distro de pruebas

La máquina donde se prueba en Linux (`pruebas.md` de canone): un Debian 13 solo de pruebas, hecho como la de los runners (`runners.create_machine`), una distro de WSL en Windows y un contenedor de `systemd-nspawn` en Linux. Lo que tiene lo instala `plantilla/pruebas/setup.sh` de canone, que se puede repetir. Sus datos son «Distro de pruebas» (`testing`), «Carpeta de pruebas», que guarda el disco en `wsl` (`machine` en Linux), y «Carpeta de la copia de pruebas», donde va la copia para restauración, `clean.tar.gz`, por ejemplo en otro disco; vacía, va en «Carpeta de pruebas» (`services/tasks/testing.py`). «Distro de pruebas» (`manage_test_distro`) tiene tres acciones, abre en «Preparar» y no recuerda la elegida ([ADR-0160](../adr/0160-la-distro-de-pruebas-va-en-un-boton.md)):

| Acción | Qué hace |
|---|---|
| «Preparar» | En Windows, escribe primero «Memoria de WSL» en `.wslconfig` (§7), que WSL lee cuando se apagan todas sus distros; con «Compactar disco», en esa misma corrida. Crea la distro si falta. Corre `setup.sh` como root con systemd: en WSL, una distro nueva lo enciende y se reinicia antes; en Linux, arranca el contenedor. Con «Crear copia para restauración», marcada de entrada, la detiene y la exporta a `clean.tar.gz.new`, que reemplaza a la copia anterior solo al terminar. Con «Compactar disco (apaga WSL un momento)», solo en Windows, devuelve a Windows lo que el disco ya no usa (abajo) |
| «Restaurar desde la copia», en rojo | Es la forma de volver a cero. Se habilita solo si la copia está, con dónde la buscó en el tooltip (`catalog.TEST_ACTIONS`), y la tarea lo vuelve a comprobar antes de borrar. Pide escribir el nombre, borra la distro y la crea de nuevo desde la copia: `wsl --import` en Windows, `tar` en el contenedor |
| «Borrar», en rojo | Pide escribir el nombre y la borra con todo lo que tiene; la copia queda |

El disco de una distro de WSL crece y no se achica solo. «Compactar disco» lo achica con `diskpart` (`testing._compact`) ([ADR-0116](../adr/0116-el-disco-de-pruebas-se-compacta-con-diskpart-y-no-es-sparse.md)):

1. Corta si el runner de «Distro local» corre un job (`Runner.Worker`), para no cortarlo.
2. Corre `fstrim /` en la distro y apaga WSL con `wsl --shutdown`: `diskpart` solo compacta un disco suelto, y WSL tiene todos los discos mientras corre cualquier distro, desde que `--install` o `--import` los crean y aunque estén detenidas.
3. Le quita la marca *sparse* (`wsl --manage --set-sparse false`): `diskpart` no compacta un disco *sparse*.
4. Corre `diskpart` como administrador (`compact vdisk`), y al final, aunque falle, vuelve a encender los runners como pide su modo (`own_runners.start_now`).

Probado con WSL 3.0.5: el disco de `Testing` pasó de 16.4 a 11.7 GB, con 11 GB usados, en 23 segundos. *Sparse* no sirve: un disco *sparse* al que se le escribe y borra 1 GB, con `discard` y `fstrim`, no devolvió espacio ni con WSL encendido ni después de apagarlo, y el de `Testing`, que ya era *sparse*, tampoco. `wsl --manage --set-sparse` además falla con `ERROR_SHARING_VIOLATION` mientras WSL tiene el disco.

Borrar no es una casilla de «Preparar»: un destructivo va en su propio botón, con el nombre escrito para confirmar.

### Servidor de ejemplo

«Servidor de ejemplo» (`sample_server`) levanta en esa distro el servidor del repo con los datos de `mock_data/`, en `http://localhost:8000`, hasta que se detiene. Lo hace `plantilla/pruebas/server.py` de canone, con un PostgreSQL y un Valkey que duran lo que dura la tarea y las credenciales inventadas de `server/sample.json`: no usa la base local ni los secretos del repo. Sirve para probar una app en un teléfono, con `adb reverse tcp:8000 tcp:8000`, y es el mismo que usan las capturas ([19](19_imagenes.md) §3, [ADR-0170](../adr/0170-las-capturas-corren-contra-el-servidor-de-ejemplo-del-repo.md)).

- Aparece en un repo con `server/sample.json` (`targets.SAMPLE_SERVER`).
- «Mandar notificaciones de verdad» le pasa `FIREBASE_CREDENTIALS` por la entrada, y nunca en los argumentos.
- Corta si el 8000 o el 8001 está ocupado: lo tiene «Levantar backend», u otro servidor de ejemplo.
- Consola lo detiene cerrando su entrada, y el programa borra todo lo que creó. Si Consola muere, la entrada se cierra igual.
- En Windows corre en la distro de WSL, que ya ve los discos. En Linux, en el contenedor: lo arranca, le monta de solo lectura la carpeta del repo y `plantilla/` de canone en `/run/sample-server` (`machinectl bind`), y systemd las desmonta al terminar el programa, también si falla. El contenedor usa la red de este equipo, así que la dirección es la misma, y queda encendido. Pide la contraseña de `sudo` una vez por sesión.

## 7c. Respaldos

«Respaldos del VPS» (`vps_backups`) hace de este equipo la receptora de «Respaldos» de [`despliegue.md` de canone](https://github.com/equipaggioe/canone/blob/main/plataformas/despliegue.md#respaldos) ([ADR-0164](../adr/0164-los-respaldos-del-vps-van-en-un-boton-que-empieza-apagado.md)). El modo y la carpeta valen para todos los repos (`services/backups.py`), y el modo empieza en «Apagado»:

| Acción | Qué hace |
|---|---|
| «Respaldar ahora» | Deshabilitada en «Apagado», y la tarea también corta. Corre `backup.ps1` de `plantilla/receiver/` de canone, o `backup.sh` en Linux: pide el respaldo del repo abierto, lo guarda en `<carpeta>/<app>`, olvida lo que pasó la retención y revisa la copia. `RESTIC_PASSWORD` va en un archivo temporal que se borra al terminar |
| «Restaurar en el VPS» | Reemplaza la base, los archivos y las estadísticas del VPS con los del respaldo elegido, el más nuevo si no se cambia. Funciona también en «Apagado», y está deshabilitada si este equipo no tiene respaldos del repo. La frenan los seguros del VPS y de la base ([14](14_seguro_de_destructivos.md)) |
| «Configurar» | Guarda el modo, «Apagado», «Manual» o «Solo con Consola abierta», y la carpeta. Vacía, queda la que había. Apagarlos no borra los respaldos |

En «Solo con Consola abierta», `services/backup_schedule.py` mira cada 10 minutos, y un minuto después de abrir, qué repos abiertos tienen su último respaldo con más de 24 horas, y los respalda uno por uno, sin abrir pestañas ([ADR-0165](../adr/0165-consola-abierta-respalda-una-vez-al-dia-y-restaura-en-el-vps.md)). Un repo sin ningún respaldo no entra: el primero se hace con «Respaldar ahora». Cuándo fue el último sale de la fecha de los archivos de `<carpeta>/<app>/snapshots`. Si uno falla, la barra de estado dice «Falló el respaldo: <repo>» en todas las pestañas, un clic abre «Respaldos del VPS» de ese repo con el registro, y se intenta otra vez una hora después. Con Consola cerrada no hay respaldos.

El primer respaldo de un repo:

1. «Preparar este equipo», con restic y rest-server.
2. «Respaldos del VPS» → «Configurar», con «Manual» y una carpeta.
3. «Configurar VPS», solo con «Instalar infraestructura», que autoriza a este equipo y deja en el VPS el programa que restaura.
4. «Respaldos del VPS» → «Respaldar ahora». «Ver eventos» dice después la fecha del último respaldo.

**Una copia de `RESTIC_PASSWORD` va fuera de este equipo:** los respaldos no se abren sin ella, y si está solo en el mismo disco, perderlo pierde las dos cosas.

Restaurar saca el respaldo con `restic dump` a un tar temporal, lo sube con `scp` a una carpeta de `VPS_USER` que solo él lee, y corre `<app>-database restore` de canone con `sudo`. Ese programa restaura junto a lo que está en uso, y si algo falla antes de que el servidor responda, el VPS sigue con lo que tenía. Los dos tar, que no van cifrados, se borran al terminar. Un VPS instalado antes de ese programa pide «Configurar VPS» con «Instalar infraestructura».

Respaldar y restaurar van de a uno en todo Consola: el segundo espera (`tasks/backups.py::_turn`).

Este equipo entra como `<app>-receiver` con `~/.ssh/consola_backups`, una llave que solo pide respaldos. Con los respaldos encendidos, «Instalar infraestructura» de «Configurar VPS» la crea si falta y la autoriza con `install.py --receiver`. Si el VPS no la acepta, el error lo dice. restic y rest-server los instala «Preparar este equipo» ([18](18_android_y_emuladores.md) §7).

Respaldar y restaurar se probaron el 2026-12-29 desde Windows contra un Debian 13 de `systemd-nspawn` instalado con `install.py` y con una versión en línea, por el puerto 3338. Contra un VPS real no corrió todavía.

## 8. Diagnóstico

«Health check» (`health_check`) entra con `vps_setup.access`, que corta si no se llega por SSH. Muestra el estado de `<app>`, `GET /api/health`, el uptime, la carga, el disco y la memoria, y después los 10 últimos errores del servidor en 7 días, con el mismo lector y el mismo criterio de nivel que «Ver logs del servicio» (`journal.last_errors`): cada uno con su fecha, o una línea que dice que no hay. Falla al final si la API no responde 204, para que el resumen y los errores queden a la vista.

«Ver eventos» (`view_events`) pide `GET /api/health/events` con `HEALTH_TOKEN` y muestra el último evento, el último crítico, el último respaldo y el disco. Corta si no responde 200. No decide cuándo avisar.

Las dos consultas van por SSH a `127.0.0.1:8000`, con `python3`, que `install.py` asegura (`vps.server_get`). El token va por stdin.

«Ver logs del servicio» (`view_logs`) muestra el journal en la sección «REGISTRO», debajo de la consola, que queda para los comandos y sus errores ([ADR-0138](../adr/0138-el-journal-va-en-su-propia-seccion-con-sus-filtros.md)). Es capacidad hermana de `systemd_action` y no un valor suyo: los filtros no tienen sentido para start/stop. Es una tarea viva, como el explorador: «Servicio» y «Seguir en vivo» de Parámetros dicen cómo empieza, y después manda la cabecera de la sección.

| En la cabecera | Qué hace |
|---|---|
| Servicio | Los del VPS, más «Todos», la máquina entera, y PostgreSQL (`vps.journal_services`). Vuelve a consultar |
| Nivel | Todo, avisos y errores, o errores. Vuelve a consultar |
| Período | Última hora, hoy (el día de este equipo), 7 días o desde el arranque. Vuelve a consultar |
| Filtrar texto | Filtra al instante lo que ya está, en el texto y en el nombre del servicio |
| Pausar, Seguir | Corta la lectura y la retoma desde la última línea leída |

La sección le pide a la tarea por `JournalFeed` (`services/journal.py`), que la tarea le entrega con `ctx.attach`, y la tarea contesta con señales. Lo que corre en el VPS es un programa de Python con `sudo` (`journal._READER`), que lee `journalctl -o json`:

- **El nivel es el más alto entre la prioridad y lo que declara el texto.** systemd da prioridad `info` a todo lo que la app escribe en stderr, también a sus errores, así que `journalctl -p err` no los muestra. El texto declara el nivel en el log del servidor de la plantilla, en el JSON de Caddy, en PostgreSQL y en la primera línea de un traceback.
- **Trae a lo sumo las 2000 líneas más nuevas** de la consulta. Si había más, la cabecera lo dice: «Últimas 2.000», o «2.000 de 11.082» con un nivel elegido, que obliga a leer el período entero. La sección guarda 5000.
- **Termina cuando se cierra su entrada**, y corta a su `journalctl`: el `journalctl -f` de un servicio callado quedaría vivo en el VPS después de cerrar la conexión.
- **Viaja en base64.** Por SSH desde Windows, el comando pierde barras invertidas, y las expresiones que buscan el nivel no encuentran nada. Visto el 2026-12-24 contra un `sshd` en la distro `Testing`.
