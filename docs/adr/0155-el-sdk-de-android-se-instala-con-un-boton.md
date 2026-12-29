# ADR-0155 · El SDK de Android se instala con un botón

- **Estado:** Reemplazada por [ADR-0163](0163-un-solo-boton-prepara-este-equipo-con-el-programa-de-canone.md)
- **Fecha:** 2026-12-27
- **Alcance:** desktop: `services/catalog.py`, `services/tasks/utils.py`

## Contexto

El grupo SDKs tenía tres botones de Android, y uno era la suma de los otros dos. Con una casilla por paso, el compuesto ya hacía lo de cualquiera de ellos.

## Decisión

Salen `install_android_tools` e `install_android_packages` como capacidades. «Instalar SDK de Android» conserva sus dos pasos, y sus funciones siguen en `tasks/utils.py`.

## Consecuencias

- Para agregar una API o un build-tools se desmarca «Instalar herramientas de línea de comandos». El panel recuerda las casillas.
