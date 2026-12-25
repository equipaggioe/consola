"""What Consola passes to canone's programs.

`services/canone.py` builds the arguments of `install.py` and the lines
of `credentials.py` without touching the network: it tests against a
fake repo on disk.
"""

from pathlib import Path
from typing import Any, cast

import pytest

from app.services import canone, envfile, fields, process, runner
from app.services.context import TaskContext
from app.services.envfile import Config
from app.services.errors import MissingConfig, TaskError
from app.services.projects import Project
from app.services.tasks import builders, launchers

KEYS = ("ssh-ed25519 AAAA uno", "sk-ssh-ed25519@openssh.com BBBB dos")
CONFIG_PY = '''
class Settings(BaseSettings):
    """Every field is required and has no default."""

    model_config = SettingsConfigDict(env_prefix="app_")

    database_url: str
    health_token: str
    refresh_key: str
    valkey_url: str
'''

TASKS_PY = """
TASKS: dict[str, Callable[[], Awaitable[None]]] = {
    "migrate": migrate,
    "purge": events.purge,
    "sweep": files.sweep,
}
"""


def repo(tmp_path: Path, state: str = "en desarrollo", **values: str) -> tuple[Path, Config]:
    """Return a fake repo and its config."""
    (tmp_path / "README.md").write_text(f"# demo\n\nEstado: {state}\n", encoding="utf-8")
    (tmp_path / "server" / "src" / "app").mkdir(parents=True)
    (tmp_path / "server" / "src" / "app" / "config.py").write_text(CONFIG_PY, encoding="utf-8")
    (tmp_path / "server" / "src" / "app" / "tasks.py").write_text(TASKS_PY, encoding="utf-8")
    (tmp_path / "panel").mkdir()
    base = {
        "DOMAIN": "ejemplo.net",
        "VALKEY_MEMORY": "256mb",
        "VPS_USER": "pablo",
        "DB_EXTENSIONS": "",
        **values,
    }
    envfile.save_config(str(tmp_path), base, fields.field_settings(tmp_path / "server"))
    return tmp_path, Config.for_project(str(tmp_path))


def test_an_installable_the_repo_does_not_publish_is_not_asked(tmp_path: Path) -> None:
    """An APK the repo does not publish does not go as --mobile.

    With RELEASE_<PIEZA>_ANDROID in false the release has no APK:
    on 2026-11-30, deploy.py refused the release of banditore.
    """
    root, config = repo(tmp_path)
    workflows = root / ".github" / "workflows"
    workflows.mkdir(parents=True)
    (workflows / "release.yml").write_text(
        '      - run: gh release upload "$GITHUB_REF_NAME" mobile-customer.apk\n', encoding="utf-8"
    )
    variables = {"RELEASE_MOBILE_CUSTOMER_ANDROID": "false"}
    args = canone.install_args(root, config, "demo", "equipaggio", KEYS, "256mb", variables)
    assert "--mobile" not in args


def test_each_pwa_the_repo_publishes_goes_with_its_route(tmp_path: Path) -> None:
    """A PWA goes as --pwa <piece>=<route> if the repo publishes it."""
    root, config = repo(tmp_path)
    workflows = root / ".github" / "workflows"
    workflows.mkdir(parents=True)
    step = (
        "      - if: vars.RELEASE_{flag}_WEB == 'true'\n"
        "        run: >-\n"
        "          flutter build web --release --wasm --base-href /{route}/ --csp\n"
        "        working-directory: {piece}\n"
    )
    (workflows / "release.yml").write_text(
        "jobs:\n  artifact:\n"
        + step.format(flag="MOBILE_CUSTOMER", route="cliente", piece="mobile-customer")
        + step.format(flag="MOBILE_VENDOR", route="vendedor", piece="mobile-vendor"),
        encoding="utf-8",
    )
    variables = {"RELEASE_MOBILE_CUSTOMER_WEB": "true", "RELEASE_MOBILE_VENDOR_WEB": "false"}
    args = canone.install_args(root, config, "demo", "equipaggio", KEYS, "256mb", variables)
    pwas = [args[i + 1] for i, a in enumerate(args) if a == "--pwa"]
    assert pwas == ["mobile-customer=cliente"]


def test_install_args_come_from_the_repo_and_the_configuration(tmp_path: Path) -> None:
    """Install arguments come from the repo and the configuration."""
    root, config = repo(tmp_path, PRIVATE="si")
    (root / "permissions").write_text("camera\ngeolocation\n", encoding="utf-8")
    workflows = root / ".github" / "workflows"
    workflows.mkdir(parents=True)
    (workflows / "release.yml").write_text(
        "jobs:\n"
        "  desktop:\n"
        "    strategy:\n"
        "      matrix:\n"
        "        include:\n"
        "          - os: ubuntu-latest\n"
        "            archivo: desktop-linux.bin\n"
        "          - os: windows-latest\n"
        "            archivo: desktop-windows.exe\n"
        "  mobile:\n"
        '      - run: gh release upload "$GITHUB_REF_NAME" mobile-customer.apk\n',
        encoding="utf-8",
    )
    variables = {
        "RELEASE_DESKTOP_LINUX": "true",
        "RELEASE_DESKTOP_WINDOWS": "false",
        "RELEASE_MOBILE_CUSTOMER_ANDROID": "true",
    }
    args = canone.install_args(root, config, "demo", "equipaggio", KEYS, "256mb", variables)
    assert args[:7] == [
        "demo",
        "ejemplo.net",
        "256mb",
        "--owner",
        "equipaggio",
        "--admin",
        "pablo",
    ]
    assert args.count("--key") == 2
    assert args.count("--signer") == 2
    assert "--private" in args
    desktops = [args[i + 1] for i, a in enumerate(args) if a == "--desktop"]
    assert desktops == ["linux"]
    mobile = args.index("--mobile")
    assert args[mobile : mobile + 2] == ["--mobile", "mobile-customer"]
    # It has panel/, not web/ or landing/.
    sin = [args[i + 1] for i, a in enumerate(args) if a == "--without"]
    assert sin == ["web", "landing"]
    allowed = [args[i + 1] for i, a in enumerate(args) if a == "--allow"]
    assert allowed == ["camera", "geolocation"]
    assert "--turn" not in args
    assert "--logs" not in args
    assert "--development" in args


