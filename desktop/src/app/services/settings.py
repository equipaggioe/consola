"""The schema of the configuration keys."""

from __future__ import annotations

from dataclasses import dataclass, field

from PySide6.QtCore import QCoreApplication

from app.services import own_runners
from app.services.language import QT_TRANSLATE_NOOP


@dataclass(frozen=True)
class Setting:
    """A key of `.consola/config.env`, declared only once.

    It has two consumers (ADR-0064): the Settings form and the check
    beforehand that marks in amber what an action lacks.
    """

    key: str
    group: str
    label: str = ""
    secret: bool = False
    # What an empty field runs with, shown as its watermark. One that
    # depends on this machine, the repo or the VPS is computed where the
    # form shows it (`MachinePanel.refresh_defaults`,
    # `EnvPanel._refresh_defaults`): always the value, as it would be
    # written in the field, never a phrase that describes it
    # (12_interfaz.md §5).
    default: str = ""
    # 'text' | 'list' | 'json' | 'file' | 'files'. 'list' is a
    # multi-line field: one entry per line, saved separated by commas.
    # The others hold files (README of canone, «Configuración de cada
    # despliegue»): 'json', one saved on one line; 'file', any other, in
    # base64; 'files', one per Android app, as a JSON object of base64.
    kind: str = "text"
    # The files its dialog offers, as in `*.jks *.keystore`.
    accepts: str = ""
    # 'repo' = goes to `.consola/config.env`, because the value is the
    # project's. 'machine' = goes to QSettings, because the value is
    # THIS machine's and writing it in each repo would be writing the
    # same thing nine times.
    scope: str = "repo"
    # (`services/params_store.py::machine_env`).
    required_by: tuple[str, ...] = field(default_factory=tuple)
    # Actions that USE the key but run without it. It appears in those
    # actions' filtered settings panel and does not block their button.
    # The difference matters: `serve_backend` never reads `API_URL`;
    # `compile_flutter` does and asks for it per step, so requiring it
    # left Backend amber for a key it would never look at
    # (docs/arquitectura/13_configuracion_y_persistencia.md).
    used_by: tuple[str, ...] = field(default_factory=tuple)
    # The `Settings` field the repo declares when the key applies to it:
    # `TURN_IP` only means something to an app with calls, the one that
    # reads `turn_secret` (ADR-0085). Without it, the form does not show
    # the key (`widgets/env_panel.py`).
    needs: str = ""
    # The machine of «Máquinas de runners» the key is of
    # (`own_runners.SYSTEM_MACHINES`): the actions of `required_by` and
    # `used_by` look at it only while that machine is chosen, so a
    # Windows PC by SSH asks nothing when Windows has another machine.
    machine: str = ""

    @property
    def display(self) -> str:
        """Return how the key reads in the form."""
        return QCoreApplication.translate("settings", self.label) if self.label else self.key


# The runner keys are claimed by the machines chosen in «Máquinas de
# runners» (`AxisDef.requires_env` and `uses_env` of the catalog): only
# those of the chosen machines show. These three buttons read some
# without choosing a machine there, and only those of the machine
# chosen (`Setting.machine`).
_RUNNER_JOBS = ("runner_jobs",)
# The button that reads the runner machines by SSH, with no axis.
_RUNNERS_STATUS = ("runners_status",)
# The buttons of the testing machine.
_TESTING = ("manage_test_distro",)
# VPS keys any operation reaching the server needs.
_VPS_REACH = (
    "ssh_login",
    "health_check",
    "run_command",
    "upload_to_vps",
    "install_software",
    "bootstrap_vps",
    "load_credentials",
    "deploy_version",
    "view_logs",
    "systemd_action",
    "revoke_ssh",
    "clean_vps",
    "view_events",
    "ssh_tunnel",
)
# «Publicar versión» asks for them per step
# (`services/catalog.py::PUBLISH_RELEASE_STEPS`): creating the tag does
# not reach the VPS.
_VPS_STEPS = ("publish_release",)

# Only those of the database without a `scope` axis: those with one
# declare their keys on the axis (`services/catalog.py::_scope_axis`),
# since they depend on the chosen scope. These go always to the local
# database (ADR-0060). The tunnel goes to the VPS, without them.
_DB_FIXED = (
    "bootstrap_db",
    "migrate_db",
    "backup_db",
    "restore_db",
    "enable_extensions",
    "reinit_migrations",
    "teardown_db",
)
# Those that run SQL as the local superuser. «Reconstruir base» asks for
# them in its «Borrar tablas» step, which exists only locally.
_PG_FIXED = ("bootstrap_db", "teardown_db", "enable_extensions", "reinit_migrations")

# Those that load the credentials on the VPS.
_LOADS = ("load_credentials", "bootstrap_vps")

