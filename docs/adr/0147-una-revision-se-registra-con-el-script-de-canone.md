# ADR-0147 · Una revisión se registra con el script de canone

- **Estado:** Aceptada. El 2026-12-26 el desarrollador aceptó que lo que ninguna herramienta comprueba lo pueda marcar una persona en Consola o una IA, con el mismo registro, y que quede en cada repo, en git. Se eligió al construirlo *(propuesta)*: las marcas entre paréntesis y que una casilla sume lo comprobado y lo revisado.
- **Fecha:** 2026-12-27
- **Alcance:** desktop: `services/reviews.py`, `services/compliance.py`, `dialogs/review_dialog.py`, `models/compliance_model.py`, `widgets/compliance_view.py`

## Contexto

La mayoría de las convenciones no las comprueba ninguna herramienta. Una IA las revisa desde una conversación cualquiera, y el desarrollador, mirando el código.

## Decisión

1. «Revisar…» le pasa lo que escribe una persona a `revisar.py` de canone, que lo valida y lo guarda en el repo (ADR-0339 de canone). Consola no escribe ese archivo.
2. Una IA usa el mismo script, sin Consola.
3. Lo revisado se muestra con marcas propias: «(✓)», «(✕)» y «↻» si hay que revisarlo de nuevo. El detalle dice quién fue, cuándo y dónde lo vio.
4. El número de una casilla suma lo comprobado y lo revisado, y su descripción los separa.
5. Al guardar se verifica solo ese repo.

## Consecuencias

- Una revisión cambia un archivo del repo, que hay que commitear.
- Hace falta que «Carpeta de canone» tenga `revisar.py`.

## Descartado

- **Que Consola valide y guarde:** habría dos programas que deciden qué revisión vale.
- **Un botón que lance una IA:** el desarrollador la pide desde sus conversaciones.