def test_each_piece_in_java_goes_to_packages_and_install(tmp_path: Path) -> None:
    """Each piece release.yml builds with java.py goes as --java."""
    root, config = repo(tmp_path)
    workflows = root / ".github" / "workflows"
    workflows.mkdir(parents=True)
    (workflows / "release.yml").write_text(
        "jobs:\n  artifact:\n      - run: python3 scripts/java.py fingerprint Afis dist\n",
        encoding="utf-8",
    )
    assert canone.package_args(root, config, "demo") == ["--java", "fingerprint"]
    args = canone.install_args(root, config, "demo", "equipaggio", KEYS, "256mb", {})
    java = args.index("--java")
    assert args[java : java + 2] == ["--java", "fingerprint"]
    assert canone.java_pieces(tmp_path / "otro") == []


def test_a_server_without_sweep_installs_without_its_timer(tmp_path: Path) -> None:
    """A server whose TASKS lacks `sweep` goes `--without sweep`."""
    root, config = repo(tmp_path)
    (root / "server" / "src" / "app" / "tasks.py").write_text(
        'TASKS = {"migrate": migrate, "purge": purge}\n', encoding="utf-8"
    )
    args = canone.install_args(root, config, "app", "duenio", KEYS, "256mb", {})
    sin = [args[i + 1] for i, a in enumerate(args) if a == "--without"]
    assert sin == ["web", "landing", "sweep"]


def test_each_task_of_timers_goes_with_its_calendar(tmp_path: Path) -> None:
    """Each task of TIMERS goes as `--task <task>=<OnCalendar>`.

    Without TIMERS no `--task` goes.
    """
    root, config = repo(tmp_path)
    args = canone.install_args(root, config, "app", "duenio", KEYS, "256mb", {})
    assert "--task" not in args
    tasks_py = root / "server" / "src" / "app" / "tasks.py"
    tasks_py.write_text(
        'TASKS = {"migrate": migrate, "alert": alert, "sweep": sweep}\n'
        'TIMERS: dict[str, str] = {"alert": "minutely"}\n',
        encoding="utf-8",
    )
    args = canone.install_args(root, config, "app", "duenio", KEYS, "256mb", {})
    assert [args[i + 1] for i, a in enumerate(args) if a == "--task"] == ["alert=minutely"]


def test_a_timer_of_a_task_that_does_not_exist_stops(tmp_path: Path) -> None:
    """A task of TIMERS that TASKS lacks stops.

    So does a calendar that is not a text.
    """
    root, config = repo(tmp_path)
    tasks_py = root / "server" / "src" / "app" / "tasks.py"
    tasks_py.write_text(
        'TASKS = {"migrate": migrate}\nTIMERS = {"alert": "minutely"}\n', encoding="utf-8"
    )
    with pytest.raises(TaskError, match="no en TASKS"):
        canone.install_args(root, config, "app", "duenio", KEYS, "256mb", {})
    tasks_py.write_text('TASKS = {"alert": alert}\nTIMERS = {"alert": MINUTE}\n', encoding="utf-8")
    with pytest.raises(TaskError, match="es un texto"):
        canone.install_args(root, config, "app", "duenio", KEYS, "256mb", {})


def test_each_task_of_browser_timers_goes_to_packages_and_install(tmp_path: Path) -> None:
    """Each task of BROWSER_TIMERS goes as `--browser <task>=<when>`.

    To `packages.py`, which installs Chromium, and to `install.py`.
    Without BROWSER_TIMERS no `--browser` goes.
    """
    root, config = repo(tmp_path)
    assert "--browser" not in canone.package_args(root, config, "demo")
    assert "--browser" not in canone.install_args(root, config, "app", "duenio", KEYS, "256mb", {})
    (root / "server" / "src" / "app" / "tasks.py").write_text(
        'TASKS = {"migrate": migrate, "attempt": attempt, "sweep": sweep}\n'
        'BROWSER_TIMERS: dict[str, str] = {"attempt": "minutely"}\n',
        encoding="utf-8",
    )
    assert canone.package_args(root, config, "demo") == ["--browser", "attempt=minutely"]
    args = canone.install_args(root, config, "app", "duenio", KEYS, "256mb", {})
    assert [args[i + 1] for i, a in enumerate(args) if a == "--browser"] == ["attempt=minutely"]
    assert "--task" not in args


def test_a_task_in_timers_and_in_browser_timers_stops(tmp_path: Path) -> None:
    """A task goes in TIMERS or in BROWSER_TIMERS, not in both.

    So does one of BROWSER_TIMERS that TASKS lacks.
    """
    root, config = repo(tmp_path)
    tasks_py = root / "server" / "src" / "app" / "tasks.py"
    tasks_py.write_text(
        'TASKS = {"attempt": attempt}\n'
        'TIMERS = {"attempt": "hourly"}\nBROWSER_TIMERS = {"attempt": "minutely"}\n',
        encoding="utf-8",
    )
    with pytest.raises(TaskError, match="en TIMERS y en BROWSER_TIMERS"):
        canone.install_args(root, config, "app", "duenio", KEYS, "256mb", {})
    tasks_py.write_text(
        'TASKS = {"migrate": migrate}\nBROWSER_TIMERS = {"attempt": "minutely"}\n',
        encoding="utf-8",
    )
    with pytest.raises(TaskError, match="en BROWSER_TIMERS y no en TASKS"):
        canone.package_args(root, config, "demo")


