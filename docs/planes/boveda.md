# Plan: bóveda de credenciales

> **Estado (2026-12-27).** Sin construir. Nada de lo que sigue está decidido salvo lo de
> «Decidido»: lo marcado *(propuesta)* espera confirmación, y «Por decidir» frena la fase 1.

## Objetivo

Que las credenciales de los repos y de sus VPS dejen de estar en texto plano en
`.consola/config.env`, y se puedan consultar, copiar y llevar a otra máquina en un solo archivo
cifrado.

Fuera de alcance: contraseñas personales de sitios web, autocompletar en el navegador y sincronizar
por cuenta propia.

## Decidido

| Decisión | Fecha |
|---|---|
| Consola tiene un gestor para las credenciales de los repos y los VPS, no uno general | 2026-12-27 |

## Cómo es hoy

| Hecho | Dónde |
|---|---|
| 14 claves del esquema son secretas, más los campos secretos del `Settings` de cada repo y `EQUIPAGGIO_API_KEY`, que es del equipo y vive en `QSettings` | `services/settings.py`, `services/fields.py` |
| Todas las tareas leen por `Config`, que se arma en `params_store.task_config`. El formulario, la barra de estado y `readiness` leen aparte, con `envfile` | [13](../arquitectura/13_configuracion_y_persistencia.md) |
| Se escriben en dos lugares: el formulario y las tareas que generan secretos | `envfile.save_config`, `vps_setup._keep` |
| Los valores reemplazados quedan en claro en `.consola/config.previous.env` | `envfile.keep_previous` |
| `consola run` corre sin ventana, así que no puede pedir una contraseña a mitad de camino | [11](../arquitectura/11_ejecucion_de_tareas.md) §9 |
| canone recibe los valores de Consola: ningún programa suyo lee `config.env` | `scripts/` y `plantilla/` de canone |

Que casi todo pase por `Config` es lo que hace viable el cambio: las tareas no se tocan.

## Por qué es un plan y no un cambio suelto

- Cambia de dónde salen los secretos en todas las acciones: un error deja a un repo sin poder
  desplegar.
- Agrega un estado nuevo, «bloqueada», que atraviesa el formulario, los botones, la barra de estado
  y `consola run`.
- La biblioteca que lee el formato obliga a decidir la licencia de Consola.

## Por decidir

### 1. El formato del archivo

| Opción | A favor | En contra |
|---|---|---|
| **KeePass (`.kdbx`), con `pykeepass`** *(propuesta)* | Lo abren KeePassXC y las apps de KeePass del teléfono, también si Consola no arranca | `pykeepass` 4.2.0 es GPL-3.0. El repo de Consola es público, publica binarios y no tiene licencia: distribuir un binario con ella obliga a publicar Consola bajo una licencia compatible con la GPL |
| Archivo propio, con `cryptography` | Licencia permisiva (Apache-2.0 o BSD) | Solo lo abre Consola, y el diseño del cifrado queda a cargo de Consola |
| `keepassxc-cli`, como programa aparte | Mismo formato `.kdbx` sin incluir código GPL | Hay que instalar KeePassXC en cada máquina. Sin comprobar que guarde bien valores de varias líneas |

Con la primera, la pregunta es si Consola pasa a GPL-3.0. Antes de publicar conviene confirmar el
alcance de la licencia con su texto.

Comprobado el 2026-12-27 con Python 3.13 en Windows, con una bóveda de 30 entradas: `pykeepass`
4.2.0 crea un KDBX 4 con Argon2, lo guarda y lo abre en unos 0,4 s cada vez, conserva un valor de dos
líneas y rechaza una contraseña equivocada con `CredentialsError`. No se probó abrirlo con
KeePassXC, ni empaquetado con Nuitka.

### 2. Fuente o copia

*(propuesta)* La bóveda es la fuente y los secretos salen de `config.env`, que se queda con lo que no
es secreto. Con una copia, el texto plano seguiría en el disco y las dos versiones se separarían.

### 3. Dónde vive el archivo

