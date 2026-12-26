# ADR-0143 · Consola pide a Stripe, Google y Cloudflare los secretos que dan

- **Estado:** Aceptada el 2026-12-26 por el desarrollador: los secretos que da un proveedor se piden
  por su API, en la misma lista. Los puntos marcados *(propuesta)* se eligieron al construirlo
- **Fecha:** 2026-12-26
- **Alcance:** `api/stripe.py`, `api/dns.py`, `services/issued.py`, `services/tasks/issue.py`,
  `services/tasks/vps_setup.py`, `services/catalog.py`. Amplía el punto 1 del
  [ADR-0142](0142-todo-secreto-se-puede-renovar-y-dice-que-rompe.md)

## Contexto

El webhook de Stripe, la cuenta de Firebase, la clave de Google Maps y la llave DKIM se creaban en
el panel de cada proveedor y se copiaban a mano, y al salir a producción hay que cambiarlos todos.

## Decisión

1. Van en «Secretos» como los demás: Consola pide el valor a quien lo da.
2. *(propuesta)* Primero se crea el nuevo, y el anterior se borra cuando el VPS ya tiene el nuevo.
3. *(propuesta)* Si falta con qué pedirlo, la casilla va deshabilitada y dice qué falta.
4. *(propuesta)* A Google se le pide con `gcloud` y la sesión del usuario.
5. *(propuesta)* La llave DKIM se publica con un selector nuevo, y se firma con ella cuando el DNS
   público ya la da. Sin `CF_API_TOKEN` sigue siendo delicada.

## Consecuencias

- Entre crear el webhook y cargar su secreto, Stripe manda cada evento a los dos: el nuevo falla la
  firma y Stripe lo reintenta, y uno repetido se reconoce por su id.
- Una clave de Firebase borrada no se recupera.
- El registro DKIM anterior se borra a mano, unos días después.

## Descartado

- **Una clave de Google guardada en Consola:** podría crear claves de cualquier proyecto, y `gcloud`
  ya tiene la sesión.
- **Reemplazar la llave DKIM en el mismo selector:** los correos en camino fallarían la firma.
- **La clave de Stripe y el token de GitHub:** no se encontró una API que los cree.
