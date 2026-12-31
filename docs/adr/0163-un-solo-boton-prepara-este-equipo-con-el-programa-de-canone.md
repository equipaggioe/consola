# ADR-0163 · Un solo botón prepara este equipo, con el programa de canone

- **Estado:** Aceptada. El desarrollador la confirmó el 2026-12-29. Se eligieron al construirlo *(propuesta)* los puntos 4 a 6. En NixOS, el punto 3 lo reemplaza el [ADR-0167](0167-en-nixos-preparar-este-equipo-agrega-herramientas-y-aplica-la-configuracion.md). Reemplaza a los ADR [0029](0029-entorno-a-nivel-usuario.md), [0114](0114-flutter-se-instala-en-una-carpeta-fija-con-la-version-de-stack.md) y [0155](0155-el-sdk-de-android-se-instala-con-un-boton.md), y saca `download` del [0089](0089-http-va-por-un-solo-manager-en-el-hilo-de-la-interfaz-y-reintenta.md).
- **Fecha:** 2026-12-29
- **Alcance:** desktop: `services/workstation.py`, `services/tasks/workstation.py`, `services/userenv.py`, `services/android.py`, `services/catalog.py`, `services/toolstatus.py`, `api/http.py`

## Contexto

Consola instalaba el SDK de Android y Flutter, y de otras ocho herramientas solo decía si estaban. Un VPS, un runner y la distro de pruebas se preparan con un programa de canone y un botón; este equipo, no. Nadie veía las versiones: Consola pedía un JDK «17 o superior», y canone, el 25.0.5.

## Decisión

1. «Preparar este equipo» instala todas las herramientas de este equipo. Ningún otro botón instala una: si falta, dice que se corra este.
2. Lo que se instala y su versión los tiene `setup.ps1` de canone (ADR-0346 de canone). Consola muestra lo que dice `status` y corre `install`.
3. Un solo botón con una casilla por herramienta: lo que falta o tiene otra versión sale marcado.
4. Lo que está bien sale deshabilitado: no hay nada que instalar.
5. «Instalar imagen de sistema» sigue aparte: no es una herramienta, sino el Android de cada emulador.
6. Las imágenes de sistema se leen con `android`, que reemplaza a `sdkmanager` en las herramientas 23.0 de canone.

## Consecuencias

- Salen `install_android_sdk`, `install_flutter_sdk`, `api/flutter.py`, `api/android_studio.py`, `http.download` y lo que escribía el entorno.
- Con unas herramientas de Android anteriores a la 23.0, los botones de emuladores piden correr este.
- Hace falta la copia de canone en `CANONE_DIR`: en un equipo nuevo se baja antes, a mano.
- En Linux no instala nada hasta que canone tenga su programa.

## Descartado

- **Un botón por herramienta.** Serían 15, y en un equipo nuevo hay que saber el orden: el JDK va antes que Android, y Node antes que pnpm.
- **Que cada acción instale lo que necesita.** Las versiones se separan sin que nadie lo vea.
