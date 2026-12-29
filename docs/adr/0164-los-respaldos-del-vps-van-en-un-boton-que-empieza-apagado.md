# ADR-0164 · Los respaldos del VPS van en un botón que empieza apagado

- **Estado:** Aceptada. El desarrollador confirmó el 2026-12-29 los puntos 1 a 3. Se eligieron al construirlo *(propuesta)* los puntos 4 a 7.
- **Fecha:** 2026-12-29
- **Alcance:** desktop: `services/backups.py`, `services/tasks/backups.py`, `services/tasks/vps_setup.py`, `services/canone.py`, `services/catalog.py`

## Contexto

Ningún VPS tenía un respaldo: canone lo pide desde una receptora, y nada en Consola la hacía funcionar. El desarrollador quiere el código listo pero apagado, porque hoy no tiene espacio, y poder sumar después otros modos, como un horario.

## Decisión

1. La receptora es este equipo. Un VPS solo para respaldos se ve cuando haya usuarios.
2. Un solo botón, «Respaldos del VPS», con una acción a elegir, como «Distro de pruebas» ([ADR-0160](0160-la-distro-de-pruebas-va-en-un-boton.md)).
3. Tiene un modo, que empieza en «Apagado» y no deja respaldar. El otro es «Manual».
4. El modo y la carpeta son de este equipo y valen para todos los repos. Se eligen solo en «Configurar».
5. Este equipo entra con una llave solo para respaldos, `~/.ssh/consola_backups`, la misma en todos los VPS. Quien la tenga solo puede pedir un respaldo.
6. «Configurar VPS» crea la llave y la pasa a `install.py` con `--receiver` (ADR-0347 de canone), solo con los respaldos encendidos.
7. `RESTIC_PASSWORD` va al programa de canone en un archivo temporal que dura lo que la corrida.

## Consecuencias

- Encenderlos en un VPS ya configurado pide correr «Configurar VPS» con «Instalar infraestructura» una vez en ese repo.
- Apagarlos no borra los respaldos ni quita la llave del VPS: `install.py` solo agrega.
- Los respaldos y la contraseña quedan en el mismo equipo: hace falta otra copia de la contraseña fuera.
- Restaurar sigue siendo a mano: canone describe los pasos y no tiene el programa.

## Descartado

- **Un botón por cosa.** «Instalar receptora» sobra: las herramientas las instala «Preparar este equipo» ([ADR-0163](0163-un-solo-boton-prepara-este-equipo-con-el-programa-de-canone.md)).
- **Entrar con `VPS_KEY_NAME`.** Un respaldo con horario tendría a mano una llave que administra el VPS.
- **La carpeta como clave del equipo.** Se editaría en otra pestaña, lejos del modo.
