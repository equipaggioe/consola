# ADR-0166 · Consola no empaqueta ejecutables: los construye el CI

- **Estado:** Aceptada. Está decidido desde el 2026-11-02 empaquetar solo en el CI, con `pyside6-deploy`, sin PyInstaller, sin subir al VPS, sin número de versión ni manifiesto. Se eligió al construirlo *(propuesta)* el punto 2: que salga el botón entero.
- **Fecha:** 2026-12-29
- **Alcance:** desktop: `services/catalog.py`, `services/tasks/builders.py`, `services/toolchain.py`, `services/versioning.py`, `services/vps.py`, `services/settings.py`. Reemplaza los ADR [0024](0024-publicar-escribe-un-manifiesto-de-release.md), [0025](0025-bump-reversible.md) y [0026](0026-compilar-es-desmarcable.md), y el punto 4 del [0056](0056-cada-tecnologia-declara-donde-va-su-icono.md)

## Contexto

«Compilar ejecutable» empaquetaba con PyInstaller, subía la versión, copiaba el ejecutable al VPS con `scp` y escribía un manifiesto de release. En un repo de canone, el `release.yml` ya construye el ejecutable de cada sistema con cada tag, y `deploy.py` lo sirve desde el release firmado: el botón era un segundo camino, fuera de la firma. Ningún repo tiene PyInstaller entre sus dependencias.

## Decisión

1. El ejecutable de escritorio lo construye solo el `release.yml` del repo, con «Publicar versión».
2. Sale «Compilar ejecutable», porque sin empaquetar, subir ni numerar no le queda nada que hacer. Con él salen los pasos ocultos `bump_version` y `upload_to_vps`, y `Step.needs`, que solo usaba este botón.
3. Salen las claves `VPS_DEPLOY_DIR` y `GIT_REPO_URL`: nada más las lee.

## Consecuencias

- Consola ya no deja nada en un VPS fuera de los programas de canone por este camino ([ADR-0074](0074-lo-que-cambia-un-vps-y-canone-no-hace-va-primero-a-canone.md)).
- Un ejecutable de prueba, sin publicar una versión, no se puede hacer desde Consola. La app se prueba con «Levantar app de escritorio».
- `pze`, que no sigue a canone, se queda sin este botón.

## Descartado

- **Que el botón corra `pyside6-deploy` en este equipo:** da un ejecutable distinto del que se publica, y pide MSVC y Nuitka en la máquina.
- **Que el botón pida al CI un ejecutable sin publicar:** pide un workflow nuevo en cada repo, y nadie lo necesitó todavía.
