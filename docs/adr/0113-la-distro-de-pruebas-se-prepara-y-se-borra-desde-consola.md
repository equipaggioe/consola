# ADR-0113 · La distro de pruebas se prepara y se borra desde Consola

- **Estado:** Aceptada. El desarrollador la confirmó el 2026-12-15: `setup.sh` en canone, un contenedor en Linux, dos botones como los de los runners. Los puntos 3 y 5 son *(propuesta)*.
- **Fecha:** 2026-12-15
- **Alcance:** desktop: `services/tasks/testing.py`, `services/tasks/runners.py`, `services/catalog.py`, `services/settings.py`

## Contexto

La distro `Testing` se hacía a mano, con `setup.sh` y una copia limpia en `D:\_testing`, fuera de cualquier repositorio. Una segunda, `TestingE`, quedó sin que nadie supiera para qué, y se borró el 2026-12-15.

## Decisión

1. `setup.sh` está en canone, `plantilla/pruebas/setup.sh`, con la página `plataformas/pruebas.md`. Consola lo lee de «Carpeta de canone».
2. La máquina de pruebas se hace como la de los runners (`runners.create_machine`): una distro de WSL en Windows y un contenedor de `systemd-nspawn` en Linux.
3. *(propuesta)* Sus datos son «Distro de pruebas» (`Testing`) y «Carpeta de pruebas», con el disco en `wsl` (`machine` en Linux) y la copia para restauración en `clean.tar.gz`.
4. Dos botones, como los de los runners: «Preparar distro de pruebas» la crea si falta y corre `setup.sh`, y «Borrar distro de pruebas» la borra. Borrar no es una casilla de «Preparar»: un destructivo va en su propio botón y se confirma escribiendo el nombre.
5. *(propuesta)* «Preparar» crea la copia para restauración con la casilla «Crear copia para restauración», marcada de entrada, y «Borrar» vuelve a crear la distro desde ella con la casilla «Restaurar desde la copia». Los dos nombres los confirmó el desarrollador el 2026-12-15; antes eran «Guardar copia limpia» y «Volver a crear desde la copia limpia», que se leían como borrar el contenido.
6. `setup.sh` no tiene componentes a elegir: instala todo lo de la página. Lo usa un solo asistente, y un componente nuevo, como Nix, se agrega una vez a `setup.sh`.

## Consecuencias

- Volver a cero son dos pasos de un botón: borrar y volver a crear desde la copia.
- Sin probar contra WSL y un contenedor de verdad: crear, correr `setup.sh`, exportar e importar.

## Descartado

- **Tres botones, uno para volver a cero.** No se lee como los de los runners.
- **Componentes de `setup.sh` como casillas.** Variarían una vez; una casilla que se marca una sola vez no ahorra nada.
