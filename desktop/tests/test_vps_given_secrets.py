"""The secrets that Equipaggio gives, and renewing them all (ADR-0140).

SSH and the API are replaced: these cover what each one receives, and
what is kept in config.env.
"""

import types
from collections.abc import Callable
from pathlib import Path

import pytest

from app.api import equipaggio, http
from app.services import canone, envfile
from app.services.context import TaskContext
from app.services.envfile import Config
from app.services.errors import TaskError
from app.services.projects import Project
from app.services.tasks import vps_setup

FIELDS = ("contact", "equipaggio_key", "equipaggio_webhook_key", "health_token", "refresh_key")
GIVEN = {
    "equipaggio_key": "key-new",
    "equipaggio_webhook_key": "whpk_new",
    "health_token": "health-new",
}
OLD = {
    "EQUIPAGGIO_KEY": "key-old",
    "EQUIPAGGIO_WEBHOOK_KEY": "whpk_old",
    "HEALTH_TOKEN": "health-old",
    "REFRESH_KEY": "refresh-old",
}
VALUES = {
    "CONTACT": "ana@example.com",
    "DOMAIN": "demo.example.com",
    "EQUIPAGGIO_API_KEY": "api-key",
    "RESTIC_PASSWORD": "restic",
}

type Machines = tuple[list[equipaggio.Order], list[str]]


def _repo(tmp_path: Path, declared: tuple[str, ...] = FIELDS) -> None:
    folder = tmp_path / "server" / "src" / "app"
    folder.mkdir(parents=True)
    body = "".join(f"    {field}: str\n" for field in declared)
    (folder / "config.py").write_text(f"class Settings(BaseSettings):\n{body}", encoding="utf-8")


@pytest.fixture
def machines(monkeypatch: pytest.MonkeyPatch) -> Callable[..., Machines]:
    """Replace the API and the VPS; return what each one receives."""

    def replace(answer: dict[str, str], stored: tuple[str, ...] = ()) -> Machines:
        asked: list[equipaggio.Order] = []
        loaded: list[str] = []

        def give(key: str, order: equipaggio.Order) -> equipaggio.Credentials:
            assert key == "api-key"
            asked.append(order)
            values = {f: answer.get(f) for f in GIVEN}
            return equipaggio.Credentials.model_validate(values, by_name=True)

        def run(ctx: TaskContext, command: str, *, text: str = "") -> None:
            loaded.append(text)

        def capture(command: str) -> str:
            names = command.partition(" in ")[2].partition(";")[0].split()
            return "\n".join(f for f in names if f in stored)

        def returning(value: object) -> Callable[..., object]:
            def answer(*_: object) -> object:
                return value

            return answer

        own = types.SimpleNamespace(run=run, capture=capture)
        monkeypatch.setattr(canone, "origin", returning(("equipaggioe", "demo")))
        monkeypatch.setattr(vps_setup, "admin", returning(own))
        monkeypatch.setattr(equipaggio, "credentials", give)
        monkeypatch.setattr(vps_setup, "_upload", returning("/tmp/infra"))
        monkeypatch.setattr(vps_setup, "_cleanup", returning(None))
        return asked, loaded

    return replace


def _context(tmp_path: Path, **values: str) -> TaskContext:
    config = Config({"SERVER_DIR": "server", **VALUES, **values})
    project = Project("demo", str(tmp_path), "")
    return TaskContext("load_credentials", project=project, config=config)


def _sent(loaded: list[str]) -> dict[str, str]:
    (text,) = loaded
    return dict(line.split("=", 1) for line in text.splitlines())


def test_a_new_product_takes_its_credentials(
    machines: Callable[..., Machines], tmp_path: Path
) -> None:
    """Equipaggio gives three, the other is made here, all are kept."""
    _repo(tmp_path)
    asked, loaded = machines(GIVEN)
    ctx = _context(tmp_path)
    vps_setup.load_credentials(ctx, FIELDS)
    order = equipaggio.Order(
        app="demo", domain="demo.example.com", fields=list(GIVEN), renew=False
    )
    assert asked == [order]
    kept = envfile.load_config(str(tmp_path))
    sent = _sent(loaded)
    assert {f: sent[f] for f in GIVEN} == {f: kept[f.upper()] for f in GIVEN} == GIVEN
    assert len(sent["refresh_key"]) == 43
    # The log does not show them.
    assert "key-new" not in ctx.mask("key-new")


def test_renewing_all_renews_each_one(machines: Callable[..., Machines], tmp_path: Path) -> None:
    """Though they have a value here and on the VPS."""
    _repo(tmp_path)
    asked, loaded = machines(GIVEN, stored=FIELDS)
    vps_setup.load_credentials(_context(tmp_path, **OLD), FIELDS, replace=True)
    assert [(list(order.fields), order.renew) for order in asked] == [(list(GIVEN), True)]
    sent = _sent(loaded)
    assert not set(sent.values()) & set(OLD.values())
    assert sent["contact"] == VALUES["CONTACT"]


