# 30 · Riesgos, deuda y pendientes

El único lugar donde vive lo que falta. Un pendiente se **borra** de aquí en el commit que lo resuelve; no se tacha.

## 1. Marcado como provisional en el código

Solo lo que el propio código declara incompleto.

| Punto | Qué dice el código |
|---|---|
| **La bitácora no existe** | `widgets/tab_panel.py`: «La bitacora todavia no existe (`services/store.py`)». `ctx.note()` está implementado y hay 18 llamadas repartidas en siete módulos de `services/tasks/`; hasta que exista el almacén, cada nota se imprime en la consola con un `✱` y se pierde al cerrar |
| **No hay botón de Detener** | `services/task_runner.py`: «el boton de Detener todavia no existe en la UI, pero cuando exista no debe encontrarse con una tarea dormida». Se detiene cerrando la pestaña, o con «Limpiar» si hay un túnel ([11](11_ejecucion_de_tareas.md) §7) |
| **La barra de estado no muestra servicios de fondo** | `WorkspaceStatusBar.add_service` existe y nadie la llama. Un túnel Postgres vivo no aparece ahí |

## 2. Hallazgos de la verificación

Encontrados al leer el código para esta serie, **sin confirmar**. No se tratan como defectos hasta que alguien los confirme.

| # | Hallazgo | Evidencia |
|---|---|---|
| H1 | **`ctx.progress()` no llega a ninguna parte.** `TaskRunner` crea el `TaskContext` sin `progress_sink`, así que el avance de «Revelar capturas», la única que lo emite, se descarta en silencio. El docstring de `TaskRunner` lo nombra entre los canales que puentea | `services/task_runner.py::run`, `services/tasks/images.py` |
| H4 | **«Migrar» no deja escribir el mensaje de la revisión.** `migrate_db(message=...)` existe y no tiene eje: toda revisión autogenerada se llama `auto` | `services/catalog.py`, `services/tasks/database.py::migrate_db` |
| H8 | **«Levantar backend» con ámbito remoto no llega a la base de un VPS de canone.** Pregunta el puerto con `sudo -n`, que pide contraseña, y entra por TCP con `DB_USER` y `DB_PASSWORD`, cuando los roles de canone entran por `peer` y sin contraseña. Solo lo usa un repo sin el `Settings` de canone | `services/database.py::connect`, `services/vps.py::postgres_port`, `services/tasks/launchers.py::serve_backend` |
| H10 | **«Control del servicio» no marca error si `sudo` falla en una consulta.** Con `status`, `is-active` e `is-enabled` el código de salida no corta, porque `systemctl` responde distinto de cero cuando la unidad está parada. Con la contraseña equivocada, el log dice `sudo: 2 incorrect password attempts` y la tarea termina bien. Probado el 2026-11-02 | `services/tasks/vps_server.py::systemd_action` |
| H11 | **Una versión que no arrancó no se puede volver a desplegar.** Si la salud falla y `current` vuelve a la anterior, su carpeta queda en `releases/`, y pedirla otra vez responde `already exists`: hay que publicar otra. Comprobado el 2026-11-02 con `v0.1.3` de prueba. Canone lo cambió en `main` (ADR-0123 de canone), sin probarlo en un VPS. | `deploy.py` de canone |
| H9 | **«Generar migración» escribe una revisión vacía si el modelo no cambió.** Su docstring promete `None` y el aviso «El modelo no cambio», pero Alembic genera el archivo igual: corrido el 2026-11-02 contra `equipaggio`, dejó un `upgrade` sin operaciones | `services/tasks/database.py::generate_migration` |
| H16 | **Ejecutar podría no mostrar el foco del teclado.** Su parte (`RUN_BUTTON`) rellena con `primary` y no declara `focus`, así que el anillo de 2 px va en `Highlight`, que también es `primary`. Los filtros de la consola tenían lo mismo: lo marcó `test_focus_shows` y se arregló con `CHIP_ON`. La prueba no lo ve en Ejecutar porque en su ventana está inactivo | `theme.py::RUN_BUTTON`, `widgets/params_panel.py` |
| H17 | **Una ruta de repo larga ensancha la ventana.** En la ventana de `tests/conftest.py`, con una carpeta temporal de nombre largo, la ventana no baja de 968 px en el commit 28d63a5: más que los 960 px del 200 %. Medido el 2026-11-23. No se buscó qué control muestra la ruta | `tests/test_accessibility.py::test_text_at_200` con un id de prueba largo |