*(propuesta)* Una sola bóveda para todos los repos, en una carpeta que elige el usuario, como clave
de este equipo. En una carpeta sincronizada pasa a otra máquina sin que Consola sincronice nada. No
va dentro de un repo: el de Consola, por ejemplo, es público.

### 4. Cómo corre `consola run`

| Opción | Qué implica |
|---|---|
| **Guardar la contraseña maestra en el llavero del sistema, con una casilla** *(propuesta)* | `consola run` y Consola abren la bóveda solas. Cualquier programa de la misma cuenta podría leerla del llavero |
| Pedirla siempre | `consola run` no puede correr lo que use un secreto |

## Diseño *(propuesta)*

### Las entradas

Un grupo por repo, con su nombre, y una entrada por clave: el título es la clave (`DB_PASSWORD`) y
la contraseña, el valor. Lo del equipo va en el grupo «Equipo». El historial de KeePass reemplaza a
`config.previous.env`.

Dos carpetas con el mismo nombre chocarían en un grupo: el grupo guarda la ruta del repo, y Consola
pregunta si no coincide.

### Bloqueada y abierta

- La bóveda se abre una vez por sesión, y se bloquea al cerrar Consola o tras un tiempo sin uso.
- Bloqueada, el formulario muestra los campos secretos deshabilitados, con «Abrir bóveda».
- Un botón cuya clave está en la bóveda bloqueada no dice «falta la clave»: dice que hay que abrir la
  bóveda. Los nombres de las claves que tienen valor se guardan fuera, sin el valor, para saberlo.
- Una tarea que ya corre conserva los valores que leyó.

### Qué no protege

- Las credenciales de desarrollo que Consola escribe para levantar el servidor
  (`runner.write_credentials`) siguen en claro en la carpeta del repo, porque el servidor las lee de
  ahí.
- Las llaves SSH siguen en `~/.ssh`.
- Con la bóveda abierta, los valores están en la memoria de Consola.
- **Sin la contraseña maestra no se recupera nada.** Consola lo dice al crearla y ofrece guardar una
  copia del archivo.

## Fases

| Fase | Qué queda andando | Cómo se comprueba |
|---|---|---|
| 1. Leer y escribir | `services/vault.py`: crear, abrir, leer, escribir y bloquear. Sin interfaz | Pruebas con una bóveda temporal: contraseña mala, archivo dañado, archivo cambiado por otra app entre la lectura y la escritura, escritura cortada a la mitad. Abrirla con KeePassXC. Un binario de Nuitka que la abra |
| 2. Fuente de los secretos | `Config` toma los secretos de la bóveda; el formulario y las tareas escriben en ella; el estado «bloqueada» en el formulario y los botones | La suite completa, y «Cargar credenciales» sobre un VPS de prueba |
| 3. Pasar lo que hay | Un botón mueve a la bóveda los secretos de `config.env` de cada repo abierto, vuelve a leerlos, los compara y recién entonces los borra del archivo, con `config.previous.env` | Sobre una copia de un repo: mismos valores antes y después |
| 4. Verla | Una vista en la pestaña de la marca: buscar, mostrar, copiar y generar. Lo copiado se borra del portapapeles a los 30 s | Con teclado y lector de pantalla, como las demás vistas |
| 5. Sin ventana | La contraseña maestra en el llavero, y `consola run` con la bóveda | `consola run` de una acción con secretos, con y sin la casilla |

Las fases 1 a 3 van seguidas: con la 2 sin la 3, los repos que ya existen quedarían sin sus valores.
La 4 y la 5 son independientes entre sí.

## Riesgos

| Riesgo | Qué se hace |
|---|---|
| Dos Consolas, o Consola y KeePassXC, escriben a la vez | Antes de guardar se compara la fecha del archivo con la de la lectura; si cambió, se vuelve a leer y se aplica encima solo la clave editada |
| Se daña el archivo | Se escribe al lado y se renombra, y queda la versión anterior como `.bak` |
| Un repo se abre en una máquina sin la bóveda | El formulario lo dice y deja elegir el archivo |