def test_only_the_webhook_key_is_copied_over_a_value(
    machines: Callable[..., Machines], tmp_path: Path
) -> None:
    """It is public: the one of Equipaggio is the right one."""
    _repo(tmp_path)
    asked, loaded = machines(GIVEN)
    vps_setup.load_credentials(_context(tmp_path, **OLD), FIELDS)
    assert [list(order.fields) for order in asked] == [["equipaggio_webhook_key"]]
    changed = {f for f, value in _sent(loaded).items() if OLD.get(f.upper(), value) != value}
    assert changed == {"equipaggio_webhook_key"}


def test_a_key_already_given_stops(machines: Callable[..., Machines], tmp_path: Path) -> None:
    """Equipaggio does not keep it, and a new one would replace it."""
    _repo(tmp_path)
    _, loaded = machines({"equipaggio_webhook_key": "whpk_new"})
    with pytest.raises(TaskError, match="ya le dio una clave a demo"):
        vps_setup.load_credentials(_context(tmp_path, **(OLD | {"EQUIPAGGIO_KEY": ""})), FIELDS)
    assert loaded == []
    assert not envfile.has_config(str(tmp_path))


def test_a_product_it_does_not_watch_makes_its_token(
    machines: Callable[..., Machines], tmp_path: Path
) -> None:
    """The monitor sends none, so any is right."""
    _repo(tmp_path)
    _, loaded = machines({})
    vps_setup.load_credentials(
        _context(tmp_path, **(OLD | {"HEALTH_TOKEN": ""})), ["health_token"]
    )
    assert len(_sent(loaded)["health_token"]) == 43


def test_equipaggio_is_asked_only_once_the_rest_is_right(
    machines: Callable[..., Machines], tmp_path: Path
) -> None:
    """A new key replaces the one in use: what is missing stops it."""
    _repo(tmp_path)
    asked, loaded = machines(GIVEN)
    with pytest.raises(TaskError, match="CONTACT|Contacto"):
        vps_setup.load_credentials(_context(tmp_path, **OLD, CONTACT=""), FIELDS, replace=True)
    assert asked == loaded == []


def test_the_server_of_equipaggio_makes_its_own(
    machines: Callable[..., Machines], tmp_path: Path
) -> None:
    """It is no client of itself: nobody is asked."""
    _repo(tmp_path, ("contact", "equipaggio_webhook_key", "health_token"))
    asked, loaded = machines(GIVEN)
    vps_setup.load_credentials(_context(tmp_path), FIELDS, replace=True)
    assert asked == []
    assert _sent(loaded)["equipaggio_webhook_key"].startswith("whpk_")


@pytest.mark.parametrize(
    ("failure", "reason"),
    [
        (
            http.HttpError("401", 401, b'{"title": "Invalid API key", "status": 401}'),
            "no reconoce Clave de API de Equipaggio",
        ),
        (
            http.HttpError("409", 409, b'{"title": "Own client", "status": 409}'),
            "rechazó la petición: Own client",
        ),
        (http.HttpError("502", 502, b"<html>"), "No se pudo hablar con Equipaggio"),
        (OSError("no route"), "No se pudo hablar con Equipaggio: no route"),
    ],
)
def test_a_failed_request_changes_nothing(
    monkeypatch: pytest.MonkeyPatch,
    machines: Callable[..., Machines],
    tmp_path: Path,
    failure: OSError,
    reason: str,
) -> None:
    """It says why, and neither config.env nor the VPS change."""
    _repo(tmp_path)
    ask = equipaggio.credentials
    _, loaded = machines(GIVEN)
    monkeypatch.setattr(equipaggio, "credentials", ask)

    def request(*_: object, **__: object) -> bytes:
        raise failure

    monkeypatch.setattr(http, "request", request)
    with pytest.raises(TaskError, match=reason):
        vps_setup.load_credentials(_context(tmp_path, **OLD), FIELDS, replace=True)
    assert loaded == []
    assert not envfile.has_config(str(tmp_path))


@pytest.mark.parametrize(("app", "offered"), [("vettore", True), ("concordia", False)])
def test_secret_key_is_renewed_only_where_it_just_signs(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path, app: str, offered: bool
) -> None:
    """Another repo also hashes with it what it keeps."""
    _repo(tmp_path, ("contact", "refresh_key", "secret_key"))

    def origin(root: Path) -> tuple[str, str]:
        return "equipaggioe", app

    monkeypatch.setattr(canone, "origin", origin)
    secrets = canone.renewable_secrets(tmp_path, Config({"SERVER_DIR": "server"}))
    assert secrets == ["refresh_key", *(["secret_key"] if offered else [])]


def test_the_request_is_the_one_of_the_api(monkeypatch: pytest.MonkeyPatch) -> None:
    """`POST /api/credentials` of Equipaggio, with its names."""
    sent: list[tuple[str, dict[str, object]]] = []

    def request(url: str, **options: object) -> bytes:
        sent.append((url, options))
        return b'{"equipaggioKey": "k", "equipaggioWebhookKey": null, "healthToken": null}'

    monkeypatch.setattr(http, "request", request)
    order = equipaggio.Order(
        app="demo", domain="d.example.com", fields=["equipaggio_key"], renew=True
    )
    assert equipaggio.credentials("api-key", order).equipaggio_key == "k"
    ((url, options),) = sent
    assert (url, options["method"]) == ("https://equipaggio.net/api/credentials", "POST")
    assert options["body"] == (
        b'{"app":"demo","domain":"d.example.com","fields":["equipaggio_key"],"renew":true}'
    )