## 3. Pendientes abiertos

### Reportados en uso

- **Arrancar tarda unos 8 s** con ocho repos abiertos. Visto el 2026-11-09. Medido sin pantalla ese día: 5,7 s son construir los ocho `TabPanel` de entrada, y unos 2 s, la hoja de estilo que `MainWindow._apply_window_border` ponía en el `centralWidget`, que ya no existe. Sin medir después de quitarla.

### Pedidos concretos sin hacer

- **Un botón que cambie la llave de un VPS.** Pedido el 2026-11-24. Debe agregar la llave nueva de `VPS_KEY_NAME` a `/etc/ssh/authorized_keys/<admin>` y a `/etc/<app>/allowed_signers`, comprobar que entra con ella y después quitar la vieja de los dos archivos. Hoy no hay forma de hacerlo desde Consola: `install.py` solo agrega llaves (`add_signers`) y «Poner llave» solo entra con la contraseña de root si la llave no entra. Ese día se hizo a mano en equipaggio: entró `vps_xs1` y salió `vps_xs152`. Sin decidir: si el programa que quita llaves va en `plantilla/infra/` de canone o en Consola.

### Decididos y sin construir

| Qué | ADR | Plan |
|---|---|---|
| Preparar el equipo igual en Windows y en NixOS (2026-12-30): el sistema se instala sin nada de canone, un programa de canone lo prepara la primera vez, y «Preparar este equipo» lo vuelve a correr. canone tiene los dos programas, y el botón corre el de cada sistema. Falta la prueba de punta a punta en un NixOS con escritorio, en el equipo real, el día de la mudanza, en febrero de 2027 («Sin verificar») | [0163](../adr/0163-un-solo-boton-prepara-este-equipo-con-el-programa-de-canone.md) | — |
| Bitácora, historial y presets en un SQLite de la máquina (`services/store.py`) | — | — |
| Que la confirmación escrita de un destructivo sea **el nombre del repo** y no una palabra fija, para que el automatismo no erosione la comprobación | [0018](../adr/0018-seguro-por-repo-y-objetivo.md) | — |
| Botón de Detener en la pestaña | — | — |
| Capturas: marcos de dispositivo, y la landing leyendo el manifiesto (del repo) | [0049](../adr/0049-la-camara-de-capturas-es-un-script-del-repo.md) | [capturas.md](../planes/capturas.md) |
| `install_python_deps`: crear el venv de una app Python y sus dependencias | — | [apps-python.md](../planes/apps-python.md) |
| **Ningún VPS tiene un respaldo todavía:** «Respaldos del VPS» está apagado hasta que el desarrollador lo encienda. Espera a que tenga espacio. Falta el primero de un VPS real, con los pasos de [15 §7c](15_vps_y_despliegue.md), y restaurarlo en una máquina de prueba | [0164](../adr/0164-los-respaldos-del-vps-van-en-un-boton-que-empieza-apagado.md), [0165](../adr/0165-consola-abierta-respalda-una-vez-al-dia-y-restaura-en-el-vps.md) | — |
| Subir Pillow a 13.1.0 cuando salga, prevista para el 2027-01-02, y quitar `--ignore-vuln GHSA-rr9w-vmjp-9cg9` del `pip-audit` de `ci.yml`. El aviso, publicado el 2026-12-22, es un DoS en `ImageMath`, que Consola no usa, y afecta a toda versión hasta la 13.0.0: bajar de versión no sirve, porque la 12.3.0 tiene 45 avisos, 6 críticos | — | — |

### Sin decidir

