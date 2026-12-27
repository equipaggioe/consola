# 01 · Contexto y alcance

## 1. Qué es

Aplicación de escritorio (PySide6) que ejecuta las operaciones de desarrollo y de operación de **los repositorios que se le abren como pestañas**: levantar los servidores de desarrollo, compilar, aprovisionar y operar un VPS, administrar la base de datos y el SDK de Android. Despliega corriendo los programas de canone, sin reimplementarlos ([15](15_vps_y_despliegue.md)).

Consola es un repositorio más de canone: cumple sus convenciones sin ADR de desviación, y lo que todavía no cumple se anota en el [30](30_riesgos_y_pendientes.md).

Reemplaza a una carpeta `scripts/` que cada repositorio arrastraba copiada. La lógica vive una sola vez, en la app, y se aplica a cualquier repo abierto.

| Principio | Cómo se ve en el código |
|---|---|
| Un botón ejecuta una función Python, no un script | Nada invoca `python scripts/x/y.py`; el único `subprocess` es a binarios externos reales (`git`, `gh`, `ssh`, `ssh-keygen`, `flutter`, `pnpm`, `adb`, `psql`, `pyinstaller`) o a un programa de canone |
| La capacidad se declara y se implementa por separado | `services/catalog.py` declara la forma; `services/tasks/` le da cuerpo con `Registry.bind` ([ADR-0002](../adr/0002-catalogo-declara-tareas-implementan.md)) |
| Lo que varía es un eje del panel, no otro botón | `systemd_action` tiene nueve acciones y un eje; no hay nueve botones ([ADR-0004](../adr/0004-un-boton-por-capacidad.md)) |
| La forma del repo decide qué se ofrece | Las apps, las SPA y el servidor salen de mirar las carpetas (`services/targets.py`); un repo sin migraciones no tiene el botón «Migrar» |
| Nada del núcleo conoce la interfaz | `services/` informa por el `TaskContext` que recibe ([ADR-0005](../adr/0005-todo-pasa-por-taskcontext.md)). No importa QtWidgets: Qt entra en él para sus hilos, para `QSettings`, para el `QLocale` de los números y como biblioteca de imágenes ([ADR-0055](../adr/0055-los-iconos-salen-del-logo-y-los-rasteriza-qt.md)) |
| Lo destructivo se frena por repo | El seguro mira qué rompe la corrida con esos parámetros, no si el botón «es peligroso» ([ADR-0018](../adr/0018-seguro-por-repo-y-objetivo.md)) |

## 2. Qué no es

- **No es un servidor ni un agente.** No corre nada propio en el VPS: lo que deja allá es lo que instalan `packages.py`, `swap.py`, `uv.py`, `install.py` y `credentials.py`, y el ejecutable que sube «Compilar ejecutable».
- **No es multiusuario ni remoto.** Corre en la máquina de una persona, con sus llaves SSH (`~/.ssh`) y sus SDK.
- **No edita el código de los repos que administra.** La excepción son las páginas de canone, donde cambia la convención que el usuario edita o mueve ([ADR-0148](../adr/0148-una-convencion-se-cambia-desde-consola-y-el-commit-es-del-usuario.md)). En los demás, los únicos archivos que escribe son suyos: `.consola/`, `releases/<app>/<plataforma>.json` y el manifiesto de versión del ejecutable ([ADR-0059](../adr/0059-desplegar-con-los-programas-de-canone.md)). Aparte están las imágenes del grupo Imágenes: las capturas reveladas y los íconos de las apps ([19](19_imagenes.md)).

## 3. Restricciones

| Restricción | Detalle |
|---|---|
| Lenguaje y GUI | Python 3.13 y PySide6, con uv (`desktop/pyproject.toml`) |
| Base de datos | `psycopg[binary]` ≥ 3.2, solo para el explorador y sus consultas de introspección |
| Sistemas | Windows y Linux (Debian/Ubuntu para Postgres y la terminal). Todo lo que difiere vive en `services/host.py`, una clase por sistema; nadie más pregunta `os.name` ([ADR-0048](../adr/0048-las-diferencias-de-sistema-viven-en-host.md)). Nunca se corrió en Linux ([30](30_riesgos_y_pendientes.md)) |
| VPS soportado | Debian 13, como lo fija canone (`services/canone.py`) |
| Imágenes | `Pillow` para revelar las capturas y armar el `.ico`; QtSvg, que viene con PySide6, para rasterizar el logo ([19](19_imagenes.md)) |
| Sin dependencias de terceros más allá de esas tres | La RAM y los discos del VPS se leen de `/proc/meminfo` y `df` por SSH, y los de este equipo de la API de Windows o de esos mismos archivos, sin `psutil`, el HTTP se hace con la biblioteca estándar (`services/tasks/utils.py`) |
| Pruebas solo de lo que no toca otras máquinas | `tests/` cubre lógica pura y las respuestas de `services/host.py` para los dos sistemas ([30](30_riesgos_y_pendientes.md)) |
| Sin telemetría ni red propia | Solo sale a internet para la API de GitHub, la de Cloudflare y las descargas de los SDK |

