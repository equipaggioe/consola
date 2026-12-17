# Plan: builder de ejecutables a medida

> **Estado (verificado 2026-12-16).** Nada construido. El primer repositorio que lo usa es
> percorso, cuyo plan `docs/planes/ejecutables-a-medida.md` define el catálogo de funciones y el
> workflow que compila. Hoy Consola tiene `build_binary` (PyInstaller, en esta máquina;
> [17](../arquitectura/17_builds_y_artefactos.md)), que no sirve aquí: canone pide empaquetar con
> `pyside6-deploy` en CI, y Linux y macOS solo se compilan en su propio sistema.
>
> Las decisiones con fecha son del usuario. Las marcadas *(propuesta)* no están confirmadas.

## Objetivo

Elegir en una interfaz las funciones de un ejecutable y construirlo, sin editar ni versionar
archivos en el repositorio.

## Decidido

| Decisión | Fecha |
|---|---|
| Las opciones se eligen solo desde Consola | 2026-12-16 |
| Lo que se construye en Consola se piensa para servir a otros repositorios | 2026-12-16 |
| No se versiona un archivo por ejecutable | 2026-12-16 |

## Diseño

### 1. Genérico: el repositorio declara y Consola dibuja *(propuesta)*

Consola no sabe qué funciones tiene un repositorio. Las lee del catálogo de cada pieza,
`<pieza>/funciones.toml` (2026-12-16; en percorso, `desktop/funciones.toml`): cada opción tiene clave, nombre visible, tipo (casilla o texto) y los
sistemas donde se ofrece. Un repositorio sin catálogo no muestra el botón. Así, un repositorio
nuevo usa el builder sin cambiar Consola.

El contrato tiene dos partes: el formato del catálogo y las entradas del workflow (`ref`,
`system`, `options`). Lo documenta Consola mientras lo use un solo repositorio. Si lo adopta un
segundo, pasa a canone *(propuesta)*.

### 2. El botón «Construir ejecutable»

| Eje | De dónde sale |
|---|---|
| Versión | Los tags del repositorio |
| Sistema | Los del catálogo |
| Funciones y valores | El catálogo: una casilla o un campo por opción |
| Nombre del archivo | Un campo, con el nombre del repositorio por omisión (2026-12-16): `percorso.exe` |
| Carpeta de salida | La elige quien construye |

Al apretarlo, Consola:

1. Comprueba las opciones contra el catálogo.
2. Dispara el workflow con `gh workflow run`.
3. Sigue la corrida con `gh run` y muestra su estado en la pestaña de la tarea.
4. Baja el exe con `gh run download`, lo renombra y lo deja en la carpeta elegida.

Una opción se muestra por lo que significa, como pide [12](../arquitectura/12_interfaz.md): «Leer
captcha», no `captcha`.

### 3. Saber qué lleva un exe

Sin historial (2026-12-16). El exe muestra en «Acerca de» un código que es la suma de los números
de sus funciones desactivadas, y cada número sale del catálogo del repositorio. «Leer código»
*(propuesta)* recibe la versión y el código, y muestra qué funciones lleva ese exe.

## Fases

1. Leer el catálogo y dibujar el formulario.
2. Disparar, seguir y bajar.
3. «Leer código».

## Cómo llega el exe al cliente

Consola lo deja en la carpeta elegida, y quien construye lo entrega por su cuenta, sin enlace
(2026-12-16). Si algún día hace falta un enlace, la opción es subirlo al VPS en una ruta imposible
de adivinar, sin cambiar lo demás.

## Preguntas abiertas

Ninguna.