- **Bajar de Play los certificados de cada app.** Por evaluar, anotado el 2026-12-29. Hoy el zip se baja a mano de Play Console. La API de publicación de Play da la huella de cada llave (`generatedapks.list`) y los APK firmados, y pide una cuenta de servicio con acceso a la app. Sin confirmar: que dé las tres llaves, y que de un APK se saquen los tres certificados. La API no da ninguna llave privada.
- **El SMS que se completa solo en Android 17.** Sin probar: `sms_hashes` lleva un hash por app, el de la llave de Android 16 o anterior ([15 §4](15_vps_y_despliegue.md)).
- **La configuración cifrada de cada repo.** Pedida el 2026-12-27: que `config.env` deje de estar en texto plano. Decidido el 2026-12-28: un `config.age` por repo, con todo, cifrado con `pyrage`, y la clave en el llavero del sistema. Está construida y sin conectar (`vault.CONNECTED`): Consola sigue usando `config.env`. Faltan pasar los `config.env` y decidir los extras, como una vista de los secretos de todos los repos: [boveda.md](../planes/boveda.md).
- **Las secciones informativas.** En la columna izquierda: «Corrida», que reemplazaría a «Deducido» con lo que va a correr, el avance de cada paso y lo que deja la tarea, y sumaría el nombre de la app, el dueño y la memoria de Valkey; «Historial», y «Gráfico», que dibuja el resultado de acciones como «Health check» y «Ver eventos». En la cabecera de la consola, el PID y el tiempo arriba de un proceso vivo. Cada punto espera una decisión: [secciones_informativas.md](../planes/secciones_informativas.md).
- **Subir a Play las capturas de la ficha de la tienda.** Hoy se suben a mano en Play Console: «Revelar capturas» las deja en `<SHOTS_DIST>/play/` con su `screenshots.json`, que dice qué cambió desde la vez anterior, y `scripts/play.py` de canone sube solo el AAB. La API de publicación de Play también sube las imágenes de la ficha. Propuesta: un paso de Consola después de «Revelar capturas», porque las imágenes solo existen en este equipo, ignoradas, y subirlas es igual en todos los repos. Pide la cuenta de servicio de Play en la máquina, que hoy solo usa el CI.
- **La base local de un repo de canone está dos veces.** `DATABASE_URL` para sus credenciales, y `DB_USER`, `DB_NAME` y `DB_PASSWORD`, que el panel sigue pidiendo en «Levantar backend» y «Correr migraciones» y que leen los demás botones de base ([ADR-0069](../adr/0069-un-repo-de-canone-corre-en-desarrollo-con-sus-credenciales.md)).
- **«Configurar base de datos» crea un rol, no los dos de canone.** Comprobado el 2026-11-02: crea `DB_USER` como dueño de `DB_NAME`, y `credentials/migrate/` entra como `<rol>_owner`, que hay que crear a mano. Además, los botones de base van al PostgreSQL de `postgresql.conf` de la instalación (5434 aquí), y `DATABASE_URL` puede apuntar a otro (5440 en `equipaggio`).
- **«Quitar acceso SSH» edita `authorized_keys` en el VPS**, y canone no trae un programa para eso: incumple la regla del [15](15_vps_y_despliegue.md) §2. Falta en canone.
- **Íconos que «Generar íconos» no cubre.** El splash de Flet (`src/assets/splash_android.png` de banditore), el ícono de ventana de las apps de escritorio (es código de cada app), y las imágenes del logo dentro de la app Flutter: `vettore/mobile/assets/brand/logomark.png` y `logo.png`, que usan la pantalla de bloqueo, el registro y la barra principal. No se sabe si alguien las regenera; falta decidir si entran en el botón ([ADR-0056](../adr/0056-cada-tecnologia-declara-donde-va-su-icono.md)).
- **Apps que no declaran dónde va su ícono.** posta/backoffice tiene el `favicon.svg` de la plantilla sin ningún `<link>` que lo use, y posta no tiene logo SVG: declararlo hoy pondría el logo de Svelte en la pestaña. posta/terminal usa la sección vieja `flutter_icons:`, que Consola no lee. banditore/spikes/background_gps no tiene `icon.png`, y es código desechable.
- **posta/clientes no sigue la forma de las PWA.** Escribe el manifest dentro de `vite.config`, y la corrida sobre ella corta ([ADR-0057](../adr/0057-el-manifest-de-la-pwa-es-un-archivo-estatico.md)). Además declara un `favicon.png` sin `sizes` que no existe, un `apple-touch-icon` a `/icons/icon-192x192.png` que tampoco existe, y un `static/manifest.json` que ningún `<link>` usa.
- **`API_URL` gana sobre el backend de la sesión en `run_mobile`.** Con un backend local corriendo y `API_URL` apuntando al VPS, la app del emulador va al VPS. Es lo que hacía el script original.
- **`BACKEND_WAIT = 90 s`** es un número puesto a ojo para un uvicorn con `--reload` y base remota por túnel. Falta uso real para saber si sobra o falta.
- **El explorador conecta como el rol de la aplicación, y en el VPS como `<app>_read`.** Una tabla sin `GRANT` —en el VPS, `event_log`— aparece en el árbol, porque sale de `pg_catalog`, pero sus datos dan «permission denied». Conectar como superusuario lo vería todo, pero ese canal es `psql` y no el driver ([ADR-0015](../adr/0015-explorador-de-solo-lectura.md)).
- **Un botón para juntar las migraciones en el VPS.** Hoy son seis pasos a mano con los botones que hay ([16](16_base_de_datos.md) §6). Los pasos 3 a 6 podrían ser una compuesta; el 1 y el 2 no, porque el commit es de quien desarrolla. El 2026-11-07 se dejó sin construir.
- **Dónde vive la parte Dart del kit de la cámara**: un paquete de Consola con dependencia `path:` o una copia por app Flutter ([ADR-0051](../adr/0051-el-kit-de-la-camara-viaja-en-un-argumento.md)).
- **Dónde vive la parte Flet del kit de la cámara.** `banditore/demo/camera/flet_camera.py` corre una app Flet en modo web y le da al recorrido `tap`, `wait_for_text` y `shoot`. No depende de banditore, salvo por cómo siembra la sesión. Se importa desde la app, así que tampoco puede llegar como ruta en `--kit` ([ADR-0051](../adr/0051-el-kit-de-la-camara-viaja-en-un-argumento.md)).
- **`OFFLINE_KEY` de este equipo es de prueba.** `~/.ssh/vps_offline.pub` es una copia de la pública de `~/.ssh/vps_offline_prueba`, cuya privada está en esta misma computadora, y la clave es una sola para todos los VPS. Antes de un VPS real hay que cambiarla por una guardada fuera; en un VPS ya instalado, `install.py` solo agrega llaves y la de prueba queda hasta quitarla a mano.
- **Terminar el lector de convenciones de canone.** Pedido el 2026-12-15; leer, marcar, ver qué repos siguen cada convención y registrar lo que se revisa ya está ([12](12_interfaz.md) §10). Falta compararlas, y editarlas y ordenarlas, que pide una excepción a «no edita el código de los repos que administra» del [01](01_contexto.md) §2: [convenciones.md](../planes/convenciones.md).
- **Una sola base por repo.** `DB_NAME` es una. Si un repo tuviera dos sería otro eje, y no hace falta decidirlo antes de que pase.

