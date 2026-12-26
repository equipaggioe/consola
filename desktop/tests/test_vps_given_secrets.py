"""The secrets that Equipaggio gives, and renewing them all (ADR-0140).

SSH and the API are replaced: these cover what each one receives, and
what is kept in config.env.
"""

import base64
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


@pytest.mark.parametrize(
    ("app", "breaks"), [("vettore", False), ("navetta", False), ("concordia", True)]
)
def test_secret_key_warns_where_it_does_more_than_sign(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path, app: str, breaks: bool
) -> None:
    """Every repo can renew it; one that hashes with it is warned."""
    _repo(tmp_path, ("contact", "refresh_key", "secret_key"))

    def origin(root: Path) -> tuple[str, str]:
        return "equipaggioe", app

    monkeypatch.setattr(canone, "origin", origin)
    secrets = canone.renewable_secrets(tmp_path, Config({"SERVER_DIR": "server"}))
    assert secrets == ["refresh_key", "secret_key", "restic_password"]
    assert ("secret_key" in canone.replacing(tmp_path, Config({}), secrets)) is breaks


def test_the_keys_that_encrypt_have_their_format() -> None:
    """32 bytes, as AES-256 and Fernet take them."""
    assert len(base64.b64decode(canone.GENERATED["biometric_key"](), validate=True)) == 32
    for field in ("webhook_key", "probe_token_key", "dkim_domains_key"):
        key = canone.GENERATED[field]()
        assert len(key) == 44
        assert len(base64.urlsafe_b64decode(key)) == 32


def test_what_encrypted_something_keeps_its_previous_value(
    machines: Callable[..., Machines], tmp_path: Path
) -> None:
    """Putting it back reads again what it encrypted; out of git."""
    _repo(tmp_path, ("contact", "biometric_key", "refresh_key"))
    _, loaded = machines({})
    old = {"BIOMETRIC_KEY": "image-old", "REFRESH_KEY": "refresh-old"}
    vps_setup.load_credentials(
        _context(tmp_path, **old),
        ["refresh_key"],
        replace=True,
        delicate=["biometric_key", "restic_password"],
        replace_delicate=True,
    )
    sent = _sent(loaded)
    assert not {"image-old", "refresh-old", "restic"} & set(sent.values())
    folder = tmp_path / ".consola"
    kept = (folder / envfile.PREVIOUS_NAME).read_text(encoding="utf-8").splitlines()
    assert kept[0].startswith("# ")
    assert set(kept[1:]) == {"BIOMETRIC_KEY=image-old", "RESTIC_PASSWORD=restic"}
    assert envfile.PREVIOUS_NAME in (folder / ".gitignore").read_text(encoding="utf-8")


def test_replacing_the_others_keeps_the_delicate(
    machines: Callable[..., Machines], tmp_path: Path
) -> None:
    """Each list has its own box; the empty one is generated."""
    _repo(tmp_path, ("contact", "biometric_key", "jwt_key", "refresh_key"))
    _, loaded = machines({})
    old = {"BIOMETRIC_KEY": "image-old", "REFRESH_KEY": "refresh-old"}
    vps_setup.load_credentials(
        _context(tmp_path, **old),
        ["refresh_key"],
        replace=True,
        delicate=["biometric_key", "jwt_key"],
    )
    sent = _sent(loaded)
    assert sent["biometric_key"] == "image-old"
    assert sent["refresh_key"] != "refresh-old"
    assert len(sent["jwt_key"]) == 43


def test_an_empty_one_is_generated_and_keeps_nothing(
    machines: Callable[..., Machines], tmp_path: Path
) -> None:
    """The password of the backups too, which is no field."""
    _repo(tmp_path, ("contact", "biometric_key"))
    _, loaded = machines({})
    ctx = _context(tmp_path, RESTIC_PASSWORD="")
    vps_setup.load_credentials(ctx, delicate=["biometric_key", "restic_password"])
    sent = _sent(loaded)
    assert len(sent["restic_password"]) == 43
    assert envfile.load_config(str(tmp_path))["RESTIC_PASSWORD"] == sent["restic_password"]
    assert not (tmp_path / ".consola" / envfile.PREVIOUS_NAME).exists()


def test_the_password_of_the_backups_on_the_vps_stops(
    machines: Callable[..., Machines], tmp_path: Path
) -> None:
    """A new one would leave its repository closed."""
    _repo(tmp_path, ("contact",))
    _, loaded = machines({}, stored=("restic_password",))
    with pytest.raises(TaskError, match="El VPS ya tiene"):
        vps_setup.load_credentials(
            _context(tmp_path, RESTIC_PASSWORD=""), delicate=["restic_password"]
        )
    assert loaded == []


def test_the_pairs_come_from_the_server_and_say_their_public_half(
    machines: Callable[..., Machines], monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    """Only of what was chosen, and the private one is not shown."""
    _repo(tmp_path, ("contact", "dkim_private_key", "license_signing_key"))
    _, loaded = machines({})
    printed = (
        "DKIM_PRIVATE_KEY=dkim-new\nLICENSE_SIGNING_KEY=license-new\n"
        "# DKIM TXT: v=DKIM1; p=public\n# LICENSE_PUBLIC_KEY=other\n"
    )

    def capture(*_: object, **__: object) -> str:
        return printed

    monkeypatch.setattr(TaskContext, "capture", capture)
    ctx = _context(tmp_path, LICENSE_SIGNING_KEY="license-old")
    notes: list[str] = []

    def warn(_: TaskContext, text: str) -> None:
        notes.append(text)

    monkeypatch.setattr(TaskContext, "warn", warn)
    vps_setup.load_credentials(ctx, delicate=["dkim_private_key"])
    sent = _sent(loaded)
    assert (sent["dkim_private_key"], sent["license_signing_key"]) == ("dkim-new", "license-old")
    assert "Mitad pública, para publicar: DKIM TXT: v=DKIM1; p=public" in notes
    assert not any("LICENSE_PUBLIC_KEY" in note for note in notes)
    assert "dkim-new" not in ctx.mask("dkim-new")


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
