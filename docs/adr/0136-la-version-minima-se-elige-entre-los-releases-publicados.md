# ADR-0136 · La versión mínima se elige entre los releases publicados

- **Estado:** Aceptada. El 2026-12-23 el desarrollador eligió que Consola ofrezca como mínima solo versiones ya publicadas y rechace las demás, junto con la regla de canone que lo pide (ADR-0321 de canone). Se eligió al construirlo *(propuesta)*: el botón «Versión mínima» del grupo VPS, con un eje de pieza y otro de versión; que las piezas sean las de las variables `RELEASE_*` en `true`; que una versión publicada sea la de un release firmado; que una clave que no es una pieza publicada no se compare, y que «Cargar credenciales» haga la misma comprobación.
- **Fecha:** 2026-12-23
- **Alcance:** desktop: `services/canone.py`, `services/catalog.py`, `services/tasks/vps_setup.py`, `services/tasks/vps_release.py`

## Contexto

La mínima de cada pieza es `min_client_versions` de `Settings`, que se escribía a mano en el campo «Versiones mínimas» de `config.env` como JSON. Nada impedía escribir una versión que todavía no estaba publicada: el servidor cortaba entonces a toda la app, y la pantalla de actualización mandaba a una versión también vetada.

## Decisión

1. «Versión mínima» (`load_min_version`) elige la pieza entre las que el repo publica, las de sus variables `RELEASE_<PIEZA>_<PLATAFORMA>` en `true`, y la versión entre los releases firmados, la misma lista de «Desplegar versión».
2. Pone esa versión como mínima de la pieza en `MIN_CLIENT_VERSIONS`, conserva las demás, la guarda en `config.env` y le pasa a `credentials.py` solo esa línea, que reinicia el servidor.
3. Antes de guardar y de cargar, corta si la mínima de alguna pieza publicada no es la versión de un release firmado. «Cargar credenciales» hace la misma comprobación con lo que tenga `config.env`.
4. Una clave que no es una pieza publicada, como el `Dart` de las apps de antes del `User-Agent` de pieza, no se compara: no deja fuera a ninguna app que pueda actualizar.

## Consecuencias

- Las dos acciones preguntan a GitHub las variables y los releases cuando hay mínimas, y sin `gh` o sin conexión no cargan. Con `{}` no preguntan.
- Una mínima de una pieza de iOS puede ser un release cuya versión la App Store todavía no aprobó: el release está publicado y la tienda no.
- Quitar una mínima sigue siendo editar `config.env` y cargar las credenciales: quitarla no deja fuera a nadie.

## Descartado

- **Solo avisar en el panel del producto cuando la mínima supera la publicada:** el aviso llega después del reinicio, con la app ya cortada.
- **Elegir la mínima desde el panel del producto, guardada en su base:** se aparta de canone, que la guarda en la configuración, y sirve solo a ese producto.
