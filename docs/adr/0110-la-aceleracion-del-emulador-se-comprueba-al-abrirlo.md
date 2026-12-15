# ADR-0110 · La aceleración del emulador se comprueba al abrirlo, y no se instala

- **Estado:** Aceptada. El desarrollador la confirmó el 2026-12-15. El punto 3 lo reemplaza el [ADR-0112](0112-abrir-emulador-activa-la-aceleracion-y-siempre-escribe-su-log.md).
- **Fecha:** 2026-12-15
- **Alcance:** desktop: `services/android.py`, `services/tasks/emulators.py`, `services/tasks/utils.py`, `services/catalog.py`, `services/host.py`

## Contexto

«Instalar aceleración del emulador» (`install_android_hypervisor`) instalaba en Windows el driver de Google (AEHD, servicio `gvm`) y en Linux solo comprobaba `/dev/kvm`. Era además un paso de «Instalar SDK de Android».

Comprobado el 2026-12-15 en Windows 10 22H2 (19045) con WSL2: `emulator -accel-check` contesta «WHPX(10.0.19045) is installed and usable», con código 0, y el servicio `gvm` no existe. Con Hyper-V encendido, que WSL2 enciende y los runners de «Linux en esta PC» necesitan, el emulador usa WHPX, la «Plataforma del hipervisor de Windows». Según la documentación de Android, AEHD no funciona con Hyper-V encendido; eso no se probó aquí. En Linux, KVM viene en el kernel: no hay nada que instalar.

## Decisión

1. No hay botón ni paso que instale la aceleración: se quitan `install_android_hypervisor` y el paso «Instalar aceleración del emulador» de «Instalar SDK de Android».
2. «Abrir emulador» corre `emulator -accel-check` antes de arrancar, salvo con `-no-accel` o `-accel off` en «Flags extra». Si falta, corta y dice qué activar: en Windows, la característica y reiniciar; en Linux, la virtualización de la BIOS y el grupo `kvm`.
3. *(propuesta)* No la activa ni ofrece una casilla para activarla: las dos piden administrador y reiniciar o volver a iniciar sesión, así que el emulador no arrancaría en la misma corrida.

## Consecuencias

- `Host.emulator_acceleration` desaparece. Reemplaza el punto 6 del [ADR-0029](0029-entorno-a-nivel-usuario.md) y el ejemplo de la aceleración del punto 3 del [ADR-0048](0048-las-diferencias-de-sistema-viven-en-host.md).
- Consola ya no pide elevación para nada del SDK.
- Abrir un emulador suma lo que tarda `-accel-check`: 0.07 s en esa PC.