### Sin verificar

Construido y nunca probado en condiciones reales:

- **La pestaña de la marca, con el ratón y el teclado reales** ([12](12_interfaz.md) §1, [ADR-0107](../adr/0107-la-marca-es-la-pestana-de-los-botones-de-la-maquina.md)). El 2026-12-14 las pruebas comprobaron, sin pantalla, que la ventana abre en ella sin repos, que sus menús y su buscador ofrecen solo los botones de la máquina, que un botón de la máquina pedido desde un repo se abre en ella y que vuelve seleccionada al reabrir; la ventana se dibujó en los tres estados de la marca. Falta probar con la ventana real que el clic la selecciona y el arrastre sigue moviendo la ventana, que el doble clic maximiza, y que el clic derecho y la tecla de menú abren el menú de la ventana.
- **«Verificar con canone», «Actualizar copias de canone» y «Cargar credenciales», en la ventana, y una carga con secretos generados en un VPS.** El 2026-11-25 corrieron sin la ventana: los dos primeros contra canone y un clon de `equipaggio`, y el panel y el formulario en las pruebas. La consulta de lo que el VPS ya tiene (`canone.stored_command`) corrió en Debian 13 de WSL, sobre lo que escribe `credentials.py`.
- **Los secretos que da Equipaggio, contra el servidor publicado** ([15](15_vps_y_despliegue.md) §4, [ADR-0140](../adr/0140-consola-pide-las-credenciales-a-la-api-de-equipaggio-con-una-clave-de-api.md)). El 2026-12-25, `api/equipaggio.py` pidió y renovó credenciales contra el servidor de Equipaggio corriendo en la distro de pruebas, y las pruebas cubrieron lo demás con la API y el VPS reemplazados. El 2026-12-26 esa versión quedó desplegada, y `https://equipaggio.net/api/credentials` responde 401 sin clave. Falta crear la clave en su panel y correr «Cargar credenciales» de un producto.
- **La passkey con el backend local.** Las credenciales de desarrollo llevan el `domain` de producción, que es el RP ID: leído en el código, no debería funcionar en `localhost`.
- **Los secretos que dan Stripe, Google y Cloudflare, contra los tres** ([15](15_vps_y_despliegue.md) §4, [ADR-0143](../adr/0143-consola-pide-a-stripe-google-y-cloudflare-los-secretos-que-dan.md)). Las pruebas cubren qué se pide y en qué orden, con los tres reemplazados. El 2026-12-26 se comprobó que Stripe rechaza una clave mala con la forma que lee `api/stripe.py`, y que `api/dns.py` une un TXT partido. Falta renovar de verdad un webhook, una clave de Firebase, una de Google Maps y la de DKIM. `gcloud` no está instalado en este equipo: sus comandos y lo que imprime salen de su documentación.
- **Consola en inglés, leída por una persona** ([04](04_conceptos_transversales.md) §10). `en.ts` traduce los 1473 textos, y las pruebas comprueban que ninguno falta ni pierde un `{…}`. El 2026-11-22 la ventana real se abrió en Windows en inglés y en español, y un cliente de UI Automation leyó la cultura `en-US` y `es-ES` en sus 53 elementos. Nadie recorrió todavía la app en inglés mirando si cada texto se entiende, ni los mensajes de las tareas.
- **El icono del binario** ([03](03_ejecucion_y_despliegue.md) §1). `release.yml` corrió en GitHub el 2026-11-22 con dos tags de prueba, que después se borraron con sus releases: pasaron todos los jobs y los dos binarios subieron con su `.sha256`. El primer `.exe` abría también una consola; con `--windows-console-mode=disable` el segundo abre solo la ventana. El icono no se miró en ningún sistema: Nuitka avisa que en Linux no lo usa fuera del modo `app`.
- **Vaciar, migrar y sembrar la base de un VPS de canone** ([16](16_base_de_datos.md) §6): «Reconstruir base» y los seeders con ámbito remoto. Las pruebas cubren qué comandos de `database.py` se mandan y cuándo se corta antes; nada de eso corrió contra un VPS, porque `v0.1.1` de equipaggio, lo único desplegado, no tiene `app.tasks migrate`. Sí se comprobó el 2026-11-07 en `74.208.72.71`, desde Windows y sin la UI: «Configurar VPS» pasa `--development` y deja la marca; «Abrir túnel a Postgres» y «Explorar datos» entran como `equipaggio_read` por el socket, leen las 24 tablas y no pueden leer `event_log`, borrar ni crear tablas; `equipaggio` y `equipaggio_owner` no entran por ese túnel.
- **Los pasos de «Reconstruir base» que cambian con el ámbito, en la ventana.** `ParamsPanel` oculta los del otro ámbito y no los manda: se comprobó el 2026-11-07 con el panel fuera de pantalla (`QT_QPA_PLATFORM=offscreen`), cambiando el ámbito por código, no con clics en la ventana.

