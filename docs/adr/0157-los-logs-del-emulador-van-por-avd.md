# ADR-0157 · Los logs del emulador van por AVD

- **Estado:** Aceptada. El 2026-12-27 el desarrollador pidió elegir primero el AVD, con casillas, y que la lista muestre solo sus logs.
- **Fecha:** 2026-12-27
- **Alcance:** desktop: `services/android.py`, `services/catalog.py`, `services/tasks/emulators.py`, `widgets/params_panel.py`

## Contexto

El log se guardaba por puerto. La lista no decía de qué AVD era cada uno, y abrir otro AVD en el mismo puerto borraba el log del anterior.

## Decisión

1. El log va en `emulators/<AVD>/emulator-<puerto>.log`. Reemplaza el archivo por puerto de [ADR-0112](0112-abrir-emulador-activa-la-aceleracion-y-siempre-escribe-su-log.md) y la elección por serial de [ADR-0115](0115-un-boton-muestra-el-ultimo-log-del-emulador.md).
2. «Ver log del emulador» ofrece los AVD que tienen logs, y debajo los logs del marcado.
3. «Borrar AVDs e imágenes» borra también los logs del AVD.

## Consecuencias

- Un log dura hasta que el mismo AVD arranca en el mismo puerto.
- Los logs guardados antes, sin carpeta de AVD, no se ofrecen.