SETTINGS: tuple[Setting, ...] = (
    # --- Server ---
    #
    # The Flutter build requires it, compiling it inside the app.
    # `run_mobile` falls back on this session's backend URL if empty.
    Setting(
        "API_URL",
        QT_TRANSLATE_NOOP("settings", "Server"),
        QT_TRANSLATE_NOOP("settings", "URL publica de la API"),
        required_by=("build_flutter",),
        used_by=("backend", "run_mobile"),
    ),
    # --- Cloudflare ---
    Setting(
        "CF_API_TOKEN",
        QT_TRANSLATE_NOOP("settings", "Cloudflare"),
        QT_TRANSLATE_NOOP("settings", "API token"),
        secret=True,
        required_by=("update_cloudflare",),
    ),
    Setting(
        "CF_DOMAIN_NAME",
        QT_TRANSLATE_NOOP("settings", "Cloudflare"),
        QT_TRANSLATE_NOOP("settings", "Dominio"),
        required_by=("update_cloudflare",),
    ),
    # --- VPS ---
    # «Refrescar known_hosts» only forgets this host in known_hosts:
    # it needs the IP, not the account nor the key.
    Setting(
        "VPS_IP",
        QT_TRANSLATE_NOOP("settings", "VPS"),
        QT_TRANSLATE_NOOP("settings", "IP del servidor"),
        required_by=(*_VPS_REACH, "refresh_known_host"),
        used_by=_VPS_STEPS,
    ),
    Setting(
        "ROOT_USER",
        QT_TRANSLATE_NOOP("settings", "VPS"),
        QT_TRANSLATE_NOOP("settings", "Usuario root"),
        default="root",
        required_by=("install_software", "bootstrap_vps"),
    ),
    # The password of the provider, for the first entry only: «Poner la
    # llave» enters with it once and leaves the key. Empty, it is asked.
    # After `install.py` root no longer enters.
    Setting(
        "ROOT_PASSWORD",
        QT_TRANSLATE_NOOP("settings", "VPS"),
        QT_TRANSLATE_NOOP("settings", "Contraseña de root"),
        secret=True,
        used_by=("bootstrap_vps",),
    ),
    # The account that administers the VPS: the `--admin` of
    # `install.py`. No default, because canone does not let it be named
    # like the app (ADR-0087 of canone).
    Setting(
        "VPS_USER",
        QT_TRANSLATE_NOOP("settings", "VPS"),
        QT_TRANSLATE_NOOP("settings", "Usuario de despliegue"),
        required_by=_VPS_REACH,
        used_by=_VPS_STEPS,
    ),
    # That account's password, which `sudo` asks for. Empty, Consola
    # asks once per session and keeps it only in memory.
    Setting(
        "SUDO_PASSWORD",
        QT_TRANSLATE_NOOP("settings", "VPS"),
        QT_TRANSLATE_NOOP("settings", "Contraseña de sudo"),
        secret=True,
        used_by=(
            "install_software",
            "bootstrap_vps",
            "load_credentials",
            "publish_release",
            "deploy_version",
            "systemd_action",
            "view_logs",
            "rebuild_db",
            "run_seeders",
            "run_mock_seeders",
            "health_check",
            "clean_vps",
        ),
    ),
    Setting(
        "VPS_KEY_NAME",
        QT_TRANSLATE_NOOP("settings", "VPS"),
        QT_TRANSLATE_NOOP("settings", "Nombre de la llave SSH"),
        required_by=_VPS_REACH,
        used_by=_VPS_STEPS,
    ),
    Setting(
        "VPS_DEPLOY_DIR",
        QT_TRANSLATE_NOOP("settings", "VPS"),
        QT_TRANSLATE_NOOP("settings", "Directorio de despliegue"),
        required_by=("upload_to_vps",),
    ),
    # The arguments of `install.py` that change between deployments
    # (ADR-0063). The domain is the landing's; the other pieces hang
    # from it (`app.<domain>`, `panel.<domain>`).
    Setting(
        "DOMAIN",
        QT_TRANSLATE_NOOP("settings", "VPS"),
        QT_TRANSLATE_NOOP("settings", "Dominio"),
        used_by=("bootstrap_vps",),
    ),
    # Its Valkey's `maxmemory`, like `256mb`. It wins: empty,
    # «Configurar VPS» computes it with `VALKEY_PERCENT` of the VPS's
    # memory (ADR-0086). The watermark is that, with the RAM the status
    # bar read (`EnvPanel.set_vps_memory`).
    Setting(
        "VALKEY_MEMORY",
        QT_TRANSLATE_NOOP("settings", "VPS"),
        QT_TRANSLATE_NOOP("settings", "Memoria de Valkey"),
        used_by=("bootstrap_vps",),
    ),
    # Only for computing `VALKEY_MEMORY` when it is empty. Valkey fixes
    # no share of a machine it shares with PostgreSQL and the server:
    # an eighth leaves a quarter at most while it saves its `.rdb`,
    # which may double it.
    Setting(
        "VALKEY_PERCENT",
        QT_TRANSLATE_NOOP("settings", "VPS"),
        QT_TRANSLATE_NOOP("settings", "% de RAM para Valkey"),
        default="12.5",
        used_by=("bootstrap_vps",),
    ),
    # `--turn-ip`: the public IPv4, when the interface only has a
    # private one. `--turn` is no key: it goes when the repo's Settings
    # declares `turn_secret` (`canone.calls`, ADR-0085).
    Setting(
        "TURN_IP",
        QT_TRANSLATE_NOOP("settings", "VPS"),
        QT_TRANSLATE_NOOP("settings", "IP pública para TURN"),
        used_by=("bootstrap_vps",),
        needs="turn_secret",
    ),
    # `--logs-ip`: the address Equipaggio gave this machine. The
    # destination and key are Equipaggio's, and go in the Machine group.
    Setting(
        "LOGS_IP",
        QT_TRANSLATE_NOOP("settings", "VPS"),
        QT_TRANSLATE_NOOP("settings", "IP del túnel de logs"),
        used_by=("bootstrap_vps", "install_software"),
    ),
    # Behind the NAT of the provider (`nat.md` of canone): the port it
    # forwards to the VPS's 22, and the addresses its TCP proxy reaches
    # the VPS from, one `--proxy` of `install.py` each. Empty, Consola
    # does what it does on a VPS with its own IPv4. Two keys and not one
    # «NAT» flag: another provider may forward the port without a proxy.
    Setting(
        "VPS_SSH_PORT",
        QT_TRANSLATE_NOOP("settings", "VPS"),
        QT_TRANSLATE_NOOP("settings", "Puerto SSH"),
        default="22",
        used_by=(*_VPS_REACH, *_VPS_STEPS, "refresh_known_host"),
    ),
    Setting(
        "VPS_PROXY",
        QT_TRANSLATE_NOOP("settings", "NAT"),
        QT_TRANSLATE_NOOP("settings", "Proxy TCP del proveedor"),
        kind="list",
        used_by=("bootstrap_vps",),
    ),
    # The other domains Postfix receives for, besides the host of
    # `--mail`: one `--mail-domain` of `install.py` each («Correo» of
    # canone's despliegue.md). Each run passes the whole list: a domain
    # left out stops being received.
    Setting(
        "MAIL_DOMAINS",
        QT_TRANSLATE_NOOP("settings", "VPS"),
        QT_TRANSLATE_NOOP("settings", "Dominios que recibe Postfix"),
        kind="list",
        used_by=("bootstrap_vps",),
        needs="mail_secret",
    ),
    # --- Database ---
    #
    # The local database's, save `DB_EXTENSIONS`, which is also the
    # VPS's: the database buttons reach the VPS's through canone's
    # `database.py`, which reads none of the others (ADR-0082).
    #
    # Empty, the role is the deployment user itself
    # (`Config._dynamic_default`).
    Setting(
        "DB_USER",
        QT_TRANSLATE_NOOP("settings", "Base de datos"),
        QT_TRANSLATE_NOOP("settings", "Rol de la base"),
        required_by=_DB_FIXED,
    ),
    Setting(
        "DB_NAME",
        QT_TRANSLATE_NOOP("settings", "Base de datos"),
        QT_TRANSLATE_NOOP("settings", "Base de datos"),
        required_by=_DB_FIXED,
    ),
    Setting(
        "DB_PASSWORD",
        QT_TRANSLATE_NOOP("settings", "Base de datos"),
        QT_TRANSLATE_NOOP("settings", "Password de la base"),
        secret=True,
        required_by=_DB_FIXED,
    ),
    # Where `backup_db` dumps fall and where `restore_db` reads them
    # from. Relative resolves against the repo's root; absolute is used
    # as is, which lets them leave the repo: `.backups/` is in no
    # `.gitignore` by default, and a dump with real data stays ready to
    # commit with no warning.
    #
    # `used_by` and not `required_by`: both have a `default`, and a key
    # with a default never counts as missing (`Config.get`), so
    # requiring them would leave no button amber. `used_by` makes them
    # appear in these two buttons' filtered settings panel.
    Setting(
        "BACKUP_DIR",
        QT_TRANSLATE_NOOP("settings", "Base de datos"),
        QT_TRANSLATE_NOOP("settings", "Carpeta de respaldos"),
        default=".backups",
        used_by=("backup_db", "restore_db"),
    ),
    # How many dumps survive rotation. Configuration and not an axis by
    # the same criterion as `DB_EXTENSIONS`: a datum the task reads, not
    # a decision of the run. How many backups a project keeps does not
    # change between two presses of the button.
    Setting(
        "BACKUP_KEEP",
        QT_TRANSLATE_NOOP("settings", "Base de datos"),
        QT_TRANSLATE_NOOP("settings", "Respaldos a conservar"),
        default="7",
        used_by=("backup_db",),
    ),
    Setting(
        "PG_SUPERUSER",
        QT_TRANSLATE_NOOP("settings", "Base de datos"),
        QT_TRANSLATE_NOOP("settings", "Superusuario Postgres"),
        default="postgres",
        required_by=_PG_FIXED,
    ),
    Setting(
        "PG_PASSWORD",
        QT_TRANSLATE_NOOP("settings", "Base de datos"),
        QT_TRANSLATE_NOOP("settings", "Password del superusuario"),
        secret=True,
        required_by=_PG_FIXED,
    ),
    # Configuration and not a run parameter: which extensions the schema
    # needs is a property of the project. It comes from no Postgres
    # catalog, since `pg_available_extensions` says what CAN be created
    # (hundreds with contrib) and `pg_extension` what IS created, nor
    # from migrations, which with `--autogenerate` never write a `CREATE
    # EXTENSION`. It is declared.
    #
    # No default: an empty list means none. canone installs PostGIS only
    # if the app uses it, and an extension nobody uses would land in
    # every VPS (ADR-0071).
    Setting(
        "DB_EXTENSIONS",
        QT_TRANSLATE_NOOP("settings", "Base de datos"),
        QT_TRANSLATE_NOOP("settings", "Extensiones de Postgres"),
        kind="list",
        # Also the VPS's: PostGIS's package (`canone.packages`) and
        # `--extension` of `install.py` come from here.
        used_by=("bootstrap_db", "enable_extensions", "install_software", "bootstrap_vps"),
    ),
    # --- GitHub ---
    #
    # The repo's name on the VPS comes from it (`vps.repo_name`).
    Setting(
        "GIT_REPO_URL",
        QT_TRANSLATE_NOOP("settings", "GitHub"),
        QT_TRANSLATE_NOOP("settings", "URL del repositorio"),
        used_by=("upload_to_vps",),
    ),
    # `--private`: the VPS downloads the release with a token. `si` or
    # `no`.
    Setting(
        "PRIVATE",
        QT_TRANSLATE_NOOP("settings", "GitHub"),
        QT_TRANSLATE_NOOP("settings", "Repo privado"),
        used_by=("bootstrap_vps", "load_credentials"),
    ),
    # --- Credentials ---
    #
    # The two `credentials.py` receives with a fixed name, besides the
    # repo's `Settings` fields, added to this group on opening it
    # (`services/fields.py`, ADR-0063).
    #
    # The local database of a canone repo: `app_database_url` of its
    # development credentials (ADR-0069). On the VPS `install.py` writes
    # it.
    Setting(
        "DATABASE_URL",
        QT_TRANSLATE_NOOP("settings", "Credenciales"),
        QT_TRANSLATE_NOOP("settings", "Base de desarrollo"),
        secret=True,
        used_by=("backend", "migrate_db"),
    ),
    # The local Valkey, the same way: `app_valkey_url` of the
    # development credentials. On the VPS `install.py` writes the
    # socket of its instance, and `credentials.py` refuses it.
    Setting(
        "VALKEY_URL",
        QT_TRANSLATE_NOOP("settings", "Credenciales"),
        QT_TRANSLATE_NOOP("settings", "Valkey de desarrollo"),
        secret=True,
        used_by=("backend",),
        needs="valkey_url",
    ),
    # The secret of the local coturn, the same way: on the VPS
    # `install.py` generates it once (ADR-0085).
    Setting(
        "TURN_SECRET",
        QT_TRANSLATE_NOOP("settings", "Credenciales"),
        QT_TRANSLATE_NOOP("settings", "Secreto TURN de desarrollo"),
        secret=True,
        used_by=("backend",),
        needs="turn_secret",
    ),
    # The secret Postfix hands its mail to the app with, the same way:
    # on the VPS `install.py --mail` generates it once («Correo» of
    # canone's despliegue.md).
    Setting(
        "MAIL_SECRET",
        QT_TRANSLATE_NOOP("settings", "Credenciales"),
        QT_TRANSLATE_NOOP("settings", "Secreto de correo de desarrollo"),
        secret=True,
        used_by=("backend",),
        needs="mail_secret",
    ),
    # The code that registers the first superadmin («Superadministrador»
    # of canone's autenticacion.md). Empty, Consola generates one when
    # it loads it on the VPS, saves it here and shows it.
    Setting(
        "SETUP_CODE",
        QT_TRANSLATE_NOOP("settings", "Credenciales"),
        QT_TRANSLATE_NOOP("settings", "Código de instalación"),
        used_by=("load_credentials", "load_setup_code", "bootstrap_vps"),
        needs="setup_code",
    ),
    Setting(
        "RESTIC_PASSWORD",
        QT_TRANSLATE_NOOP("settings", "Credenciales"),
        QT_TRANSLATE_NOOP("settings", "Contraseña de restic"),
        secret=True,
        # Empty, it does not block: «Cargar credenciales» can generate
        # it, and stops if it is not chosen.
        used_by=("load_credentials", "vps_backups"),
    ),
    # The read-only token the VPS downloads a private repo's release
    # with, and CI installs Equipaggio's packages with (ADR-0105).
    Setting(
        "GITHUB_TOKEN",
        QT_TRANSLATE_NOOP("settings", "Credenciales"),
        QT_TRANSLATE_NOOP("settings", "Token de GitHub"),
        secret=True,
        used_by=("load_credentials",),
        required_by=("upload_token",),
    ),
    # The upload key that signs the Android apps, as CI receives it in
    # its secrets of the same names (ADR-0103): the .jks in base64.
    Setting(
        "UPLOAD_KEYSTORE",
        QT_TRANSLATE_NOOP("settings", "Firma de Android"),
        QT_TRANSLATE_NOOP("settings", "Llave de subida"),
        secret=True,
        kind="file",
        accepts="*.jks *.keystore",
        used_by=("build_flutter", *_LOADS),
        required_by=("upload_signing",),
    ),
    Setting(
        "UPLOAD_STORE_PASSWORD",
        QT_TRANSLATE_NOOP("settings", "Firma de Android"),
        QT_TRANSLATE_NOOP("settings", "Contraseña del almacén"),
        secret=True,
        used_by=("build_flutter", *_LOADS),
        required_by=("upload_signing",),
    ),
    Setting(
        "UPLOAD_KEY_ALIAS",
        QT_TRANSLATE_NOOP("settings", "Firma de Android"),
        QT_TRANSLATE_NOOP("settings", "Alias de la llave"),
        used_by=("build_flutter", *_LOADS),
        required_by=("upload_signing",),
    ),
    Setting(
        "UPLOAD_KEY_PASSWORD",
        QT_TRANSLATE_NOOP("settings", "Firma de Android"),
        QT_TRANSLATE_NOOP("settings", "Contraseña de la llave"),
        secret=True,
        used_by=("build_flutter", *_LOADS),
        required_by=("upload_signing",),
    ),
    # The certificates Play signs each app with, as it gives them: a zip
    # per app. «Cargar credenciales» takes from them the origins, the
    # SMS hashes and assetlinks.json (`services/play.py`, ADR-0162).
    Setting(
        "PLAY_CERTIFICATES",
        QT_TRANSLATE_NOOP("settings", "Firma de Android"),
        QT_TRANSLATE_NOOP("settings", "Certificados de Play"),
        kind="files",
        accepts="*.zip",
        used_by=_LOADS,
    ),
    # --- Server ---
    Setting(
        "SERVER_DIR",
        QT_TRANSLATE_NOOP("settings", "Server"),
        QT_TRANSLATE_NOOP("settings", "Carpeta del server"),
        default="server",
        used_by=("load_credentials",),
    ),
    # --- Builds ---
    #
    # Where each `build_flutter` build lands, relative to the app's
    # folder. Empty, where the framework leaves it, and the watermark is
    # that folder (`EnvPanel._build_folder`). With a value, the build
    # copies there. No `used_by`: each platform's checkbox claims them
    # (`AxisDef.uses_env` of the catalog), and only those of the checked
    # platforms show.
    *(
        Setting(f"BUILD_OUT_{key}", QT_TRANSLATE_NOOP("settings", "Builds"), label)
        for key, label in (
            ("APK", QT_TRANSLATE_NOOP("settings", "Carpeta del build APK")),
            ("AAB", QT_TRANSLATE_NOOP("settings", "Carpeta del build AAB")),
            ("WEB", QT_TRANSLATE_NOOP("settings", "Carpeta del build web")),
            ("WINDOWS", QT_TRANSLATE_NOOP("settings", "Carpeta del build Windows")),
            ("LINUX", QT_TRANSLATE_NOOP("settings", "Carpeta del build Linux")),
            ("MACOS", QT_TRANSLATE_NOOP("settings", "Carpeta del build macOS")),
            ("IPA", QT_TRANSLATE_NOOP("settings", "Carpeta del build iOS")),
        )
    ),
    # --- Brand ---
    #
    # The logo belongs to the repo and Consola rasterizes it for each
    # app and the executable. No default: a repo without a logo has no
    # icons to generate. By convention the three SVGs live in `brand/`
    # (ADR-0056).
    Setting(
        "BRAND_ICON",
        QT_TRANSLATE_NOOP("settings", "Marca"),
        QT_TRANSLATE_NOOP("settings", "Logo (SVG)"),
        required_by=("generate_icons",),
        used_by=("build_binary",),
    ),
    # The front layer of Android's adaptive icon: the same logo, with
    # the margin the system's crop demands. Only the Flutter app whose
    # pubspec declares `adaptive_icon_foreground` asks for it, and there
    # missing is an error.
    Setting(
        "BRAND_ICON_FOREGROUND",
        QT_TRANSLATE_NOOP("settings", "Marca"),
        QT_TRANSLATE_NOOP("settings", "Capa frontal Android (SVG)"),
        used_by=("generate_icons",),
    ),
    # A PWA's maskable icon: a full-bleed background and the logo inside
    # the central 80 % circle, which Android does not crop. Only the SPA
    # whose manifest declares a `maskable` icon asks for it.
    Setting(
        "BRAND_ICON_MASKABLE",
        QT_TRANSLATE_NOOP("settings", "Marca"),
        QT_TRANSLATE_NOOP("settings", "Ícono maskable de PWA (SVG)"),
        used_by=("generate_icons",),
    ),
    # --- Screenshots ---
    #
    # The camera is a script of the repo (Playwright, `flutter drive`):
    # Consola runs it and does not ask what it does inside. No default:
    # no repo has a camera until it writes one. It only runs with
    # Consola's kit, so it goes in .consola/camera/, versioned, and what
    # it generates in .consola/screenshots/ and .consola/publishable/,
    # which .consola/.gitignore ignores (ADR-0087).
    Setting(
        "SHOTS_CMD",
        QT_TRANSLATE_NOOP("settings", "Capturas"),
        QT_TRANSLATE_NOOP("settings", "Comando para capturas"),
        required_by=("shoot_screens",),
    ),
    Setting(
        "SHOTS_RAW",
        QT_TRANSLATE_NOOP("settings", "Capturas"),
        QT_TRANSLATE_NOOP("settings", "Carpeta de capturas crudas"),
        default=".consola/screenshots",
        used_by=("shoot_screens", "render_shots", "screenshots"),
    ),
    Setting(
        "SHOTS_PUBLISH",
        QT_TRANSLATE_NOOP("settings", "Capturas"),
        QT_TRANSLATE_NOOP("settings", "Carpeta de la landing"),
        default="landing/static/screenshots",
        used_by=("render_shots", "screenshots"),
    ),
    # Any destination that is not the landing (stores, manual, social,
    # press kit): one folder per destination, with its manifest. They
    # are deliverables, not the site's.
    Setting(
        "SHOTS_DIST",
        QT_TRANSLATE_NOOP("settings", "Capturas"),
        QT_TRANSLATE_NOOP("settings", "Carpeta de los demás destinos"),
        default=".consola/publishable",
        used_by=("render_shots", "screenshots", "generate_icons"),
    ),
    # --- Machine ---
    #
    # `scope='machine'`: these belong to the machine, not the project.
    # In `config.env` the same value would be written in each repo, and
    # nine copies of a datum are eight chances to disagree.
    # The `.pub` of the key whose private half is kept off this machine
    # (a physical key, a USB): with `VPS_KEY_NAME`'s, they are the two
    # `--key` and two `--signer` of `install.py`. It is one for all
    # VPSs, and its file sits in `~/.ssh` like the local key's.
    Setting(
        "OFFLINE_KEY",
        QT_TRANSLATE_NOOP("settings", "General"),
        QT_TRANSLATE_NOOP("settings", "Llave externa"),
        default="~/.ssh/vps_offline.pub",
        scope="machine",
        used_by=("bootstrap_vps",),
    ),
    # The local canone copy: the programs Consola uploads to the VPS
    # come from its `plantilla/infra/` (ADR-0059).
    Setting(
        "CANONE_DIR",
        QT_TRANSLATE_NOOP("settings", "General"),
        QT_TRANSLATE_NOOP("settings", "Carpeta de canone"),
        scope="machine",
        required_by=(
            "install_software",
            "bootstrap_vps",
            "load_credentials",
            "clean_vps",
            "create_skeleton",
            "verify_canone",
            "update_copies",
            "read_conventions",
            "verify_repos",
            "runner_machines",
            "runner_jobs",
            "runners_status",
            "prepare_machine",
        ),
    ),
    # The API key of Equipaggio, made in its panel: Consola asks with it
    # for the credentials of every product (ADR-0140). It shows with
    # «Cargar credenciales» open, whatever is checked (ADR-0141).
    Setting(
        "EQUIPAGGIO_API_KEY",
        QT_TRANSLATE_NOOP("settings", "General"),
        QT_TRANSLATE_NOOP("settings", "Clave de API de Equipaggio"),
        secret=True,
        scope="machine",
        used_by=("load_credentials",),
    ),
    # `--logs` and `--logs-key`: Equipaggio's WireGuard endpoint and its
    # public key. They are the same for all VPSs sending it their
    # journal.
    Setting(
        "LOGS",
        QT_TRANSLATE_NOOP("settings", "General"),
        QT_TRANSLATE_NOOP("settings", "Destino de logs"),
        scope="machine",
        used_by=("bootstrap_vps", "install_software"),
    ),
    Setting(
        "LOGS_KEY",
        QT_TRANSLATE_NOOP("settings", "General"),
        QT_TRANSLATE_NOOP("settings", "Llave de logs"),
        scope="machine",
        used_by=("bootstrap_vps",),
    ),
    # runner.md of canone: the machines of the runners of their own.
    # The data of each are kept, and «Máquinas de runners» chooses
    # which.
    # «Jobs a la vez» is `runner.py --jobs`: it belongs to the machine,
    # since it holds for every repo and depends on its cores and memory,
    # and each install sets it again.
    Setting(
        "LINUX_RUNNER_HOST",
        QT_TRANSLATE_NOOP("settings", "Runner de Linux"),
        QT_TRANSLATE_NOOP("settings", "Host SSH"),
        scope="machine",
        machine="ssh",
        used_by=_RUNNERS_STATUS,
    ),
    Setting(
        "LINUX_RUNNER_PORT",
        QT_TRANSLATE_NOOP("settings", "Runner de Linux"),
        QT_TRANSLATE_NOOP("settings", "Puerto SSH"),
        default="22",
        scope="machine",
        machine="ssh",
        used_by=_RUNNERS_STATUS,
    ),
    Setting(
        "LINUX_RUNNER_USER",
        QT_TRANSLATE_NOOP("settings", "Runner de Linux"),
        QT_TRANSLATE_NOOP("settings", "Cuenta SSH"),
        default="root",
        scope="machine",
        machine="ssh",
        used_by=_RUNNERS_STATUS,
    ),
    Setting(
        "LINUX_RUNNER_KEY",
        QT_TRANSLATE_NOOP("settings", "Runner de Linux"),
        QT_TRANSLATE_NOOP("settings", "Llave SSH de ~/.ssh"),
        scope="machine",
        machine="ssh",
        used_by=_RUNNERS_STATUS,
    ),
    Setting(
        "LINUX_RUNNER_JOBS",
        QT_TRANSLATE_NOOP("settings", "Runner de Linux"),
        QT_TRANSLATE_NOOP("settings", "Jobs a la vez por SSH"),
        default="1",
        scope="machine",
        machine="ssh",
    ),
    # What the jobs of a machine take at most, together: `4G` or `50%`
    # (`runner.py --memory`, `runner.ps1 -Memory`).
    Setting(
        "LINUX_RUNNER_MEMORY",
        QT_TRANSLATE_NOOP("settings", "Runner de Linux"),
        QT_TRANSLATE_NOOP("settings", "Memoria de los jobs por SSH"),
        default="90%",
        scope="machine",
        machine="ssh",
    ),
    # «Linux local»: a distro of WSL on Windows, a container of
    # systemd-nspawn on Linux (`tasks/runners.py`).
    Setting(
        "WSL_RUNNER_DISTRO",
        QT_TRANSLATE_NOOP("settings", "Runner de Linux"),
        QT_TRANSLATE_NOOP("settings", "Distro local"),
        default="runner",
        scope="machine",
        machine="wsl",
    ),
    # Where «Crear distro» leaves it. Empty, where WSL leaves it, or
    # /var/lib/machines/<distro> on Linux; the watermark is the real
    # folder (`MachinePanel.refresh_defaults`).
    Setting(
        "WSL_RUNNER_DIR",
        QT_TRANSLATE_NOOP("settings", "Runner de Linux"),
        QT_TRANSLATE_NOOP("settings", "Carpeta de la distro"),
        scope="machine",
        machine="wsl",
    ),
    Setting(
        "WSL_RUNNER_JOBS",
        QT_TRANSLATE_NOOP("settings", "Runner de Linux"),
        QT_TRANSLATE_NOOP("settings", "Jobs locales a la vez"),
        default="1",
        scope="machine",
        machine="wsl",
    ),
    # A percentage is of what WSL takes, «Memoria de WSL».
    Setting(
        "WSL_RUNNER_MEMORY",
        QT_TRANSLATE_NOOP("settings", "Runner de Linux"),
        QT_TRANSLATE_NOOP("settings", "Memoria de los jobs locales"),
        default="90%",
        scope="machine",
        machine="wsl",
    ),
    # The `memory` of `.wslconfig`, for every distro (`wsl_config.py`),
    # that «Máquinas de runners» writes with «Linux local» on Windows
    # (ADR-0135). Empty, WSL takes half of the RAM: the watermark is
    # that size (`MachinePanel.refresh_defaults`).
    Setting(
        "WSL_MEMORY",
        QT_TRANSLATE_NOOP("settings", "Runner de Linux"),
        QT_TRANSLATE_NOOP("settings", "Memoria de WSL"),
        scope="machine",
        machine="wsl",
    ),
    # A Windows PC with OpenSSH, entered with an administrator account.
    Setting(
        "WINDOWS_RUNNER_HOST",
        QT_TRANSLATE_NOOP("settings", "Runner de Windows"),
        QT_TRANSLATE_NOOP("settings", "Host SSH"),
        scope="machine",
        machine="windows_ssh",
        used_by=_RUNNER_JOBS + _RUNNERS_STATUS,
    ),
    Setting(
        "WINDOWS_RUNNER_PORT",
        QT_TRANSLATE_NOOP("settings", "Runner de Windows"),
        QT_TRANSLATE_NOOP("settings", "Puerto SSH"),
        default="22",
        scope="machine",
        machine="windows_ssh",
        used_by=_RUNNER_JOBS + _RUNNERS_STATUS,
    ),
    Setting(
        "WINDOWS_RUNNER_USER",
        QT_TRANSLATE_NOOP("settings", "Runner de Windows"),
        QT_TRANSLATE_NOOP("settings", "Cuenta SSH"),
        scope="machine",
        machine="windows_ssh",
        used_by=_RUNNER_JOBS + _RUNNERS_STATUS,
    ),
    Setting(
        "WINDOWS_RUNNER_KEY",
        QT_TRANSLATE_NOOP("settings", "Runner de Windows"),
        QT_TRANSLATE_NOOP("settings", "Llave SSH de ~/.ssh"),
        scope="machine",
        machine="windows_ssh",
        used_by=_RUNNER_JOBS + _RUNNERS_STATUS,
    ),
    Setting(
        "WINDOWS_RUNNER_JOBS",
        QT_TRANSLATE_NOOP("settings", "Runner de Windows"),
        QT_TRANSLATE_NOOP("settings", "Jobs a la vez por SSH"),
        default="1",
        scope="machine",
        machine="windows_ssh",
    ),
    Setting(
        "WINDOWS_RUNNER_MEMORY",
        QT_TRANSLATE_NOOP("settings", "Runner de Windows"),
        QT_TRANSLATE_NOOP("settings", "Memoria de los jobs por SSH"),
        default="90%",
        scope="machine",
        machine="windows_ssh",
    ),
    Setting(
        "WINDOWS_PC_RUNNER_JOBS",
        QT_TRANSLATE_NOOP("settings", "Runner de Windows"),
        QT_TRANSLATE_NOOP("settings", "Jobs locales a la vez"),
        default="1",
        scope="machine",
        machine="windows",
    ),
    Setting(
        "WINDOWS_PC_RUNNER_MEMORY",
        QT_TRANSLATE_NOOP("settings", "Runner de Windows"),
        QT_TRANSLATE_NOOP("settings", "Memoria de los jobs locales"),
        default="90%",
        scope="machine",
        machine="windows",
    ),
    # The testing machine (`pruebas.md` of canone, `tasks/testing.py`).
    Setting(
        "TEST_DISTRO",
        QT_TRANSLATE_NOOP("settings", "Pruebas"),
        QT_TRANSLATE_NOOP("settings", "Distro de pruebas"),
        default="testing",
        scope="machine",
        required_by=_TESTING,
    ),
    # Its disk in `wsl` (`machine` on Linux), and its copy for restoring
    # if «Carpeta de la copia de pruebas» is empty.
    Setting(
        "TEST_DIR",
        QT_TRANSLATE_NOOP("settings", "Pruebas"),
        QT_TRANSLATE_NOOP("settings", "Carpeta de pruebas"),
        scope="machine",
        required_by=_TESTING,
    ),
    # Where `clean.tar.gz` goes; empty, in «Carpeta de pruebas». «Distro
    # de pruebas» reads it to know if «Restaurar desde la copia» can be
    # checked (`catalog.TEST_ACTIONS`).
    Setting(
        "TEST_COPY_DIR",
        QT_TRANSLATE_NOOP("settings", "Pruebas"),
        QT_TRANSLATE_NOOP("settings", "Carpeta de la copia de pruebas"),
        scope="machine",
        used_by=_TESTING,
    ),
)