def test_each_worker_goes_to_install(tmp_path: Path) -> None:
    """Each task of WORKERS goes as `--worker <task>`, without seconds.

    Without WORKERS no `--worker` goes, and `packages.py` takes none.
    """
    root, config = repo(tmp_path)
    assert "--worker" not in canone.install_args(root, config, "app", "duenio", KEYS, "256mb", {})
    (root / "server" / "src" / "app" / "tasks.py").write_text(
        'TASKS = {"migrate": migrate, "mailer": mailer, "sweep": sweep}\n'
        'WORKERS: dict[str, float] = {"mailer": 1}\n',
        encoding="utf-8",
    )
    args = canone.install_args(root, config, "app", "duenio", KEYS, "256mb", {})
    assert [args[i + 1] for i, a in enumerate(args) if a == "--worker"] == ["mailer"]
    assert "--worker" not in canone.package_args(root, config, "demo")


def test_a_worker_without_its_task_or_with_a_timer_stops(tmp_path: Path) -> None:
    """A task of WORKERS that TASKS lacks stops.

    So does one that is also in TIMERS or in BROWSER_TIMERS.
    """
    root, config = repo(tmp_path)
    tasks_py = root / "server" / "src" / "app" / "tasks.py"
    tasks_py.write_text(
        'TASKS = {"migrate": migrate}\nWORKERS = {"mailer": 1}\n', encoding="utf-8"
    )
    with pytest.raises(TaskError, match="en WORKERS y no en TASKS"):
        canone.install_args(root, config, "app", "duenio", KEYS, "256mb", {})
    for timers in ("TIMERS", "BROWSER_TIMERS"):
        tasks_py.write_text(
            f'TASKS = {{"mailer": mailer}}\n{timers} = {{"mailer": "minutely"}}\n'
            'WORKERS = {"mailer": 1}\n',
            encoding="utf-8",
        )
        with pytest.raises(TaskError, match="en WORKERS y en TIMERS o BROWSER_TIMERS"):
            canone.install_args(root, config, "app", "duenio", KEYS, "256mb", {})


def test_a_server_without_tasks_stops(tmp_path: Path) -> None:
    """A server without tasks.py stops: its units run them."""
    root, config = repo(tmp_path)
    (root / "server" / "src" / "app" / "tasks.py").unlink()
    with pytest.raises(TaskError, match="tareas de canone"):
        canone.install_args(root, config, "app", "duenio", KEYS, "256mb", {})


def test_without_permissions_nothing_is_allowed(tmp_path: Path) -> None:
    """Without the repo's `permissions`, no `--allow` goes."""
    root, config = repo(tmp_path)
    assert "--allow" not in canone.install_args(
        root, config, "demo", "equipaggio", KEYS, "1mb", {}
    )


def test_the_largest_upload_comes_from_the_server_config(tmp_path: Path) -> None:
    """`UPLOAD_MB` goes as `--upload`; without it, nothing goes."""
    root, config = repo(tmp_path)
    path = root / "server" / "src" / "app" / "config.py"
    args = canone.install_args(root, config, "demo", "equipaggio", KEYS, "1mb", {})
    assert "--upload" not in args
    code = path.read_text(encoding="utf-8")
    path.write_text(f"UPLOAD_MB = 53\n{code}", encoding="utf-8")
    args = canone.install_args(root, config, "demo", "equipaggio", KEYS, "1mb", {})
    assert args[args.index("--upload") + 1] == "53"
    path.write_text(f"UPLOAD_MB: int = 50 + 3\n{code}", encoding="utf-8")
    with pytest.raises(TaskError, match="UPLOAD_MB"):
        canone.install_args(root, config, "demo", "equipaggio", KEYS, "1mb", {})


def test_valkey_memory_is_a_share_of_memtotal() -> None:
    """`VALKEY_PERCENT` of `MemTotal`, in whole MB."""
    meminfo = "MemTotal:        2014000 kB\nMemFree:          500000 kB\n"
    assert canone.valkey_memory(meminfo, "12.5") == "245mb"
    assert canone.valkey_memory(meminfo, "25") == "491mb"


@pytest.mark.parametrize("percent", ["", "doce", "0", "120"])
def test_a_wrong_percent_stops(percent: str) -> None:
    """A percent outside 0 to 100, or not a number, stops."""
    with pytest.raises(TaskError, match="% de RAM para Valkey"):
        canone.valkey_memory("MemTotal: 1000 kB\n", percent)


def test_a_repo_in_production_installs_without_the_development_mark(tmp_path: Path) -> None:
    """A repo in production installs without `--development`."""
    root, config = repo(tmp_path, state="en producción")
    assert "--development" not in canone.install_args(
        root, config, "demo", "equipaggio", KEYS, "256mb", {}
    )


def test_a_readme_without_a_state_stops(tmp_path: Path) -> None:
    """A README without its state stops: none is assumed."""
    root, config = repo(tmp_path)
    (root / "README.md").write_text("# demo\n", encoding="utf-8")
    with pytest.raises(TaskError, match="Estado"):
        canone.install_args(root, config, "demo", "equipaggio", KEYS, "256mb", {})


def test_database_py_only_receives_its_commands() -> None:
    """`database.py` only receives its own commands."""
    assert (
        canone.database_command("demo", "seed --mock")
        == "/usr/local/sbin/demo-database seed --mock"
    )
    with pytest.raises(TaskError):
        canone.database_command("demo", "empty; reboot")


