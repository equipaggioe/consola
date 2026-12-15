# ADR-0116 · El disco de pruebas se compacta con diskpart y no es sparse

- **Estado:** Aceptada. El desarrollador pidió el 2026-12-15 la carpeta de la copia y una casilla para achicar el disco, y dejó elegir entre *sparse* y compactar.
- **Fecha:** 2026-12-15
- **Alcance:** desktop: `services/tasks/testing.py`, `services/catalog.py`, `services/settings.py`

## Contexto

El disco de `Testing` medía 16.4 GB con 11 GB usados: el de WSL crece y no se achica solo. La copia para restauración iba siempre en «Carpeta de pruebas», junto al disco.

## Decisión

1. «Carpeta de la copia de pruebas» elige dónde va `clean.tar.gz`; vacía, en «Carpeta de pruebas».
2. «Preparar distro de pruebas» tiene en Windows la casilla «Compactar disco (apaga WSL un momento)», desmarcada de entrada: apaga WSL, quita la marca *sparse* y compacta con `diskpart` como administrador. Vuelve a encender los runners al final, y no empieza si el runner corre un job.

## Consecuencias

- Compactar detiene un momento toda distro de WSL, también la de los runners.
- Probado: el disco de `Testing` pasó de 16.4 a 11.7 GB en 23 segundos.

## Descartado

- ***Sparse*.** Un disco *sparse* no devolvió espacio en la prueba, ni con WSL encendido ni apagado, y `diskpart` no lo compacta. Marcarlo pide además WSL apagado.
- **Comprimir más la copia con `tar.xz`.** La exportación pasó 43 minutos sin terminar.
- **Compresión de NTFS sobre el disco.** `diskpart` rechaza un disco comprimido, con el mismo error que uno *sparse*.
