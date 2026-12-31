# Plan: configuración cifrada de cada repo

> **Estado (verificado 2026-12-31).** Construidas en Consola las fases 1, 2 y 4 y el script de la 3,
> **sin conectar**: con `vault.CONNECTED` en `False`, Consola sigue usando `config.env` y
> `credentials/` como siempre. Falta cambiar los programas de Banditore y de Vettore, comprobar lo de
> «Falta comprobar» y [conectarlo](#conectarlo). Rige lo de «Decidido»; «Por decidir» y lo marcado
> *(propuesta)* esperan confirmación.

## Objetivo

Que la configuración de cada repo, con sus credenciales, deje de estar en texto plano en
`.consola/config.env`, sin que cambie el uso de Consola: los valores se ven y se editan en
Configuración como hoy. Las que lee el servidor de desarrollo están en claro solo mientras existe
su carpeta temporal.

Fuera de alcance: las contraseñas personales, las de la máquina y sincronizar entre equipos.

## Decidido

| Decisión | Fecha |
|---|---|
| Consola guarda ella misma las credenciales de los repos y sus VPS, sin un gestor externo | 2026-12-27 |
| Un archivo cifrado por repo, con toda su configuración: secretos y no secretos juntos | 2026-12-28 |
| Se cifra con `pyrage`, en formato `age` | 2026-12-28 |
| El archivo se llama `config.age` y reemplaza a `config.env` | 2026-12-28 |
| La clave vive en el llavero del sistema, con una copia protegida por la contraseña maestra | 2026-12-28 |
| Si falta la clave, Consola da un error claro: no muestra la configuración vacía ni deja guardar encima | 2026-12-28 |
| Los programas de otros repos no leen la configuración: Consola les pasa por la entrada estándar solo el valor que necesitan | 2026-12-28 |
| Desarrollo usa los mismos secretos que producción. Consola se los da en una carpeta temporal | 2026-12-28 |
| La carpeta temporal se crea y se borra a mano, o al abrir y cerrar Consola. Se elige, como el modo de los runners de este equipo | 2026-12-28 |

## Por qué así

| Opción descartada | Motivo |
|---|---|
| Bitwarden, 1Password o KeePassXC | Consola tendría que integrarse igual, y se suma un programa que instalar o una nube |
| `pykeepass` | Es GPL-3.0: publicar un binario de Consola con ella obliga a una licencia compatible |
| `cryptography` o `PyNaCl` | El formato del archivo lo diseñaría Consola, y solo lo abriría lo que ella programe. El de `age` es público y lo abre el programa `age` |
| Cada valor en el llavero del sistema | El de Windows rechazó un valor de 2354 caracteres, el largo del mayor que hay hoy |
| Un archivo para todos los repos | Si se daña, afecta a todos, y mover o renombrar un repo rompe el vínculo |
| Cifrar solo los secretos | Deja dos lugares y dos operaciones |
| Secretos propios para desarrollo | Es lo que más recomiendan las guías, y son dos juegos que mantener para una sola persona |
| Dejar `credentials/` siempre escrita | Los secretos del servidor quedan en claro aunque la configuración esté cifrada |
| Atar la carpeta a cada corrida del servidor | Las pruebas y lo que se corre a mano se quedan sin sus datos al pararlo |

## Cómo es hoy

| Hecho | Dónde |
|---|---|
| 11 repos tienen `config.env`; 8 de ellos guardan secretos | `.consola/` de cada repo |
| La configuración de un repo se lee y se escribe en un solo módulo: `load_config`, `config_text`, `has_config` y `save_config` | `services/envfile.py` |
| `load_config` devuelve una configuración vacía si el archivo no se puede leer; `config_text`, que usa el formulario, sí falla | `envfile.load_env` |
| Los secretos reemplazados que habían cifrado algo quedan en claro en `config.previous.env` | `envfile.keep_previous` |
| `EQUIPAGGIO_API_KEY` es del equipo y está en claro en `Consola.ini` | `params_store.machine_env` |
| Al levantar el backend o correr Alembic, Consola escribe `<servidor>/credentials/` y `credentials/migrate/` en claro, con los valores de producción salvo los de servicios locales, y ahí se quedan | `runner.write_credentials` |
| Dos programas de otros repos leen `config.env` por su cuenta: `.consola/camera/database.py` de Banditore (`PG_SUPERUSER`, `PG_PASSWORD`) y `mobile/integration_test/server.sh` de Vettore (`FIREBASE_CREDENTIALS`) | Esos repos |

## Diseño

### Los archivos

- `.consola/config.age` reemplaza a `config.env`. Descifrado, es el mismo texto que escribe hoy
  `render_config`.
- `.consola/config.previous.age` reemplaza a `config.previous.env`.
- `.consola/.gitignore` ignora los dos.
- Se escribe al lado y se renombra encima, para que un corte no deje el archivo a medias.

### La clave

- Una sola clave de `age` (X25519) abre los archivos de todos los repos. La crea Consola y la guarda
  en el llavero del sistema con `keyring`.
- Al crearla, Consola pide una contraseña maestra y escribe con ella una copia cifrada de la clave,
  en la carpeta que elija el usuario. Esa copia y su contraseña sirven para otra máquina.
- Si la clave no está en el llavero, Consola ofrece traer la copia o crear una nueva. Si el repo
  abierto ya tiene `config.age`, dice que una clave nueva no lo abre.
- Se lee del llavero una vez por proceso. `consola run` la lee igual, sin preguntar nada.

### Lo que ve el usuario

| Cuándo | Qué ve |
|---|---|
| Uso normal | Lo mismo que hoy: el formulario muestra los valores en claro y los guarda |
| La primera vez | Crear la contraseña maestra y elegir dónde queda la copia de la clave |
| En otra máquina | Elegir la copia y escribir la contraseña, una vez |
| Falta la clave, no es la del archivo o el archivo está dañado | Un error que dice cuál de las tres es. El formulario no deja guardar y la tarea no corre: nunca se trata como una configuración vacía |
| Linux sin un llavero activo, como un servidor o WSL | Un error que lo dice. La clave no se guarda en texto plano |

### Los programas de otros repos

Consola abre `config.age` y le pasa a cada uno solo su valor, por la entrada estándar, con el formato
que ya recibe `credentials.py` de canone: una línea `campo=valor`, con el campo en minúsculas. No va por variable de entorno,
que heredan los procesos hijos y puede acabar en un registro.

| Programa | Qué recibe | Cómo |
|---|---|---|
| `database.py` de Banditore | `PG_SUPERUSER` y `PG_PASSWORD` | Consola se los pasa a `shoot.mjs`, que ya lo corre, y este a `database.py`. La cámara dice qué claves necesita cada app en `config`, en lo que contesta a `--supported` *(propuesta)* |
| `server.sh` de Vettore | `FIREBASE_CREDENTIALS` | Una acción nueva de Consola, «Servidor de pruebas» *(propuesta)*, lo corre en la distro `Testing`. A mano funciona sin notificaciones, y lo dice |

### La carpeta temporal de desarrollo

Es la misma de hoy, `<servidor>/credentials/` con `migrate/` adentro, y con los mismos datos
*(propuesta)*: lo que cambia es cuándo existe. Así el servidor, `pytest` y lo que se corre a mano la
encuentran donde siempre, y no cambian canone ni los otros repos. Vale para los repos de canone.

Un modo por equipo, para todos los repos, dice cuándo existe:

| Modo | Cuándo se crea | Cuándo se borra |
|---|---|---|
| «Solo con Consola abierta», el inicial *(propuesta)* | Al abrir Consola, la de cada repo abierto en ella; la de un repo que se abre después, en ese momento | Al cerrar Consola, después de parar sus tareas |
| «Manual» | Con «Crear» | Con «Borrar». Cerrar Consola no la toca |

- El modo y las acciones «Crear» y «Borrar» van en un botón, «Credenciales de desarrollo»
  *(propuesta)*. «Crear» y «Borrar» valen para el repo abierto, en los dos modos.
- Guardar la configuración actualiza la carpeta si existe.
- Una tarea que la necesita y no la encuentra, como «Levantar backend» o `consola run` con la ventana
  cerrada, la crea y al terminar borra solo la que ella creó. Si otra tarea la usa, la borra la última.
- Si Consola se cae o se apaga la máquina, la carpeta queda. En «Solo con Consola abierta», la
  siguiente vez que se abre la vuelve a escribir, y la borra al cerrarse.
- Un servidor levantado a mano que sigue corriendo cuando se borra la carpeta falla en su siguiente
  recarga, porque `Settings` se vuelve a leer con cada cambio del código.
- Se mantiene la guarda de hoy: no escribe si git no ignora la carpeta.

### Qué no protege

- Con la sesión del sistema abierta, cualquier programa de la misma cuenta puede pedir la clave al
  llavero. Se protegen el archivo y sus copias.
- Mientras existe la carpeta temporal, otro programa de la misma cuenta puede leerla.
- Las llaves SSH siguen en `~/.ssh`.
- **Sin la clave del llavero y sin su copia, o sin la contraseña de la copia, no se recupera nada.**
  Consola lo dice al crearla.

## Por decidir

| Pregunta | Propuesta |
|---|---|
| Si hay una vista de los secretos de todos los repos | Sí, después de la fase 2: buscar, mostrar, copiar y cambiar un valor en todos los repos que lo repiten. `CF_API_TOKEN` es el mismo en 8 |
| Si hay una app aparte para verlos sin Consola | Decidirlo cuando exista la vista, que usaría el mismo código. Mientras tanto los abre `age` |
| Si se exportan todos los archivos juntos, como respaldo | Sí, sin descifrarlos, en «Exportar configuración» |
| Si `EQUIPAGGIO_API_KEY` sale de `Consola.ini` | Sí, al llavero |

## Dónde está cada parte

| Parte | Archivos |
|---|---|
| La clave, su copia, cifrar y descifrar | `services/vault.py`; `services/key_job.py` lo corre en un hilo |
| `config.age` y `config.previous.age` | `services/envfile.py` |
| La pantalla de un repo que no abre, y el diálogo de la clave | `widgets/locked_view.py`, `dialogs/key_dialog.py` |
| La carpeta temporal, su modo y quién la usa | `services/dev_credentials.py`, `runner.use_credentials`, `TaskContext.on_end` |
| «Credenciales de desarrollo» | `services/tasks/credentials.py` |
| Los valores que recibe la cámara | `images.camera_values`, y `readConfig` del kit |
| «Servidor de pruebas» | `services/tasks/testing.py` |
| Pasar los `config.env` | `desktop/scripts/encrypt_configs.py` |

Un repo que no abre no muestra su espacio de trabajo, sino por qué y qué hacer: traer la clave de su
copia, crear una nueva o reintentar. Con la clave de otro repo, la que se trae reemplaza a la del
llavero solo si abre ese archivo.

## Conectarlo

En este orden, con Consola cerrada desde el paso 3:

1. **Banditore**: `shoot.mjs` declara `config: ['pg_superuser', 'pg_password']` en cada app que levanta
   la base, los lee con `readConfig()` del kit y se los pasa a `database.py` por su entrada;
   `database.py` deja de abrir `config.env`.
2. **Vettore**: `server.sh` lee de su entrada la línea `firebase_credentials=`, quitando el `\r` que le
   agrega Windows, solo si la entrada no es una terminal; sin ella avisa que no manda notificaciones.
3. Desde `desktop/`, en una terminal, porque pide la contraseña maestra:

   | Comando | Qué hace |
   |---|---|
   | `uv run python scripts/encrypt_configs.py --new-key <carpeta>` | Crea la clave en el llavero y deja su copia en la carpeta. La copia se guarda fuera de este equipo |
   | `uv run python scripts/encrypt_configs.py --copy <copia> <repo>…` | Cifra los archivos de cada repo al lado de los que hay, los vuelve a leer con la clave y con la copia, y compara. No borra |
   | El mismo, con `--delete` | Vuelve a comparar todos los repos y, solo si son iguales, borra los de texto plano |

4. En el código: `CONNECTED` y la rama de `config.env` se borran, `config.env` pasa a `config.age` en los
   textos, las traducciones y las pruebas, y se borran `encrypt_configs.py` y su prueba.
5. En la documentación: la arquitectura, un ADR que reemplaza en parte al 0069, y este plan se borra.
6. Las comprobaciones de «Falta comprobar».

## Fases

| Fase | Estado | Cómo se comprueba |
|---|---|---|
| 1. Cifrar | Construida y con pruebas | Falta Consola completa, compilada con Nuitka, y la copia de la clave en otra cuenta o máquina |
| 2. Usarlo | Construida en Consola, sin conectar. Faltan Banditore y Vettore | «Cargar credenciales» sobre un VPS de prueba, las capturas de Banditore y `server.sh` con y sin la credencial |
| 3. Pasar lo que hay | El script está listo, sin correr | Los mismos valores antes y después, en los 11 repos |
| 4. Carpeta temporal | Construida y con pruebas, sin conectar | A mano, en los dos modos: abrir, cerrar y volver a abrir Consola; matarla y abrirla; `consola run backend` con la ventana cerrada; dos tareas a la vez; guardar un valor con la carpeta creada. Con ella creada, `pytest` de Cadenza corre a mano |
| 5. Lo que se apruebe de «Por decidir» | Sin empezar | Según lo aprobado |

La 2 y la 3 se conectan juntas: con la 2 sola, Consola no encontraría la configuración de los repos.

## Comprobado

El 2026-12-28, con datos falsos y Python 3.13, `pyrage` 1.4.0 y `keyring` 25.7.0:

| Qué | Windows 10 | Debian 13 |
|---|---|---|
| Cifrar, abrir y rechazar otra clave | Sí | Sí |
| Copia de la clave cifrada con una contraseña | Sí | Sí |
| Guardar, leer y borrar la clave en el llavero | Sí | Sí, con `gnome-keyring` 48.0. Sin llavero, `NoKeyringError` |
| Lo anterior en un binario de Nuitka 4.3.5 de un solo archivo | Sí | Sí |
| `age` 1.4.0 abre un archivo de `pyrage` con la clave | Sí | Sin probar |
| Rechazar un archivo dañado | Sí | Sin probar |

Abrir 11 archivos pequeños con la clave tomó 2 ms en Windows. Abrir uno con contraseña tomó 1,2 s:
por eso la contraseña protege solo la copia de la clave.

El 2026-12-31, con el código de Consola y datos falsos:

| Qué | Resultado |
|---|---|
| La suite con el código sin conectar | Pasa |
| La suite en una copia del repo con el paso 4 ensayado, sin borrar las ramas: `CONNECTED` en `True` y los textos cambiados | Pasa |
| Guardar, leer y borrar una clave en el llavero de Windows con `vault.py` | Sí |
| `age` 1.4.0 abre un `config.age` con la copia de la clave y su contraseña, en Debian 13 | Sí. Con otra contraseña, `incorrect passphrase` |

Falta comprobar:

- Consola completa compilada con las dos bibliotecas.
- KWallet, en KDE.
- Un daño en la cabecera de un archivo se informa como «cifrado con otra clave»: `pyrage` da el mismo
  error en los dos casos.
- `age` avisa que una clave X25519 no resiste una futura computadora cuántica. No se revisó si
  `pyrage` ofrece el otro tipo de clave.
