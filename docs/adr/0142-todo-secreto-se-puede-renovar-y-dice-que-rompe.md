# ADR-0142 · Todo secreto se puede renovar, y dice qué rompe

- **Estado:** Aceptada el 2026-12-26 por el desarrollador, que pidió que fueran opcionales en vez de
  prohibidos. El punto 1 lo amplía el
  [ADR-0143](0143-consola-pide-a-stripe-google-y-cloudflare-los-secretos-que-dan.md). El nombre del punto 2 y el punto 3 los reemplaza el
  [ADR-0150](0150-los-secretos-maestros-comparten-la-casilla-de-reemplazar.md). Los puntos marcados *(propuesta)* se eligieron al construirlo
- **Fecha:** 2026-12-26
- **Alcance:** `services/canone.py`, `services/tasks/vps_setup.py`, `services/envfile.py`,
  `services/catalog.py`, `services/registry.py`, `widgets/params_panel.py`. Reemplaza el punto 2 del
  [ADR-0098](0098-cada-secreto-se-genera-si-se-elige-y-reemplazar-es-un-parametro.md) y el 2 del
  [ADR-0141](0141-renovar-todos-los-secretos-es-marcar-la-lista-y-reemplazar.md)

## Contexto

La lista dejaba fuera los secretos cuyo cambio rompe algo, como los que cifran datos guardados. Así
tampoco se podían generar la primera vez, que no rompe nada, y quien aceptaba la pérdida no tenía
cómo cambiarlos.

## Decisión

1. «Cargar credenciales» ofrece todo secreto que no da otro proveedor ni escribe `install.py`, y
   también `RESTIC_PASSWORD`.
2. Van en dos listas: «Secretos» y «Secretos delicados». Delicado es el que al reemplazarse pierde
   algo guardado o deja un paso a mano.
3. Cada lista lleva debajo su casilla de reemplazar. Sin marcarla, solo se generan los que faltan.
4. Si tiene valor y qué rompe van en el tooltip, no en el texto de la casilla.
5. *(propuesta)* El valor anterior de un delicado queda en `.consola/config.previous.env`, fuera de
   git.
6. *(propuesta)* `dkim_private_key` y `license_signing_key` los genera `generate-credentials` del
   servidor de Equipaggio, y el log muestra la mitad pública.

## Consecuencias

- Reemplazar por error una clave que cifra se deshace: se vuelve a poner la anterior. Lo cifrado
  entre los dos cambios queda con la nueva.
- `config.previous.env` guarda secretos sin cifrar, como `config.env`, hasta que alguien lo borre.
- `RESTIC_PASSWORD` vacía ya no bloquea el botón: la corrida se detiene si tampoco está marcada.

## Descartado

- **Ofrecerlos solo si están vacíos:** sigue prohibiendo cambiarlos.
- **Una sola casilla de reemplazar:** no deja renovar los demás y generar los delicados que faltan
  en la misma corrida.
- **«Crear solo los que faltan» además de «Reemplazar»:** es el mismo sí o no en dos casillas.
- **Volver a cifrar los datos con la clave nueva:** es lo mejor para una clave en uso, y lo tiene que
  hacer cada servidor.