GROUP_ORDER = (
    QT_TRANSLATE_NOOP("settings", "Server"),
    QT_TRANSLATE_NOOP("settings", "Cloudflare"),
    QT_TRANSLATE_NOOP("settings", "VPS"),
    QT_TRANSLATE_NOOP("settings", "NAT"),
    QT_TRANSLATE_NOOP("settings", "Base de datos"),
    QT_TRANSLATE_NOOP("settings", "GitHub"),
    QT_TRANSLATE_NOOP("settings", "Credenciales"),
    QT_TRANSLATE_NOOP("settings", "Firma de Android"),
    QT_TRANSLATE_NOOP("settings", "Builds"),
    QT_TRANSLATE_NOOP("settings", "Marca"),
    QT_TRANSLATE_NOOP("settings", "Capturas"),
    QT_TRANSLATE_NOOP("settings", "General"),
    QT_TRANSLATE_NOOP("settings", "Runner de Linux"),
    QT_TRANSLATE_NOOP("settings", "Runner de Windows"),
    QT_TRANSLATE_NOOP("settings", "Pruebas"),
)

# The repo's guards (`PROTECT_*`) are NOT here and are no `Setting`:
# they are no datum a task consumes, since no step reads one, but a
# console decision about this repo, and they live with the others in
# `.consola/params.json` (`widgets/security_panel.py`,
# `services/params_store.py::load_protection`).


