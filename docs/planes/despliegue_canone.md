# Plan — desplegar con el mecanismo de canone

> **Estado (verificado 2026-12-29).** Desplegar está construido y en uso: las fases 0 a 5 y la 7
> están en el código, y cómo funcionan lo dicen [13](../arquitectura/13_configuracion_y_persistencia.md),
> [15](../arquitectura/15_vps_y_despliegue.md) y [16](../arquitectura/16_base_de_datos.md). El
> porqué está en los ADR desde el [0059](../adr/0059-desplegar-con-los-programas-de-canone.md).
> `equipaggio`, `banditore` y `percorso` están desplegados: `/api/health` responde 204 en los tres.
>
> **Falta usar la fase 6, el respaldo:** «Respaldos del VPS» está construido y apagado
> ([15](../arquitectura/15_vps_y_despliegue.md) §7c), y ninguno de los tres VPS tiene un respaldo.
> «Ver eventos» dice «último respaldo: ninguno» en cada uno. También falta sacar PyInstaller y la
> subida al VPS de «Compilar ejecutable» (§3).
>
> El plan completo de las fases construidas está en git:
> `git show dd9f056:docs/planes/despliegue_canone.md`.

## 1. Qué falta

| # | Qué | Espera |
|---|---|---|
| 1 | Fase 6: el primer respaldo de un VPS real, y restaurarlo en una máquina de prueba (§2) | Que el desarrollador tenga espacio y encienda los respaldos |
| 2 | «Compilar ejecutable» sin PyInstaller y sin subir al VPS (§3) | Construirlo |
| 3 | `BUILD_OUT_WEB` | La pregunta del §5 |

Llevar los demás repos a la plantilla (§4) es trabajo de cada repo, y no de Consola.

## 2. Fase 6: el respaldo

Construido el 2026-12-29 ([ADR-0164](../adr/0164-los-respaldos-del-vps-van-en-un-boton-que-empieza-apagado.md)
y ADR-0347 de canone). El modo «Solo con Consola abierta» y «Restaurar en el VPS», el mismo día
([ADR-0165](../adr/0165-consola-abierta-respalda-una-vez-al-dia-y-restaura-en-el-vps.md)
y ADR-0348 de canone). Para el primer respaldo de un repo:

1. «Preparar este equipo», con restic y rest-server.
2. «Respaldos del VPS» → «Configurar», con «Manual» y una carpeta.
3. «Configurar VPS», con «Instalar infraestructura» y nada más, que autoriza a este equipo y deja
   el programa que restaura.
4. «Respaldos del VPS» → «Respaldar ahora».
5. Si se quiere uno por día, «Configurar» → «Solo con Consola abierta».

Una copia de `RESTIC_PASSWORD` va fuera de este equipo: los respaldos y la contraseña están en el
mismo disco, y perderlo pierde las dos cosas.

Medido el 2026-12-29: las bases de los tres repos desplegados pesan 19, 11 y 9 MB, y ninguno tiene
archivos de usuarios.

Después, sin decidir cuándo:

| Qué | Espera |
|---|---|
| Respaldar con Consola cerrada, con una tarea del sistema | Que el desarrollador lo pida |
| Un VPS solo para respaldos | Que haya usuarios |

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
