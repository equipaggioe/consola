# Plan — desplegar con el mecanismo de canone

> **Estado (verificado 2026-12-29).** Desplegar está construido y en uso: las fases 0 a 5 y la 7
> están en el código, y cómo funcionan lo dicen [13](../arquitectura/13_configuracion_y_persistencia.md),
> [15](../arquitectura/15_vps_y_despliegue.md) y [16](../arquitectura/16_base_de_datos.md). El
> porqué está en los ADR desde el [0059](../adr/0059-desplegar-con-los-programas-de-canone.md).
> `equipaggio`, `banditore` y `percorso` están desplegados: `/api/health` responde 204 en los tres.
>
> **Falta la fase 6, el respaldo:** «Respaldos del VPS» no existe, y ninguno de
> los tres VPS tiene un respaldo. «Ver eventos» dice «último respaldo: ninguno» en cada uno. También
> falta sacar PyInstaller y la subida al VPS de «Compilar ejecutable» (§3).
>
> El plan completo de las fases construidas está en git:
> `git show dd9f056:docs/planes/despliegue_canone.md`.

## 1. Qué falta

| # | Qué | Espera |
|---|---|---|
| 1 | Fase 6: «Respaldos del VPS» (§2) | Construirlo, con un cambio en canone. Sigue a «Preparar este equipo» ([18](../arquitectura/18_android_y_emuladores.md) §7), que ya instala restic y rest-server |
| 2 | Restaurar en un VPS desde la receptora | Un programa en canone: `despliegue.md` describe los pasos, y ninguno de sus programas los corre |
| 3 | «Compilar ejecutable» sin PyInstaller y sin subir al VPS (§3) | Construirlo |
| 4 | `BUILD_OUT_WEB` | La pregunta del §5 |

Llevar los demás repos a la plantilla (§4) es trabajo de cada repo, y no de Consola.

## 2. Fase 6: el respaldo

### Qué fija canone

