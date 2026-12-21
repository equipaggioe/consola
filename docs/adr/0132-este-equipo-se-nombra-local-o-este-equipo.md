# ADR-0132 · Este equipo se nombra «local» o «este equipo»

- **Estado:** Aceptada. El desarrollador eligió el 2026-12-21 la recomendación, para todos los
  textos que nombran su equipo, sin atarse a lo que ya decía la app, y pidió documentarla.
- **Fecha:** 2026-12-21
- **Alcance:** desktop: todo texto de la interfaz

## Contexto

Los textos decían «esta PC» unas 30 veces y «esta máquina» otras 30. «Máquina» nombraba además el
nivel frente al repo («de la máquina») y las máquinas de runners y el VPS. «La PC» es de América y
«el PC», de España: no es español neutro.

## Decisión

1. Con un opuesto remoto (el VPS, origin, una máquina por SSH), el adjetivo «local»: «Runners
   locales», «Linux local», «Distro local», «Borrar clave local», «Commits locales que se pierden».
2. Sin opuesto, y para el nivel frente al repo, «este equipo» o «del equipo»: «Configuración del
   equipo», «Del equipo, no del repo», «RAM de este equipo».
3. «Máquina» nombra solo lo que corre algo para Consola: las máquinas de runners y el VPS.
4. La IP pública es «IP pública de este equipo»: «IP local» se lee como la de la red interna.
5. «PC» no se usa.
6. Los nombres del código (`scope='machine'`, `is_machine_wide`) no cambian.

## Consecuencias

- Un texto nuevo sigue esta regla, que está en 12_interfaz.md, §3.
- Las claves de `QSettings` no cambian: el cambio es solo de lo que se lee.

## Descartado

- **«Esta PC»:** cambia de género según el país.
- **«Esta máquina»:** se confunde con las máquinas de runners y el VPS.
- **El nombre del equipo («DESKTOP-ABC»):** cambia en cada equipo y no se reconoce.