def test_logs_go_all_three_or_none(tmp_path: Path) -> None:
    """The log arguments go all three or none."""
    root, config = repo(tmp_path)
    # LOGS belongs to the machine: it reaches the run from QSettings,
    # not from config.env.
    config = Config({**config.values, "LOGS": "equipaggio.net:51820"}, repo_name="demo")
    with pytest.raises(TaskError):
        canone.install_args(root, config, "demo", "equipaggio", KEYS, "256mb", {})


def _with_calls(root: Path) -> None:
    """Declare `turn_secret` in Settings: an app with calls."""
    config_py = root / "server" / "src" / "app" / "config.py"
    config_py.write_text(CONFIG_PY + "    turn_secret: str\n", encoding="utf-8")


def test_turn_ip_without_calls_stops(tmp_path: Path) -> None:
    """`TURN_IP` in a repo without `turn_secret` stops."""
    root, config = repo(tmp_path, TURN_IP="203.0.113.5")
    with pytest.raises(TaskError, match="turn_secret"):
        canone.install_args(root, config, "demo", "equipaggio", KEYS, "256mb", {})


def test_turn_comes_from_turn_secret(tmp_path: Path) -> None:
    """A Settings with `turn_secret` installs coturn, with its IP."""
    root, config = repo(tmp_path, TURN_IP="203.0.113.5")
    _with_calls(root)
    args = canone.install_args(root, config, "demo", "equipaggio", KEYS, "256mb", {})
    assert args[args.index("--turn") :][:3] == ["--turn", "--turn-ip", "203.0.113.5"]


def test_each_proxy_goes_as_its_own_flag(tmp_path: Path) -> None:
    """Each address of VPS_PROXY is a `--proxy` (`nat.md` of canone)."""
    (tmp_path / "con_proxy").mkdir()
    (tmp_path / "sin_proxy").mkdir()
    root, config = repo(tmp_path / "con_proxy", VPS_PROXY="10.0.0.57,10.0.0.58")
    args = canone.install_args(root, config, "demo", "equipaggio", KEYS, "256mb", {})
    proxies = [args[i + 1] for i, a in enumerate(args) if a == "--proxy"]
    assert proxies == ["10.0.0.57", "10.0.0.58"]
    root, config = repo(tmp_path / "sin_proxy")
    args = canone.install_args(root, config, "demo", "equipaggio", KEYS, "256mb", {})
    assert "--proxy" not in args


def _with_mail(root: Path) -> None:
    """Declare `mail_secret` in Settings: the app that sends email."""
    config_py = root / "server" / "src" / "app" / "config.py"
    config_py.write_text(
        CONFIG_PY + "    email_bounce_domain: str\n    mail_secret: str\n", encoding="utf-8"
    )


def test_mail_comes_from_mail_secret(tmp_path: Path) -> None:
    """A Settings with `mail_secret` installs Postfix for its host.

    The host is EMAIL_BOUNCE_DOMAIN. Without the field no `--mail` goes,
    and `credentials.py` never gets `mail_secret`: `install.py` writes
    it.
    """
    root, config = repo(tmp_path)
    assert "--mail" not in canone.install_args(
        root, config, "demo", "equipaggio", KEYS, "256mb", {}
    )
    assert "--mail" not in canone.package_args(root, config, "demo")
    _with_mail(root)
    config = Config(
        {**config.values, "EMAIL_BOUNCE_DOMAIN": "correo.ejemplo.net"}, repo_name="demo"
    )
    args = canone.install_args(root, config, "demo", "equipaggio", KEYS, "256mb", {})
    assert args[args.index("--mail") :][:2] == ["--mail", "correo.ejemplo.net"]
    assert canone.package_args(root, config, "demo") == ["--mail", "correo.ejemplo.net"]
    assert "MAIL_SECRET" not in [s.key for s in fields.field_settings(root / "server")]


def test_each_mail_domain_goes_as_its_own_flag(tmp_path: Path) -> None:
    """Each domain of MAIL_DOMAINS is a `--mail-domain`, after `--mail`.

    packages.py does not get them: they add no package.
    """
    root, config = repo(tmp_path)
    _with_mail(root)
    config = Config(
        {
            **config.values,
            "EMAIL_BOUNCE_DOMAIN": "correo.ejemplo.net",
            "MAIL_DOMAINS": "ejemplo.net,otro.example",
        },
        repo_name="demo",
    )
    args = canone.install_args(root, config, "demo", "equipaggio", KEYS, "256mb", {})
    assert args[args.index("--mail") :][:6] == [
        "--mail",
        "correo.ejemplo.net",
        "--mail-domain",
        "ejemplo.net",
        "--mail-domain",
        "otro.example",
    ]
    assert canone.package_args(root, config, "demo") == ["--mail", "correo.ejemplo.net"]


def test_mail_domains_without_mail_stops(tmp_path: Path) -> None:
    """`MAIL_DOMAINS` in a repo without `mail_secret` stops."""
    root, config = repo(tmp_path, MAIL_DOMAINS="ejemplo.net")
    with pytest.raises(TaskError, match="mail_secret"):
        canone.install_args(root, config, "demo", "equipaggio", KEYS, "256mb", {})


