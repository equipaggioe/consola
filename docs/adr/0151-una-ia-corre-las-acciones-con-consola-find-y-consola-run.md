# ADR-0151 · Una IA corre las acciones con `consola find` y `consola run`

- **Estado:** Aceptada el 2026-12-27 por el desarrollador, que aprobó los dos comandos. Los puntos marcados *(propuesta)* se eligieron al construirlo
- **Fecha:** 2026-12-27
- **Alcance:** `services/cli.py`, `services/startup.py`, `services/request.py`, `services/readiness.py`

## Contexto

Una IA que trabaja en un repo hacía a mano lo que un botón de Consola ya hace: buscaba cómo, armaba los comandos y leía toda su salida. Cada paso gasta tokens. El catálogo entero en JSON son unos 21 000 caracteres.

## Decisión

1. `consola find` devuelve solo las acciones que coinciden con lo que se busca, con sus parámetros. Con el id de una, la muestra sola y consulta los valores de sus listas.
2. `consola run` la corre con `nombre=valor` y dice el resultado. El registro entero queda en un archivo.
3. *(propuesta)* Lo que no se da toma el valor por defecto del catálogo, no el que el panel guardó.
4. *(propuesta)* Una acción destructiva, una que pregunta algo y una que se ve en su propia vista no corren ahí: se corren en la ventana. Un simulacro sí corre.

## Consecuencias

- El que corre es el mismo `TaskRunner` y la misma función del botón: no hay otra implementación que mantener.
- Las reglas del panel sobre qué bloquea una corrida se leen de la misma declaración, pero en `services/request.py`: una regla nueva del panel se agrega en los dos.

## Descartado

- **Un servidor MCP:** sus herramientas ocupan contexto en cada conversación, se usen o no.
- **`consola answer`, para contestar desde la línea de comandos:** una confirmación que contesta la IA no confirma nada.
