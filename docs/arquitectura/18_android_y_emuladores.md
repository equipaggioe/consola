# 18 · Android y emuladores

## 1. Tres actividades, no una

Un emulador no es un botón: son tres cosas que se hacen en momentos distintos y se repiten con frecuencias distintas ([ADR-0027](../adr/0027-emuladores-tres-actividades.md)).

| Botón | Qué hace | Cada cuánto |
|---|---|---|
| `install_system_image` | Baja la máquina virtual del catálogo del SDK | Una vez cada varios meses; son varios GB |
| `create_avd` | Crea el dispositivo virtual con un modelo y una imagen ya bajada | Cuando hace falta otro dispositivo |
| `launch_emulator` | Arranca un AVD y sigue su salida | Todos los días |

Los cuatro botones del grupo (con `purge_emulators`) son `scope='machine'`: un AVD sirve para cualquier proyecto, igual que el SDK, así que sus parámetros se guardan una sola vez y no por repo, y se abren en la pestaña de la marca ([12](12_interfaz.md) §1).

Antes eran tres constantes escritas a mano (`pixel_4`, `pixel_8`, `resizable`) en tres scripts. Esas constantes escondían los catálogos reales del SDK —un centenar de perfiles de dispositivo y varios cientos de system images—, así que un eje `preset` no habría sido una simplificación sino una amputación.

## 2. Los dos catálogos

| Fuente | Qué da | Caché |
|---|---|---|
| `avdmanager list device` | Perfiles de dispositivo | Un mes |
| `android sdk list --all` | System images publicadas | Un mes |
| `android sdk list` | Imágenes ya bajadas | Nunca |
| `avdmanager list avd` | AVD creados | Nunca |
| `adb devices` + consola del emulador | Emuladores vivos | **Nunca** |

Lo que cambia mientras Consola está abierta es estado y no se cachea: se pregunta cada vez que se muestra el panel, que mientras tanto sigue mostrando la última respuesta ([12](12_interfaz.md) §6).

Las dos consultas grandes tardan de segundos a decenas de segundos, así que corren fuera del hilo de la interfaz ([12](12_interfaz.md) §6).

## 3. La imagen se elige por característica

El id del SDK trae tres cosas permutadas en un solo paquete: `system-images;android-36;google_apis;x86_64`. Una lista con todas las combinaciones es la misma pregunta hecha trescientas veces.

`AxisDef.facets` declara que ese valor se compone de versión, variante y arquitectura. El panel dibuja **tres listas cortas que se recortan entre sí**, y el valor que se guarda sigue siendo el paquete entero.

El recorte es una cascada, no un filtro cruzado: cada lista se acota con las que están **antes**, nunca con las de abajo. Recortar también hacia arriba parece más listo y deja la primera lista sin salida — con «Play Store» marcado, las versiones que no lo publican desaparecen, y no queda forma de llegar a ellas desde el único control que debería poder cambiarlo todo.

Cambiar una de arriba puede dejar a las de abajo en un valor imposible; esas caen en su mejor opción disponible (`resolve_facets`). Las de arriba no se tocan nunca: lo que uno acaba de elegir no se mueve solo.

`create_avd` **no** usa facetas para su lista de imágenes: ahí solo están las ya bajadas, casi siempre una o dos. Partir dos entradas en tres listas no ahorra ninguna lectura y haría creer que hay un catálogo detrás.

## 4. Arrancar

Antes de arrancar, `emulator -accel-check` comprueba la aceleración por hardware (`android.acceleration`), salvo con `-no-accel` o `-accel off` en «Flags extra»: sin ella el emulador corre por software y no se puede usar ([ADR-0110](../adr/0110-la-aceleracion-del-emulador-se-comprueba-al-abrirlo.md)). Si falta, con «Activar aceleración si falta» marcada la activa y no arranca, porque la activación surte efecto después de reiniciar o de volver a iniciar sesión; sin marcar, corta con un error en la consola que dice qué activar y que la casilla lo hace ([ADR-0112](../adr/0112-abrir-emulador-activa-la-aceleracion-y-siempre-escribe-su-log.md)). La activación pide los permisos al sistema: el aviso de Windows para el administrador, o la contraseña de `sudo` una vez por sesión (`services/elevation.py`).

| Sistema | Qué usa | Qué hace la casilla |
|---|---|---|
| Windows | WHPX, la «Plataforma del hipervisor de Windows». Con Hyper-V encendido, como lo enciende WSL2, es la única | `Enable-WindowsOptionalFeature -Online -FeatureName HypervisorPlatform -All -NoRestart` como administrador, y pide reiniciar. Si ya estaba activa, falta la virtualización en la BIOS |
| Linux | KVM, que viene en el kernel | Sin `/dev/kvm`, nada: es la BIOS, y lo dice. Con `/dev/kvm`, `usermod -aG kvm <cuenta>` como root, y pide volver a iniciar sesión |

Tres cosas que el script original no hacía:

