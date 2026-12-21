# ADR-0129 · La barra va de los candados a las herramientas, los runners y el VPS

- **Estado:** Aceptada. El desarrollador la pidió el 2026-12-21: «cambia el orden de los items de
  la barra de estado: candados, herramientas, github y ram/disco». Reemplaza el lugar del punto 1
  del [ADR-0120](0120-la-barra-de-estado-dice-donde-corren-los-jobs-del-repo.md), «tras los
  candados». El punto 3 se eligió al construirlo, sin preguntar.
- **Fecha:** 2026-12-21
- **Alcance:** desktop: `widgets/workspace_status_bar.py`

## Decisión

1. De izquierda a derecha: los candados, las herramientas de este equipo, los runners y los
   minutos de GitHub; al otro lado, el VPS, su RAM y sus discos, o los de este equipo en la
   pestaña de la marca.
2. Entre los candados y las herramientas va una raya, solo si están los candados.
3. *(propuesta)* Entre las herramientas y los runners va una raya, solo si hay algo antes: los
   candados o alguna herramienta.

## Consecuencias

- Lo que hay que mirar al trabajar en el repo queda junto, a la izquierda.
- El orden en que se ocultan las partes al angostar la barra no cambia: va por las partes, no por
  su lugar ([ADR-0123](0123-al-angostar-la-barra-se-ocultan-primero-las-herramientas-y-despues-los-candados.md)).