- **La primera instalación en una máquina recién creada, desde la ventana.** El 2026-11-02 se apretaron en la ventana de Consola, con clics simulados, «Configurar VPS» (sobre un VPS ya instalado), «Instalar paquetes base», «Cargar credenciales», «Control del servicio», «Ver logs del servicio», «Health check», «Ver eventos», «Ejecutar comando», «Desplegar versión», «Levantar backend» y «Correr migraciones». La primera corrida de `install.py` como root corrió sin la ventana, y la huella nueva se simuló olvidando la anterior. «Publicar versión» corrió por el panel, sin mostrar la ventana.
- **`--mail` y `--central`, contra un VPS** ([15](15_vps_y_despliegue.md) §4). Las pruebas cubren los argumentos de `install.py` y de `packages.py`; ninguna corrida de «Configurar VPS» pasó todavía un `--mail` ni un `--central`.
- **El valor `worker:` del eje, contra un VPS** ([15](15_vps_y_despliegue.md) §5). Las pruebas cubren la traducción entre el eje y la unidad; no se probó con un worker en un VPS.
- **«Configurar VPS» con el `install.py` del ADR-0336 de canone, contra un VPS** ([15](15_vps_y_despliegue.md) §4). Las pruebas cubren los argumentos; falta correrlo en cada VPS, después de desplegar una versión con `release.json`.
- **«Instalar paquetes base» con `packages.py` de canone, contra un VPS.** Se comprobó el 2026-11-09 que `packages.py` instala los catorce paquetes con `--extension postgis --turn --logs` en un Debian 13 de WSL, y que el panel muestra la lista de `--list` desde Windows. Que Consola lo suba y lo corra con `sudo` en un VPS no se probó.
- **«Vaciar VPS» desde la ventana, y `scripts/infra/uninstall.sh` de canone** ([ADR-0083](../adr/0083-vaciar-vps-corre-uninstall-py-de-canone.md)). El 2026-11-09, sin la ventana, cada nivel corrió contra el VPS de prueba y después «Configurar VPS» lo dejó sirviendo: `/api/health` respondió 204 las tres veces (con «Base», además «Reconstruir base» → migrar). «Máquina» corrió en su forma actual, sin purgar paquetes. `uninstall.sh` corre en el `infra.yml` de canone al empujar.
- **«Poner llave» contra un VPS nuevo.** El 2026-11-09 corrió contra el sshd de la distribución `CanoneTest` de WSL, entrando como root con contraseña: con `ROOT_PASSWORD`, pedida y equivocada, con una contraseña con `%`, `^`, `&`, `!` y `"`, y otra vez con la llave ya puesta. Falta un VPS recién creado del proveedor y la ventana.
- **«Abrir sesión SSH».** Abre una terminal externa, y no se probó.
- **La comprobación de la raíz del panel en `caddy.sh` de canone.** Aquí no hay Caddy, así que corre por primera vez en `infra.yml` cuando se empuje canone. El arreglo del `Caddyfile` sí se comprobó en el VPS de prueba.