- **El puerto se elige antes de arrancar** (`-port`), así el serial (`emulator-5554`) se conoce desde el principio. Sin eso no hay forma de saber cuál de los emuladores vivos es el de esta pestaña, ni de apagarlo limpio, ni de decirle a la app móvil contra cuál correr.
- **Si ese AVD ya está corriendo, la segunda copia va en `-read-only`.** El emulador toma un lock sobre la carpeta del AVD, y sin ese flag el segundo arranque muere con «another emulator instance is running».
- **Detener la pestaña le pide al emulador que se cierre por adb**, no le mata el proceso ([ADR-0028](../adr/0028-apagar-es-cerrar-la-pestana.md)).

Los flags llegan por tres caminos que se **suman**, nunca se reemplazan: los de siempre de `android.DEFAULT_FLAGS`, las casillas del panel (cuyo valor **es** el flag, así que no hace falta una tabla que traduzca) y el campo libre para lo que no esté arriba (`-memory 4096`). El campo se parte en tokens como lo haría una shell.

El nombre de un AVD se pregunta al correr: dos AVD no pueden llamarse igual, así que un nombre guardado solo sirve la primera vez. Vacío es la respuesta normal —se deriva del dispositivo y la API (`pixel_4_api36`)— y se pregunta igual, no solo cuando hay colisión, porque el derivado se muestra ahí mismo: se ve con qué nombre va a quedar antes de que exista.

## 5. Apagar

Todo emulador arranca en su propio grupo de procesos, con la salida en `emulators/<AVD>/emulator-<puerto>.log` de la carpeta de datos de Consola, y la pestaña sigue ese archivo (`TaskContext.follow`, `android.log_path`): una tubería se cierra con Consola, y en Linux eso termina el emulador. Hay un archivo por AVD y puerto; cada arranque vacía el suyo, y queda al cerrar, para ver por qué un emulador se cerró solo ([ADR-0112](../adr/0112-abrir-emulador-activa-la-aceleracion-y-siempre-escribe-su-log.md)).

«Ver log del emulador» (`view_emulator_log`) lo muestra después, también con Consola cerrada y vuelta a abrir: se marca el AVD, entre los que tienen logs, y la lista ofrece solo los suyos, por su serial y cuándo se escribieron, el último primero ([ADR-0157](../adr/0157-los-logs-del-emulador-van-por-avd.md)). Si ese emulador sigue corriendo en ese puerto, lo sigue hasta que se cierra ([ADR-0115](../adr/0115-un-boton-muestra-el-ultimo-log-del-emulador.md)).

Cerrar Consola apaga los emuladores de sus pestañas, salvo los abiertos con «Seguir abierto al cerrar Consola» ([ADR-0111](../adr/0111-un-emulador-puede-seguir-abierto-al-cerrar-consola.md)): a esos no se les pide `adb emu kill` ni se les mata (`TaskContext.on_cancel` con `on_quit=False`, `follow` con `outlives`). Cerrar su pestaña o Detener los apaga igual que a los demás. Al volver a abrir Consola aparecen en la cabecera de estado, con su ✕; la pestaña no vuelve, y su log sigue en el archivo.

No hay botón «Apagar emulador» en el menú: cerrar la pestaña ya lo apaga. Para los huérfanos —uno de una sesión anterior, o arrancado desde Android Studio— está el ✕ de la cabecera de estado del panel, que es donde se ven ([ADR-0028](../adr/0028-apagar-es-cerrar-la-pestana.md)).

`stop_emulator` sigue siendo una capacidad, oculta: la corre el mismo runner que a todas las demás, con su log en la consola, en vez de que la interfaz toque `adb` por su cuenta ([ADR-0036](../adr/0036-la-interfaz-no-toca-binarios.md)). Corre con `track=False`, para que cerrar la pestaña no detenga el apagado en vez del emulador.

`live_state` es lo que dibuja ese inventario: la capacidad declara qué fuente consultada se muestra como cabecera de estado, y el panel pone un ✕ por fila.

## 6. Liberar disco

Un solo botón para las dos cosas que ocupan: el AVD pesa cientos de MB y la imagen, varios GB. Se eligen con casillas, se ve la lista con su tamaño, y el modo `simulacro` es el default. Borrar de verdad pide escribir `BORRAR`. Con el AVD se van sus logs.

Es el único destructivo que no entra en el seguro por repo, porque no es de ningún repo ([14](14_seguro_de_destructivos.md) §3).

## 7. Preparar este equipo