def test_central_goes_without_logs(tmp_path: Path) -> None:
    """Equipaggio installs the end of the tunnel, and sends no journal.

    It is the repo, not a choice: no other repo gets `--central`.
    """
    root, config = repo(tmp_path)
    config = Config(
        {
            **config.values,
            "LOGS": "equipaggio.net:51820",
            "LOGS_KEY": "k",
            "LOGS_IP": "10.77.0.2",
        },
        repo_name="demo",
    )
    args = canone.install_args(root, config, "demo", "equipaggio", KEYS, "256mb", {})
    assert "--central" not in args
    assert args[args.index("--logs") :][:2] == ["--logs", "equipaggio.net:51820"]
    assert canone.package_args(root, config, "demo") == ["--logs"]
    args = canone.install_args(root, config, "equipaggio", "equipaggioe", KEYS, "256mb", {})
    assert "--central" in args
    assert "--logs" not in args
    assert canone.package_args(root, config, "equipaggio") == ["--central"]


def test_mail_without_its_host_stops(tmp_path: Path) -> None:
    """`mail_secret` without EMAIL_BOUNCE_DOMAIN asks for it."""
    root, config = repo(tmp_path)
    _with_mail(root)
    with pytest.raises(MissingConfig):
        canone.install_args(root, config, "demo", "equipaggio", KEYS, "256mb", {})


def test_package_options_by_repo(tmp_path: Path) -> None:
    """The options of packages.py depend on the repo."""
    root, config = repo(tmp_path, DB_EXTENSIONS="postgis")
    assert canone.package_args(root, config, "demo") == ["--extension", "postgis"]
    _with_calls(root)
    assert canone.package_args(root, config, "demo") == ["--extension", "postgis", "--turn"]


def test_packages_come_from_packages_py(tmp_path: Path) -> None:
    """The packages are what packages.py --list prints."""
    infra = tmp_path / "canone" / "plantilla" / "infra"
    infra.mkdir(parents=True)
    (infra / "install.py").write_text("", encoding="utf-8")
    (infra / "packages.py").write_text(
        "import sys\nprint(*['base', *sys.argv[1:]], sep='\\n')\n", encoding="utf-8"
    )
    config = Config({"DB_EXTENSIONS": "postgis", "CANONE_DIR": str(tmp_path / "canone")})
    assert canone.packages(tmp_path, config, "demo") == [
        "base",
        "--list",
        "--extension",
        "postgis",
    ]


def test_without_packages_py_it_says_so(tmp_path: Path) -> None:
    """A canone copy without packages.py stops and says so."""
    infra = tmp_path / "canone" / "plantilla" / "infra"
    infra.mkdir(parents=True)
    (infra / "install.py").write_text("", encoding="utf-8")
    config = Config({"CANONE_DIR": str(tmp_path / "canone")})
    with pytest.raises(TaskError, match="packages.py"):
        canone.packages(tmp_path, config, "demo")


def test_credentials_by_source(tmp_path: Path) -> None:
    """Credentials come by source."""
    root, config = repo(tmp_path, HEALTH_TOKEN="h", REFRESH_KEY="p", RESTIC_PASSWORD="r")
    assert canone.credential_lines(root, config) == (
        "health_token=h\nrefresh_key=p\nrestic_password=r\n"
    )


def test_valkey_url_is_local_only(tmp_path: Path) -> None:
    """valkey_url goes to the local credentials, not credentials.py."""
    root, config = repo(
        tmp_path,
        DATABASE_URL="d",
        HEALTH_TOKEN="h",
        REFRESH_KEY="p",
        RESTIC_PASSWORD="r",
        VALKEY_URL="v",
    )
    assert "valkey_url" not in canone.credential_lines(root, config)
    files = canone.credential_files(root / "server", config)
    assert files["app_valkey_url"] == "v"


def test_turn_secret_is_local_only(tmp_path: Path) -> None:
    """turn_secret goes to the local credentials, not credentials.py."""
    root, config = repo(
        tmp_path,
        DATABASE_URL="d",
        HEALTH_TOKEN="h",
        REFRESH_KEY="p",
        RESTIC_PASSWORD="r",
        VALKEY_URL="v",
        TURN_SECRET="t",
    )
    config_py = root / "server" / "src" / "app" / "config.py"
    config_py.write_text(CONFIG_PY + "    turn_secret: str\n", encoding="utf-8")
    assert "turn_secret" not in canone.credential_lines(root, config)
    assert canone.credential_files(root / "server", config)["app_turn_secret"] == "t"


def test_mail_secret_is_local_only(tmp_path: Path) -> None:
    """mail_secret goes to the local credentials, not credentials.py."""
    root, config = repo(
        tmp_path,
        DATABASE_URL="d",
        HEALTH_TOKEN="h",
        REFRESH_KEY="p",
        RESTIC_PASSWORD="r",
        VALKEY_URL="v",
        MAIL_SECRET="m",
    )
    config_py = root / "server" / "src" / "app" / "config.py"
    config_py.write_text(CONFIG_PY + "    mail_secret: str\n", encoding="utf-8")
    assert "mail_secret" not in canone.credential_lines(root, config)
    assert canone.credential_files(root / "server", config)["app_mail_secret"] == "m"


def test_a_foreign_key_stops_before_sending(tmp_path: Path) -> None:
    """A key in no source stops before sending."""
    root, _ = repo(tmp_path, HEALTH_TOKEN="h", REFRESH_KEY="p", RESTIC_PASSWORD="r")
    # Written by hand: Consola's save writes no key without a source.
    with Path(envfile.config_path(str(root))).open("a", encoding="utf-8") as fh:
        fh.write("SECRET_FILES=viejo\n")
    config = Config.for_project(str(root))
    with pytest.raises(TaskError) as error:
        canone.credential_lines(root, config)
    assert "SECRET_FILES" in str(error.value)


