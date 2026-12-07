# ADR-0105 · Consola sube el token de GitHub como `EQUIPAGGIO_TOKEN`

- **Estado:** Aceptada el 2026-12-07 por el desarrollador, que pidió que Consola suba el secreto
  con `gh secret set` desde el `GITHUB_TOKEN` de `config.env`. Los puntos marcados *(propuesta)*
  se eligieron al construirlo, sin preguntar.
- **Fecha:** 2026-12-07
- **Alcance:** `services/settings.py` (`GITHUB_TOKEN`), `services/tasks/vps_release.py`
  (`upload_token`), `services/catalog.py` y `services/command_docs.py`

## Contexto

turno instala `packages/licenses/` desde el repo privado de Equipaggio, en los jobs `desktop` de
`ci.yml` y `release.yml`, con el secreto `EQUIPAGGIO_TOKEN`. El token que GitHub da a cada
workflow solo lee su propio repo. Consola ya sube secretos con `gh secret set` (los `UPLOAD_*` del
[ADR-0103](0103-la-llave-de-subida-de-android-vive-en-config-env-y-consola-la-sube-a-github.md)),
pero no este, y `config.env` ya tiene un token de GitHub, `GITHUB_TOKEN`.

## Decisión

1. «Subir token de Equipaggio a GitHub» pasa `GITHUB_TOKEN` de `config.env` al secreto
   `EQUIPAGGIO_TOKEN` del repo, con `gh secret set`, por la entrada y fuera del log.
2. *(propuesta)* Corta, sin tocar GitHub, si ningún workflow de `.github/workflows/` lee
   `secrets.EQUIPAGGIO_TOKEN`.
3. *(propuesta)* Sin `GITHUB_TOKEN`, el botón queda en ámbar.

## Consecuencias

- El token que baja el release en el VPS y el que instala los paquetes de Equipaggio en CI son el
  mismo: tiene que leer el repo propio y el de Equipaggio.
- «Despliegue» de canone pide que el del VPS sea de solo lectura. Un token con escritura funciona
  en los dos lados, y quien lo lee en CI puede escribir en los repos que alcanza.

## Descartado

- **Una clave aparte, `EQUIPAGGIO_TOKEN`, en `config.env`:** dos tokens que leen lo mismo.
- **Subirlo con «Subir firma a GitHub»:** esa sube la llave de Android, y un repo sin Android no la
  tiene.