«Preparar este equipo» (`prepare_machine`) es el único botón que instala herramientas en este equipo: Git, GitHub CLI, Python, Node, el JDK, PostgreSQL con PostGIS, OpenSSH, WSL, uv, pnpm, VS Code, el SDK de Android, Flutter, restic y rest-server ([ADR-0163](../adr/0163-un-solo-boton-prepara-este-equipo-con-el-programa-de-canone.md)). Corre `plantilla/equipo/setup.ps1` de `CANONE_DIR`, o `setup.sh` en NixOS: qué instala, en qué versión y cómo está en [`equipo.md` de canone](https://github.com/equipaggioe/canone/blob/main/plataformas/equipo.md).

En Windows:

| Parte | Qué hace |
|---|---|
| Casillas | `workstation.tools` corre `setup.ps1 status` cada vez que se muestra el panel. Lo que falta o tiene otra versión sale marcado, con «falta» o «tiene …» al lado. Lo que está bien sale deshabilitado, y su tooltip dice la versión |
| Carpetas | Las del SDK de Android y de Flutter: por defecto, donde están (`ANDROID_HOME`, `FLUTTER_HOME`), y si no hay, en `%LOCALAPPDATA%` |
| Correr | `setup.ps1 install` con lo marcado. Windows pide el administrador una sola vez. Se detiene en la primera que falla, y repetir sigue desde ahí |
| Entorno | `userenv.reload` vuelve a leer del registro el PATH y las variables, también si falló: los indicadores de la barra y la tarea que sigue ven lo nuevo sin reiniciar Consola |

En NixOS ([ADR-0167](../adr/0167-en-nixos-preparar-este-equipo-agrega-herramientas-y-aplica-la-configuracion.md)):

| Parte | Qué hace |
|---|---|
| Casillas | Las mismas, con lo que dice `setup.sh status`. Lo que falta se elige. Lo que tiene otra versión sale marcado y no se quita, porque NixOS lo actualiza junto con lo demás |
| Carpetas | Las mismas: por defecto, `ANDROID_HOME` y `FLUTTER_HOME`, y si no hay, `~/Android/Sdk` y `~/flutter`. Consola solo pasa una distinta, y `setup.sh` la recuerda |
| Correr | `setup.sh install --tools` con lo marcado y con `sudo` (`elevation.as_root`), que pide la contraseña una vez por sesión, y no la pide si las reglas de `sudo` no la exigen. Trae lo que cambió en la carpeta de canone y en la de la configuración de NixOS: también se ejecuta sin nada marcado |
| La primera vez | Se corre a mano, con la carpeta de la configuración, que `setup.sh` recuerda. Antes de eso el panel dice el comando |
| Entorno | Una variable que cambió, como `JAVA_HOME`, llega al cerrar la sesión del equipo y volver a entrar, y la tarea lo dice al terminar |

En otro Linux el panel dice que canone solo prepara un NixOS.

### Paginación de Windows

Windows no entrega entre todos los programas más memoria que la RAM más la paginación. La automática va solo en el disco de Windows y crece hasta un octavo de él. «Paginación de Windows» (`set_page_file`), solo en Windows, la pone también en otros discos (`services/page_file.py`, [ADR-0172](../adr/0172-la-paginacion-de-windows-se-amplia-desde-consola.md)):

| Acción | Qué hace |
|---|---|
| «También en otros discos» | Una casilla por cada otro disco fijo con NTFS, marcada si hoy tiene paginación, con el tamaño recomendado: el de la RAM, sin pasar de la mitad del espacio del disco, que cuenta un `pagefile.sys` que ya esté ahí, también si Windows ya no lo usa y lo dejó. Un disco sin espacio sale deshabilitado. Cada disco marcado pide su tamaño inicial y su máximo, como `8G` o `8192M`, sin valor de entrada; iguales, es de tamaño fijo. Deja la del disco de Windows con el tamaño que él le da, y quita la de un disco sin marcar. Corta si un máximo no cabe, y el log dice cuánto queda libre |
| «Volver a la automática» | Windows decide otra vez dónde va y cuánto ocupa |

Escribe `PagingFiles` en el registro como administrador (`elevation.as_admin`), lo vuelve a leer y falla si no quedó. Windows lo lee al arrancar: la tarea dice que hay que reiniciar, y no reinicia.

## 8. La CLI de Android

Las imágenes de sistema se listan, instalan y borran con `android`, la CLI de las herramientas de línea de comandos 23.0, que reemplazó a `sdkmanager`. Escribe un paquete con `/` (`system-images/android-36/google_apis/x86_64`) y `avdmanager` lo pide con `;`: Consola guarda el de `;` y lo convierte al llamar a `android` (`android._read_images`). Va siempre con `--no-metrics`.

La aceleración del emulador no se instala: la comprueba «Abrir emulador» (§4).

## 9. Correr la app móvil

`run_mobile` elige el emulador en este orden: el que se pidió a mano, el que arrancó la pestaña «Emulador» de esta sesión (`session.MACHINE`), y recién después el primero que conteste — con dos vivos, «el primero» es una lotería. Sin ninguno lo dice y no intenta arrancar contra el escritorio, que era el modo más fácil de perder diez minutos con `flutter run`.

El eje del emulador admite vacío y arranca vacío: la función ya elige sola, y un eje que obligara a elegir dejaría el botón en ámbar justo cuando no hay ninguno, que es cuando el mensaje útil es el de la función.
