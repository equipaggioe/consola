# ADR-0103 · La llave de subida de Android vive en `config.env`, y Consola la sube a GitHub

- **Estado:** Aceptada el 2026-12-03 por el desarrollador: la llave de subida se guarda con los
  demás secretos del repo, como el token de GitHub. Los puntos marcados *(propuesta)* se eligieron
  al construirlo, sin preguntar.
- **Fecha:** 2026-12-03
- **Alcance:** `services/settings.py` (las claves `UPLOAD_*`), `services/tasks/builders.py`
  (`_signing`, `compile_flutter`), `services/tasks/vps_release.py` (`upload_signing`),
  `services/catalog.py` y `services/command_docs.py`

## Contexto

`release.yml` de canone firma cada app de Android con la llave de subida que recibe en los secretos
`UPLOAD_KEYSTORE`, el `.jks` en base64, `UPLOAD_STORE_PASSWORD`, `UPLOAD_KEY_ALIAS` y
`UPLOAD_KEY_PASSWORD`. En banditore la llave vivía en `~/.banditore/firma/`, fuera de Consola, con
las contraseñas en `firma.properties`, y los secretos de GitHub salen de ella. Consola no
conocía esas claves: escribirlas en `config.env` hacía cortar «Cargar credenciales», que rechaza
las claves que no son de Consola ni de `Settings`. Canone no dice dónde guarda quien despliega sus
valores, y no tiene que decirlo.

## Decisión

1. La llave de subida va en `config.env` del repo, con los demás secretos, en las cuatro claves
   `UPLOAD_*`, con los nombres y la forma de los secretos de GitHub.
2. *(propuesta)* «Compilar app Flutter» firma el APK y el AAB con ella: a Flutter le escribe
   `android/key.properties` solo durante el build, y a Flet le pasa sus variables
   `FLET_ANDROID_SIGNING_*`. Un `key.properties` que la app ya tiene queda y firma.
3. *(propuesta)* «Subir firma a GitHub» pasa las cuatro a los secretos del repo con
   `gh secret set`, por la entrada.

## Consecuencias

- El APK que compila esta máquina lleva la misma firma que el del release.
- Quien lee `config.env` tiene la llave de subida, como ya tiene el token de GitHub y las
  credenciales del VPS. Con Play App Signing, una llave de subida perdida o filtrada se reemplaza
  pidiéndolo en Play Console; la llave que firma la app la guarda Google.
- `~/.banditore/firma/` deja de hacer falta en banditore.

## Descartado

- **Guardarla en QSettings, como una clave de la máquina:** es del repo, no de la máquina: cada
  app tiene su llave.
- **Una regla en canone sobre dónde se guarda:** canone dice cómo se reciben los valores, no dónde
  los guarda quien despliega.
- **Escribir `key.properties` en la app y dejarlo:** git lo ignora, pero quedaría una copia de las
  contraseñas fuera de `config.env`.
