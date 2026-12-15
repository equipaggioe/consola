# ADR-0112 · «Abrir emulador» activa la aceleración con una casilla, y siempre escribe su log en un archivo

- **Estado:** Aceptada. El desarrollador la pidió el 2026-12-15: la casilla, y el log igual en los dos casos. El punto 4 es *(propuesta)*.
- **Fecha:** 2026-12-15
- **Alcance:** desktop: `services/elevation.py`, `services/tasks/emulators.py`, `services/android.py`, `services/context.py`, `services/tasks/runners.py`, `services/catalog.py`

## Contexto

Sin aceleración, «Abrir emulador» cortaba diciendo qué activar ([ADR-0110](0110-la-aceleracion-del-emulador-se-comprueba-al-abrirlo.md), punto 3). Activarla a mano pide los mismos permisos y el mismo reinicio que activarla desde Consola.

Con «Seguir abierto al cerrar Consola», la salida del emulador iba a un archivo, y sin ella a la consola de la pestaña ([ADR-0111](0111-un-emulador-puede-seguir-abierto-al-cerrar-consola.md)): dos caminos para lo mismo, y sin ella no quedaba nada que leer después.

## Decisión

1. «Abrir emulador» tiene la casilla «Activar aceleración si falta». Marcada y sin aceleración, la activa y no arranca: en Windows, la «Plataforma del hipervisor de Windows» como administrador, y pide reiniciar; en Linux, la cuenta en el grupo `kvm` como root, y pide volver a iniciar sesión. Sin `/dev/kvm` no hay nada que activar desde Consola, y lo dice.
2. Sin marcar, corta con un error en la consola, sin ningún diálogo, que dice qué activar y que la casilla lo hace.
3. Todo emulador escribe su salida en `emulators/emulator-<puerto>.log`, de la carpeta de datos de Consola, y la pestaña sigue ese archivo, con la casilla «Seguir abierto al cerrar Consola» o sin ella. La casilla solo decide si cerrar Consola lo deja abierto.
4. *(propuesta)* El archivo se vacía al arrancar otro emulador en ese puerto y no al cerrar: queda para ver por qué un emulador se cerró solo, y no son más de dieciséis.
5. Correr como root en Linux y como administrador en Windows es `services/elevation.py`, que usan los runners y el emulador.

## Consecuencias

- Los únicos avisos son los del sistema: el de Windows para el administrador, y la contraseña de `sudo` en Linux, una vez por sesión.
- Sin la casilla «Seguir abierto», un emulador ya no muere si Consola se cierra de golpe: ya no escribe en una tubería. Lo apaga cerrar Consola normalmente.
- Sin probar: activar la característica de Windows y el grupo `kvm` de verdad.
