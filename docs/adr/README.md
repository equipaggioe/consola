# Registros de decisión (ADR)

Por qué Consola es como es. Las reglas —cuándo se escribe un ADR, los estados, el formato— están en [`docs/README.md`](../README.md#adr).

La serie se escribió de una vez, al reconstruir la documentación desde el código (2026-09-21): la fecha de cada registro es la de su escritura, no la del día en que se tomó la decisión. Cada punto de cada ADR se puede verificar en el archivo y el símbolo que nombra.

## Índice

| # | Decisión |
|---|---|
| [0001](0001-reimplementar-no-ejecutar-scripts.md) | Los scripts se reimplementan como funciones; el único subproceso es un binario externo |
| [0002](0002-catalogo-declara-tareas-implementan.md) | El catálogo declara la forma de un botón y `core/tasks/` le da cuerpo |
| [0003](0003-contrato-de-nombres.md) | El nombre de un eje y el id de un paso son el nombre del parámetro de la función |
| [0004](0004-un-boton-por-capacidad.md) | Una variación que solo cambia una constante es un eje del panel, no otro botón |
| [0005](0005-todo-pasa-por-taskcontext.md) | El nivel 0 no imprime, no lee stdin y no sale del proceso: informa por su contexto |
| [0006](0006-ejes-descubiertos-y-consultados.md) | Los valores de un eje pueden salir de mirar el repo o de preguntarle a una herramienta |
| [0007](0007-lo-inaplicable-desaparece.md) | Lo que no aplica a este repo desaparece; lo que solo espera un dato queda en ámbar |
| [0008](0008-un-launcher-entrega-un-endpoint.md) | Lo que un launcher entrega es una URL, no su log |
| [0009](0009-estado-de-sesion-en-memoria.md) | Lo que una tarea le deja a otra vive en memoria, no en un archivo del repo |
| [0010](0010-fanout-o-bucle-segun-kind.md) | Un eje de varios valores se reparte en pestañas si la tarea vive, y se recorre en bucle si termina |
| [0011](0011-compuesta-concurrente-sin-cuerpo.md) | La compuesta que levanta un entorno entero no tiene función: su cuerpo es el despachador de la interfaz |
| [0012](0012-el-eje-scope.md) | El ámbito local/remoto cambia contra qué base se apunta, no dónde corre el script |
| [0013](0013-generar-en-local-aplicar-donde-este-la-base.md) | Las migraciones se generan en esta máquina y se aplican del lado que diga el ámbito |
| [0014](0014-extensiones-declaradas.md) | Qué extensiones de Postgres necesita el esquema se declara; no sale de ningún catálogo |
| [0015](0015-explorador-de-solo-lectura.md) | El explorador es de solo lectura, garantizado por el servidor, y vive como tarea viva |
| [0016](0016-siempre-por-tunel.md) | A la base del VPS se llega siempre por un túnel SSH, nunca por su IP pública |
| [0017](0017-datos-en-el-env-decisiones-en-el-json.md) | En `config.env` van los datos que las tareas leen; las decisiones van a `params.json` o a QSettings |
| [0018](0018-seguro-por-repo-y-objetivo.md) | El seguro de los destructivos es por repositorio y por tipo de objetivo, no por botón |
| [0019](0019-tabla-de-rutas-publicas.md) | Bajo qué ruta se publica cada cosa es una tabla ordenada de reglas, y es un dato del despliegue |
| [0020](0020-ruta-publica-no-implica-proxy.md) | Declarar una ruta pública no significa que haya un reverse proxy delante |
| [0021](0021-configuracion-en-etc-no-en-el-repo.md) | La configuración de los servicios se escribe en `/etc` del VPS; en el repo solo queda una copia de referencia |
| [0022](0022-instalar-y-configurar-son-dos-botones.md) | Instalar un paquete y configurar su servicio son dos acciones distintas |
| [0023](0023-los-servicios-son-un-eje.md) | Los tres servicios systemd del VPS son un eje, no tres botones |
| [0024](0024-publicar-escribe-un-manifiesto-de-release.md) | Un artefacto nunca se sube solo: va con su manifiesto de versión y con un manifiesto de release |
| [0025](0025-bump-reversible.md) | Si el build falla, la versión vuelve a lo que era |
| [0026](0026-compilar-es-desmarcable.md) | Se puede subir el artefacto que ya está en disco, sin volver a compilarlo |
| [0027](0027-emuladores-tres-actividades.md) | Instalar la máquina virtual, crear el AVD y arrancarlo son tres botones con dos catálogos |
| [0028](0028-apagar-es-cerrar-la-pestana.md) | Apagar un emulador es cerrar su pestaña; el inventario del panel es para los huérfanos |
| [0029](0029-entorno-a-nivel-usuario.md) | Las variables y el PATH se escriben a nivel usuario, en un bloque delimitado |
| [0030](0030-cache-de-catalogo-no-de-estado.md) | Se cachea lo que una herramienta publica, nunca lo que cambia solo |
| [0031](0031-la-ventana-como-navegador.md) | Un repositorio abierto es una pestaña de la barra de título; las ejecuciones son el segundo nivel |
| [0032](0032-abrir-no-es-ejecutar.md) | Un clic en una acción abre su pestaña; ejecutar es un gesto aparte |
| [0033](0033-que-es-de-la-app-y-que-del-repo.md) | Las favoritas y las secciones son de la aplicación; las pestañas abiertas son del repo |
| [0034](0034-refrescar-al-abrir.md) | Lo que se consulta se relee al mostrar la pestaña, sin botón de recargar |
| [0035](0035-clonar-abre-el-repo.md) | Clonar termina con el repositorio abierto como pestaña |
| [0036](0036-la-interfaz-no-toca-binarios.md) | Todo lo que ejecuta algo es una capacidad, incluso lo que dispara un ícono de la interfaz |
| [0037](0037-sincronizar-solo-las-claves-compartidas.md) | Sincronizar env iguala solo los valores de las claves que los dos archivos ya tienen |
| [0038](0038-una-compuesta-reusa-otra-entera.md) | Una compuesta reusa a otra solo si quiere todos sus pasos |
| [0039](0039-mostrar-antes-de-escribir.md) | Nada se sobrescribe a ciegas: primero se muestra qué va a cambiar |
| [0040](0040-una-regla-es-host-mas-ruta.md) | Una regla de publicación es un host más una ruta, y cada pieza va en su propio host |
| [0041](0041-un-repo-declara-sus-servicios.md) | Un repo declara sus servicios en una tabla; uno solo es el caso de una fila |
| [0042](0042-una-paleta-por-repo.md) | El color de un repo es una paleta entera, se elige, y tiñe sin cambiar la luminosidad |
| [0043](0043-un-menu-sin-secciones.md) | Un menú es un grupo sin secciones, y el nombre de un botón nombra lo que corre |
| [0044](0044-el-lado-que-gana-es-un-eje.md) | El menú separa la máquina del código que corre en ella, y el lado que gana un forzado es un eje |
| [0045](0045-la-carpeta-y-el-conteo-de-respaldos-son-configuracion.md) | Dónde caen los respaldos y cuántos sobreviven son configuración del repo, no ejes del botón |
| [0046](0046-el-volcado-corre-de-este-lado.md) | El volcado y la restauración corren de este lado y alcanzan la base remota por el túnel |
| [0047](0047-restaurar-es-un-destructivo-del-seguro-por-repo.md) | Restaurar es un destructivo del seguro por repositorio, y el respaldo se elige de una lista que se mira al abrir |
| [0048](0048-las-diferencias-de-sistema-viven-en-host.md) | Las diferencias entre Windows y Linux viven en un solo módulo, con una clase por sistema |
| [0049](0049-la-camara-de-capturas-es-un-script-del-repo.md) | La cámara de capturas es un script del repo que Consola corre con argumentos |
| [0050](0050-las-capturas-no-tocan-la-base.md) | Las capturas no tocan la base: los datos salen de un escenario servido por un servidor ficticio |
| [0051](0051-el-kit-de-la-camara-viaja-en-un-argumento.md) | La plomería de las cámaras es un kit de Consola que la cámara recibe en `--kit` |
| [0052](0052-la-camara-dice-que-apps-necesitan-emulador.md) | Qué apps necesitan emulador lo dice la cámara, no el tipo de la app |
| [0053](0053-el-servidor-ficticio-tambien-mapea-las-escrituras.md) | El servidor ficticio también mapea las escrituras |
| [0054](0054-la-camara-dice-que-sabe-capturar.md) | Lo que se ofrece capturar lo dice la cámara |
| [0055](0055-los-iconos-salen-del-logo-y-los-rasteriza-qt.md) | Los íconos salen del logo del repo, los rasteriza Qt y van donde cada app declara |
| [0056](0056-cada-tecnologia-declara-donde-va-su-icono.md) | Cada tecnología declara dónde va su ícono, y todos salen de `brand/` |
| [0057](0057-el-manifest-de-la-pwa-es-un-archivo-estatico.md) | El manifest de la PWA es un archivo estático que la app enlaza |
| [0058](0058-el-logo-del-repo-en-la-interfaz.md) | La interfaz muestra el logo del repo, y un repo sin logo lleva la marca de Equipaggio |
| [0059](0059-desplegar-con-los-programas-de-canone.md) | Consola despliega con los programas de canone y no reimplementa el despliegue |
| [0060](0060-crear-migrar-respaldar-y-restaurar-solo-en-local.md) | Crear, migrar, respaldar y restaurar actúan solo sobre la base local |
| [0061](0061-los-forzados-corren-en-esta-maquina.md) | Los forzados de git corren solo en esta máquina |
| [0062](0062-vaciar-vps-sale.md) | «Vaciar VPS» sale hasta que canone traiga el programa que desinstala |
| [0063](0063-las-lineas-de-config-env-se-clasifican-por-fuente.md) | Las líneas de `config.env` se clasifican por la fuente que declara cada clave |
| [0064](0064-consola-se-ignora-con-su-propio-gitignore.md) | En `config.env` van los datos que las tareas leen, y `.consola/` se ignora con su propio `.gitignore` |
| [0065](0065-cada-spa-va-en-la-raiz-de-su-host.md) | Cada SPA se compila para la raíz de su host, y la tabla de rutas públicas sale |
| [0066](0066-configurar-vps-prepara-la-maquina-y-corre-install-py.md) | «Configurar VPS» prepara la máquina y corre `install.py`; root entra solo la primera vez |
| [0067](0067-publicar-version-sube-el-ultimo-tag-de-origin.md) | «Publicar versión» sube el último tag de origin, y «Desplegar versión» elige entre los releases firmados |
| [0068](0068-el-eje-de-servicios-sale-de-las-unidades-de-canone.md) | El eje de servicios sale de las unidades de canone, y operarlas pide la contraseña de `sudo` |
| [0069](0069-un-repo-de-canone-corre-en-desarrollo-con-sus-credenciales.md) | Un repo de canone corre en desarrollo con sus credenciales, escritas desde `config.env` |
| [0070](0070-las-credenciales-del-dueno-van-dentro-de-credentials.md) | Las credenciales de desarrollo del dueño del esquema van en `credentials/migrate/` |
| [0071](0071-las-extensiones-las-declara-el-repo-sin-valor-por-defecto.md) | Las extensiones de Postgres las declara el repo, sin valor por defecto |
| [0072](0072-las-spa-usan-pnpm-y-la-plantilla-de-canone.md) | Las SPA corren con pnpm, y una nueva parte de la plantilla de canone |
| [0073](0073-el-respaldo-no-se-arranca-desde-control-del-servicio.md) | El respaldo no se arranca desde «Control del servicio» |
| [0074](0074-lo-que-cambia-un-vps-y-canone-no-hace-va-primero-a-canone.md) | Lo que deja un cambio permanente en un VPS y ningún programa de canone hace va primero a canone |
| [0075](0075-consola-sigue-las-convenciones-de-canone-como-cualquier-repositorio.md) | Consola sigue las convenciones de canone como cualquier repositorio |
| [0076](0076-un-fallo-al-consultar-o-al-guardar-en-cache-se-dice.md) | Un fallo al consultar o al guardar en caché se dice, y no se esconde |
| [0077](0077-el-eje-de-servicios-pregunta-al-vps-que-unidades-existen.md) | El eje de servicios le pregunta al VPS qué unidades existen |
| [0078](0078-contra-un-vps-de-canone-la-base-no-se-migra-por-tunel.md) | Contra un VPS de canone la base no se migra por túnel, y el ámbito remoto espera a canone |
| [0079](0079-http-bloquea-el-hilo-de-la-tarea.md) | HTTP va por QNetworkAccessManager y bloquea el hilo de la tarea |
| [0080](0080-las-respuestas-http-se-leen-con-modelos-en-api.md) | Las respuestas HTTP de terceros se leen con modelos de Pydantic en `api/` |
| [0081](0081-consola-se-publica-para-windows-y-linux.md) | Consola se publica para Windows y Linux |
| [0082](0082-contra-el-vps-los-botones-de-base-corren-database-py.md) | Contra el VPS, los botones de base corren `database.py` de canone y leen como `<app>_read` |
| [0083](0083-vaciar-vps-corre-uninstall-py-de-canone.md) | «Vaciar VPS» vuelve y corre `uninstall.py` de canone, en tres niveles |
| [0084](0084-configurar-vps-pone-la-llave-con-la-contrasena-de-root.md) | «Configurar VPS» pone la llave con la contraseña de root |
| [0085](0085-turn-sale-de-turn-secret.md) | `--turn` sale de que `Settings` declare `turn_secret`, no de una clave |
| [0086](0086-la-memoria-de-valkey-sale-de-un-valor-o-de-un-porcentaje.md) | La memoria de Valkey sale de un valor, o de un porcentaje de la RAM del VPS |
| [0087](0087-la-camara-va-en-consola-camera-y-sus-capturas-en-consola.md) | La cámara del repo va en `.consola/camera/`, y sus capturas en `.consola/screenshots/` y `.consola/publishable/` |
| [0088](0088-actualizar-cloudflare-apunta-cada-host-de-la-app-sin-proxy.md) | «Actualizar Cloudflare» apunta el host de cada pieza web de la app, sin el proxy |
| [0089](0089-http-va-por-un-solo-manager-en-el-hilo-de-la-interfaz-y-reintenta.md) | HTTP va por un solo manager, en el hilo de la interfaz, y reintenta |
| [0090](0090-el-codigo-sigue-el-arbol-de-qt-de-canone.md) | El código sigue el árbol de `qt.md` de canone |
| [0091](0091-los-textos-se-escriben-en-espanol-y-linguist-los-traduce.md) | Los textos de la interfaz se escriben en español y Qt Linguist los traduce |
| [0092](0092-el-tema-de-color-se-elige-por-repo-y-viaja-con-el.md) | El tema de color se elige por repo y viaja con él |
| [0093](0093-los-colores-son-los-roles-de-material-en-brand-tokens-solo-en-modo-oscuro.md) | Los colores son los roles de Material en `brand/tokens/`, solo en modo oscuro |
| [0094](0094-cada-parte-da-sus-colores-en-una-qpalette-y-style-dibuja-lo-demas.md) | Cada parte da sus colores en una `QPalette`, y `Style` dibuja lo demás |
| [0095](0095-tab-sigue-el-orden-de-lectura-ver-detiene-lo-que-se-mueve-y-los-cambios-se-anuncian.md) | Tab sigue el orden de lectura, Ver detiene lo que se mueve y los cambios de estado se anuncian |
| [0096](0096-el-ingles-es-el-segundo-idioma-y-ver-lo-elige.md) | El inglés es el segundo idioma, y Ver lo elige |
| [0097](0097-los-secretos-vacios-se-generan-solo-si-se-elige.md) | Los secretos vacíos se generan solo si se elige al cargar las credenciales |
| [0098](0098-cada-secreto-se-genera-si-se-elige-y-reemplazar-es-un-parametro.md) | Cada secreto se genera si se elige, y reemplazar los que tienen valor es un parámetro |
| [0099](0099-un-booleano-es-una-sola-casilla.md) | Un booleano es una sola casilla, nunca un segmentado de dos valores |
| [0100](0100-el-simulacro-es-solo-el-boton-simulacro.md) | El simulacro es solo el botón Simulacro |
| [0101](0101-la-app-tiene-un-solo-host-y-la-web-y-el-panel-van-en-su-ruta.md) | La app tiene un solo host, y la web y el panel van en su ruta |
| [0102](0102-generar-iconos-deja-el-icono-y-el-grafico-de-funciones-de-la-ficha-de-google-play.md) | «Generar íconos» deja el ícono y el gráfico de funciones de la ficha de Google Play |
| [0103](0103-la-llave-de-subida-de-android-vive-en-config-env-y-consola-la-sube-a-github.md) | La llave de subida de Android vive en `config.env`, y Consola la sube a GitHub |
| [0104](0104-consola-genera-la-llave-de-webhooks-de-equipaggio.md) | Consola genera la llave de webhooks de Equipaggio |
| [0105](0105-consola-sube-el-token-de-github-como-equipaggio-token.md) | Consola sube el token de GitHub como `EQUIPAGGIO_TOKEN` |
| [0106](0106-una-vps-detras-de-nat-se-describe-con-su-puerto-ssh-y-su-proxy.md) | Una VPS detrás de NAT se describe con su puerto SSH y su proxy |
| [0107](0107-la-marca-es-la-pestana-de-los-botones-de-la-maquina.md) | La marca es la pestaña de los botones de la máquina |
| [0108](0108-la-distro-y-desinstalar-la-maquina-son-botones-de-la-marca.md) | Crear y borrar la distro, y desinstalar la máquina, son también botones de la marca |
| [0109](0109-la-marca-tiene-un-boton-por-cada-boton-de-runner-del-repo.md) | La marca tiene un botón por cada botón de runner del repo |
| [0110](0110-la-aceleracion-del-emulador-se-comprueba-al-abrirlo.md) | La aceleración del emulador se comprueba al abrirlo, y no se instala |
| [0111](0111-un-emulador-puede-seguir-abierto-al-cerrar-consola.md) | Un emulador puede seguir abierto al cerrar Consola |
| [0112](0112-abrir-emulador-activa-la-aceleracion-y-siempre-escribe-su-log.md) | «Abrir emulador» activa la aceleración con una casilla, y siempre escribe su log en un archivo |
| [0113](0113-la-distro-de-pruebas-se-prepara-y-se-borra-desde-consola.md) | La distro de pruebas se prepara y se borra desde Consola |
| [0114](0114-flutter-se-instala-en-una-carpeta-fija-con-la-version-de-stack.md) | Flutter se instala en una carpeta fija, con la versión de stack.md |
| [0115](0115-un-boton-muestra-el-ultimo-log-del-emulador.md) | Un botón muestra el último log del emulador |
| [0116](0116-el-disco-de-pruebas-se-compacta-con-diskpart-y-no-es-sparse.md) | El disco de pruebas se compacta con diskpart y no es *sparse* |
| [0117](0117-preparar-maquina-reemplaza-a-crear-distro-en-la-marca.md) | «Preparar máquina» reemplaza a «Crear distro» en la marca |
| [0118](0118-una-maquina-por-sistema-para-todos-los-repos.md) | Una máquina por sistema para los runners de todos los repos |
| [0119](0119-ver-no-detiene-las-animaciones-ni-oculta-la-ram-ni-los-discos.md) | Ver no detiene las animaciones ni oculta la RAM ni los discos |
| [0120](0120-la-barra-de-estado-dice-donde-corren-los-jobs-del-repo.md) | La barra de estado dice dónde corren los jobs del repo |
| [0121](0121-el-estado-se-pregunta-cada-vez-y-solo-se-cachea-el-catalogo.md) | El estado se pregunta cada vez, y solo se cachea el catálogo |
| [0122](0122-la-barra-dice-los-minutos-libres-de-lo-que-incluye-el-plan.md) | La barra dice los minutos libres de lo que incluye el plan |
| [0123](0123-al-angostar-la-barra-se-ocultan-primero-las-herramientas-y-despues-los-candados.md) | Al angostar la barra se ocultan primero las herramientas y después los candados |
| [0124](0124-la-barra-dice-en-dolares-lo-que-queda-de-actions.md) | La barra dice en dólares lo que queda de Actions |
| [0125](0125-el-avance-de-un-job-sale-de-sus-corridas-anteriores-en-el-mismo-runner.md) | El avance de un job sale de sus corridas anteriores en el mismo runner |
| [0126](0126-un-runner-desconectado-se-le-pregunta-a-su-maquina.md) | A un runner desconectado se le pregunta a su máquina |
| [0127](0127-la-memoria-de-los-jobs-y-la-de-wsl-se-eligen-en-consola.md) | La memoria de los jobs y la de WSL se eligen en Consola |
| [0128](0128-los-commits-sin-empujar-avisan-si-se-marca-ignorarlos.md) | Los commits sin empujar avisan si se marca ignorarlos |
| [0129](0129-la-barra-va-de-los-candados-a-las-herramientas-los-runners-y-el-vps.md) | La barra va de los candados a las herramientas, los runners y el VPS |
| [0130](0130-el-tooltip-de-una-accion-es-su-descripcion.md) | El tooltip de una acción es su descripción |
| [0131](0131-un-control-que-depende-de-otro-del-panel-se-deshabilita.md) | Un control que depende de otro del panel se deshabilita |
| [0132](0132-este-equipo-se-nombra-local-o-este-equipo.md) | Este equipo se nombra «local» o «este equipo» |
| [0133](0133-la-barra-dice-que-puertos-usa-el-vps-y-cuales-estan-abiertos.md) | La barra dice qué puertos usa el VPS y cuáles están abiertos |
| [0134](0134-lo-de-github-se-pregunta-cada-10-s-con-la-ventana-activa-sin-gastar-cuota.md) | Lo de GitHub se pregunta cada 10 s con la ventana activa, sin gastar cuota |
| [0135](0135-la-memoria-de-wsl-se-fija-en-maquinas-de-runners.md) | La memoria de WSL se fija en «Máquinas de runners» |
| [0136](0136-la-version-minima-se-elige-entre-los-releases-publicados.md) | La versión mínima se elige entre los releases publicados |
| [0137](0137-jobs-propios-crea-la-variable-que-falta.md) | «Jobs propios» crea la variable que falta |
| [0138](0138-el-journal-va-en-su-propia-seccion-con-sus-filtros.md) | El journal va en su propia sección, con sus filtros |
| [0139](0139-consola-pide-a-equipaggio-las-credenciales-que-el-da-y-renueva-todas-con-una-casilla.md) | Consola pide a Equipaggio las credenciales que él da, y las renueva todas con una casilla |
| [0140](0140-consola-pide-las-credenciales-a-la-api-de-equipaggio-con-una-clave-de-api.md) | Consola pide las credenciales a la API de Equipaggio, con una clave de API |
| [0141](0141-renovar-todos-los-secretos-es-marcar-la-lista-y-reemplazar.md) | Renovar todos los secretos es marcar la lista y «Reemplazar» |
| [0142](0142-todo-secreto-se-puede-renovar-y-dice-que-rompe.md) | Todo secreto se puede renovar, y dice qué rompe |
| [0143](0143-consola-pide-a-stripe-google-y-cloudflare-los-secretos-que-dan.md) | Consola pide a Stripe, Google y Cloudflare los secretos que dan |
| [0144](0144-la-marca-leida-es-del-lector-y-se-guarda-fuera-de-canone.md) | La marca «Leída» es del lector y se guarda fuera de canone |
| [0145](0145-el-mapa-de-repos-lo-da-verificar-y-se-pregunta-al-mostrarlo.md) | El mapa de repos lo da `verificar.py`, y se pregunta al mostrarlo |
| [0146](0146-el-mapa-abre-cada-seccion-en-sus-convenciones.md) | El mapa abre cada sección en sus convenciones |
| [0147](0147-una-revision-se-registra-con-el-script-de-canone.md) | Una revisión se registra con el script de canone |
| [0148](0148-una-convencion-se-cambia-desde-consola-y-el-commit-es-del-usuario.md) | Una convención se cambia desde Consola, y el commit es del usuario |
| [0149](0149-ordenar-y-cancelar-jobs-van-en-un-boton.md) | Ordenar y cancelar jobs van en un botón |
| [0150](0150-los-secretos-maestros-comparten-la-casilla-de-reemplazar.md) | Los secretos maestros comparten la casilla de reemplazar |
| [0151](0151-una-ia-corre-las-acciones-con-consola-find-y-consola-run.md) | Una IA corre las acciones con `consola find` y `consola run` |
| [0152](0152-un-job-se-muestra-por-su-clave.md) | Un job se muestra por su clave |
| [0153](0153-gestionar-jobs-y-un-solo-boton-para-recuperar-conversaciones.md) | «Gestionar jobs», y un solo botón para recuperar conversaciones |
| [0154](0154-sale-recuperar-conversacion.md) | Sale «Recuperar conversación de Claude Code» |
| [0155](0155-el-sdk-de-android-se-instala-con-un-boton.md) | El SDK de Android se instala con un botón |
| [0156](0156-gestionar-jobs-vuelve-a-correr-y-muestra-lo-que-fallo.md) | «Gestionar jobs» vuelve a correr y muestra lo que falló |
| [0157](0157-los-logs-del-emulador-van-por-avd.md) | Los logs del emulador van por AVD |
| [0158](0158-el-backend-y-las-spa-corren-una-sola-vez.md) | El backend y las SPA corren una sola vez |
| [0159](0159-el-modo-de-los-runners-va-en-maquinas-de-runners.md) | El modo de los runners va en «Máquinas de runners» |
| [0160](0160-la-distro-de-pruebas-va-en-un-boton.md) | La distro de pruebas va en un botón |
| [0161](0161-el-mapa-de-repos-tiene-su-boton.md) | El mapa de repos tiene su botón |
| [0162](0162-los-datos-de-play-salen-de-sus-certificados-al-cargar-las-credenciales.md) | Los datos de Play salen de sus certificados al cargar las credenciales |
| [0163](0163-un-solo-boton-prepara-este-equipo-con-el-programa-de-canone.md) | Un solo botón prepara este equipo, con el programa de canone |
| [0164](0164-los-respaldos-del-vps-van-en-un-boton-que-empieza-apagado.md) | Los respaldos del VPS van en un botón que empieza apagado |
| [0165](0165-consola-abierta-respalda-una-vez-al-dia-y-restaura-en-el-vps.md) | Consola abierta respalda una vez al día, y restaura en el VPS |
| [0166](0166-consola-no-empaqueta-ejecutables-los-construye-el-ci.md) | Consola no empaqueta ejecutables: los construye el CI |
| [0167](0167-en-nixos-preparar-este-equipo-agrega-herramientas-y-aplica-la-configuracion.md) | En NixOS, «Preparar este equipo» agrega las herramientas elegidas y aplica la configuración |
| [0168](0168-en-nixos-la-distro-de-los-runners-se-configura-en-system-control.md) | En NixOS, la distro de los runners se configura en `system.control` |
| [0169](0169-un-ejecutable-a-medida-se-elige-en-consola-y-su-codigo-dice-que-lleva.md) | Un ejecutable a medida se elige en Consola, y su código dice qué lleva |
| [0170](0170-las-capturas-corren-contra-el-servidor-de-ejemplo-del-repo.md) | Las capturas corren contra el servidor de ejemplo del repo, y no contra uno ficticio |
| [0171](0171-la-memoria-de-wsl-se-fija-tambien-al-preparar-la-distro-de-pruebas.md) | La memoria de WSL se fija también al preparar la distro de pruebas |
| [0172](0172-la-paginacion-de-windows-se-amplia-desde-consola.md) | La paginación de Windows se amplía desde Consola, y la barra la muestra |
