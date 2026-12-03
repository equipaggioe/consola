# ADR-0102 · «Generar íconos» deja el ícono y el gráfico de funciones de la ficha de Google Play

- **Estado:** Aceptada el 2026-12-03 por el desarrollador: Consola genera el ícono de 512 y el
  gráfico de funciones de 1024×500 de la ficha de Google Play, y el gráfico muestra solo el logo y
  el nombre. Los puntos marcados *(propuesta)* se eligieron al construirlo, sin preguntar.
- **Fecha:** 2026-12-03
- **Alcance:** `services/icons.py` (`play_name`, `IconJob.play_name`, `plan`),
  `services/tasks/raster.py` (`feature_graphic`), `services/tasks/images.py::generate_icons`, la
  clave `SHOTS_DIST`; extiende el [ADR-0056](0056-cada-tecnologia-declara-donde-va-su-icono.md)

## Contexto

La ficha de Google Play pide, además de las capturas, un ícono de 512×512 y un gráfico de funciones
de 1024×500. «Revelar capturas» ya dejaba las capturas en `<SHOTS_DIST>/play/`, pero el ícono y el
gráfico había que hacerlos a mano: «Generar íconos» solo escribía los archivos que declara cada
app, como el PNG de 1024 de `flutter_launcher_icons`.

Las especificaciones de íconos de Google Play piden un PNG de 32 bits y 512×512 que llene su
cuadrado: Play le pone las esquinas redondeadas y la sombra, y deja ver su fondo por las partes
transparentes. El logo de banditore, `brand/logomark.svg`, es un cuadrado de esquinas
redondeadas y transparentes. El gráfico de funciones se rechaza con canal alfa.

## Decisión

1. «Generar íconos» deja, para cada app de Flutter marcada que tiene
   `android/app/src/main/AndroidManifest.xml`, `icon.png` de 512×512 y `feature-graphic.png` de
   1024×500 con el logo y el nombre de la app.
2. *(propuesta)* Los dos salen de la capa `maskable` (`BRAND_ICON_MASKABLE`), que llena su
   cuadrado, y una app con Android la pide aunque su `pubspec.yaml` no la nombre.
3. *(propuesta)* Van en `<SHOTS_DIST>/play/<app>/`, junto a las capturas de «Revelar capturas».
4. *(propuesta)* El nombre es el `android:label` del `<application>`, o el texto de
   `res/values/strings.xml` que nombra un `@string/`. Corta si no está.
5. *(propuesta)* El gráfico toma el color de la esquina de la capa, y el nombre, en negrita y con
   la fuente sans-serif del sistema, el color de su dibujo: el opaco más frecuente que se aleja del
   fondo. Corta si la esquina no es opaca o si la capa no tiene un dibujo que se distinga de su
   fondo. El PNG va sin canal alfa.

## Consecuencias

- Un repositorio con una app de Android declara `BRAND_ICON_MASKABLE` para correr «Generar
  íconos». banditore agrega `brand/maskable.svg`, su logo sin las esquinas redondeadas.
- La fuente es la del sistema: el mismo gráfico sale con otros bytes en otra máquina, y el log lo
  da por actualizado.
- `raster.py` necesita la `QGuiApplication` de Consola para el texto del gráfico, además de la
  imagen.

## Descartado

- **El ícono de la tienda desde el logo:** sus esquinas transparentes dejan ver el fondo de Play.
- **Una frase además del nombre:** el desarrollador eligió solo el logo y el nombre.
- **El color del gráfico desde `brand/tokens/`:** un rol elegido por Consola podría no ser el del
  logo, y el dibujo sobre él se perdería. La esquina de la capa es el fondo del logo.
- **Negro o blanco según el contraste cuando la capa no tiene dibujo:** sería un color fuera de
  los esquemas, que `tests/test_theme.py` no deja, y una capa así no sirve de logo.
- **Las dos imágenes en «Revelar capturas»:** ese botón sale de los crudos de la cámara, y estas
  dos salen del logo.