def test_the_config_it_receives_is_checked_not_the_file(tmp_path: Path) -> None:
    """The foreign keys are those of the config the task runs with."""
    root, config = repo(tmp_path, HEALTH_TOKEN="h", REFRESH_KEY="p", RESTIC_PASSWORD="r")
    with Path(envfile.config_path(str(root))).open("a", encoding="utf-8") as fh:
        fh.write("SECRET_FILES=viejo\n")
    assert "SECRET_FILES" not in canone.credential_lines(root, config)
    built = Config({**config.values, "SECRET_FILES": "viejo"})
    with pytest.raises(TaskError) as error:
        canone.credential_lines(root, built)
    assert "SECRET_FILES" in str(error.value)


def test_an_empty_field_stops(tmp_path: Path) -> None:
    """An empty field stops, naming each key by its label."""
    root, config = repo(tmp_path, HEALTH_TOKEN="h", RESTIC_PASSWORD="r", PRIVATE="si")
    with pytest.raises(TaskError) as error:
        canone.credential_lines(root, config)
    assert "REFRESH_KEY" in str(error.value)
    assert "Token de GitHub" in str(error.value)


def test_the_tag_follows_the_highest() -> None:
    """The tag follows the highest."""
    tags = ["v1.2.9", "v1.10.0", "v0.9.0", "probar", "v2.0"]
    assert canone.next_tag(tags, "patch") == "v1.10.1"
    assert canone.next_tag(tags, "minor") == "v1.11.0"
    assert canone.next_tag(tags, "major") == "v2.0.0"


def test_without_tags_it_rises_from_zero() -> None:
    """Without tags it rises from zero."""
    assert canone.next_tag([], "patch") == "v0.0.1"
    assert canone.next_tag([], "minor") == "v0.1.0"


def test_only_published_and_signed_releases_count() -> None:
    """Only published and signed releases count."""

    def release(tag: str, *names: str, draft: bool = False) -> dict[str, Any]:
        return {"tag_name": tag, "draft": draft, "assets": [{"name": n} for n in names]}

    items = [
        release("v1.2.0", "demo-v1.2.0.tar.gz", "demo-v1.2.0.sha256"),
        release("v1.1.0", "demo-v1.1.0.sha256", "demo-v1.1.0.sha256.sig"),
        release("v1.0.1", "demo-v1.0.1.sha256.sig", draft=True),
        release("v1.0.0", "otro-v1.0.0.sha256.sig"),
    ]
    assert [r["tag_name"] for r in canone.signed("demo", items)] == ["v1.1.0"]


def test_deploy_py_only_receives_a_tag() -> None:
    """`deploy.py` only receives a tag."""
    assert canone.deploy_command("demo", "v1.4.0") == "/usr/local/sbin/demo-deploy v1.4.0"
    with pytest.raises(TaskError):
        canone.deploy_command("demo", "v1.4.0; reboot")


def test_the_events_summary_says_none_if_there_are_none() -> None:
    """The events summary says none if there are none."""
    summary = canone.events_summary(
        {
            "lastEventAt": "2026-11-02T08:00:00Z",
            "lastCriticalAt": None,
            "lastBackupAt": None,
            "diskFreeBytes": 5_000_000_000,
            "diskTotalBytes": 10_000_000_000,
        }
    )
    assert summary == {
        "último evento": "2026-11-02T08:00:00Z",
        "último crítico": "ninguno",
        "último respaldo": "ninguno",
        "disco libre": "5.0 GB de 10.0 GB",
    }


def test_the_owner_is_the_role_with_owner() -> None:
    """The owner is the role with `_owner`."""
    assert (
        canone.owner_url("postgresql+asyncpg://app@127.0.0.1:5440/app")
        == "postgresql+asyncpg://app_owner@127.0.0.1:5440/app"
    )
    assert (
        canone.owner_url("postgresql+asyncpg://app:clave@127.0.0.1:5440/app")
        == "postgresql+asyncpg://app_owner:clave@127.0.0.1:5440/app"
    )


def test_a_url_without_a_role_has_no_owner() -> None:
    """A URL without a role has no owner."""
    with pytest.raises(TaskError, match="no nombra su rol"):
        canone.owner_url("postgresql+asyncpg://127.0.0.1:5440/app")


def _server(tmp_path: Path) -> Path:
    config = tmp_path / "server" / "src" / "app" / "config.py"
    config.parent.mkdir(parents=True)
    config.write_text(CONFIG_PY, encoding="utf-8")
    return tmp_path / "server"


def test_the_development_files_come_from_config_env(tmp_path: Path) -> None:
    """The development files come from `config.env`."""
    config = Config(
        {
            "DATABASE_URL": "postgresql://app@h/app",
            "HEALTH_TOKEN": "t",
            "REFRESH_KEY": "k",
            "VALKEY_URL": "v",
        }
    )
    assert canone.credential_files(_server(tmp_path), config) == {
        "app_database_url": "postgresql://app@h/app",
        "app_health_token": "t",
        "app_refresh_key": "k",
        "app_valkey_url": "v",
    }


def test_alembic_enters_as_the_owner(tmp_path: Path) -> None:
    """Alembic enters as the owner."""
    config = Config(
        {
            "DATABASE_URL": "postgresql://app@h/app",
            "HEALTH_TOKEN": "t",
            "REFRESH_KEY": "k",
            "VALKEY_URL": "v",
        }
    )
    files = canone.credential_files(_server(tmp_path), config, owner=True)
    assert files["app_database_url"] == "postgresql://app_owner@h/app"
    assert files["app_health_token"] == "t"


def test_the_development_files_stop_if_a_field_is_missing(tmp_path: Path) -> None:
    """The development files stop if a field is missing."""
    with pytest.raises(TaskError, match="Base de desarrollo, REFRESH_KEY"):
        canone.credential_files(_server(tmp_path), Config({"HEALTH_TOKEN": "t"}))