def repo_settings() -> tuple[Setting, ...]:
    """Return those written in `.consola/config.env`.

    That is what regenerates the file (`services/envfile.py`): a machine
    key there would be a project datum that is not the project's.
    """
    return tuple(s for s in SETTINGS if s.scope == "repo")


def machine_settings() -> tuple[Setting, ...]:
    """Return those saved in QSettings."""
    return tuple(s for s in SETTINGS if s.scope == "machine")


def settings_by_group(fields: tuple[Setting, ...] = ()) -> dict[str, list[Setting]]:
    """Return the schema by group.

    With the repo's `Settings` fields if given.
    """
    groups: dict[str, list[Setting]] = {g: [] for g in GROUP_ORDER}
    for s in (*SETTINGS, *fields):
        groups.setdefault(s.group, []).append(s)
    return {g: items for g, items in groups.items() if items}


def get_setting(key: str) -> Setting | None:
    """Return the key's declaration, if any."""
    for s in SETTINGS:
        if s.key == key:
            return s
    return None


def names(keys: list[str] | tuple[str, ...]) -> str:
    """Return the keys as the form labels them, comma separated.

    A label two keys share goes after its group, as the form shows it
    under its title: «Runner de Windows: Host SSH». A key with no
    declaration reads as it is.
    """
    return ", ".join(_named(k) for k in keys)


