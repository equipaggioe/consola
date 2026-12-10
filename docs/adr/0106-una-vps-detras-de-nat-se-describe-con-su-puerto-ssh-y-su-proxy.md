# ADR-0106 · Una VPS detrás de NAT se describe con su puerto SSH y su proxy

- **Estado:** Aceptada el 2026-12-10 por el desarrollador
- **Fecha:** 2026-12-10
- **Alcance:** `services/settings.py` (`VPS_SSH_PORT`, `VPS_PROXY`), `services/ssh.py`,
  `services/canone.py` (`install_args`) y `services/tasks/vps_setup.py`

## Contexto

canone acepta una máquina sin IPv4 propia (`nat.md`, ADR-0293 de canone). El proveedor reenvía un
puerto de su IPv4 al 22 de la VPS, y su proxy TCP pasa el 80 y el 443 con un encabezado PROXY, que
`install.py --proxy <dirección>` le enseña a leer a Caddy. Consola entraba siempre por el 22 y no
pasaba `--proxy`.

## Decisión

1. Dos claves de `config.env`, vacías por defecto: `VPS_SSH_PORT`, el puerto del SSH, y
   `VPS_PROXY`, las direcciones del proxy, una `--proxy` cada una.
2. `Remote` lleva el puerto, y cada `ssh` y `scp` lo usa.
3. Con `--proxy` y llamadas, «Configurar VPS» avisa que TURN no tiene por dónde entrar y sigue.

## Consecuencias

- Con las dos claves vacías, Consola hace lo mismo que con una VPS con IPv4 propia.
- `VPS_IP` sigue siendo la IPv4 del SSH y del registro A: detrás de NAT, las dos son la IPv4
  compartida del proveedor.

## Descartado

- Una sola marca de «VPS NAT»: el puerto y el proxy son independientes, y otro proveedor puede
  reenviar el SSH sin dar un proxy.
- Cortar con `--proxy` y llamadas: lo decide quien despliega, y `nat.md` solo dice con qué no se
  usa.