- **Consola en Linux**, con la ventana ([ADR-0048](../adr/0048-las-diferencias-de-sistema-viven-en-host.md)). `pytest` pasó el 2026-11-04 en Debian 13 dentro de WSL, con las tres pruebas `posix_only` de `tests/test_host.py`. Falta una pasada a mano: detener una tarea y una «App Python» que relanza al guardar, respaldar y restaurar contra la base local, «SSH Login» y ver la fuente de la consola. El servidor de ejemplo ([15](15_vps_y_despliegue.md) §7b) ya se comprobó ahí sin la ventana; abajo está qué le falta.
- **Consola en un NixOS con escritorio** ([ADR-0167](../adr/0167-en-nixos-preparar-este-equipo-agrega-herramientas-y-aplica-la-configuracion.md), [ADR-0168](../adr/0168-en-nixos-la-distro-de-los-runners-se-configura-en-system-control.md)). El 2026-12-31, en NixOS simulados y sin pantalla, «Preparar este equipo» corrió con `consola run`, y los comandos que Consola genera crearon, encendieron y borraron una distro. Falta la ventana: el botón con la contraseña de `sudo`, que las variables de las herramientas lleguen a una sesión de escritorio, la terminal, la base local, e instalar un runner en la distro. Los repos en un disco NTFS funcionan si el disco se monta a nombre de la cuenta (`uid` y `gid`) y siempre en la misma ruta: lo que `root` crea ahí queda de `root`.
- **El servidor de ejemplo y las capturas, en el equipo NixOS y con un teléfono** ([ADR-0170](../adr/0170-las-capturas-corren-contra-el-servidor-de-ejemplo-del-repo.md)). El 2026-12-31, en máquinas simuladas en la distro de pruebas y con una cuenta que usa `sudo` con contraseña:

  | Dónde | Qué pasó |
  |---|---|
  | NixOS 26.11, preparado con `setup.sh` de canone | Levantarlo, devolverlo a sus datos, detener la tarea y matar a Consola: no queda nada |
  | Debian 13 | Lo mismo, y las capturas del panel de banditore, la web de vettore, la web y las dos apps de navetta, y la app del cliente de banditore en un emulador de Android |
  | Windows | El botón, con clics en la ventana, y «Mandar notificaciones de verdad»: la cuenta de Firebase de banditore mandó una y llegó a la app del vendedor en un emulador |

  Faltan un teléfono de verdad, las capturas en NixOS, el job `sample` de `infra.yml` de canone, que corre al empujar, y «Correr mock seeders» contra un VPS con el `database.py` nuevo.
