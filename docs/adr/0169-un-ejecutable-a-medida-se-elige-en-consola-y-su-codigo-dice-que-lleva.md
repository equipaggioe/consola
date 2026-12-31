# ADR-0169 · Un ejecutable a medida se elige en Consola, y su código dice qué lleva

- **Estado:** Aceptada. El desarrollador decidió el 2026-12-16 los puntos 1, 2, 3 y 6, el 2026-12-29 el 5, y el 2026-12-31 el 7. Los puntos marcados *(propuesta)* se eligieron al construirlo, sin preguntar.
- **Fecha:** 2026-12-31
- **Alcance:** desktop: `services/tailor.py`, `services/tasks/tailored.py`, `services/catalog.py`

## Contexto

Percorso entrega a cada cliente un ejecutable con unas funciones y sin otras. Su lado está en sus ADR-0042 y ADR-0043: el catálogo `funciones.toml`, el workflow que construye y el código de «Acerca de», que es la suma de los números de las funciones que quedaron fuera.

## Decisión

1. Las opciones de un ejecutable se eligen solo desde Consola.
2. No se versiona un archivo por ejecutable, ni se guarda un historial de los construidos.
3. Lo que se construye en Consola sirve a otros repos: Consola no conoce ninguna función de percorso.
4. *(propuesta)* El repo declara sus funciones en `<pieza>/funciones.toml` y Consola las dibuja. El contrato lo documenta Consola mientras lo use un solo repo; con un segundo, pasa a canone.
5. La carpeta de salida es obligatoria y no tiene valor por omisión.
6. Consola deja el ejecutable en esa carpeta, y quien construye lo entrega por su cuenta, sin un enlace.
7. Un botón recibe la versión y el código de «Acerca de» y dice qué funciones lleva ese ejecutable.
8. *(propuesta)* El botón se llama «Leer código de un ejecutable», y corta con un código que no sale de las funciones de esa versión.

## Consecuencias

- Un repo nuevo usa los dos botones con su catálogo y su workflow, sin cambiar Consola.
- Sin historial, lo que lleva un ejecutable entregado se sabe solo por su «Acerca de».
- El código no dice el valor de un texto, como «Sitio fijo»: para saberlo hay que ver el ejecutable.
- El número de una función no se reutiliza nunca, tampoco cuando la función sale.

## Descartado

- **Un archivo versionado por ejecutable:** obliga a editar el repo para construir.
- **Un enlace de descarga:** no hace falta hoy. Si hace falta, el ejecutable se sube al VPS en una ruta imposible de adivinar, sin cambiar lo demás.