def _named(key: str) -> str:
    setting = get_setting(key)
    if setting is None:
        return key
    if sum(s.label == setting.label for s in SETTINGS) > 1:
        group = QCoreApplication.translate("settings", setting.group)
        return f"{group}: {setting.display}"
    return setting.display


# A key an action claims only with one of these machines chosen in
# «Máquinas de runners»: canone's runner programs are for a machine.
# «Estado de runners» runs them only on a machine by SSH, and «Jobs
# propios» only to install or remove a runner.
_ONLY_WITH = {
    ("CANONE_DIR", "runners_status"): {"ssh", "windows_ssh"},
    ("CANONE_DIR", "runner_jobs"): {"wsl", "ssh", "windows", "windows_ssh"},
}


def _claims(setting: Setting, capability_id: str) -> bool:
    """Return whether the action looks at the key with these machines.

    A key of a runner machine (`Setting.machine`), only while it is
    chosen; one of `_ONLY_WITH`, only with one of its machines.
    """
    chosen = {own_runners.machine(s) for s in own_runners.SYSTEM_MACHINES}
    if setting.machine and setting.machine not in chosen:
        return False
    machines = _ONLY_WITH.get((setting.key, capability_id))
    return machines is None or bool(machines & chosen)


def required_keys_for(capability_id: str) -> list[str]:
    """Return those without which the action cannot run.

    Its button stays amber.
    """
    return [
        s.key for s in SETTINGS if capability_id in s.required_by and _claims(s, capability_id)
    ]


def relevant_keys_for(capability_id: str) -> list[str]:
    """Return those the action may come to look at, required or not.

    That filters the settings panel: `API_URL` not blocking Backend does
    not mean it is not where one looks for it with that tab open.
    """
    return [
        s.key
        for s in SETTINGS
        if (capability_id in s.required_by or capability_id in s.used_by)
        and _claims(s, capability_id)
    ]