- **«Preparar este equipo», con los instaladores de la máquina y desde la ventana.** El 2026-12-29, una copia de `setup.ps1` que escribía en una carpeta aparte instaló de verdad uv, restic, rest-server, el SDK de Android y Flutter, y `status` corrió sobre este equipo. Git, GitHub CLI, Python, Node, el JDK, PostgreSQL, PostGIS, OpenSSH y WSL no se instalaron en ninguna máquina: los prueba, salvo WSL, `equipo.yml` de canone cuando se empuje. Falta el pedido de administrador de Windows, y crear un AVD con las herramientas 23.0.
- **«Actualizar Cloudflare» desde la ventana, con la IP del VPS.** El 2026-11-22 `update_cloudflare` corrió contra el Cloudflare real, sin la ventana, sobre `consola-prueba.equipaggio.net`: creó el registro, lo dejó como estaba al repetir, lo cambió con un PUT y el script lo borró. La IP pública de este equipo se detectó contra el servicio real. Un token mal formado responde 400, y la tarea muestra el motivo que da Cloudflare. El TTL (automático) sigue sin eje.
- **El revelado para tiendas con capturas reales.** Las reglas de Play y las medidas de App Store se tomaron de las fichas oficiales el 2026-09-24, pero ninguna tanda se subió a una tienda. El tope de recorte de App Store (`max_crop` 3 %) es un número elegido para que un teléfono 1080×2400 pase; nadie miró todavía qué se pierde en esa franja.
- Los builds de **escritorio, macOS e iOS**: `BUILD_PLATFORMS` los declara y el eje solo ofrece los del sistema anfitrión.
- **«Respaldar» y «Restaurar» con PostGIS y con los roles de canone.** Corrieron el 2026-11-02 contra una base aparte con `pg_trgm`: el respaldo y la restauración recuperan los datos, y la extensión sigue. Falta una base con PostGIS y una cuyo dueño sea `<app>_owner` ([ADR-0060](../adr/0060-crear-migrar-respaldar-y-restaurar-solo-en-local.md), [ADR-0047](../adr/0047-restaurar-es-un-destructivo-del-seguro-por-repo.md)).

## 4. Deuda estructural declarada