class _GitContext:
    def capture(self, argv: list[str], *, cwd: Path | str | None = None) -> str:
        return process.capture(argv, cwd=cwd)


def _repo_with_canone_gitignore(tmp_path: Path) -> Path:
    process.capture(["git", "init", "-q", str(tmp_path)])
    (tmp_path / ".gitignore").write_text("credentials/\n", encoding="utf-8")
    server = tmp_path / "server"
    server.mkdir()
    return server


def test_the_owner_folder_only_needs_the_canone_gitignore(tmp_path: Path) -> None:
    """The owner's folder only needs canone's gitignore."""
    server = _repo_with_canone_gitignore(tmp_path)
    folder = runner.write_credentials(
        cast(TaskContext, _GitContext()),
        server,
        runner.MIGRATE_CREDENTIALS,
        {"app_database_url": "owner"},
    )
    assert folder == server / "credentials" / "migrate"
    assert (folder / "app_database_url").read_text(encoding="utf-8") == "owner"


def test_the_server_folder_keeps_the_owner_folder(tmp_path: Path) -> None:
    """The server's folder keeps the owner's folder."""
    server = _repo_with_canone_gitignore(tmp_path)
    owner = runner.write_credentials(
        cast(TaskContext, _GitContext()),
        server,
        runner.MIGRATE_CREDENTIALS,
        {"app_database_url": "owner"},
    )
    runner.write_credentials(
        cast(TaskContext, _GitContext()),
        server,
        runner.CREDENTIALS,
        {"app_database_url": "server"},
    )
    assert (owner / "app_database_url").is_file()


# The signature of equipaggio-v0.1.2.sha256, made with a key that was
# no longer in the VPS's allowed_signers (2026-11-24).
SIGNATURE = """-----BEGIN SSH SIGNATURE-----
U1NIU0lHAAAAAQAAADMAAAALc3NoLWVkMjU1MTkAAAAgnQCoiLr260+p5sfrfdUnwqc589
Vjb3PNA7tI2sqekH4AAAAGZGVwbG95AAAAAAAAAAZzaGE1MTIAAABTAAAAC3NzaC1lZDI1
NTE5AAAAQKWZdyKvt1ziPvzeBRpLtpL4Q/dPVJ+MG+u9O3fTphZQ36gBnhrSbiLLqKq92S
tFenY1Sqn41t62XuBVcqocMA8=
-----END SSH SIGNATURE-----
"""
SIGNER = "ssh-ed25519 AAAAC3NzaC1lZDI1NTE5AAAAIJ0AqIi69utPqebH633VJ8KnOfPVY29zzQO7SNrKnpB+"
OTHER = "ssh-ed25519 AAAAC3NzaC1lZDI1NTE5AAAAIMJwj/h7VIh9c8swXsS0KWOBL/8/WobA2b3r26cVI7Id"


def test_the_signer_is_the_key_inside_the_signature() -> None:
    """The signature carries the public key that made it."""
    assert canone.signer(SIGNATURE) == SIGNER


def test_allowed_signers_gives_its_keys_without_principal_or_comment() -> None:
    """allowed_signers puts the principal and options before the key."""
    allowed = f'deploy namespaces="deploy" {OTHER} equipaggio\n'
    allowed += f'deploy namespaces="deploy" {SIGNER}\n'
    assert canone.public_keys(allowed) == {OTHER, SIGNER}


def test_a_signature_of_a_key_the_vps_lacks_is_not_accepted() -> None:
    """The signing key is compared with the VPS's, not its comment."""
    allowed = f'deploy namespaces="deploy" {OTHER} equipaggio\n'
    assert canone.signer(SIGNATURE) not in canone.public_keys(allowed)
    assert canone.signer(SIGNATURE) in canone.public_keys(f"{SIGNER} -@DESKTOP-1")


def test_a_text_that_is_not_a_signature_stops() -> None:
    """Without the SSHSIG mark it is not an SSH signature."""
    with pytest.raises(TaskError):
        canone.signer("-----BEGIN SSH SIGNATURE-----\nAAAA\n-----END SSH SIGNATURE-----\n")


VITE = """export default defineConfig({
	plugins: [sveltekit({ paths: { relative: false } })]
});
"""


def test_the_web_and_the_panel_get_their_path_as_base(tmp_path: Path) -> None:
    """`_create_spa` writes the path of the domain into paths.base."""
    vite = tmp_path / "vite.config.ts"
    vite.write_text(VITE, encoding="utf-8")
    builders._set_base(vite, canone.BASES["panel"])
    assert "paths: { relative: false, base: '/panel' }" in vite.read_text(encoding="utf-8")


def test_a_template_without_its_paths_stops(tmp_path: Path) -> None:
    """Without the paths it expects, the SPA would build for /."""
    vite = tmp_path / "vite.config.ts"
    vite.write_text("export default defineConfig({});\n", encoding="utf-8")
    with pytest.raises(TaskError, match=r"paths\.base"):
        builders._set_base(vite, "/web")