«Respaldos» de [`despliegue.md`](../../../canone/plataformas/despliegue.md#respaldos):

| Pieza | Qué hace |
|---|---|
| `install.py` | Crea la cuenta `<app>-receiver` y `/etc/<app>/receivers` vacío. No recibe la llave de la receptora |
| `plantilla/receiver/backup.ps1` y `backup.sh` | Abren `rest-server` en el 8001 de la receptora y el túnel, piden el respaldo, borran lo que pasó la retención y revisan la copia. Reciben el producto, el servidor, la carpeta y el archivo con la contraseña |
| Receptora | Tiene en el `PATH` `ssh`, restic 0.18.0 y rest-server 0.15.0 |

### Decidido

- La receptora es esta máquina. Equipaggio no puede serlo (ADR-0078 de canone).
- Los respaldos y `RESTIC_PASSWORD` quedan en el mismo disco: perder la máquina pierde las dos
  cosas, así que una copia de la contraseña va fuera de ella.

Decidido el 2026-12-29:

- Los respaldos van en esta máquina. Pasar a un VPS solo para respaldos se ve cuando haya usuarios.
- Un solo botón, «Respaldos del VPS», con una acción a elegir, como «Distro de pruebas».
- Tiene un modo, y empieza en «Apagado», que no deja respaldar.

### El botón

| Acción | Qué hace |
|---|---|
| **Respaldar ahora** | Corre `backup.ps1` de canone para el repo abierto. *(Propuesta)* Escribe `RESTIC_PASSWORD` en un archivo temporal para esa corrida y lo borra al terminar. Si falta restic o rest-server, corta y manda a «Preparar este equipo» |
| **Configurar** | La carpeta de los respaldos y el modo: «Apagado» o «Manual». Después, «Solo con Consola abierta» y «Con horario» |
| **Restaurar** | Después: espera el programa de canone (§1) |

*(Propuesta, sin objeción del desarrollador)* «Configurar VPS» autoriza a esta máquina con
`install.py --receiver <llave>`, un argumento nuevo de canone que agrega la llave como `--key` y
`--signer`. La llave es una sola, solo para respaldos: si la roban, solo pide un respaldo.

Medido el 2026-12-29: las bases de los tres repos desplegados pesan 19, 11 y 9 MB, y ninguno tiene
archivos de usuarios.

### Lo que lo impide hoy

| Qué | Cómo se vio |
|---|---|
| `backup.ps1` y `backup.sh` llaman a `ssh` sin llave ni puerto: usan la llave por defecto y el 22. No sirven con una llave propia, ni en `percorso`, que entra por el puerto 3338 | Leído en canone el 2026-12-29, *sin confirmar* con una corrida |
| restic y rest-server faltan en esta máquina: los instala «Preparar este equipo» | Comprobado el 2026-12-29 |

`RESTIC_PASSWORD` ya tiene valor en el `config.env` de los tres repos desplegados.

La fase termina cuando «Respaldar ahora» corrió contra un VPS y «Ver eventos» da su fecha, y cuando
un respaldo se restauró en una máquina de prueba.

## 3. «Compilar ejecutable»

Hoy empaqueta con PyInstaller, sube el número de versión, copia el ejecutable al VPS y escribe un
manifiesto de release. Lo decidido está en el [30](../arquitectura/30_riesgos_y_pendientes.md):
empaquetar solo en el CI, con `pyside6-deploy`. Al hacerlo:

- Sale el [ADR-0024](../adr/0024-publicar-escribe-un-manifiesto-de-release.md), y cambian el 0025,
  el 0026 y el punto 4 del 0056.
- Salen `upload_to_vps` y `VPS_DEPLOY_DIR`. `GIT_REPO_URL` sale si nada más la lee.
- Se actualizan [15](../arquitectura/15_vps_y_despliegue.md) §3 y
  [17](../arquitectura/17_builds_y_artefactos.md).

Un APK tampoco se sube al VPS (decidido el 2026-10-30): va por la tienda o a mano.

## 4. Los repos

Visto el 2026-12-29 en GitHub, en el dominio de cada uno y con `verificar.py` de canone.

| Repo | Último release firmado | Desplegado | Qué le falta |
|---|---|---|---|
| `equipaggio` | `v0.1.25` | Sí | Respaldo. Su `ci.yml` falla |
| `banditore` | `v0.0.21` | Sí | Respaldo. El `release.yml` de `v0.0.22` falló |
| `percorso` | `v0.1.10` | Sí | Respaldo. El `release.yml` de `v0.1.11` falló |
| `cadenza` | `v0.0.4` | No responde | Desplegar. Su `ci.yml` falla |
| `concordia` | `v0.0.8` | No | `DOMAIN` y `VPS_IP`, incumplimientos de canone, y borrar `UVICORN_APP` de `config.env` |
| `posta`, `presenze`, `raccolta` | Sí | No | `DOMAIN` y `VPS_IP`. Su `ci.yml` falla |
| `vettore` | Ninguno | No responde | Publicar. Su `ci.yml` falla |
| `servizio` | Ninguno | No | `DOMAIN` y `VPS_IP`, y publicar. Su `ci.yml` falla |
| `consegne`, `navetta` | Ninguno | No | `release.yml` |
| `parametri`, `spazio` | Ninguno | No | `ci.yml`, `release.yml` y `uv.lock` |

`pze` usa `backend/` y queda fuera hasta que siga a canone.

Antes de un VPS real, `OFFLINE_KEY` tiene que ser una llave guardada fuera: hoy es la de prueba, y
su privada está en esta máquina ([30](../arquitectura/30_riesgos_y_pendientes.md), «Sin decidir»).

## 5. Preguntas abiertas

| # | Pregunta | Propuesta |
|---|---|---|
| 1 | ¿Sale `BUILD_OUT_WEB`? | Sin propuesta: depende de si «Compilar app Flutter» sigue ofreciendo la web |
