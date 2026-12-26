"""The secrets that Equipaggio gives, and renewing them all (ADR-0139).

SSH is replaced: these cover what each VPS receives, and what is kept in
config.env.
"""

import types
from collections.abc import Callable
from pathlib import Path

import pytest

from app.services import canone, envfile, process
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
VALUES = {"CONTACT": "ana@example.com", "DOMAIN": "demo.example.com", "RESTIC_PASSWORD": "restic"}

type Machines = tuple[list[str], list[str]]


def _repo(tmp_path: Path, declared: tuple[str, ...] = FIELDS) -> None:
    folder = tmp_path / "server" / "src" / "app"
    folder.mkdir(parents=True)
    body = "".join(f"    {field}: str\n" for field in declared)
    (folder / "config.py").write_text(f"class Settings(BaseSettings):\n{body}", encoding="utf-8")


@pytest.fixture
def machines(monkeypatch: pytest.MonkeyPatch) -> Callable[..., Machines]:
    """Replace both VPSs; return what each one receives."""

    def replace(answer: dict[str, str], stored: tuple[str, ...] = ()) -> Machines:
        asked: list[str] = []
        loaded: list[str] = []

        def give(command: str) -> str:
            asked.append(command.partition("app.tasks ")[2])
            return "".join(f"{field}={value}\n" for field, value in answer.items())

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
        source = types.SimpleNamespace(capture=give)
        monkeypatch.setattr(canone, "origin", returning(("equipaggioe", "demo")))
        monkeypatch.setattr(vps_setup, "admin", returning(own))
        monkeypatch.setattr(vps_setup, "equipaggio_vps", returning(source))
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
    assert asked == [
        "give-credentials demo/demo.example.com/equipaggio_key,equipaggio_webhook_key,health_token"
    ]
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
    vps_setup.load_credentials(_context(tmp_path, **OLD), renew_all=True)
    assert asked[0].startswith("renew-credentials demo/demo.example.com/equipaggio_key,")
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
    assert asked == ["give-credentials demo/demo.example.com/equipaggio_webhook_key"]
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
        vps_setup.load_credentials(_context(tmp_path, **OLD, CONTACT=""), renew_all=True)
    assert asked == loaded == []


def test_the_server_of_equipaggio_makes_its_own(
    machines: Callable[..., Machines], tmp_path: Path
) -> None:
    """It is no client of itself: nobody is asked."""
    _repo(tmp_path, ("contact", "equipaggio_webhook_key", "health_token"))
    asked, loaded = machines(GIVEN)
    vps_setup.load_credentials(_context(tmp_path), renew_all=True)
    assert asked == []
    assert _sent(loaded)["equipaggio_webhook_key"].startswith("whpk_")


def test_it_enters_with_the_config_of_equipaggio(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    """Not with that of the product; another repo stops."""
    folder = tmp_path / "equipaggio"
    folder.mkdir()
    envfile.save_config(str(folder), {"VPS_IP": "203.0.113.9"}, ())
    entered: list[tuple[str, str]] = []

    def admin(ctx: TaskContext) -> None:
        entered.append((ctx.project_name, ctx.config.get("VPS_IP")))

    remote = "https://github.com/equipaggioe/equipaggio.git\n"

    def capture(*_: object, **__: object) -> str:
        return remote

    monkeypatch.setattr(process, "capture", capture)
    monkeypatch.setattr(vps_setup, "admin", admin)
    ctx = _context(tmp_path, VPS_IP="203.0.113.1", EQUIPAGGIO_DIR=str(folder))
    vps_setup.equipaggio_vps(ctx)
    assert entered == [("equipaggio", "203.0.113.9")]
    remote = "https://github.com/equipaggioe/demo.git\n"
    with pytest.raises(TaskError, match="no es el repo de Equipaggio"):
        vps_setup.equipaggio_vps(ctx)