- **Cambiar `VALKEY_MEMORY` en un VPS ya instalado no se aplica hasta reiniciar Valkey.** «Configurar VPS» corre `install.py`, que escribe el `maxmemory` nuevo y enciende la instancia con `enable --now`, que no reinicia la que ya corre.
- **`config.env` escribe `TURN_IP=` en un repo sin llamadas.** El formulario no la muestra sin `turn_secret` (`Setting.needs`), pero `envfile.render_config` escribe todas las claves del esquema.

- **Las pruebas cubren la lógica pura.** Lo que Consola ejecuta de verdad (SSH, `subprocess`, el driver de Postgres) no se prueba aquí: son efectos sobre máquinas y repos ajenos. Sigue sin ejercitar parte de esa lógica pura: `AxisDef` y `kwargs_from` (`services/registry.py`), `protection.decide`, `services/targets.py` y `services/versioning.py`.
- **La interfaz asume una sola ventana.** `favorites`, `section_visibility` y `project_store` escriben en `QSettings` global, sin instancia.
- **`widgets/tab_panel.py` tiene 1.815 líneas** y concentra el espacio de trabajo entero: sub-pestañas, acordeón, barra de estado, despacho de la ejecución y los diálogos de las preguntas.
- **La app móvil solo se ejecuta contra Android.** `run_mobile` busca emuladores Android y `pick_emulator` filtra por `targetPlatform` que empiece con `android`.
- **En Linux un túnel sobrevive a una caída de Consola.** `PosixHost.bind_to_app` no hace nada; al cerrar normalmente lo apaga `TabPanel.shutdown()`. El camino es `PR_SET_PDEATHSIG` lanzando los túneles desde un hilo que viva lo que la aplicación ([ADR-0048](../adr/0048-las-diferencias-de-sistema-viven-en-host.md), «Descartado»).
- **Windows no multiplexa SSH** (`services/host.py::WindowsHost.ssh_multiplex`), así que cada consulta remota paga un handshake nuevo contra un timeout de 30 s. Por eso hay funciones que agrupan preguntas que se contestan juntas (`vps.installed_services`), y no es microoptimización.

## 5. Glosario

| Término | Qué es en Consola |
|---|---|
| **Capacidad** | Una acción del catálogo: su declaración (`Capability`) más su función |
| **Atómica / compuesta** | Una responsabilidad / varias atómicas encadenadas. `◦` y `◈` en la interfaz |
| **Eje** (`AxisDef`) | Algo que se elige en cada corrida. Su `name` es el nombre del parámetro |
| **Paso** (`Step`) | Una casilla de una compuesta. Su `id` es el nombre del booleano |
| **Faceta** (`Facet`) | Una parte de un valor compuesto, con lista propia en el panel |
| **Eje descubierto** | Sus valores salen de mirar el repo abierto |
| **Eje consultado** | Sus valores salen de preguntarle al SDK o al VPS |
| **Payload** | Lo que el panel devuelve, agrupado por tipo de control; y también un programa que viaja por `-c` |
| **Ámbar** | El botón existe pero no puede correr: le faltan claves de configuración |
| **Objetivo** (del seguro) | Un tipo de cosa que un destructivo puede romper: el VPS, la base, otros repos… |
| **Endpoint** | Una URL que una tarea publicó, con su estado (`starting`/`ready`/`down`) |
| **Fanout** | Repartir los valores marcados de un eje en una pestaña cada uno |
| **Compuesta concurrente** | Sus pasos se lanzan a la vez, uno por pestaña, y ninguno termina |
| **Ámbito** (`scope`) | `local` o `remote` para una base; `repo` o `machine` para una capacidad |
| **Objetivo de compilación** (`Target`) | Un subproyecto del repo: una SPA, una app móvil, el servidor |
| **Característica** (del repo) | Algo que el repo tiene o no tiene, y decide si un paso existe. Hoy solo `migrations` |
| **Runner** | El intérprete de Python del proyecto, con su directorio y su base |
| **Simulacro** | Modo de un destructivo que solo lista lo que haría |
