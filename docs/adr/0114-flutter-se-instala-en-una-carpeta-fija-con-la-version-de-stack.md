# ADR-0114 · Flutter se instala en una carpeta fija, con la versión de stack.md

- **Estado:** Reemplazada por [ADR-0163](0163-un-solo-boton-prepara-este-equipo-con-el-programa-de-canone.md)
- **Fecha:** 2026-12-15
- **Alcance:** desktop: `services/tasks/utils.py`, `services/canone.py`, `api/flutter.py`

## Contexto

«Instalar SDK de Flutter» instalaba la última del canal stable en `D:\flutter`, y saltaba la descarga si ya había un Flutter ahí, de la versión que fuera. La versión que usan las piezas es la de `stack.md` de canone, la 3.50.1, que se instaló a mano en `D:\flutter-3.50.1`; `D:\flutter` quedó con la 3.47.5, sin que nadie la usara.

## Decisión

1. Instala la versión de Flutter de `stack.md` de canone, del canal stable de su índice de releases.
2. Siempre en la misma carpeta, «Directorio» (`D:\flutter` en Windows): si tiene otra versión, la borra y la reemplaza.

## Consecuencias

- Cambiar de versión es cambiar `stack.md` y volver a correr el botón: `FLUTTER_HOME`, el PATH y el IDE no cambian, y no queda una carpeta vieja.
- Volver a una versión anterior es instalarla de nuevo.

## Descartado

- **Una carpeta por versión (`D:\flutter-3.50.1`).** Cada cambio toca el entorno y el IDE, y deja la carpeta anterior: es como quedó la 3.47.5.