@pytest.mark.parametrize(
    ("piece", "url"),
    [
        ("web", "http://localhost:5173/web/"),
        ("panel", "http://localhost:5173/panel/"),
        ("landing", "http://localhost:5173"),
    ],
)
def test_vite_dev_opens_the_path_of_its_piece(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path, piece: str, url: str
) -> None:
    """The web and the panel open under their base, the landing at /."""
    (tmp_path / piece).mkdir()
    (tmp_path / piece / "package.json").write_text("{}", encoding="utf-8")
    (tmp_path / piece / "vite.config.ts").write_text(VITE, encoding="utf-8")
    ctx = TaskContext("prueba", project=Project(name="ejemplo", path=str(tmp_path), theme="blue"))
    served: list[str] = []

    def port(preferred: int, label: str) -> int:
        return preferred

    def serve(url: str, **kwargs: Any) -> None:
        served.append(url)

    def nothing(*args: Any, **kwargs: Any) -> None:
        return None

    def no_backend(*args: Any, **kwargs: Any) -> str:
        return ""

    monkeypatch.setattr(launchers.ports, "resolve_port", port)
    monkeypatch.setattr(launchers, "backend_url", no_backend)
    monkeypatch.setattr(ctx, "serve", serve)
    monkeypatch.setattr(launchers.toolchain, "pnpm_cmd", lambda: ["pnpm"])
    monkeypatch.setattr(ctx, "run", nothing)
    launchers.serve_spa(ctx, piece, wait_backend=0)
    assert served == [url]


def test_a_template_folder_copies_with_its_words(tmp_path: Path) -> None:
    """Each word takes its value in the text and in the paths."""
    source = tmp_path / "flet"
    (source / "src" / "locales").mkdir(parents=True)
    (source / ".ruff_cache").mkdir()
    (source / "pyproject.toml").write_text('name = "PRODUCTO-PIEZA"\n', encoding="utf-8")
    (source / "theme.py").write_text('"""Theme."""\n', encoding="utf-8")
    (source / "src" / "locales" / "PIEZA.po").write_text("PIEZA", encoding="utf-8")
    (source / "src" / "icon.png").write_bytes(b"PRODUCTO")
    (source / ".ruff_cache" / "x").write_text("", encoding="utf-8")
    piece = tmp_path / "mobile"
    words = {"PRODUCTO": "demo", "PIEZA": "mobile"}
    written = builders._copy_template(source, piece, words, {"theme.py": "src/theme.py"})
    assert (piece / "pyproject.toml").read_text(encoding="utf-8") == 'name = "demo-mobile"\n'
    assert (piece / "src" / "locales" / "mobile.po").read_text(encoding="utf-8") == "mobile"
    assert (piece / "src" / "theme.py").is_file()
    assert not (piece / "theme.py").exists()
    # a binary goes as it is
    assert (piece / "src" / "icon.png").read_bytes() == b"PRODUCTO"
    assert not (piece / ".ruff_cache").exists()
    assert len(written) == 4


def test_what_the_template_leaves_to_fill_is_said(tmp_path: Path) -> None:
    """The words the product fills, as the company, are listed."""
    pyproject = tmp_path / "pyproject.toml"
    pyproject.write_text('company = "EMPRESA"\nteam_id = "EQUIPO"\n', encoding="utf-8")
    assert builders._unfilled([pyproject]) == ["EMPRESA", "EQUIPO"]


def test_in_git_the_template_is_what_canone_keeps(tmp_path: Path) -> None:
    """What an editor leaves in canone's template is not copied."""
    process.capture(["git", "init", "-q", str(tmp_path)])
    source = tmp_path / "plantilla" / "flutter"
    (source / "lib").mkdir(parents=True)
    (source / "lib" / "main.dart").write_text("void main() {}\n", encoding="utf-8")
    process.capture(["git", "add", "."], cwd=tmp_path)
    (source / "pubspec.lock").write_text("packages:\n", encoding="utf-8")
    assert builders._template_files(source) == [source / "lib" / "main.dart"]


@pytest.mark.parametrize(
    ("domain", "reverse"),
    [("app.example.com", "com.example.app"), ("mi-tienda.com", "com.mi_tienda"), ("", "")],
)
def test_the_bundle_id_reverses_the_domain(domain: str, reverse: str) -> None:
    """A hyphen, which a bundle id does not take, becomes «_»."""
    ctx = TaskContext("create_skeleton", config=Config({"DOMAIN": domain}))
    assert builders._reverse_domain(ctx) == reverse


@pytest.mark.parametrize(
    ("kind", "folder"),
    [
        ("sveltekit", "web"),
        ("sveltekit", "web-vendor"),
        ("sveltekit", "panel"),
        ("qt", "desktop"),
        ("flet", "mobile-driver"),
        ("flet", "desktop"),
        ("flutter", "mobile"),
    ],
)
def test_a_folder_says_where_the_piece_runs(kind: str, folder: str) -> None:
    """repositorio.md of canone: `<where it runs>[-<for whom>]`."""
    builders._check_folder(kind, folder)


@pytest.mark.parametrize(
    ("kind", "folder"),
    [
        ("sveltekit", ""),
        ("sveltekit", "frontend"),
        ("sveltekit", "landing"),
        ("sveltekit", "Web"),
        ("sveltekit", "web_vendor"),
        ("qt", "desktop-admin"),
        ("qt", "app"),
        ("flet", "web"),
        ("flutter", "desktop"),
    ],
)
def test_a_folder_that_names_no_place_stops(kind: str, folder: str) -> None:
    """Not the technology, nor nothing: no `frontend/`, no `app/`."""
    with pytest.raises(TaskError):
        builders._check_folder(kind, folder)


def test_a_piece_without_template_stops() -> None:
    """A kind the button does not offer is no silent SvelteKit."""
    with pytest.raises(TaskError, match="plantilla"):
        builders.create_skeleton(TaskContext("create_skeleton"), kind="kotlin", folder="mobile")


def test_a_folder_that_exists_stops(tmp_path: Path) -> None:
    """The skeleton never writes over a piece."""
    (tmp_path / "web").mkdir()
    ctx = TaskContext("create_skeleton", project=Project("demo", str(tmp_path), ""))
    with pytest.raises(TaskError, match="Ya existe"):
        builders.create_skeleton(ctx, kind="sveltekit", folder="web")
