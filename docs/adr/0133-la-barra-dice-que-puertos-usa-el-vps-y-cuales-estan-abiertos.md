# ADR-0133 · La barra dice qué puertos usa el VPS y cuáles están abiertos

- **Estado:** Aceptada. El desarrollador pidió el 2026-12-21 que la barra liste todos los puertos
  que se usan, si están abiertos o no, y los que están abiertos sin usarse. Los puntos marcados
  *(propuesta)* se eligieron al construirlo, sin preguntar. Agrega los puertos entre los puntos 1
  y 2 del
  [ADR-0123](0123-al-angostar-la-barra-se-ocultan-primero-las-herramientas-y-despues-los-candados.md).
- **Fecha:** 2026-12-21
- **Alcance:** desktop: `services/vps_ports.py`, `services/sysinfo.py`,
  `widgets/workspace_status_bar.py`

## Contexto

Comprobado el 2026-12-21 en los VPS de banditore, equipaggio, percorso y pze, entrando como su
`VPS_USER`, sin root:

- `ss -Htuln` lista lo que escucha, sin el proceso de cada puerto.
- `/etc/nftables.conf` y `/etc/nftables.d/*.nft` se leen; el ruleset cargado (`nft list ruleset`)
  pide root. `systemctl is-active nftables` dice si corre.
- Un VPS puede servir a más de un repo: cadenza nombra el VPS de equipaggio. Lo que despliega un
  solo repo no dice qué usa la máquina.
- En equipaggio, percorso y pze escucha LLMNR (5355), de systemd-resolved; en percorso, además,
  mDNS (5353) y dos UDP altos, de avahi-daemon. pze no tiene el firewall de canone.

## Decisión

1. La barra lista los puertos que usa el VPS, cada uno abierto o cerrado, y los que están abiertos
   sin usarse.
2. *(propuesta)* A la izquierda de la RAM, «Puertos: 7/7»: los abiertos de los que se usan; el
   detalle va en el tooltip.
3. *(propuesta)* Se usan los puertos que deja entrar el firewall de canone según sus archivos. Un
   VPS sin ellos usa los que el repo despliega, como los abriría `install.py` (`vps_ports.used`).
4. *(propuesta)* Un puerto está abierto si algo escucha en él fuera del loopback. El firewall
   cargado no se lee.
5. *(propuesta)* «· N sin usar» cuenta lo que escucha y no se usa, sin el cliente DHCP. El tooltip
   dice si el firewall lo frena.
6. *(propuesta)* «· sin firewall» si el VPS no tiene el firewall de canone o no corre.
7. *(propuesta)* Un rango del firewall, como los relés de Coturn, no se cuenta: se abre al usarse.
8. *(propuesta)* En color de aviso si un puerto usado está cerrado, si algo escucha sin usarse o si
   no hay firewall.
9. *(propuesta)* Se pide en el mismo `ssh` que la RAM y los discos, y cuando ellos.
10. *(propuesta)* Al angostar la barra, los puertos se ocultan después de las herramientas y antes
    de los candados.

## Consecuencias

- Un servicio caído que el firewall deja entrar se ve como un puerto cerrado.
- Un servicio que escucha en todas las interfaces sin hacer falta se ve, aunque el firewall lo
  frene.
- Lo que bloquea el proveedor fuera del VPS no se ve.

## Descartado

- **Probar los puertos desde este equipo:** un puerto que el firewall descarta tarda en contestar,
  UDP no contesta, y detrás de `VPS_PROXY` o de un NAT se prueba otra máquina.
- **Usar lo que despliega el repo abierto:** en un VPS de varios repos, los puertos de los otros
  saldrían como sin usar.
