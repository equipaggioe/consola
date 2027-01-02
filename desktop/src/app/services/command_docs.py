"""Long descriptions of the commands.

For the right panel's section «Acción», which shows, in this order, the
`Capability`'s `description`, the `details` and the `steps` of here
(12_interfaz.md, §5, «Qué dice cada texto de una acción»). The
description is the one line the tooltip shows too: `details` never
repeats it, and says what it does not; it may be empty.

Only what the button does. The `steps` are the exact trail of the run,
in the real order: one operation per line and one line per branch the
code takes. They are not the panel's checkboxes, since one checkbox
abstracts several operations, but the plumbing: what is read from disk,
what goes over SSH, which binary runs and with which flags. Reading the
list from top to bottom has to be enough to tell whether a step is
missing, extra or out of order.

The text draws as plain text (`widgets/command_info_panel.py`), so it
carries no markup: no backticks or tags.
"""

from __future__ import annotations

from dataclasses import dataclass, field

from PySide6.QtCore import QCoreApplication

from app.services.host import HOST
from app.services.language import QT_TRANSLATE_NOOP


@dataclass(frozen=True)
class CommandDoc:
    """The long text of one command."""

    # what the description does not say: empty if nothing
    details: str = ""
    # what it runs, in order
    steps: list[str] = field(default_factory=list)


