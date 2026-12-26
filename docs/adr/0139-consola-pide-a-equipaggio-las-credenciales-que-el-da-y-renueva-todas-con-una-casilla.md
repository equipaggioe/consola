# ADR-0139 · Consola pide a Equipaggio las credenciales que él da, y las renueva todas con una casilla

- **Estado:** Aceptada el 2026-12-25 por el desarrollador: Consola registra el repo activo como
  cliente de Equipaggio, con el nombre del repo si no lo es, y trae sus claves; y todos los
  secretos que se pueden renovar desde aquí se renuevan con una casilla. Los puntos marcados
  *(propuesta)* se eligieron al construirlo, sin preguntar. El punto 5 lo reemplaza el
  [ADR-0140](0140-consola-pide-las-credenciales-a-la-api-de-equipaggio-con-una-clave-de-api.md), y
  los puntos 3 y 4, el [ADR-0141](0141-renovar-todos-los-secretos-es-marcar-la-lista-y-reemplazar.md).
- **Fecha:** 2026-12-25
- **Alcance:** `services/canone.py`, `services/tasks/vps_setup.py`, `services/catalog.py`,
  `services/settings.py`, `services/registry.py`, `widgets/params_panel.py`. Reemplaza el punto 2
  del [ADR-0104](0104-consola-genera-la-llave-de-webhooks-de-equipaggio.md) en un producto. Usa los
  comandos del ADR-0038 de equipaggio

## Contexto

La clave de cliente y la llave de webhooks se copiaban a mano del panel de Equipaggio. «Secretos a
generar» ofrecía además una llave de webhooks al azar, con la que un producto rechaza todos los
webhooks. El token de salud generado aquí tampoco servía al monitor de Equipaggio, que manda el que
dio su panel. En desarrollo las claves pasaron por muchas manos, y al salir a producción hay que
poder cambiarlas todas.

## Decisión

1. «Cargar credenciales» pide a Equipaggio `equipaggio_key`, `equipaggio_webhook_key` y
   `health_token` en un repo cuyo `Settings` declara `equipaggio_key`. Los demás se generan aquí, y
   en el servidor de Equipaggio, todos.
2. Equipaggio registra el producto con el nombre del repo si no es su cliente.
3. La casilla «Renovar todos los secretos» renueva todos los de la lista, tengan valor o no.
4. *(propuesta)* Con ella marcada, «Secretos a generar» y «Reemplazar» se deshabilitan
   (`AxisDef.off_with`).
5. *(propuesta)* Consola entra al VPS de Equipaggio con el `config.env` de su repo, que está en
   `EQUIPAGGIO_DIR`, una clave de este equipo.
6. *(propuesta)* Equipaggio se consulta al final, cuando ya se comprobó todo lo demás, y lo que da
   se guarda en `config.env` antes de cargarlo: la clave nueva anula la anterior en ese momento, y
   Equipaggio no la puede volver a mostrar.
7. *(propuesta)* La llave de webhooks marcada se copia aunque ya haya una y no se marque
   «Reemplazar»: es pública, y copiarla no cambia nada en Equipaggio.
8. *(propuesta)* Sin «Reemplazar», una clave que Equipaggio ya dio y que falta en `config.env` corta.
9. *(propuesta)* Si Equipaggio no vigila los eventos del producto, `health_token` se genera aquí, y
   el log lo dice.

## Consecuencias

- La clave deja de servir solo mientras `credentials.py` carga la nueva y reinicia el servidor.
- El servidor de Equipaggio tiene que correr una versión con esos comandos.
- El producto necesita `DOMAIN` y un VPS configurado. Antes de eso, sus claves salen del panel.
- Renovar cierra las sesiones de las apps (`refresh_key`) y pide suscribirse otra vez al push de la
  web (`vapid_key`).

## Descartado

- **Un botón aparte:** entre registrar y cargar, la app no puede enviar.
- **La API del panel de Equipaggio:** pide la sesión de un superadministrador con passkey.
- **Renovar también lo que da otro proveedor**, como Firebase, Stripe o GitHub: se cambia en su
  consola.
- **Renovar lo que cifra datos guardados**, como `restic_password`, `biometric_key` de presenze o
  las claves Fernet de Equipaggio: lo ya cifrado no se podría leer.
- **Renovar `dkim_private_key` y `license_signing_key` de Equipaggio:** piden cambiar el DNS o
  publicar otra vez las apps.
