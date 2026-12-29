# ADR-0162 · Los datos de Play salen de sus certificados al cargar las credenciales

- **Estado:** Aceptada el 2026-12-29 por el desarrollador: guardar los certificados, el ícono dentro del campo y el cálculo dentro de «Cargar credenciales». Los puntos marcados *(propuesta)* se eligieron al construirlo, sin preguntar.
- **Fecha:** 2026-12-29
- **Alcance:** desktop: `services/play.py`, `services/tasks/play.py`, `services/tasks/vps_setup.py`, `services/settings.py`, `services/fields.py`, `widgets/load_row.py`, `widgets/file_row.py`, `widgets/files_row.py`, `widgets/env_row.py`, `widgets/env_panel.py`, `theme.py`

## Contexto

`APP_ORIGINS`, `SMS_HASHES` y las huellas de `assetlinks.json` salen de los certificados con que Play firma cada app. Se calculaban a mano, y sin los certificados guardados había que volver a Play para repetirlo. Un archivo, como la llave de subida, había que pasarlo a base64 y pegarlo. Además, Guardar no escribía el grupo «Firma de Android» y borraba sus claves.

## Decisión

1. `PLAY_CERTIFICATES` guarda el zip de Play de cada app, con una fila por app en el formulario.
2. Una clave que es un archivo lo carga con un ícono dentro de su campo.
3. «Cargar credenciales» calcula los datos cada vez, sin una casilla: del mismo certificado sale siempre lo mismo, y así no se carga uno viejo.
4. Actualiza `assetlinks.json` solo si existe: lo tiene la landing de un repo cuyas apps usan passkey.
5. *(propuesta)* Una app sin certificados usa la llave de subida, que es la que la firma hasta que está en Play.
6. *(propuesta)* Supr quita el archivo de un campo.

## Consecuencias

- Una app nueva se agrega cargando su zip, sin calcular nada.
- «Cargar credenciales» puede cambiar un archivo del repo, y lo dice.
- `keytool`, del JDK, hace falta para leer la llave de subida.

## Descartado

- **Un botón que calcule los datos:** se puede olvidar, y los datos van al servidor con las credenciales.
- **Un botón al lado del campo:** la columna es angosta y ese campo quedaría más corto.
- **Calcularlos sin guardar los certificados:** habría que volver a Play para repetirlo.
