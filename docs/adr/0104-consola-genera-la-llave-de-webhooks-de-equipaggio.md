# ADR-0104 · Consola genera la llave de webhooks de Equipaggio

- **Estado:** Aceptada el 2026-12-07 por el desarrollador, que pidió que Consola la genere. Los
  puntos marcados *(propuesta)* se eligieron al construirlo, sin preguntar. En un producto, el
  punto 2 lo reemplaza el [ADR-0139](0139-consola-pide-a-equipaggio-las-credenciales-que-el-da-y-renueva-todas-con-una-casilla.md).
- **Fecha:** 2026-12-07
- **Alcance:** `services/canone.py` (`GENERATED`), `services/fields.py` (`LABELS`). Reemplaza el
  punto 2 del [ADR-0098](0098-cada-secreto-se-genera-si-se-elige-y-reemplazar-es-un-parametro.md)

## Contexto

Desde el ADR-0268 de canone, el `Settings` de todo servidor declara `equipaggio_webhook_key`: la
llave pública `whpk_…` con que comprueba los webhooks de Equipaggio. El servidor no arranca sin
ella. Un producto la toma del panel de Equipaggio, de su cliente. Equipaggio no se manda webhooks
a sí mismo, así que en su servidor nadie firma con ella, y el panel, que corre en ese servidor, no
puede darla antes de que arranque. Consola no la generaba: «Cargar credenciales» cortaba con
«Faltan en config.env: EQUIPAGGIO_WEBHOOK_KEY», y la única salida era fuera de Consola.

## Decisión

1. «Secretos a generar» de «Cargar credenciales» ofrece también `equipaggio_webhook_key`, si
   `Settings` la declara, con las mismas reglas del ADR-0098.
2. *(propuesta)* El valor es `whpk_` y 32 bytes al azar en base64 con relleno, el formato que pide
   `config.py` de la plantilla, sin llave privada.
3. *(propuesta)* Se lee «Llave de webhooks de Equipaggio».

## Consecuencias

- Equipaggio se despliega con Consola sin pasos fuera de ella.
- En un producto que recibe webhooks, la casilla también aparece, sin marcar. Si se marca, los
  webhooks de Equipaggio responden 401 hasta escribir la llave del panel. Probado: una llave de 32
  bytes al azar se carga como llave pública Ed25519, y una firma cualquiera da `InvalidSignature`,
  no otro error.

## Descartado

- **`generate-credentials` de Equipaggio:** genera todas sus llaves a la vez y se copia a mano a
  `config.env`, fuera de Consola.
- **Sacarla del panel de Equipaggio:** el panel es el del servidor que no arranca sin ella.