## 4. Contexto (C4 nivel 1)

```mermaid
flowchart LR
    U([Desarrollador]) --> C[Consola<br/>PySide6]
    C <--> REPO[(Repos abiertos<br/>carpetas locales)]
    C -- "ssh · scp · túnel -L" --> VPS[VPS Debian 13<br/>programas de canone]
    VPS --> PG[(Postgres del VPS)]
    C -- "git clone/push/fetch · gh release · gh run" --> GH[GitHub]
    C -- "registro A" --> CF[API de Cloudflare]
    C -- "sdkmanager · avdmanager · adb · emulator" --> SDK[SDK de Android]
    C -- "flutter · flet · pnpm · pyinstaller · uvicorn" --> TOOLS[Cadenas de herramientas]
    C <--> PGL[(Postgres local)]
```

## 5. Alcance del catálogo

77 capacidades registradas: 74 con botón y 3 ocultas (`stop_emulator`, `bump_version`, `upload_to_vps`), que existen como paso de otras o como acción de la interfaz. 64 atómicas y 13 compuestas (`Capability.is_composite`). Todas tienen cuerpo salvo `dev_env`, que por diseño no lo tiene: su cuerpo es el despachador de la interfaz ([ADR-0011](../adr/0011-compuesta-concurrente-sin-cuerpo.md)).

| Grupo | Botones | Qué resuelve |
|---|---|---|
| Ejecutar | 5 | Levantar lo que corre en desarrollo: backend, SPA, app móvil, app de escritorio, y todo junto |
| Compilar | 6 | Compilar: Flutter/Flet, Vite y el ejecutable, que además se publica; el esqueleto de una pieza y la limpieza de artefactos |
| Imágenes | 4 | Los íconos de las apps a partir del logo, y las capturas publicables: sacarlas, revelarlas y las dos juntas |
| Repositorio | 9 | Clonar, comparar el repo con canone y actualizar sus copias, leer y cambiar las convenciones de canone ([12](12_interfaz.md) §10), los dos forzados contra origin desde este equipo ([ADR-0061](../adr/0061-los-forzados-corren-en-esta-maquina.md)), la sincronización de archivos entre repos y recuperar una conversación de Claude Code tal como estaba antes de compactarse |
| Base de datos | 12 | Ciclo de vida del esquema, migraciones, datos, respaldo, túnel y explorador |
| Despliegue | 6 | Publicar, firmar y desplegar versiones con el `deploy.py` de canone, y los servicios systemd del VPS: acciones y logs |
| VPS | 14 | Preparar el VPS con los programas de canone, diagnóstico: paquetes, credenciales, DNS, salud, eventos, comandos sueltos y revocación |
| Emuladores | 5 | Imágenes de sistema, dispositivos virtuales, arranque y limpieza de disco |
| SDKs | 4 | Dejar este equipo listo para compilar: Android y Flutter |
| Runners | 5 | Las máquinas que corren los jobs de GitHub Actions |
| Pruebas | 2 | La distro de pruebas en Linux |
| Configuración | 2 | Exportar e importar lo que Consola guarda en este equipo |

## 6. Interesados

| Quién | Qué espera |
|---|---|
| El desarrollador que la usa | Que un botón haga lo que dice, sobre el repo que tiene abierto, y que lo destructivo no se dispare en el repo equivocado |
| Los repos administrados | Que Consola no les escriba código: solo su carpeta `.consola/` y lo que declaran como generado |
| El VPS | Que Consola no escriba encima de lo que instalan los programas de canone ([ADR-0059](../adr/0059-desplegar-con-los-programas-de-canone.md)) |