DOCS: dict[str, CommandDoc] = {
    # --- Run ---
    "backend": CommandDoc(
        details=QT_TRANSLATE_NOOP(
            "command_docs",
            "Publica su URL para el resto de la sesión. Con la base del VPS entra por un "
            "túnel SSH, que se cierra al detener la pestaña. Un repo de canone corre solo "
            "contra la base local: no ofrece la del VPS.",
        ),
        steps=[
            QT_TRANSLATE_NOOP(
                "command_docs",
                "Ubica el servidor elegido: la carpeta cuyo app/main.py o main.py crea "
                "FastAPI(, o que tiene alembic.ini y app/main.py. Toma el intérprete de "
                "su venv.",
            ),
            QT_TRANSLATE_NOOP(
                "command_docs", "Toma el puerto preferido, o el siguiente libre si está ocupado."
            ),
            QT_TRANSLATE_NOOP("command_docs", "Publica ese puerto en la sesión del repo."),
            QT_TRANSLATE_NOOP(
                "command_docs",
                "Arma la línea de uvicorn con el módulo donde se encontró la app "
                "(app.main:app o main:app), --host y --port, y le agrega --reload si "
                "está marcado.",
            ),
            QT_TRANSLATE_NOOP(
                "command_docs",
                "Busca certs/cert.pem y certs/key.pem en la carpeta del servidor; si los "
                "dos existen, agrega --ssl-certfile y --ssl-keyfile.",
            ),
            QT_TRANSLATE_NOOP(
                "command_docs",
                "Abre la base del ámbito: local arma la URL contra 127.0.0.1 y el puerto "
                "del Postgres local; remoto pregunta el puerto real al "
                "Postgres del VPS, abre el túnel SSH y arma la URL contra el extremo "
                "local del túnel.",
            ),
            QT_TRANSLATE_NOOP(
                "command_docs",
                "Anuncia como endpoint de la pestaña http://localhost:PUERTO, o https si "
                "hay certificados.",
            ),
            QT_TRANSLATE_NOOP(
                "command_docs",
                "Corre uvicorn desde la carpeta del servidor, con DATABASE_URL en el entorno.",
            ),
            QT_TRANSLATE_NOOP(
                "command_docs",
                "En un repo de canone, en vez de la base: corta si el ámbito no es local, "
                "escribe sus credenciales de desarrollo y corre uvicorn con "
                "CREDENTIALS_DIRECTORY y su .env.",
            ),
            QT_TRANSLATE_NOOP(
                "command_docs", "Al terminar, olvida el puerto publicado y cierra el túnel."
            ),
        ],
    ),
    "serve_vite": CommandDoc(
        details=QT_TRANSLATE_NOOP("command_docs", "Cada SPA marcada abre su propia pestaña."),
        steps=[
            QT_TRANSLATE_NOOP("command_docs", "Ubica la carpeta de la SPA elegida."),
            QT_TRANSLATE_NOOP(
                "command_docs", "Toma el puerto preferido, o el siguiente libre si está ocupado."
            ),
            QT_TRANSLATE_NOOP(
                "command_docs",
                "Espera hasta 90 segundos el endpoint del backend de esta sesión, y "
                "sigue igual si no aparece.",
            ),
            QT_TRANSLATE_NOOP(
                "command_docs",
                "Anuncia http://localhost:PUERTO como endpoint de la pestaña, con /web/ o "
                "/panel/ si la SPA es la web o el panel.",
            ),
            QT_TRANSLATE_NOOP(
                "command_docs",
                "Corre pnpm run dev con --port desde la carpeta de la SPA, con "
                "VITE_SERVER_URL puesto en la URL del backend cuando la hay.",
            ),
        ],
    ),
    "run_mobile": CommandDoc(
        details=QT_TRANSLATE_NOOP(
            "command_docs",
            "El framework, Flutter o Flet, sale de la carpeta de la app.",
        ),
        steps=[
            QT_TRANSLATE_NOOP("command_docs", "Ubica la app móvil elegida."),
            QT_TRANSLATE_NOOP("command_docs", "Detecta si es Flutter o Flet por su manifiesto."),
            QT_TRANSLATE_NOOP(
                "command_docs",
                "Elige el emulador, en este orden: el indicado a mano, el que lanzó la "
                "pestaña Emulador de esta sesión, y el primero que conteste por adb.",
            ),
            QT_TRANSLATE_NOOP("command_docs", "Corta si no hay ningún emulador vivo."),
            QT_TRANSLATE_NOOP(
                "command_docs",
                "Resuelve la URL de la API: API_URL de la configuración, o el endpoint "
                "del backend de esta sesión esperándolo hasta 90 segundos.",
            ),
            QT_TRANSLATE_NOOP(
                "command_docs",
                "Si es Flutter, corre flutter run -d SERIAL con "
                "--dart-define=API_BASE_URL desde la carpeta de la app.",
            ),
            QT_TRANSLATE_NOOP(
                "command_docs",
                "Si es Flet, corre flet run --android desde esa carpeta, con "
                "API_BASE_URL en el entorno.",
            ),
        ],
    ),
    "run_python": CommandDoc(
        details=QT_TRANSLATE_NOOP(
            "command_docs",
            "Cada app marcada abre su propia pestaña. Con «Relanzar al detectar "
            "cambios», se reinicia cuando cambian sus fuentes.",
        ),
        steps=[
            QT_TRANSLATE_NOOP(
                "command_docs",
                "Ubica la app elegida y su punto de entrada: src/main.py, y si no main.py.",
            ),
            QT_TRANSLATE_NOOP(
                "command_docs",
                "Toma el intérprete del venv de la app; si no tiene, el del venv de la "
                "raíz del repo; si tampoco, el Python del PATH.",
            ),
            QT_TRANSLATE_NOOP(
                "command_docs",
                "Espera hasta 90 segundos el endpoint del backend y, si aparece, lo pone "
                "en SERVER_URL; si no, sigue sin él.",
            ),
            QT_TRANSLATE_NOOP(
                "command_docs",
                "Agrega TERMINAL_DEV_AUTO_LOGIN al entorno si la casilla de auto-login "
                "está marcada.",
            ),
            QT_TRANSLATE_NOOP(
                "command_docs",
                'Sin la casilla "Relanzar al detectar cambios": corre python main.py una '
                "sola vez, desde la carpeta del punto de entrada.",
            ),
            QT_TRANSLATE_NOOP(
                "command_docs",
                "Con ella (el default): corre python main.py y, en paralelo, compara "
                "cada medio segundo las fechas de modificación de los .py y .qss de esa "
                "carpeta, sin venv ni artefactos.",
            ),
            QT_TRANSLATE_NOOP(
                "command_docs", "Si algún fuente cambió, mata el proceso y su árbol y lo relanza."
            ),
            QT_TRANSLATE_NOOP(
                "command_docs", "Si el proceso termina solo, informa el código de salida y cierra."
            ),
        ],
    ),
    "dev_env": CommandDoc(
        details=QT_TRANSLATE_NOOP(
            "command_docs",
            "Cada uno corre con los parámetros que su propio botón tiene guardados para "
            "este repo. El backend corre siempre: los demás esperan su endpoint.",
        ),
        steps=[
            QT_TRANSLATE_NOOP(
                "command_docs",
                "Recorre los pasos marcados y busca cada uno como capacidad del catálogo.",
            ),
            QT_TRANSLATE_NOOP("command_docs", "Lanza Backend en su propia pestaña."),
            QT_TRANSLATE_NOOP(
                "command_docs", "Lanza SPA Vite en la suya, sin esperar al anterior."
            ),
            QT_TRANSLATE_NOOP(
                "command_docs", "Lanza App Python en la suya, sin esperar al anterior."
            ),
            QT_TRANSLATE_NOOP("command_docs", "Informa en la consola cuáles quedaron lanzados."),
        ],
    ),
    # --- Build ---
    "build_flutter": CommandDoc(
        details=QT_TRANSLATE_NOOP(
            "command_docs",
            "Las plataformas posibles son APK, AAB, web, escritorio e iOS.",
        ),
        steps=[
            QT_TRANSLATE_NOOP("command_docs", "Ubica la app elegida."),
            QT_TRANSLATE_NOOP(
                "command_docs",
                "Detecta si la app es Flutter o Flet y lee API_URL de la configuración.",
            ),
            QT_TRANSLATE_NOOP(
                "command_docs",
                "Por cada plataforma corre flutter build <plataforma> --release, o flet "
                "build <plataforma>, con --dart-define=API_BASE_URL.",
            ),
            QT_TRANSLATE_NOOP(
                "command_docs",
                "En APK y AAB, con UPLOAD_KEYSTORE en config.env, firma con la llave de "
                "subida: Flutter con un android/key.properties que escribe solo para el build, "
                "salvo que la app ya tenga uno, y Flet con sus variables "
                "FLET_ANDROID_SIGNING_*.",
            ),
            QT_TRANSLATE_NOOP(
                "command_docs",
                "Busca el build donde lo deja el framework y, si BUILD_OUT_<PLATAFORMA> "
                "tiene una carpeta, lo copia ahí.",
            ),
        ],
    ),
    "build_vite": CommandDoc(
        details=QT_TRANSLATE_NOOP("command_docs", "Las recorre de a una, en un solo log."),
        steps=[
            QT_TRANSLATE_NOOP("command_docs", "Ubica la carpeta de la primera SPA marcada."),
            QT_TRANSLATE_NOOP("command_docs", "Corre pnpm install en la carpeta de la SPA."),
            QT_TRANSLATE_NOOP("command_docs", "Corre pnpm run build."),
            QT_TRANSLATE_NOOP("command_docs", "Busca la salida en dist/ o en build/."),
            QT_TRANSLATE_NOOP(
                "command_docs", "Vuelve al primer paso con la siguiente SPA marcada."
            ),
        ],
    ),
    # --- Images ---
    "build_tailored": CommandDoc(
        details=QT_TRANSLATE_NOOP(
            "command_docs",
            "Usa el workflow <pieza>-build.yml del repo. Las funciones son las de "
            "<pieza>/funciones.toml.",
        ),
        steps=[
            QT_TRANSLATE_NOOP(
                "command_docs",
                "Lee <pieza>/funciones.toml del disco y, con git show, el de la versión elegida.",
            ),
            QT_TRANSLATE_NOOP(
                "command_docs",
                "Arma las opciones: una por función que la versión ofrece en el sistema, "
                "true o false si es una casilla y el texto escrito si es un campo. Avisa de "
                "lo elegido que el catálogo del disco ofrece en el sistema y la versión no.",
            ),
            QT_TRANSLATE_NOOP(
                "command_docs",
                "Lista con gh run list las corridas de <pieza>-build.yml y la dispara con gh "
                "workflow run -f ref=<tag> -f system=<sistema> -f options=<JSON>.",
            ),
            QT_TRANSLATE_NOOP(
                "command_docs",
                "Espera la corrida nueva y la sigue con gh run view hasta que termina; si falla, "
                "muestra los pasos fallidos y corta.",
            ),
            QT_TRANSLATE_NOOP(
                "command_docs",
                "Baja el artefacto <pieza>-<sistema> con gh run download y deja su archivo en "
                "la carpeta de salida con el nombre elegido, o el del repo.",
            ),
            QT_TRANSLATE_NOOP(
                "command_docs",
                "Dice el código que muestra «Acerca de»: la suma, en hexadecimal, de los "
                "números de las funciones que quedaron fuera.",
            ),
        ],
    ),
    "read_tailored": CommandDoc(
        details=QT_TRANSLATE_NOOP(
            "command_docs",
            "«Acerca de» muestra <versión>+<código>, como 0.1.11+02: se elige v0.1.11 y se "
            "escribe 02.",
        ),
        steps=[
            QT_TRANSLATE_NOOP(
                "command_docs",
                "Lee con git show el <pieza>/funciones.toml de la versión elegida.",
            ),
            QT_TRANSLATE_NOOP(
                "command_docs",
                "Separa el código, que es hexadecimal, en los números de las funciones que "
                "quedaron fuera. Si no sale de las de esa versión, corta.",
            ),
            QT_TRANSLATE_NOOP(
                "command_docs",
                "Dice qué funciones lleva y cuáles no. El valor de un campo, como «Sitio fijo», "
                "no está en el código.",
            ),
        ],
    ),
    "generate_icons": CommandDoc(
        details=QT_TRANSLATE_NOOP(
            "command_docs",
            "El logo es BRAND_ICON. Agrega la capa frontal de Android y la maskable de "
            "PWA donde la app las pida. Se ofrecen las apps que declaran dónde va su "
            "ícono: Flutter con sección flutter_launcher_icons, Flet con "
            'src/assets/icon.png, y SPA con un <link rel="icon"> o "apple-touch-icon", o '
            'con un <link rel="manifest"> a su manifest. Una app de Flutter con Android '
            "recibe además el ícono y el gráfico de funciones de su ficha de Google Play.",
        ),
        steps=[
            QT_TRANSLATE_NOOP(
                "command_docs",
                "Corta si BRAND_ICON, o una capa escrita (BRAND_ICON_FOREGROUND, "
                "BRAND_ICON_MASKABLE), no es un SVG que exista.",
            ),
            QT_TRANSLATE_NOOP(
                "command_docs",
                "Por cada app marcada, antes de escribir nada, junta sus archivos de "
                "ícono. Flutter: las rutas image_path y adaptive_icon_foreground del "
                "pubspec.yaml; corta si falta el paquete en dev_dependencies, si no "
                "declara image_path o si pide otra imagen. Flet: src/assets/icon.png. "
                "SPA: el <link> del +layout.svelte cuando importa de $lib/, los de "
                "app.html e index.html resueltos en static/ o public/, y los íconos del "
                'manifest que enlaza <link rel="manifest">, leído como JSON. Corta si el '
                "plugin de PWA genera el manifest desde vite.config (le falta manifest: "
                "false).",
            ),
            QT_TRANSLATE_NOOP(
                "command_docs",
                'Un PNG sin sizes="NxN", o no cuadrado, corta. Un ícono del manifest con '
                "purpose maskable lleva la capa maskable; uno que es any y maskable a la "
                "vez corta.",
            ),
            QT_TRANSLATE_NOOP(
                "command_docs",
                "Corta si la app pide una capa que no está configurada, y abre la "
                "configuración en esa clave.",
            ),
            QT_TRANSLATE_NOOP(
                "command_docs",
                "Escribe cada archivo según su extensión: .svg copia la capa tal cual; "
                ".png la rasteriza con Qt al lado declarado (1024 en Flutter y Flet); "
                ".ico la rasteriza con los lados de 16 a 256. Corta si el SVG no es "
                "cuadrado.",
            ),
            QT_TRANSLATE_NOOP(
                "command_docs",
                "Escribe cada archivo solo si cambió, y dice si es nuevo, actualizado o "
                "sin cambios.",
            ),
            QT_TRANSLATE_NOOP(
                "command_docs",
                "Flutter: corre dart run flutter_launcher_icons desde la carpeta de la "
                "app, que reparte el ícono en cada plataforma.",
            ),
            QT_TRANSLATE_NOOP(
                "command_docs",
                "Una app de Flutter con android/app/src/main/AndroidManifest.xml pide la "
                "capa maskable, y en SHOTS_DIST/play/<app>/ deja icon.png, de 512 px, y "
                "feature-graphic.png, de 1024×500: el logo y el nombre de android:label "
                "sobre el color de la esquina de la capa, sin canal alfa.",
            ),
        ],
    ),
    "upload_signing": CommandDoc(
        details=QT_TRANSLATE_NOOP(
            "command_docs",
            "La toma de config.env y la guarda en los secretos UPLOAD_KEYSTORE, "
            "UPLOAD_STORE_PASSWORD, UPLOAD_KEY_ALIAS y UPLOAD_KEY_PASSWORD del repo.",
        ),
        steps=[
            QT_TRANSLATE_NOOP(
                "command_docs",
                "Corta si falta alguna de las cuatro claves en config.env, y abre la "
                "configuración en ellas.",
            ),
            QT_TRANSLATE_NOOP(
                "command_docs",
                "Corre gh secret set con cada una, contra el repo de origin, y le pasa el valor "
                "por la entrada: el log no lo muestra.",
            ),
        ],
    ),
    "upload_token": CommandDoc(
        details=QT_TRANSLATE_NOOP(
            "command_docs",
            "Pasa GITHUB_TOKEN de config.env al secreto EQUIPAGGIO_TOKEN del repo, que "
            "leen ci.yml y release.yml.",
        ),
        steps=[
            QT_TRANSLATE_NOOP(
                "command_docs",
                "Corta si ningún workflow de .github/workflows/ lee secrets.EQUIPAGGIO_TOKEN.",
            ),
            QT_TRANSLATE_NOOP(
                "command_docs",
                "Corta si falta GITHUB_TOKEN en config.env, y abre la configuración en él.",
            ),
            QT_TRANSLATE_NOOP(
                "command_docs",
                "Corre gh secret set EQUIPAGGIO_TOKEN contra el repo de origin, y le pasa el "
                "valor por la entrada: el log no lo muestra.",
            ),
        ],
    ),
    "shoot_screens": CommandDoc(
        details=QT_TRANSLATE_NOOP(
            "command_docs",
            "La cámara es el script de SHOTS_CMD. Corre con las apps, temas e idiomas "
            "marcados, y al final comprueba que haya una captura por cada combinación.",
        ),
        steps=[
            QT_TRANSLATE_NOOP(
                "command_docs", "Ubica cada app marcada entre las SPA y las apps móviles del repo."
            ),
            QT_TRANSLATE_NOOP(
                "command_docs",
                "Si hay una app móvil marcada y no se eligió emulador, corta antes de empezar.",
            ),
            QT_TRANSLATE_NOOP(
                "command_docs",
                "Borra de SHOTS_RAW las capturas de las combinaciones que se van a "
                "volver a sacar.",
            ),
            QT_TRANSLATE_NOOP(
                "command_docs",
                "Si hay una app móvil: usa el AVD elegido si ya está encendido; si no, "
                "lo enciende y espera a que termine de arrancar.",
            ),
            QT_TRANSLATE_NOOP(
                "command_docs",
                "Levanta el servidor de ejemplo del repo, como «Servidor de ejemplo», y lo borra "
                "al terminar.",
            ),
            QT_TRANSLATE_NOOP(
                "command_docs",
                "Corre SHOTS_CMD desde la raíz del repo, agregándole --apps, --themes, "
                "--languages, --output, --kit con la ruta del kit de la cámara y, con "
                "app móvil, --device. Con app móvil, el adb del SDK va primero en el "
                "PATH de la cámara.",
            ),
            QT_TRANSLATE_NOOP("command_docs", "Si encendió el emulador, lo apaga por adb."),
            QT_TRANSLATE_NOOP(
                "command_docs",
                "Lee SHOTS_RAW y corta si un archivo no se llama "
                "<pantalla>.<tema>.<idioma>.png o si falta alguna combinación.",
            ),
        ],
    ),
    "render_shots": CommandDoc(
        details=QT_TRANSLATE_NOOP(
            "command_docs",
            "Lee las capturas de SHOTS_RAW y deja un manifiesto por destino.",
        ),
        steps=[
            QT_TRANSLATE_NOOP(
                "command_docs",
                "Corta si algún destino marcado no tiene preset en "
                "assets/shots_presets.json, si ninguna captura es de un tipo que le "
                "sirva, o si una captura no cumple sus reglas (Play) o no cabe en "
                "ninguna de sus medidas sin recortar de más (App Store). Lo revisa para "
                "todos los destinos antes de convertir nada.",
            ),
            QT_TRANSLATE_NOOP(
                "command_docs",
                "Lee SHOTS_RAW y corta ante una carpeta que no es una app del repo o un "
                "archivo con otro nombre.",
            ),
            QT_TRANSLATE_NOOP(
                "command_docs",
                "Landing: por cada captura, la achica al ancho tope de su tipo de app "
                "(nunca la agranda) y la guarda como .webp en SHOTS_PUBLISH, con el "
                "mismo nombre.",
            ),
            QT_TRANSLATE_NOOP(
                "command_docs",
                "Play y Manual: PNG a resolución nativa, sin canal alfa, en SHOTS_DIST.",
            ),
            QT_TRANSLATE_NOOP(
                "command_docs",
                "App Store, Open Graph y Redes sociales: escala hasta cubrir la medida "
                "exacta del preset y recorta del centro, en SHOTS_DIST.",
            ),
            QT_TRANSLATE_NOOP("command_docs", "Press kit: los crudos sin comprimir en un ZIP."),
            QT_TRANSLATE_NOOP(
                "command_docs",
                "Escribe un screenshots.json por destino con el hash de cada archivo, y "
                "dice qué archivos cambiaron, cuáles son nuevos y cuáles ya no están "
                "respecto de la corrida anterior.",
            ),
        ],
    ),
    "screenshots": CommandDoc(
        details=QT_TRANSLATE_NOOP(
            "command_docs",
            "Es «Sacar capturas» seguido de «Revelar capturas», en un solo log.",
        ),
        steps=[
            QT_TRANSLATE_NOOP(
                "command_docs",
                "Si Sacar capturas está marcado, corre la cámara del repo como el botón "
                "Sacar capturas.",
            ),
            QT_TRANSLATE_NOOP(
                "command_docs",
                "Si Revelar capturas está marcado, convierte lo que haya en SHOTS_RAW "
                "como el botón Revelar capturas.",
            ),
        ],
    ),
    # --- Emulators ---
    "install_system_image": CommandDoc(
        steps=[
            QT_TRANSLATE_NOOP(
                "command_docs",
                "Resuelve el SDK de Android por ANDROID_SDK_ROOT, ANDROID_HOME o las "
                "rutas habituales.",
            ),
            QT_TRANSLATE_NOOP(
                "command_docs",
                "Lee del id del paquete la API, la variante y la arquitectura, y las informa.",
            ),
            QT_TRANSLATE_NOOP(
                "command_docs",
                "Consulta android sdk list y termina si la máquina ya está.",
            ),
            QT_TRANSLATE_NOOP(
                "command_docs",
                "Corre android sdk install con el paquete y sigue su salida hasta el final.",
            ),
            QT_TRANSLATE_NOOP("command_docs", "Olvida la caché de imágenes instaladas."),
        ],
    ),
    "create_avd": CommandDoc(
        details=QT_TRANSLATE_NOOP("command_docs", "Usa una imagen de sistema ya instalada."),
        steps=[
            QT_TRANSLATE_NOOP("command_docs", "Resuelve el SDK de Android."),
            QT_TRANSLATE_NOOP(
                "command_docs",
                "Pregunta el nombre del AVD, mostrando el derivado del dispositivo y la "
                "API; vacío usa ese derivado, saneado a lo que acepta avdmanager.",
            ),
            QT_TRANSLATE_NOOP(
                "command_docs", "Si ya existe un AVD con ese nombre, salta la creación."
            ),
            QT_TRANSLATE_NOOP(
                "command_docs",
                "Comprueba que la máquina virtual elegida esté instalada y corta si no lo está.",
            ),
            QT_TRANSLATE_NOOP(
                "command_docs",
                "Corre avdmanager create avd con el nombre, el paquete de la imagen y el "
                "perfil del dispositivo.",
            ),
            QT_TRANSLATE_NOOP("command_docs", "Escribe hw.keyboard=yes en el config.ini del AVD."),
            QT_TRANSLATE_NOOP("command_docs", "Olvida la caché de AVD."),
        ],
    ),
    "launch_emulator": CommandDoc(
        steps=[
            QT_TRANSLATE_NOOP(
                "command_docs",
                "Resuelve el SDK y comprueba que el AVD exista en emulator -list-avds.",
            ),
            QT_TRANSLATE_NOOP(
                "command_docs",
                "Corre emulator -accel-check, salvo con -no-accel o -accel off. Sin "
                "aceleración por hardware, con «Activar aceleración si falta» la activa "
                "como administrador o root y pide reiniciar o volver a iniciar sesión; "
                "sin ella, corta diciendo qué activar.",
            ),
            QT_TRANSLATE_NOOP(
                "command_docs",
                "Consulta los emuladores vivos; si ese mismo AVD ya corre, marca esta "
                "copia como -read-only.",
            ),
            QT_TRANSLATE_NOOP(
                "command_docs",
                "Arma la lista de flags: los de siempre (-no-boot-anim, -netdelay none, "
                "-netspeed full), los de las casillas marcadas, el -gpu elegido y el "
                "campo libre partido en tokens.",
            ),
            QT_TRANSLATE_NOOP(
                "command_docs", "Toma un puerto libre y arma con él el serial (emulator-5554)."
            ),
            QT_TRANSLATE_NOOP("command_docs", "Publica ese serial en la sesión del equipo."),
            QT_TRANSLATE_NOOP(
                "command_docs", "Engancha el cierre de la pestaña a adb emu kill sobre ese serial."
            ),
            QT_TRANSLATE_NOOP(
                "command_docs",
                "Corre emulator -avd con ese puerto y esos flags, más -read-only y "
                "-wipe-data si corresponden, en su propio grupo, con la salida en "
                "emulators/emulator-<puerto>.log de los datos de Consola, y sigue ese "
                "archivo.",
            ),
            QT_TRANSLATE_NOOP(
                "command_docs",
                "Con «Seguir abierto al cerrar Consola», cerrar Consola no le pide que se cierre.",
            ),
            QT_TRANSLATE_NOOP("command_docs", "Al cerrarse, olvida el serial publicado."),
        ],
    ),
    "view_emulator_log": CommandDoc(
        steps=[
            QT_TRANSLATE_NOOP(
                "command_docs",
                "Lee emulators/<AVD>/emulator-<puerto>.log de los datos de Consola, de principio "
                "a fin.",
            ),
            QT_TRANSLATE_NOOP(
                "command_docs",
                "Cada dos segundos pregunta a adb si ese emulador sigue vivo; si no, termina.",
            ),
        ],
    ),
    "purge_emulators": CommandDoc(
        details=QT_TRANSLATE_NOOP("command_docs", "En simulacro los lista con su tamaño."),
        steps=[
            QT_TRANSLATE_NOOP("command_docs", "Resuelve el SDK y termina si no hay nada marcado."),
            QT_TRANSLATE_NOOP(
                "command_docs",
                "Mide la carpeta .avd de cada AVD marcado y lo lista con su tamaño.",
            ),
            QT_TRANSLATE_NOOP(
                "command_docs", "Lista las máquinas marcadas con su etiqueta legible."
            ),
            QT_TRANSLATE_NOOP("command_docs", "En modo simulacro, termina."),
            QT_TRANSLATE_NOOP("command_docs", "Pide escribir BORRAR y cancela si no coincide."),
            QT_TRANSLATE_NOOP(
                "command_docs",
                "Corre avdmanager delete avd por cada AVD marcado y borra sus logs.",
            ),
            QT_TRANSLATE_NOOP(
                "command_docs", "Corre android sdk remove por cada máquina marcada."
            ),
            QT_TRANSLATE_NOOP(
                "command_docs", "Olvida las cachés de AVD y de imágenes instaladas."
            ),
        ],
    ),
    # --- Deployment and VPS ---
    "ssh_login": CommandDoc(
        steps=[
            QT_TRANSLATE_NOOP(
                "command_docs",
                "Resuelve el destino VPS_USER en VPS_IP y la identidad VPS_KEY_NAME de ~/.ssh.",
            ),
            QT_TRANSLATE_NOOP(
                "command_docs",
                "Arma la línea de ssh con esa identidad y sus opciones de conexión.",
            ),
            QT_TRANSLATE_NOOP(
                "command_docs", "La lanza en una terminal externa y devuelve el control."
            ),
        ],
    ),
    "health_check": CommandDoc(
        details=QT_TRANSLATE_NOOP("command_docs", "Falla si GET /api/health no responde 204."),
        steps=[
            QT_TRANSLATE_NOOP(
                "command_docs",
                "Entra por la cuenta que administra o por root, y corta si no entra.",
            ),
            QT_TRANSLATE_NOOP(
                "command_docs", "Corre systemctl cat y systemctl is-active del servicio."
            ),
            QT_TRANSLATE_NOOP("command_docs", "Pide GET /api/health al 8000, por loopback."),
            QT_TRANSLATE_NOOP(
                "command_docs",
                "Corre uptime -p, uptime para la carga, df -h de la raíz y free -h.",
            ),
            QT_TRANSLATE_NOOP(
                "command_docs",
                "Lee con journalctl y sudo -S los 10 últimos errores del servidor en 7 días, por "
                "su prioridad o por lo que dice su texto.",
            ),
            QT_TRANSLATE_NOOP("command_docs", "Vuelca cada dato en la consola con su nombre."),
        ],
    ),
    "view_events": CommandDoc(
        details=QT_TRANSLATE_NOOP(
            "command_docs",
            "Es lo que el servidor dice que hay que vigilar.",
        ),
        steps=[
            QT_TRANSLATE_NOOP("command_docs", "Lee HEALTH_TOKEN de la configuración."),
            QT_TRANSLATE_NOOP(
                "command_docs",
                "Pide GET /api/health/events al 8000 por loopback, con el token por stdin.",
            ),
            QT_TRANSLATE_NOOP("command_docs", "Corta si no responde 200."),
            QT_TRANSLATE_NOOP("command_docs", "Vuelca cada dato en la consola con su nombre."),
        ],
    ),
    "run_command": CommandDoc(
        steps=[
            QT_TRANSLATE_NOOP("command_docs", "Corta si el campo del comando está vacío."),
            QT_TRANSLATE_NOOP("command_docs", "Resuelve el destino SSH del repo."),
            QT_TRANSLATE_NOOP("command_docs", "Manda el comando tal cual por SSH."),
            QT_TRANSLATE_NOOP(
                "command_docs", "Vuelca su salida en la consola a medida que llega."
            ),
        ],
    ),
    "revoke_ssh": CommandDoc(
        details=QT_TRANSLATE_NOOP(
            "command_docs",
            "Cada lado es un paso: desmarcar el local sirve para quitar el acceso de una "
            "máquina que ya no está a mano.",
        ),
        steps=[
            QT_TRANSLATE_NOOP(
                "command_docs",
                "Lee VPS_KEY_NAME y ubica el par en ~/.ssh; corta si falta la privada.",
            ),
            QT_TRANSLATE_NOOP("command_docs", "Deriva la clave pública y la muestra recortada."),
            QT_TRANSLATE_NOOP(
                "command_docs",
                "Reescribe ~/.ssh/authorized_keys del VPS sin esa línea exacta, pasando "
                "por un temporal que después reemplaza al original. Corta si no entra, "
                "si la línea no está o si es la última.",
            ),
            QT_TRANSLATE_NOOP(
                "command_docs",
                "Borra la clave privada local y su .pub, solo si lo anterior salió bien.",
            ),
        ],
    ),
    "clean_vps": CommandDoc(
        details=QT_TRANSLATE_NOOP(
            "command_docs",
            "Usa uninstall.py de canone. El nivel elige hasta dónde: la base, la app o "
            "la máquina, y cada uno incluye al anterior. En simulacro solo lo lista.",
        ),
        steps=[
            QT_TRANSLATE_NOOP(
                "command_docs",
                "Entra por la cuenta que administra, con sudo, y sube plantilla/infra/ de canone.",
            ),
            QT_TRANSLATE_NOOP(
                "command_docs",
                "La base: detiene el servidor y sus timers, y borra la base, sus roles, "
                "sus credenciales, su línea de pg_hba y los archivos de los usuarios.",
            ),
            QT_TRANSLATE_NOOP(
                "command_docs",
                "La app: además, cada unidad, sitio, credencial, cuenta y carpeta de la app.",
            ),
            QT_TRANSLATE_NOOP(
                "command_docs",
                "La máquina: además el swap, uv, el túnel del journal y los archivos que "
                "install.py escribe para toda la máquina. Los paquetes quedan: dejarlo "
                "como lo entrega el proveedor es reinstalarlo desde su panel.",
            ),
            QT_TRANSLATE_NOOP(
                "command_docs",
                "Ningún nivel toca la cuenta que administra, sus llaves ni el sshd, y "
                "root sigue bloqueado. En simulacro solo lista lo que haría.",
            ),
        ],
    ),
    # --- Deployment ---
    "publish_release": CommandDoc(
        details=QT_TRANSLATE_NOOP(
            "command_docs",
            "El tag sube la versión de los manifiestos y la commitea antes de etiquetar. "
            "La firma del .sha256 se hace en este equipo, y el despliegue, con "
            "deploy.py de canone. Sin «Crear tag», firma y despliega el último release: "
            "retoma una publicación cortada después del CI.",
        ),
        steps=[
            QT_TRANSLATE_NOOP(
                "command_docs",
                "Corta si hay cambios sin commitear, salvo con «Ignorar cambios sin "
                "commitear», que solo avisa; si la rama no tiene rama en origin; y si "
                "tiene commits que origin no tiene, salvo con «Ignorar commits sin "
                "empujar», que solo avisa y los sube con el tag.",
            ),
            QT_TRANSLATE_NOOP(
                "command_docs",
                "Lee con git ls-remote los tags v* de origin y sube el más alto según el "
                "eje: major, minor o patch. Sin ninguno, sube desde v0.0.0.",
            ),
            QT_TRANSLATE_NOOP("command_docs", "Crea el tag anotado y lo empuja a origin."),
            QT_TRANSLATE_NOOP(
                "command_docs",
                "Busca con gh run list la corrida de release.yml del tag, cada 5 "
                "segundos durante un minuto.",
            ),
            QT_TRANSLATE_NOOP(
                "command_docs",
                "Pregunta con gh run view su estado cada 15 segundos hasta que termina. "
                "Si no termina bien, muestra el log de los pasos que fallaron y corta.",
            ),
            QT_TRANSLATE_NOOP(
                "command_docs", "Sin «Crear tag», toma el último release publicado de GitHub."
            ),
            QT_TRANSLATE_NOOP(
                "command_docs",
                "Lee con gh release view los archivos del release. Si ya tiene "
                "<app>-<tag>.sha256.sig hecha con VPS_KEY_NAME, no lo vuelve a firmar; "
                "si la hizo otra llave, lo firma de nuevo y reemplaza la firma; sin "
                ".sha256, corta.",
            ),
            QT_TRANSLATE_NOOP(
                "command_docs", "Baja el .sha256 con gh release download a una carpeta temporal."
            ),
            QT_TRANSLATE_NOOP(
                "command_docs",
                "Lo firma con ssh-keygen -Y sign -n deploy y la llave VPS_KEY_NAME.",
            ),
            QT_TRANSLATE_NOOP("command_docs", "Sube la firma con gh release upload --clobber."),
            QT_TRANSLATE_NOOP(
                "command_docs", "Corre los pasos de «Desplegar versión» con ese tag."
            ),
        ],
    ),
    "deploy_version": CommandDoc(
        details=QT_TRANSLATE_NOOP("command_docs", "Usa deploy.py de canone."),
        steps=[
            QT_TRANSLATE_NOOP(
                "command_docs",
                "Lista con gh api los releases del repo que tienen su <app>-<tag>.sha256.sig.",
            ),
            QT_TRANSLATE_NOOP(
                "command_docs",
                "Entra como VPS_USER, con la contraseña de sudo de SUDO_PASSWORD o "
                "pedida una vez por sesión. Corta si la cuenta todavía no existe.",
            ),
            QT_TRANSLATE_NOOP(
                "command_docs",
                "Baja la firma del release y lee /etc/<app>/allowed_signers del VPS. "
                "Si la llave que firmó no está, corta y dice si se agrega con "
                "«Instalar infraestructura» o se firma de nuevo.",
            ),
            QT_TRANSLATE_NOOP(
                "command_docs",
                "Corre sudo /usr/local/sbin/<app>-deploy <tag>, que baja el release, "
                "comprueba la firma, migra, cambia current y espera la salud; si no "
                "responde y no hubo migraciones, vuelve a la anterior.",
            ),
        ],
    ),
    "systemd_action": CommandDoc(
        details=QT_TRANSLATE_NOOP(
            "command_docs",
            "Las unidades son las que instaló canone, Caddy y coturn.",
        ),
        steps=[
            QT_TRANSLATE_NOOP(
                "command_docs",
                "Corta si se pide arrancar o reiniciar el respaldo: lo pide la receptora.",
            ),
            QT_TRANSLATE_NOOP(
                "command_docs", "Traduce el servicio elegido al nombre real de la unidad."
            ),
            QT_TRANSLATE_NOOP(
                "command_docs",
                "Comprueba con systemctl cat que la unidad exista y corta si no está.",
            ),
            QT_TRANSLATE_NOOP(
                "command_docs",
                "Corre por SSH sudo -S systemctl ACCIÓN UNIDAD, con la contraseña de la "
                "cuenta por stdin; daemon-reload va sin unidad.",
            ),
            QT_TRANSLATE_NOOP("command_docs", "Vuelca la salida en la consola."),
        ],
    ),
    "view_logs": CommandDoc(
        steps=[
            QT_TRANSLATE_NOOP(
                "command_docs", "Le pregunta al VPS qué servicios tiene, y comprueba sudo."
            ),
            QT_TRANSLATE_NOOP(
                "command_docs",
                "Corre por SSH journalctl con el servicio y el período elegidos, con sudo -S y "
                "la contraseña de la cuenta por stdin, y se queda con las 2000 líneas más "
                "nuevas del nivel elegido.",
            ),
            QT_TRANSLATE_NOOP(
                "command_docs",
                "Las muestra en la sección Registro y, en vivo, las que llegan después. Cambiar "
                "el servicio, el nivel o el período en su cabecera vuelve a consultar.",
            ),
        ],
    ),
    # --- VPS -------------------------------------------------------
    "bootstrap_vps": CommandDoc(
        details=QT_TRANSLATE_NOOP(
            "command_docs",
            "Instala paquetes y uv, crea el swap, corre install.py con los datos del "
            "repo, carga las credenciales y despliega el último release.",
        ),
        steps=[
            QT_TRANSLATE_NOOP(
                "command_docs", "Si está marcado, borra del known_hosts la huella vieja del VPS."
            ),
            QT_TRANSLATE_NOOP(
                "command_docs",
                "Crea la llave VPS_KEY_NAME en ~/.ssh si falta. Si no entra al VPS, "
                "entra una vez como root con su contraseña (ROOT_PASSWORD, o la pide), "
                "sube authorize.py de canone y lo corre, que la agrega a su "
                "authorized_keys.",
            ),
            QT_TRANSLATE_NOOP("command_docs", "Corre los pasos de «Instalar paquetes base»."),
            QT_TRANSLATE_NOOP(
                "command_docs",
                "Si el swap no llega a la memoria, crea /swapfile con lo que falta, lo "
                "activa y lo agrega a /etc/fstab.",
            ),
            QT_TRANSLATE_NOOP(
                "command_docs",
                "Corre proxies.py de canone, que durante unos segundos anota la dirección "
                "de cada conexión al 80 o al 443 que abre con un encabezado PROXY: los "
                "chequeos del proxy del proveedor, uno por región. Con el 443 libre escucha "
                "ahí, y con Caddy en el 443 lee los paquetes. Lo que encuentra reemplaza "
                "VPS_PROXY; sin nada, la deja como está.",
            ),
            QT_TRANSLATE_NOOP(
                "command_docs", "Lee de git remote el dueño y el nombre del repo en GitHub."
            ),
            QT_TRANSLATE_NOOP(
                "command_docs",
                "Si VALKEY_MEMORY está vacía, lee la RAM del VPS y la calcula con VALKEY_PERCENT.",
            ),
            QT_TRANSLATE_NOOP(
                "command_docs",
                "Arma los argumentos de install.py: DOMAIN, la memoria de Valkey, "
                "--owner, --admin VPS_USER, las dos llaves (VPS_KEY_NAME y OFFLINE_KEY) "
                "como --key y --signer, --private, --without landing si el repo no la "
                "tiene, --extension, --turn si Settings declara turn_secret, "
                "--mail si declara mail_secret, con un --mail-domain por cada uno de "
                "MAIL_DOMAINS, --receiver con los respaldos encendidos, y --central si el "
                "repo es equipaggio, o si no --logs.",
            ),
            QT_TRANSLATE_NOOP(
                "command_docs", "Sube plantilla/infra/ de CANONE_DIR a /tmp/consola-canone."
            ),
            QT_TRANSLATE_NOOP(
                "command_docs",
                "La primera vez corre install.py como root por ssh -tt y escribe la "
                "contraseña de la cuenta cuando la pide, dos veces; después, con sudo "
                "desde VPS_USER.",
            ),
            QT_TRANSLATE_NOOP("command_docs", "Corre los pasos de «Cargar credenciales»."),
            QT_TRANSLATE_NOOP("command_docs", "Borra /tmp/consola-canone."),
            QT_TRANSLATE_NOOP(
                "command_docs",
                "Toma el último release publicado de GitHub y corta si no tiene su "
                ".sha256.sig. Si /srv/<app>/current ya es ese release, no hace nada; si "
                "no, corta si el VPS no acepta la llave que lo firmó, y lo instala con "
                "deploy.py.",
            ),
        ],
    ),
    "install_software": CommandDoc(
        steps=[
            QT_TRANSLATE_NOOP(
                "command_docs",
                "Entra como VPS_USER si la llave ya lo deja entrar, con la contraseña de "
                "sudo de SUDO_PASSWORD o pedida una vez por sesión; si no, como root con "
                "la misma llave.",
            ),
            QT_TRANSLATE_NOOP(
                "command_docs",
                "Arma la lista: los de la máquina de canone, más PostGIS si "
                "DB_EXTENSIONS la nombra, coturn si Settings declara turn_secret, "
                "Postfix si declara mail_secret y lo del journal: el receptor si el repo es "
                "equipaggio, o si no el envío con LOGS.",
            ),
            QT_TRANSLATE_NOOP(
                "command_docs",
                "Corre apt-get update y apt-get install -y con DEBIAN_FRONTEND=noninteractive.",
            ),
            QT_TRANSLATE_NOOP(
                "command_docs",
                "Sube plantilla/infra/ de CANONE_DIR a /tmp/consola-canone y corre "
                "uv.py, que instala la versión de uv que fija canone, y goatcounter.py si el "
                "repo tiene landing.",
            ),
            QT_TRANSLATE_NOOP("command_docs", "Borra /tmp/consola-canone."),
        ],
    ),
    "load_credentials": CommandDoc(
        steps=[
            QT_TRANSLATE_NOOP(
                "command_docs", "Lee los campos de Settings de server/src/app/config.py."
            ),
            QT_TRANSLATE_NOOP(
                "command_docs",
                "Si Settings declara setup_code y SETUP_CODE está vacío, genera uno de 6 "
                "dígitos, lo guarda en config.env y lo muestra.",
            ),
            QT_TRANSLATE_NOOP(
                "command_docs",
                "Si Settings declara min_client_versions, corta si la mínima de una pieza que "
                "el repo publica no es la versión de un release firmado.",
            ),
            QT_TRANSLATE_NOOP(
                "command_docs",
                "Consigue los secretos marcados que no tienen valor, de los que declara Settings, "
                "y RESTIC_PASSWORD. Corta si config.env tiene uno vacío "
                "y el VPS ya lo tiene.",
            ),
            QT_TRANSLATE_NOOP(
                "command_docs",
                "Pide a Equipaggio los que también tiene que conocer: equipaggio_key, "
                "equipaggio_webhook_key y health_token. Llama a su API con EQUIPAGGIO_API_KEY, y "
                "Equipaggio registra el producto con el nombre del repo si no es cliente. La "
                "llave de webhooks se copia aunque ya haya una. Los demás se generan aquí, y "
                "también health_token si Equipaggio no vigila los eventos del producto.",
            ),
            QT_TRANSLATE_NOOP(
                "command_docs",
                "Con «Reemplazar los que ya tienen valor», renueva los marcados de las dos "
                "listas, aunque tengan valor en config.env o en el VPS, y el anterior deja de "
                "servir. Con otra refresh_key las apps vuelven a entrar, y con otra vapid_key la "
                "web se vuelve a suscribir al push.",
            ),
            QT_TRANSLATE_NOOP(
                "command_docs",
                "De un secreto maestro, reemplazarlo pierde algo guardado o deja un paso a mano, "
                "que dice su tooltip. Su valor anterior queda en .consola/config.previous.env, y "
                "con él se vuelve a leer lo que cifró.",
            ),
            QT_TRANSLATE_NOOP(
                "command_docs",
                "Pide a Stripe otro webhook con los eventos del que hay, a Google otra clave de "
                "la cuenta de Firebase y otra de Google Maps con sus restricciones, con gcloud y "
                "tu sesión. La anterior se borra cuando el VPS ya tiene la nueva. Con las de "
                "Google espera un minuto, que es lo que tardan en servir.",
            ),
            QT_TRANSLATE_NOOP(
                "command_docs",
                "dkim_private_key y license_signing_key los genera el servidor de Equipaggio, "
                "con generate-credentials. Con CF_API_TOKEN publica la de DKIM en Cloudflare, "
                "con otro selector, y espera a que el DNS la tenga. Sin él, y en la de licencias, "
                "el log muestra la mitad pública, que hay que publicar a mano.",
            ),
            QT_TRANSLATE_NOOP(
                "command_docs",
                "No ofrece la clave de Stripe ni GITHUB_TOKEN, que se cambian en su panel, ni "
                "TURN_SECRET y MAIL_SECRET, que escribe install.py en el VPS.",
            ),
            QT_TRANSLATE_NOOP(
                "command_docs",
                "Con certificados de Play en PLAY_CERTIFICATES, calcula de ellos y de la llave de "
                "subida app_origins y sms_hashes, los que declare Settings, y los guarda en "
                "config.env si cambian. Una app sin el suyo usa la llave de subida, y corta si "
                "tampoco la hay. Sin ninguno, quedan como están escritos.",
            ),
            QT_TRANSLATE_NOOP(
                "command_docs",
                "Pone las huellas en landing/static/.well-known/assetlinks.json, si existe: si "
                "cambia, falta hacer commit y publicar una versión.",
            ),
            QT_TRANSLATE_NOOP(
                "command_docs",
                "Guarda los nuevos en config.env justo antes de cargarlos, cuando ya se "
                "comprobó todo lo demás.",
            ),
            QT_TRANSLATE_NOOP(
                "command_docs",
                "Corta si config.env tiene una clave que no es de Consola ni un campo, o "
                "si falta el valor de un campo o de RESTIC_PASSWORD (y de GITHUB_TOKEN "
                "con PRIVATE).",
            ),
            QT_TRANSLATE_NOOP(
                "command_docs",
                "Entra como VPS_USER si la llave ya lo deja entrar, con la contraseña de "
                "sudo de SUDO_PASSWORD o pedida una vez por sesión; si no, como root con "
                "la misma llave.",
            ),
            QT_TRANSLATE_NOOP(
                "command_docs", "Corta si todavía no existe la cuenta que administra."
            ),
            QT_TRANSLATE_NOOP(
                "command_docs", "Sube plantilla/infra/ de CANONE_DIR a /tmp/consola-canone."
            ),
            QT_TRANSLATE_NOOP(
                "command_docs",
                "Corre sudo python3 credentials.py <app> y le pasa por stdin una línea "
                "campo=valor por credencial; nada de eso va al log.",
            ),
            QT_TRANSLATE_NOOP("command_docs", "Borra /tmp/consola-canone."),
        ],
    ),
    "reset_passkeys": CommandDoc(
        details=QT_TRANSLATE_NOOP(
            "command_docs",
            "Es el último recurso de una cuenta que perdió sus passkeys, como un "
            "superadministrador al que le robaron la única. El servidor además cierra "
            "sus sesiones y avisa a sus direcciones; el código dura 10 minutos.",
        ),
        steps=[
            QT_TRANSLATE_NOOP("command_docs", "Pregunta el correo o el teléfono de la cuenta."),
            QT_TRANSLATE_NOOP(
                "command_docs",
                "Entra como VPS_USER y corre con sudo y systemd-run python -m app.tasks "
                "reset-passkeys <dirección>, con la cuenta y las credenciales del servidor.",
            ),
            QT_TRANSLATE_NOOP(
                "command_docs",
                "Muestra el código. El titular lo escribe en «Tengo un código de recuperación» "
                "del panel y crea una passkey nueva.",
            ),
        ],
    ),
    "load_setup_code": CommandDoc(
        details=QT_TRANSLATE_NOOP(
            "command_docs",
            "Si el campo está vacío, genera uno y lo muestra.",
        ),
        steps=[
            QT_TRANSLATE_NOOP(
                "command_docs",
                "Toma SETUP_CODE de la configuración del repo. Si está vacío, genera uno de "
                "6 dígitos, lo guarda ahí y lo muestra en el log.",
            ),
            QT_TRANSLATE_NOOP(
                "command_docs",
                "Entra como VPS_USER y sube plantilla/infra/ de CANONE_DIR a /tmp/consola-canone.",
            ),
            QT_TRANSLATE_NOOP(
                "command_docs",
                "Corre sudo python3 credentials.py <app> con la sola línea setup_code=…; "
                "credentials.py la cifra y reinicia el servidor.",
            ),
            QT_TRANSLATE_NOOP("command_docs", "Borra /tmp/consola-canone."),
        ],
    ),
    "load_min_version": CommandDoc(
        details=QT_TRANSLATE_NOOP(
            "command_docs",
            "Solo ofrece versiones de releases firmados: una mínima mayor que todas deja fuera "
            "a toda la app.",
        ),
        steps=[
            QT_TRANSLATE_NOOP(
                "command_docs",
                "Lista las piezas que el repo publica, por sus variables RELEASE_* de GitHub, "
                "y los releases firmados.",
            ),
            QT_TRANSLATE_NOOP(
                "command_docs",
                "Pone la versión elegida como mínima de la pieza en MIN_CLIENT_VERSIONS, sin "
                "tocar las demás, y corta si alguna mínima de una pieza publicada no es un "
                "release firmado.",
            ),
            QT_TRANSLATE_NOOP(
                "command_docs",
                "Entra como VPS_USER y sube plantilla/infra/ de CANONE_DIR a /tmp/consola-canone.",
            ),
            QT_TRANSLATE_NOOP(
                "command_docs",
                "Guarda MIN_CLIENT_VERSIONS en la configuración del repo.",
            ),
            QT_TRANSLATE_NOOP(
                "command_docs",
                "Corre sudo python3 credentials.py <app> con la sola línea "
                "min_client_versions=…; credentials.py la cifra y reinicia el servidor.",
            ),
            QT_TRANSLATE_NOOP("command_docs", "Borra /tmp/consola-canone."),
        ],
    ),
    "refresh_known_host": CommandDoc(
        steps=[
            QT_TRANSLATE_NOOP("command_docs", "Lee VPS_IP de la configuración del repo."),
            QT_TRANSLATE_NOOP("command_docs", "Corre ssh-keygen -R contra ese host."),
        ],
    ),
    # --- Database ---
    "bootstrap_db": CommandDoc(
        details=QT_TRANSLATE_NOOP(
            "command_docs",
            "Crea rol, base, permisos y extensiones, migra, crea particiones y carga "
            "datos. Lo que crea objetos va por psql como superusuario.",
        ),
        steps=[
            QT_TRANSLATE_NOOP("command_docs", "Abre el canal de superusuario local."),
            QT_TRANSLATE_NOOP("command_docs", "Crea el rol de la aplicación si no existe."),
            QT_TRANSLATE_NOOP(
                "command_docs", "Corre ALTER ROLE con la contraseña de la configuración."
            ),
            QT_TRANSLATE_NOOP(
                "command_docs",
                "Crea la base con ese rol como dueño, o le cambia el dueño si ya existe.",
            ),
            QT_TRANSLATE_NOOP(
                "command_docs",
                "Corre GRANT ALL PRIVILEGES sobre la base y GRANT ALL sobre el esquema public.",
            ),
            QT_TRANSLATE_NOOP(
                "command_docs",
                "Por cada nombre de DB_EXTENSIONS consulta pg_available_extensions y "
                "corre CREATE EXTENSION IF NOT EXISTS; corta si el sistema no la tiene.",
            ),
            QT_TRANSLATE_NOOP("command_docs", "Corre alembic upgrade head."),
            QT_TRANSLATE_NOOP(
                "command_docs",
                "Corre el mantenimiento de particiones del proyecto con el python de su venv.",
            ),
            QT_TRANSLATE_NOOP(
                "command_docs",
                "Ejecuta en orden las funciones seed_ del paquete seeders/, con un solo "
                "commit al final.",
            ),
            QT_TRANSLATE_NOOP(
                "command_docs", "Ejecuta las del paquete mock_data/, si está marcado."
            ),
        ],
    ),
    "enable_extensions": CommandDoc(
        details=QT_TRANSLATE_NOOP(
            "command_docs",
            "Son las de DB_EXTENSIONS, y van por el canal de superusuario. En el VPS las "
            "crea install.py.",
        ),
        steps=[
            QT_TRANSLATE_NOOP(
                "command_docs", "Lee DB_EXTENSIONS, descarta repetidos y termina si queda vacía."
            ),
            QT_TRANSLATE_NOOP("command_docs", "Abre el canal de superusuario local con psql."),
            QT_TRANSLATE_NOOP(
                "command_docs",
                "Consulta pg_available_extensions por cada nombre y corta si el sistema "
                "no la tiene.",
            ),
            QT_TRANSLATE_NOOP(
                "command_docs",
                "Corre CREATE EXTENSION IF NOT EXISTS sobre la base de la aplicación.",
            ),
        ],
    ),
    "teardown_db": CommandDoc(
        details=QT_TRANSLATE_NOOP(
            "command_docs",
            "En el VPS los roles son de install.py, y la base se vacía con «Reconstruir base».",
        ),
        steps=[
            QT_TRANSLATE_NOOP("command_docs", "Abre el canal de superusuario local."),
            QT_TRANSLATE_NOOP(
                "command_docs",
                "Corre pg_terminate_backend sobre las conexiones vivas de esa base.",
            ),
            QT_TRANSLATE_NOOP("command_docs", "Corre DROP DATABASE IF EXISTS."),
            QT_TRANSLATE_NOOP(
                "command_docs", "Corre DROP ROLE IF EXISTS del rol de la aplicación."
            ),
        ],
    ),
    "migrate_db": CommandDoc(
        details=QT_TRANSLATE_NOOP("command_docs", "La revisión se genera con Alembic."),
        steps=[
            QT_TRANSLATE_NOOP("command_docs", "Anota qué archivos hay en alembic/versions."),
            QT_TRANSLATE_NOOP("command_docs", "Abre la base local."),
            QT_TRANSLATE_NOOP(
                "command_docs",
                "Corre alembic revision --autogenerate con el python del venv del servidor.",
            ),
            QT_TRANSLATE_NOOP(
                "command_docs",
                "Compara los archivos de alembic/versions e informa la revisión "
                "generada, o que el modelo no cambió.",
            ),
            QT_TRANSLATE_NOOP("command_docs", "Corre alembic upgrade head."),
        ],
    ),
    "rebuild_db": CommandDoc(
        details=QT_TRANSLATE_NOOP(
            "command_docs",
            "En local borra las tablas; en el VPS corre database.py de canone, que vacía "
            "también los archivos subidos.",
        ),
        steps=[
            QT_TRANSLATE_NOOP("command_docs", "En local:"),
            QT_TRANSLATE_NOOP("command_docs", "Abre el canal de superusuario local."),
            QT_TRANSLATE_NOOP(
                "command_docs",
                "Lista las tablas del esquema public, salvo spatial_ref_sys, e informa "
                "cuántas son.",
            ),
            QT_TRANSLATE_NOOP("command_docs", "Corre DROP TABLE IF EXISTS CASCADE sobre todas."),
            QT_TRANSLATE_NOOP("command_docs", "Corre alembic upgrade head."),
            QT_TRANSLATE_NOOP(
                "command_docs", "Corre el mantenimiento de particiones del proyecto."
            ),
            QT_TRANSLATE_NOOP("command_docs", "Ejecuta las funciones seed_ del paquete seeders/."),
            QT_TRANSLATE_NOOP("command_docs", "Ejecuta las del paquete mock_data/."),
            QT_TRANSLATE_NOOP("command_docs", "En el VPS:"),
            QT_TRANSLATE_NOOP("command_docs", "Corta si el README dice Estado: en producción."),
            QT_TRANSLATE_NOOP(
                "command_docs",
                "Entra como VPS_USER, con la contraseña de sudo de SUDO_PASSWORD o "
                "pedida una vez por sesión; corta si todavía no existe la cuenta que "
                "administra.",
            ),
            QT_TRANSLATE_NOOP(
                "command_docs",
                "Corre sudo /usr/local/sbin/<app>-database empty: detiene el servidor y "
                "borra la base y los archivos subidos; la crea otra vez vacía.",
            ),
            QT_TRANSLATE_NOOP(
                "command_docs",
                "Corre database.py migrate: las migraciones y los seeders de la versión "
                "activa, y arranca el servidor.",
            ),
            QT_TRANSLATE_NOOP("command_docs", "Corre database.py seed: los seeders otra vez."),
            QT_TRANSLATE_NOOP(
                "command_docs", "Corre database.py seed --mock: el paquete mock_data/."
            ),
        ],
    ),
    "reinit_migrations": CommandDoc(
        details=QT_TRANSLATE_NOOP(
            "command_docs",
            "La migración inicial sale de los modelos de hoy. Borra alembic/versions.",
        ),
        steps=[
            QT_TRANSLATE_NOOP(
                "command_docs",
                "Lista las tablas del esquema public y las borra con DROP TABLE CASCADE.",
            ),
            QT_TRANSLATE_NOOP(
                "command_docs",
                "Borra uno por uno los .py de alembic/versions, nombrando cada uno.",
            ),
            QT_TRANSLATE_NOOP(
                "command_docs",
                "Corre alembic revision --autogenerate con el mensaje initial_migration, "
                "en este equipo.",
            ),
        ],
    ),
    "run_seeders": CommandDoc(
        details=QT_TRANSLATE_NOOP(
            "command_docs",
            "Corre las funciones seed_ del paquete seeders/: en local con el python de "
            "su venv, y en el VPS con database.py seed.",
        ),
        steps=[
            QT_TRANSLATE_NOOP("command_docs", "En local:"),
            QT_TRANSLATE_NOOP(
                "command_docs", "Lanza por -c el programa de seeders, sin escribir nada en disco."
            ),
            QT_TRANSLATE_NOOP(
                "command_docs",
                "Recorre el paquete seeders/ y junta todas las funciones que empiezan con seed_.",
            ),
            QT_TRANSLATE_NOOP(
                "command_docs", "Las ejecuta en orden dentro de una sesión, nombrando cada una."
            ),
            QT_TRANSLATE_NOOP(
                "command_docs",
                "Hace rollback y corta si alguna falla, o un solo commit si todas pasan.",
            ),
            QT_TRANSLATE_NOOP("command_docs", "En el VPS:"),
            QT_TRANSLATE_NOOP(
                "command_docs",
                "Entra como VPS_USER, con la contraseña de sudo de SUDO_PASSWORD o "
                "pedida una vez por sesión; corta si todavía no existe la cuenta que "
                "administra.",
            ),
            QT_TRANSLATE_NOOP(
                "command_docs",
                "Corre sudo /usr/local/sbin/<app>-database seed: los seeders de la "
                "versión activa.",
            ),
        ],
    ),
    "run_mock_seeders": CommandDoc(
        details=QT_TRANSLATE_NOOP(
            "command_docs",
            "Corre las funciones seed_ del paquete mock_data/: en local con el python de "
            "su venv, y en el VPS con database.py seed --mock.",
        ),
        steps=[
            QT_TRANSLATE_NOOP("command_docs", "En local:"),
            QT_TRANSLATE_NOOP(
                "command_docs",
                "Lanza por -c el mismo programa de los seeders, apuntado al paquete mock_data/.",
            ),
            QT_TRANSLATE_NOOP("command_docs", "Recorre el paquete y junta sus funciones seed_."),
            QT_TRANSLATE_NOOP(
                "command_docs", "Las ejecuta en orden y commitea una sola vez al final."
            ),
            QT_TRANSLATE_NOOP("command_docs", "En el VPS:"),
            QT_TRANSLATE_NOOP("command_docs", "Corta si el README dice Estado: en producción."),
            QT_TRANSLATE_NOOP(
                "command_docs",
                "Entra como VPS_USER, con la contraseña de sudo de SUDO_PASSWORD o "
                "pedida una vez por sesión; corta si todavía no existe la cuenta que "
                "administra.",
            ),
            QT_TRANSLATE_NOOP(
                "command_docs",
                "Corre sudo /usr/local/sbin/<app>-database seed --mock, que falla en una "
                "máquina sin la marca de desarrollo.",
            ),
        ],
    ),
    "backup_db": CommandDoc(
        details=QT_TRANSLATE_NOOP("command_docs", "El volcado es de pg_dump, en formato custom."),
        steps=[
            QT_TRANSLATE_NOOP(
                "command_docs",
                "Resuelve la carpeta de respaldos de BACKUP_DIR: relativa cuelga de la "
                "raíz del repo, absoluta se usa tal cual.",
            ),
            QT_TRANSLATE_NOOP("command_docs", "Abre la conexión a la base local."),
            QT_TRANSLATE_NOOP(
                "command_docs",
                "Busca pg_dump en la instalación local de PostgreSQL y corta si su "
                "versión es más vieja que la del servidor, nombrando las dos.",
            ),
            QT_TRANSLATE_NOOP(
                "command_docs",
                "Corre pg_dump -Fc como el rol de la aplicación, escribiendo directo en "
                "el archivo local, con la fecha y hora en el nombre.",
            ),
            QT_TRANSLATE_NOOP(
                "command_docs",
                "Ordena los respaldos de esta base por fecha, deja los BACKUP_KEEP más "
                "nuevos y borra los que sobran, nombrando cada uno.",
            ),
        ],
    ),
    "restore_db": CommandDoc(
        steps=[
            QT_TRANSLATE_NOOP(
                "command_docs",
                "Comprueba que el respaldo elegido exista en la carpeta de respaldos.",
            ),
            QT_TRANSLATE_NOOP("command_docs", "Abre la conexión a la base local."),
            QT_TRANSLATE_NOOP(
                "command_docs",
                "Busca pg_restore en la instalación local de PostgreSQL y corta si su "
                "versión es más vieja que la del servidor.",
            ),
            QT_TRANSLATE_NOOP(
                "command_docs",
                "Corre pg_restore como el rol de la aplicación, borrando cada objeto "
                "antes de recrearlo y cortando en el primer error.",
            ),
        ],
    ),
    "ssh_tunnel": CommandDoc(
        details=QT_TRANSLATE_NOOP(
            "command_docs",
            "Queda levantado como servicio de fondo. Entra como <app>_read: lee y no cambia nada.",
        ),
        steps=[
            QT_TRANSLATE_NOOP("command_docs", "Resuelve el destino SSH del repo."),
            QT_TRANSLATE_NOOP(
                "command_docs", "Toma de este lado el próximo puerto libre desde el 5433."
            ),
            QT_TRANSLATE_NOOP(
                "command_docs",
                "Levanta el reenvío por SSH al socket /run/postgresql/.s.PGSQL.5432 del VPS.",
            ),
            QT_TRANSLATE_NOOP(
                "command_docs",
                "Informa el extremo local, el rol <app>_read, sin contraseña, y la base <app>.",
            ),
        ],
    ),
    "explore_db": CommandDoc(
        details=QT_TRANSLATE_NOOP(
            "command_docs",
            "Muestra esquemas y tablas a la izquierda, y datos y estructura a la "
            "derecha. Queda conectada hasta que se cierra la pestaña.",
        ),
        steps=[
            QT_TRANSLATE_NOOP(
                "command_docs",
                "Abre la base del ámbito: la local con el rol de la app contra "
                "127.0.0.1; la del VPS como <app>_read, por un túnel SSH a su socket.",
            ),
            QT_TRANSLATE_NOOP(
                "command_docs",
                "Se conecta en solo lectura: el servidor rechaza cualquier escritura.",
            ),
            QT_TRANSLATE_NOOP(
                "command_docs",
                "Muestra en la consola el servidor, la base, su tamaño y las tablas con "
                "su estimado de filas.",
            ),
            QT_TRANSLATE_NOOP(
                "command_docs", "Publica la conexión y cambia a la vista del explorador."
            ),
            QT_TRANSLATE_NOOP(
                "command_docs",
                "Espera hasta que cierres la pestaña; si el túnel se cae, termina con error.",
            ),
        ],
    ),
    # --- Utils ---
    "clean_artifacts": CommandDoc(
        details=QT_TRANSLATE_NOOP(
            "command_docs",
            "En simulacro las lista con su tamaño, sin borrar.",
        ),
        steps=[
            QT_TRANSLATE_NOOP(
                "command_docs",
                "Recorre el repo una sola vez, salteando .git, .consola y las carpetas "
                "pesadas que no se marcaron.",
            ),
            QT_TRANSLATE_NOOP(
                "command_docs",
                "Anota como una unidad las carpetas pesadas marcadas: node_modules, "
                ".venv, build o dist, .dart_tool.",
            ),
            QT_TRANSLATE_NOOP(
                "command_docs",
                "Anota, según las familias marcadas, las carpetas __pycache__, .gradle, "
                ".kotlin y .cxx, los archivos .pyc y .pyo, los residuos de Flutter y los "
                "volcados de crash.",
            ),
            QT_TRANSLATE_NOOP("command_docs", "Termina si no encontró nada."),
            QT_TRANSLATE_NOOP(
                "command_docs", "Muestra hasta cuarenta rutas y dice cuántas quedaron sin listar."
            ),
            QT_TRANSLATE_NOOP("command_docs", "Suma el tamaño total en disco y lo informa."),
            QT_TRANSLATE_NOOP("command_docs", "En modo simulacro, termina."),
            QT_TRANSLATE_NOOP("command_docs", "Borra todo lo listado e informa cuánto se liberó."),
        ],
    ),
    "prepare_machine": CommandDoc(
        details=QT_TRANSLATE_NOOP(
            "command_docs",
            "Es el único botón que instala herramientas en este equipo. Lo que falta, o tiene "
            "otra versión que la de canone, sale marcado. Se puede repetir.",
        ),
        steps=[
            QT_TRANSLATE_NOOP(
                "command_docs",
                "Corre setup.ps1 de canone, que baja cada herramienta marcada y verifica su "
                "SHA-256 antes de instalarla.",
            ),
            QT_TRANSLATE_NOOP(
                "command_docs",
                "Pide el administrador una sola vez, para Git, GitHub CLI, Python, Node, el JDK, "
                "PostgreSQL, PostGIS, OpenSSH y WSL. Las demás van en la cuenta del usuario.",
            ),
            QT_TRANSLATE_NOOP(
                "command_docs",
                "No toca un PostgreSQL de la misma serie que pide canone, y deja instalado un JDK "
                "anterior, sin que nada lo use.",
            ),
            QT_TRANSLATE_NOOP(
                "command_docs",
                "Reemplaza un Flutter de otra versión en su carpeta, y completa el SDK de Android "
                "con la plataforma y las build-tools de canone.",
            ),
            QT_TRANSLATE_NOOP(
                "command_docs",
                "Se detiene en la primera que falla: lo ya instalado queda, y al repetir sigue "
                "desde ahí.",
            ),
        ],
    ),
    "set_page_file": CommandDoc(
        details=QT_TRANSLATE_NOOP(
            "command_docs",
            "Sube el límite de memoria que los programas piden entre todos: la RAM más la "
            "paginación. Cuando se agota, se cierran programas aunque quede RAM libre.",
        ),
        steps=[
            QT_TRANSLATE_NOOP(
                "command_docs",
                "También en otros discos: pone una en cada disco marcado, con su tamaño inicial "
                "y su máximo, escritos como 8G o 8192M. Iguales, es de tamaño fijo. Corta si el "
                "máximo no cabe.",
            ),
            QT_TRANSLATE_NOOP(
                "command_docs",
                "El tamaño recomendado es el de la RAM, sin pasar de la mitad del espacio del "
                "disco, que cuenta la paginación que ya tenga.",
            ),
            QT_TRANSLATE_NOOP(
                "command_docs",
                "Deja la del disco de Windows con el tamaño que él le da, y quita la de un disco "
                "sin marcar.",
            ),
            QT_TRANSLATE_NOOP(
                "command_docs",
                "Volver a la automática: Windows decide otra vez dónde va y cuánto ocupa.",
            ),
            QT_TRANSLATE_NOOP(
                "command_docs",
                "Pide el administrador para escribir PagingFiles en el registro, y comprueba que "
                "quedó. Vale después de reiniciar el equipo, y Consola no lo reinicia.",
            ),
        ],
    ),
    "update_cloudflare": CommandDoc(
        details=QT_TRANSLATE_NOOP(
            "command_docs",
            "Es el único host de la app: la landing, la web y el panel van en rutas de "
            "él. La IP puede ser la del VPS, la pública de este equipo u otra escrita.",
        ),
        steps=[
            QT_TRANSLATE_NOOP(
                "command_docs",
                "Resuelve la IP según el modo: VPS_IP, la detectada preguntándole a un "
                "servicio externo, o la escrita.",
            ),
            QT_TRANSLATE_NOOP(
                "command_docs",
                "Busca en Cloudflare la zona de CF_DOMAIN_NAME con el token de la API.",
            ),
            QT_TRANSLATE_NOOP(
                "command_docs",
                "Crea el registro A de DOMAIN si falta, lo deja como está si ya apunta "
                "a esa IP sin proxy, o lo cambia con un PUT.",
            ),
            QT_TRANSLATE_NOOP("command_docs", "Deja en el log el cambio."),
        ],
    ),
    "verify_canone": CommandDoc(
        details=QT_TRANSLATE_NOOP(
            "command_docs",
            "Corre verificar.py de canone sobre el repo. La consola da cada incumplimiento, y la "
            "sección Cumplimiento, el estado de cada sección de canone. Al volver a la pestaña "
            "se verifica otra vez.",
        ),
        steps=[
            QT_TRANSLATE_NOOP(
                "command_docs", "Toma scripts/verificar.py de CANONE_DIR, y corta si no está."
            ),
            QT_TRANSLATE_NOOP(
                "command_docs",
                "Lo corre con el Python de este equipo y --repo con la carpeta del repo, "
                "sobre los archivos como están, también los que no tienen commit.",
            ),
            QT_TRANSLATE_NOOP(
                "command_docs",
                "Lo corre primero con --json, y con eso abre la sección Cumplimiento.",
            ),
            QT_TRANSLATE_NOOP("command_docs", "Falla si verificar.py encuentra algo."),
        ],
    ),
    "read_conventions": CommandDoc(
        details=QT_TRANSLATE_NOOP(
            "command_docs",
            "La marca «Leída» es solo tuya: se guarda en este equipo, fuera de canone, y una "
            "convención sin leer rige igual. No cambia ningún archivo de canone.",
        ),
        steps=[
            QT_TRANSLATE_NOOP(
                "command_docs",
                "Lee las páginas generales y las de plataformas/ de CANONE_DIR, sin "
                "«Cumplimiento», y corta si esa carpeta no es canone.",
            ),
            QT_TRANSLATE_NOOP("command_docs", "Lee qué ADR nombran cada sección."),
            QT_TRANSLATE_NOOP(
                "command_docs",
                "Compara cada convención con el texto que se marcó como leído, y corta si el "
                "archivo de las marcas no se puede leer.",
            ),
            QT_TRANSLATE_NOOP("command_docs", "Abre la sección Convenciones."),
        ],
    ),
    "verify_repos": CommandDoc(
        details=QT_TRANSLATE_NOOP(
            "command_docs",
            "Es «Verificar con canone» de todos los repos en pestañas, sin canone. La sección "
            "Cumplimiento tiene una fila por sección de canone y una columna por repo. Al volver "
            "a la pestaña se verifica otra vez.",
        ),
        steps=[
            QT_TRANSLATE_NOOP(
                "command_docs", "Toma scripts/verificar.py de CANONE_DIR, y corta si no está."
            ),
            QT_TRANSLATE_NOOP(
                "command_docs", "Lo corre con --json en cada repo abierto, hasta cuatro a la vez."
            ),
            QT_TRANSLATE_NOOP(
                "command_docs", "Dice de cada repo en cuántas secciones le falta algo."
            ),
            QT_TRANSLATE_NOOP(
                "command_docs",
                "Abre la sección Cumplimiento, y falla si algún repo no se pudo verificar.",
            ),
        ],
    ),
    "update_copies": CommandDoc(
        details=QT_TRANSLATE_NOOP(
            "command_docs",
            "Corre copiar.py de canone: copia los que faltan o se separaron, y no toca "
            "los que se completan. En simulacro solo los nombra.",
        ),
        steps=[
            QT_TRANSLATE_NOOP(
                "command_docs", "Toma scripts/copiar.py de CANONE_DIR, y corta si no está."
            ),
            QT_TRANSLATE_NOOP(
                "command_docs", "Nombra cada archivo que crea o reemplaza; en simulacro, termina."
            ),
            QT_TRANSLATE_NOOP(
                "command_docs",
                "Con «Agregar archivos de cuentas», suma los de un servidor con cuentas. "
                "Reemplaza los del repo que se llaman igual, como routers/auth.py.",
            ),
            QT_TRANSLATE_NOOP(
                "command_docs",
                "No copia nada si reemplazaría un archivo cuyo contenido no está en un commit.",
            ),
        ],
    ),
    "sync_common_files": CommandDoc(
        details=QT_TRANSLATE_NOOP(
            "command_docs",
            "En simulacro muestra las diferencias, sin copiar.",
        ),
        steps=[
            QT_TRANSLATE_NOOP("command_docs", "Corta si no hay ningún repo destino."),
            QT_TRANSLATE_NOOP(
                "command_docs",
                "Toma la lista de archivos escrita, o los archivos comunes del catálogo "
                "si está vacía.",
            ),
            QT_TRANSLATE_NOOP(
                "command_docs", "Saltea con aviso los destinos que no existen como carpeta."
            ),
            QT_TRANSLATE_NOOP(
                "command_docs",
                "Compara cada archivo contra su par en cada destino y se queda con los "
                "que faltan o difieren.",
            ),
            QT_TRANSLATE_NOOP("command_docs", "Termina si no hay diferencias."),
            QT_TRANSLATE_NOOP("command_docs", "Lista cada diferencia con su estado y su repo."),
            QT_TRANSLATE_NOOP("command_docs", "En modo simulacro, termina."),
            QT_TRANSLATE_NOOP("command_docs", "Copia archivo por archivo, nombrando cada uno."),
        ],
    ),
    "clone_repo": CommandDoc(
        steps=[
            QT_TRANSLATE_NOOP("command_docs", "Corta si no hay URL o si no hay git en el PATH."),
            QT_TRANSLATE_NOOP("command_docs", "Corta si no hay carpeta destino."),
            QT_TRANSLATE_NOOP(
                "command_docs",
                "Deriva el nombre de la carpeta del último tramo de la URL, sin .git.",
            ),
            QT_TRANSLATE_NOOP(
                "command_docs",
                "Corta si esa carpeta ya existe: clonar encima sería mezclar dos repos.",
            ),
            QT_TRANSLATE_NOOP(
                "command_docs", "Corre git clone, con --branch si se escribió una rama."
            ),
            QT_TRANSLATE_NOOP("command_docs", "Lee el commit corto del clon y lo deja en el log."),
            QT_TRANSLATE_NOOP(
                "command_docs", "Devuelve la carpeta, que la ventana abre como pestaña nueva."
            ),
        ],
    ),
    "create_skeleton": CommandDoc(
        details=QT_TRANSLATE_NOOP(
            "command_docs",
            "El esqueleto abre y pasa sus pruebas; lo que la pieza hace lo escribe el "
            "producto. La carpeta dice dónde corre la pieza, como pide repositorio.md de "
            "canone.",
        ),
        steps=[
            QT_TRANSLATE_NOOP("command_docs", "Corta si no hay plantilla para el tipo elegido."),
            QT_TRANSLATE_NOOP(
                "command_docs",
                "Toma la carpeta escrita, o la del tipo si está vacía, y corta si repositorio.md "
                "de canone no la permite.",
            ),
            QT_TRANSLATE_NOOP("command_docs", "Corta si la carpeta ya existe."),
            QT_TRANSLATE_NOOP(
                "command_docs",
                "SPA: copia plantilla/sveltekit de canone con el producto y la pieza, fija "
                "paths.base para la web y el panel, genera los colores y corre pnpm install y "
                "prettier.",
            ),
            QT_TRANSLATE_NOOP(
                "command_docs",
                "Qt: copia plantilla/qt en desktop/ con un ícono provisional, genera los "
                "colores, corre uv lock y uv sync, los modelos de la API si el repo tiene "
                "server/openapi.json, las traducciones y ruff format.",
            ),
            QT_TRANSLATE_NOOP(
                "command_docs",
                "Flet: copia plantilla/flet con un ícono provisional, genera los colores, corre "
                "uv lock y uv sync, los modelos de la API, compila las traducciones con pybabel "
                "y corre ruff format.",
            ),
            QT_TRANSLATE_NOOP(
                "command_docs",
                "Flutter: corre flutter create, copia encima plantilla/flutter, genera los "
                "colores, corre flutter pub get, los modelos de la API, build_runner, gen-l10n y "
                "dart format.",
            ),
            QT_TRANSLATE_NOOP(
                "command_docs",
                "Avisa si el ícono es provisional o si quedaron datos que el producto tiene que "
                "completar.",
            ),
        ],
    ),
    "git_force_push": CommandDoc(
        details=QT_TRANSLATE_NOOP(
            "command_docs",
            "Usa --force y no --force-with-lease: este botón existe para cuando origin "
            "tiene commits que la rama local no tiene, y los pierde. En simulacro muestra "
            "los commits que origin pierde y los que recibe.",
        ),
        steps=[
            QT_TRANSLATE_NOOP(
                "command_docs",
                "Corta si el repo no es de git; toma la rama actual.",
            ),
            QT_TRANSLATE_NOOP("command_docs", "Corre git fetch."),
            QT_TRANSLATE_NOOP(
                "command_docs",
                "Simulacro: lista los commits de origin que se pierden y los que se suben, corre "
                "git push --force --dry-run y termina.",
            ),
            QT_TRANSLATE_NOOP("command_docs", "Corre git push --force origin y la rama."),
            QT_TRANSLATE_NOOP("command_docs", "Deja en el log el commit en que quedó origin."),
        ],
    ),
    "git_force_reset": CommandDoc(
        details=QT_TRANSLATE_NOOP(
            "command_docs",
            "Borra también lo que git no sigue. Los cambios sin commitear lo detienen, "
            "salvo con «Descartar cambios sin commitear». En simulacro muestra lo que se "
            "perdería.",
        ),
        steps=[
            QT_TRANSLATE_NOOP(
                "command_docs",
                "Corta si el repo no es de git; toma la rama actual y lee git status.",
            ),
            QT_TRANSLATE_NOOP(
                "command_docs",
                "Simulacro: corre git fetch, lista los commits que se pierden, los cambios sin "
                "commitear y lo que git clean borraría, y termina.",
            ),
            QT_TRANSLATE_NOOP(
                "command_docs",
                "Corta si hay cambios sin commitear y no está marcada «Descartar cambios sin "
                "commitear».",
            ),
            QT_TRANSLATE_NOOP(
                "command_docs",
                "Corre git fetch origin, git reset --hard origin/<rama> y git clean -fd.",
            ),
            QT_TRANSLATE_NOOP("command_docs", "Deja en el log el commit en que quedó la rama."),
        ],
    ),
    "runner_jobs": CommandDoc(
        details=QT_TRANSLATE_NOOP(
            "command_docs",
            "Cada job marcado corre en el runner propio de su sistema, y el que no, en "
            "GitHub. El repo tiene el runner de un sistema mientras algún job lo pida.",
        ),
        steps=[
            QT_TRANSLATE_NOOP(
                "command_docs",
                "Le pregunta a GitHub dónde corre hoy cada job del repo, por sus variables "
                "RUNNER_.",
            ),
            QT_TRANSLATE_NOOP("command_docs", "Avisa de cada job sin name: en su workflow."),
            QT_TRANSLATE_NOOP(
                "command_docs",
                "Un job de un sistema sin máquina pasa a GitHub, si pedía el runner propio, y "
                "queda esperando una máquina.",
            ),
            QT_TRANSLATE_NOOP(
                "command_docs",
                "Pone cada variable con gh variable set: el runner propio si el job está "
                "marcado, GitHub si no. Crea la que falta, y deja como está un job que no se "
                "puede mover.",
            ),
            QT_TRANSLATE_NOOP(
                "command_docs",
                "Dice dónde quedó cada job, y avisa de cada variable RUNNER_ que no es de ningún "
                "job.",
            ),
            QT_TRANSLATE_NOOP(
                "command_docs",
                "Registra el runner del repo en la máquina de cada sistema que ahora lo pide, y "
                "lo quita de la que ya no.",
            ),
        ],
    ),
    "runner_machines": CommandDoc(
        details=QT_TRANSLATE_NOOP(
            "command_docs",
            "Cambiarla mueve los runners, y desmarcarla los quita y pasa sus jobs a "
            "GitHub. La que no cambia no se toca, salvo con «Preparar de nuevo». En "
            "Windows, con «Linux local», fija también la memoria de WSL, que vale para "
            "todas sus distros: WSL la lee al arrancar, y «Reiniciar WSL» la aplica ya.",
        ),
        steps=[
            QT_TRANSLATE_NOOP(
                "command_docs",
                "Corta si un sistema pide una máquina que no existe, si «Borrar distro de "
                "runners» pide borrar la que es la máquina de Linux o una que no existe, o si "
                "«Reiniciar WSL» va sin «Linux local».",
            ),
            QT_TRANSLATE_NOOP(
                "command_docs",
                "Escribe en el log lo que le va a pasar a cada sistema, las líneas de «Al "
                "ejecutar».",
            ),
            QT_TRANSLATE_NOOP(
                "command_docs",
                "En Windows, con «Linux local»: escribe en .wslconfig el tope de «Memoria de "
                "WSL» y autoMemoryReclaim=dropCache, o dice que ya estaba.",
            ),
            QT_TRANSLATE_NOOP(
                "command_docs",
                "Si algún sistema cambia, le pregunta a GitHub los repos de la cuenta y sus "
                "variables.",
            ),
            QT_TRANSLATE_NOOP(
                "command_docs",
                "Sin máquina: pasa a GitHub los jobs del sistema y quita los runners de la "
                "máquina que tenía.",
            ),
            QT_TRANSLATE_NOOP(
                "command_docs",
                "Con otra máquina: crea la distro si es «Linux local» y falta, devuelve al "
                "runner propio los jobs que esperaban, registra en la nueva los runners de los "
                "repos privados que los piden y después los quita de la vieja.",
            ),
            QT_TRANSLATE_NOOP(
                "command_docs",
                "La máquina que no cambia no se toca, salvo con «Preparar de nuevo».",
            ),
            QT_TRANSLATE_NOOP(
                "command_docs",
                "Si cambia cuándo corren los runners de este equipo, los arranca o los detiene, "
                "lo que corta el job que corran, y lo guarda. En Windows pide permiso de "
                "administrador si pasa a «Siempre» o deja de serlo.",
            ),
            QT_TRANSLATE_NOOP(
                "command_docs",
                "Con «Reiniciar WSL»: corta si la distro de los runners está corriendo un job; "
                "si no, corre wsl --shutdown y vuelve a arrancar sus runners. Sin él, si "
                ".wslconfig cambió, dice que WSL lo lee al arrancar.",
            ),
            QT_TRANSLATE_NOOP(
                "command_docs", "Con «Borrar distro de runners», la borra al final."
            ),
        ],
    ),
    "runners_status": CommandDoc(
        details=QT_TRANSLATE_NOOP(
            "command_docs",
            "Entra por SSH a cada máquina elegida en «Máquinas de runners» y le pregunta "
            "a GitHub si ve conectados sus runners y qué hay en la cola.",
        ),
        steps=[
            QT_TRANSLATE_NOOP(
                "command_docs",
                "Toma las máquinas por SSH elegidas en «Máquinas de runners» que tienen sus "
                "datos, o avisa si no hay ninguna.",
            ),
            QT_TRANSLATE_NOOP(
                "command_docs",
                "Le pregunta a GitHub los repos de la cuenta y sus runners registrados.",
            ),
            QT_TRANSLATE_NOOP(
                "command_docs",
                "Por cada máquina: los lugares ocupados y los que esperan uno; primero los "
                "runners con problemas, con su servicio y lo que GitHub dice de cada uno, "
                "después los que corren un job, y al final los libres.",
            ),
            QT_TRANSLATE_NOOP(
                "command_docs",
                "Lista los runs de la cuenta que esperan en la cola de GitHub, y desde hace "
                "cuánto.",
            ),
        ],
    ),
    "manage_runs": CommandDoc(
        details=QT_TRANSLATE_NOOP(
            "command_docs",
            "Ofrece los de todos los repos de la cuenta, en un runner propio o de GitHub. El "
            "orden solo cambia en los runners propios, y entre jobs de repos distintos: los de "
            "un mismo repo los reparte GitHub, por llegada. Cancelar es del run entero: todos "
            "sus jobs. «Con fallas» lista los de los últimos 14 días cuya última corrida, en ese "
            "workflow y esa rama, falló.",
        ),
        steps=[
            QT_TRANSLATE_NOOP("command_docs", "Termina si no se marcó ningún job."),
            QT_TRANSLATE_NOOP(
                "command_docs",
                "Con «Correr antes que los demás», corre first de canone en cada máquina elegida "
                "en «Máquinas de runners»: los marcados toman el próximo lugar libre, en el "
                "orden de la lista. Ningún job que ya corre se detiene.",
            ),
            QT_TRANSLATE_NOOP(
                "command_docs", "Dice qué jobs esperan lugar en cada máquina, en su orden nuevo."
            ),
            QT_TRANSLATE_NOOP(
                "command_docs",
                "Con «Cancelar», corre gh run cancel por cada run marcado, primero los que "
                "corren, en su repo, y dice cuántos canceló. El que ya terminó se salta.",
            ),
            QT_TRANSLATE_NOOP(
                "command_docs",
                "Con «Volver a correr lo que falló», corre gh run rerun --failed por cada run "
                "marcado: solo sus jobs fallidos y los que dependen de ellos.",
            ),
            QT_TRANSLATE_NOOP(
                "command_docs",
                "Con «Ver el log de lo que falló», baja con gh run view --log-failed el log de "
                "cada job fallido y muestra solo el paso que falló.",
            ),
            QT_TRANSLATE_NOOP(
                "command_docs",
                "Con «Abrir en GitHub», abre la página de cada run marcado en el navegador.",
            ),
        ],
    ),
    "vps_backups": CommandDoc(
        details=QT_TRANSLATE_NOOP(
            "command_docs",
            "El respaldo lleva el dump de la base, los archivos de los usuarios y, con landing, "
            "sus estadísticas, cifrado. El modo y la carpeta valen para todos los repos.",
        ),
        steps=[
            QT_TRANSLATE_NOOP(
                "command_docs",
                "Configurar: guarda el modo y la carpeta. En «Apagado», el inicial, no se puede "
                "respaldar. En «Solo con Consola abierta», Consola respalda además una vez al "
                "día cada repo abierto que ya tenga un respaldo, y avisa abajo si uno falla.",
            ),
            QT_TRANSLATE_NOOP(
                "command_docs",
                "Respaldar ahora: corta si los respaldos están apagados, si falta restic o "
                "rest-server, o si este equipo no tiene la llave consola_backups, que crea "
                "«Configurar VPS».",
            ),
            QT_TRANSLATE_NOOP(
                "command_docs",
                "Escribe RESTIC_PASSWORD en un archivo temporal, que borra al terminar.",
            ),
            QT_TRANSLATE_NOOP(
                "command_docs",
                "Corre backup.ps1 de CANONE_DIR, o backup.sh en Linux: abre rest-server en el "
                "puerto 8001 de este equipo y un túnel, y pide el respaldo al VPS.",
            ),
            QT_TRANSLATE_NOOP(
                "command_docs",
                "Lo guarda en esa carpeta, en un repositorio de restic por app.",
            ),
            QT_TRANSLATE_NOOP(
                "command_docs",
                "Conserva uno por día de la última semana, uno por semana del último mes y uno "
                "por mes del último año, y revisa la copia.",
            ),
            QT_TRANSLATE_NOOP(
                "command_docs",
                "Restaurar en el VPS: reemplaza su base, sus archivos y sus estadísticas con los "
                "del respaldo elegido. Lo que entró después de ese respaldo se pierde. Funciona "
                "también en «Apagado».",
            ),
            QT_TRANSLATE_NOOP(
                "command_docs",
                "Saca el respaldo con restic a un archivo temporal, lo sube con scp a una "
                "carpeta que solo lee VPS_USER, y borra los dos al terminar.",
            ),
            QT_TRANSLATE_NOOP(
                "command_docs",
                "Corre sudo /usr/local/sbin/<app>-database restore: restaura junto a lo que "
                "está en uso, lo reemplaza, corre las migraciones de la versión activa y "
                "arranca el servidor. Si algo falla antes, el VPS sigue con lo que tenía.",
            ),
        ],
    ),
    "dev_credentials": CommandDoc(
        details=QT_TRANSLATE_NOOP(
            "command_docs",
            "Solo mientras esa carpeta existe hay secretos en texto plano. El modo vale para "
            "todos los repos.",
        ),
        steps=[
            QT_TRANSLATE_NOOP(
                "command_docs",
                "Crear: escribe credentials/ y credentials/migrate/ en la carpeta del servidor, "
                "un archivo app_ por campo de Settings, con los valores de Configuración.",
            ),
            QT_TRANSLATE_NOOP(
                "command_docs",
                "Corta si falta el valor de un campo, o si git no ignora la carpeta.",
            ),
            QT_TRANSLATE_NOOP(
                "command_docs",
                "Borrar: borra los archivos app_ de las dos, y las carpetas si quedan vacías. Si "
                "una tarea las usa, se borran cuando termine la última.",
            ),
            QT_TRANSLATE_NOOP(
                "command_docs",
                "Configurar: guarda el modo. En «Solo con Consola abierta», el inicial, Consola "
                "las crea para cada repo abierto al abrirse, y las borra al cerrarse. En "
                "«Manual», solo con este botón.",
            ),
            QT_TRANSLATE_NOOP(
                "command_docs",
                "En los dos modos, guardar la configuración las actualiza si existen, y una tarea "
                "que no las encuentra las crea y las borra al terminar.",
            ),
        ],
    ),
    "sample_server": CommandDoc(
        details=QT_TRANSLATE_NOOP(
            "command_docs",
            "Queda en http://localhost:8000 hasta que se detiene, con una base propia y "
            "credenciales inventadas: no toca la base local ni usa los secretos del repo.",
        ),
        steps=[
            QT_TRANSLATE_NOOP(
                "command_docs",
                "Corta si el puerto 8000 o el 8001 está ocupado, o si falta server/sample.json.",
            ),
            QT_TRANSLATE_NOOP(
                "command_docs",
                "Corre server.py de canone en la distro de pruebas: copia el servidor con sus "
                "cambios sin commit, crea un PostgreSQL y un Valkey temporales, migra, carga los "
                "datos de ejemplo y arranca el servidor.",
            ),
            QT_TRANSLATE_NOOP(
                "command_docs",
                "Mandar notificaciones de verdad: le pasa por la entrada el valor de "
                "FIREBASE_CREDENTIALS.",
            ),
            QT_TRANSLATE_NOOP(
                "command_docs",
                "Al detener la tarea, o si Consola se cierra, el programa borra todo lo que creó.",
            ),
        ],
    ),
    "manage_test_distro": CommandDoc(
        details=QT_TRANSLATE_NOOP(
            "command_docs",
            "Preparar se puede repetir: instala solo lo que falta, y deja la copia para "
            "restaurarla. Restaurar y borrar piden escribir el nombre de la distro.",
        ),
        steps=[
            QT_TRANSLATE_NOOP(
                "command_docs",
                "Preparar: toma TEST_DISTRO, la carpeta de pruebas y setup.sh de la copia de "
                "canone.",
            ),
            QT_TRANSLATE_NOOP(
                "command_docs",
                "En Windows, escribe en .wslconfig el tope de «Memoria de WSL», que vale para "
                "todas las distros.",
            ),
            QT_TRANSLATE_NOOP(
                "command_docs",
                "Crea la distro, o el contenedor en Linux, si no existe.",
            ),
            QT_TRANSLATE_NOOP(
                "command_docs",
                "Windows: enciende systemd en la distro si hace falta, copia setup.sh y lo corre "
                "como root.",
            ),
            QT_TRANSLATE_NOOP(
                "command_docs",
                "Linux: copia setup.sh al contenedor y lo corre como root.",
            ),
            QT_TRANSLATE_NOOP(
                "command_docs",
                "Con «Crear copia para restauración», exporta la copia para restaurarla, "
                "clean.tar.gz, y reemplaza la anterior al terminar.",
            ),
            QT_TRANSLATE_NOOP(
                "command_docs",
                "Con «Compactar disco», en Windows, apaga WSL y devuelve a Windows lo que el "
                "disco ya no usa.",
            ),
            QT_TRANSLATE_NOOP(
                "command_docs",
                "Restaurar desde la copia: corta si no hay copia, borra la distro y la vuelve a "
                "crear desde clean.tar.gz.",
            ),
            QT_TRANSLATE_NOOP("command_docs", "Borrar: borra la distro. La copia queda."),
        ],
    ),
    "export_settings": CommandDoc(
        details=QT_TRANSLATE_NOOP(
            "command_docs",
            "Lleva sus claves, los parámetros de sus botones, los repos abiertos y las "
            "preferencias. El archivo lleva la fecha de hoy.",
        ),
        steps=[
            QT_TRANSLATE_NOOP(
                "command_docs",
                "Guarda en disco lo que Consola todavía no escribió.",
            ),
            QT_TRANSLATE_NOOP("command_docs", "Corta si todavía no hay configuración guardada."),
            QT_TRANSLATE_NOOP(
                "command_docs",
                "Copia el archivo de configuración a la carpeta destino como consola-<fecha>.ini.",
            ),
        ],
    ),
    "import_settings": CommandDoc(
        details=QT_TRANSLATE_NOOP(
            "command_docs",
            "Pide escribir IMPORTAR, porque lo de ahora se pierde. Lo abierto no cambia "
            "hasta volver a abrir Consola.",
        ),
        steps=[
            QT_TRANSLATE_NOOP(
                "command_docs",
                "Corta si el archivo no existe o no tiene configuración de Consola.",
            ),
            QT_TRANSLATE_NOOP("command_docs", "Pide escribir IMPORTAR."),
            QT_TRANSLATE_NOOP(
                "command_docs",
                "Borra la configuración de este equipo y copia clave por clave la del archivo.",
            ),
            QT_TRANSLATE_NOOP(
                "command_docs",
                "Dice cuántas claves importó, y que hay que cerrar y abrir Consola para verlas.",
            ),
        ],
    ),
}

