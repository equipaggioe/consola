# ADR-0140 · Consola pide las credenciales a la API de Equipaggio, con una clave de API

- **Estado:** Aceptada el 2026-12-25 por el desarrollador, que pidió una clave de API como las de
  Cloudflare o Stripe. Los puntos marcados *(propuesta)* se eligieron al construirlo.
- **Fecha:** 2026-12-25
- **Alcance:** `api/equipaggio.py`, `services/tasks/vps_setup.py`, `services/settings.py`. Reemplaza
  el punto 5 del [ADR-0139](0139-consola-pide-a-equipaggio-las-credenciales-que-el-da-y-renueva-todas-con-una-casilla.md). Usa la ruta del ADR-0039 de equipaggio

## Contexto

Consola entraba por SSH al VPS de Equipaggio con el `config.env` de su repo. Para pedir unas claves
necesitaba una copia de ese repo, su llave SSH y su contraseña de sudo, que abren todo el VPS.

## Decisión

1. Consola llama a `POST /api/credentials` de Equipaggio con `EQUIPAGGIO_API_KEY`.
2. *(propuesta)* Es una clave de este equipo (`scope='machine'`): vale para todos los repos.
3. *(propuesta)* La dirección de la API es una constante, `api/equipaggio.py`, como en la plantilla
   del servidor de canone.

## Consecuencias

- En otro equipo basta pegar una clave.
- La clave se guarda sin cifrar en `Consola.ini`, como los demás datos de este equipo, y sale en su
  exportación.
- Una petición que no contesta no se reintenta (ADR-0089). Si Equipaggio alcanzó a renovar, se corre
  otra vez con «Reemplazar».

## Descartado

- **Buscar el repo de Equipaggio entre las pestañas abiertas:** sigue usando el acceso al VPS.
- **Entrar con la passkey en el navegador:** no guarda ninguna credencial, pero pide un paso a mano
  en cada sesión, y ningún otro servicio que usa Consola se maneja así.
