# ADR-0144 · La marca «Leída» es del lector y se guarda fuera de canone

- **Estado:** Aceptada. El 2026-12-26 el desarrollador pidió una marca solo suya de las convenciones que ya revisó, sin efecto en lo que sigue el asistente, aceptó el nombre «Leída» y pidió que las convenciones se lean desde la pestaña de la marca, sin tener canone abierto. Se eligió al construirla *(propuesta)*: guardar el texto leído, el estado «Releer», que un texto que se parece en la mitad de sus palabras sea la misma convención, y que las convenciones se muestren en una sección de la pestaña y no en una ventana aparte.
- **Fecha:** 2026-12-26
- **Alcance:** desktop: `services/conventions.py`, `services/readings.py`, `widgets/conventions_view.py`, `models/conventions_model.py`, `services/tasks/consola.py`

## Contexto

La mayoría de las convenciones de canone las escribió el asistente y el desarrollador no las ha visto. Necesita saber cuáles ya vio. canone rige entero, y el asistente lo lee: una marca dentro de canone, o una que se llame «aprobada», daría a entender que lo que no la tiene no rige.

Una convención no tiene id. Medido en canone el 2026-12-26 contra 14 días antes: de 2.061 convenciones, 1.991 seguían con el mismo texto y 62 se emparejaron con su versión reescrita.

## Decisión

1. La marca habla del lector: «Leída», «Sin leer» y «Releer».
2. Se guarda en un archivo de este equipo, fuera de canone y de todo repo. Canone no la menciona, ninguna tarea decide con ella, y lo que se copia no la lleva.
3. Se guarda el texto leído. Si la convención cambia, pide releerla y muestra qué cambió.
4. En la duda queda sin leer: nunca se da por leído un texto que no se vio.
5. Abrir una convención no la marca.
6. «Leer convenciones» es un botón de la máquina, que lee canone de `CANONE_DIR`: las convenciones rigen en todos los repos.

## Consecuencias

- El archivo no se puede reconstruir: exportar la configuración lo incluye.
- Una corrección de una letra pide releer esa convención.
- Las marcas no se comparten entre equipos, salvo exportando.

## Descartado

- **El botón solo en la pestaña de canone:** obligaba a abrir canone para leer algo que no es de un repo.
- **La marca en las páginas de canone:** el asistente la leería, y cada lectura sería un commit.
- **Guardar una huella del texto:** no permite mostrar qué cambió sin buscarlo en git.
- **Una clave de `QSettings`:** los textos completos pesan cientos de KB, y el INI se reescribe entero con cada preferencia.