# canone prepares a NixOS with another program (ADR-0167).
if HOST.system != "Windows":
    DOCS["prepare_machine"] = CommandDoc(
        details=QT_TRANSLATE_NOOP(
            "command_docs",
            "Es el único botón que instala herramientas en este equipo. Lo que falta sale "
            "marcado, y lo que ya está se actualiza siempre. Sin nada marcado, aplica lo que "
            "cambió en la configuración de NixOS. Se puede repetir.",
        ),
        steps=[
            QT_TRANSLATE_NOOP(
                "command_docs",
                "Corre setup.sh de canone como root. Pide la contraseña de sudo una vez por "
                "sesión, si sudo la necesita.",
            ),
            QT_TRANSLATE_NOOP(
                "command_docs",
                "Agrega lo marcado a las herramientas que ya están, toma lo que cambió en la "
                "carpeta de canone y en la de la configuración de NixOS, y corre "
                "nixos-rebuild switch.",
            ),
            QT_TRANSLATE_NOOP(
                "command_docs",
                "Baja el SDK de Android y Flutter a su carpeta, si se eligieron y no están en "
                "la versión de canone.",
            ),
            QT_TRANSLATE_NOOP(
                "command_docs",
                "Muestra cómo quedó cada herramienta, y falla si una elegida no está.",
            ),
        ],
    )


def get(capability_id: str) -> CommandDoc | None:
    """Return the command's long text, if it has one.

    In the interface language: `DOCS` builds on import, before the
    translator exists.
    """
    doc = DOCS.get(capability_id)
    if doc is None:
        return None
    return CommandDoc(
        QCoreApplication.translate("command_docs", doc.details) if doc.details else "",
        [QCoreApplication.translate("command_docs", step) for step in doc.steps],
    )
