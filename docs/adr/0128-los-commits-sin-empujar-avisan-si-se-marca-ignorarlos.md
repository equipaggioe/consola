# ADR-0128 · Los commits sin empujar avisan si se marca ignorarlos

- **Estado:** Aceptada. El desarrollador la pidió el 2026-12-21: que los commits sin empujar se
  traten «como ignorar cambios sin commitear». Reemplaza el punto 5 del
  [ADR-0067](0067-publicar-version-sube-el-ultimo-tag-de-origin.md) en lo que
  toca a los commits.
- **Fecha:** 2026-12-21
- **Alcance:** desktop: `services/tasks/vps_release.py`, `services/catalog.py`

## Contexto

El punto 5 del ADR-0067 cortaba la creación del tag si la rama tenía commits que origin no tenía:
el CI construye el commit del tag en GitHub, no la carpeta local. Desde entonces, `create_tag`
empuja `HEAD` junto con el tag (`git push --atomic origin HEAD <tag>`), así que esos commits llegan
a GitHub con el tag y el corte ya no protegía de nada en ese caso.

## Decisión

1. «Publicar versión» tiene la casilla «Ignorar commits sin empujar», como «Ignorar cambios sin
   commitear».
2. Desmarcada, los commits que origin no tiene cortan la creación del tag y el mensaje dice cuántos.
3. Marcada, avisan en el log («salen con el tag») y la publicación sigue.
4. Una rama sin rama en origin corta siempre: sin ella no se puede contar qué le falta a origin.

## Consecuencias

- Publicar con commits locales es un clic, y el log dice cuántos salieron.
- La casilla sigue a «Crear tag», como las otras opciones de ese paso
  ([ADR-0131](0131-un-control-que-depende-de-otro-del-panel-se-deshabilita.md)).

## Descartado

- **Empujar siempre sin preguntar:** los commits locales pueden no estar listos para publicarse; la
  casilla los hace una decisión de cada corrida.
