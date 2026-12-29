"""The backups of the VPS: off at the start, and canone's program."""

import shutil
from pathlib import Path
from typing import Any

import pytest
from PySide6.QtCore import QCoreApplication, QSettings
from PySide6.QtWidgets import QLineEdit
from pytestqt.qtbot import QtBot

from app.services import backups, canone, palettes, params_store, ssh
from app.services.catalog import load_catalog
from app.services.context import TaskContext
from app.services.envfile import Config
from app.services.errors import TaskError
from app.services.host import HOST
from app.services.projects import Project
from app.services.registry import registry
from app.services.tasks import backups as task
from app.services.tasks import vps_setup
from app.widgets.env_panel import EnvPanel
from app.widgets.params_panel import ParamsPanel
from tests.stubs import returns

PASSWORD = "clave-de-restic"


@pytest.fixture(autouse=True)
def _settings(tmp_path: Path, qapp: QCoreApplication) -> None:
    """Keep the mode in a QSettings of its own."""
    del qapp
    QSettings.setDefaultFormat(QSettings.Format.IniFormat)
    QSettings.setPath(QSettings.Format.IniFormat, QSettings.Scope.UserScope, str(tmp_path))


@pytest.fixture
def machine(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Config:
    """Return the config of a machine that can back up, on Windows."""
    receiver = tmp_path / "canone" / "plantilla" / "receiver"
    receiver.mkdir(parents=True)
    for name in ("backup.ps1", "backup.sh"):
        (receiver / name).touch()
    key = tmp_path / "consola_backups"
    key.touch()
    backups.save_folder(tmp_path / "respaldos")
    monkeypatch.setattr(HOST, "system", "Windows")
    monkeypatch.setattr(shutil, "which", returns("found"))
    monkeypatch.setattr(ssh, "identity_path", returns(key))
    monkeypatch.setattr(canone, "origin", returns(("equipaggio", "demo")))
    return Config(
        {
            "CANONE_DIR": str(tmp_path / "canone"),
            "VPS_IP": "192.0.2.2",
            "VPS_SSH_PORT": "3338",
            "RESTIC_PASSWORD": PASSWORD,
        }
    )


def _context(config: Config) -> TaskContext:
    """Return the context of a run in a repo that nothing reads."""
    return TaskContext("prueba", project=Project("demo", "demo", ""), config=config)


def _runs(monkeypatch: pytest.MonkeyPatch, code: int = 0) -> list[tuple[list[str], str]]:
    """Return what runs, with the password its file had."""
    ran: list[tuple[list[str], str]] = []

    def run(_ctx: TaskContext, argv: list[str], **_options: Any) -> int:
        file = next(Path(part) for part in argv if Path(part).name == "password")
        ran.append((argv, file.read_text(encoding="utf-8")))
        return code

    monkeypatch.setattr(TaskContext, "run", run)
    return ran


def test_it_starts_off_and_asks_for_nothing(
    machine: Config, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Off also stops what runs without the panel, as the CLI."""
    ran = _runs(monkeypatch)
    ctx = _context(machine)
    with pytest.raises(TaskError, match="apagados"):
        task.vps_backups(ctx, "now")
    task.vps_backups(ctx, "configure", "manual")
    task.vps_backups(ctx, "configure", "off")
    with pytest.raises(TaskError, match="apagados"):
        task.vps_backups(ctx, "now")
    assert ran == []


def test_it_runs_the_program_of_canone(
    machine: Config, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """With the key and the port, and a password that does not stay."""
    ran = _runs(monkeypatch)
    ctx = _context(machine)
    task.vps_backups(ctx, "configure", "manual")
    task.vps_backups(ctx, "now")
    argv, password = ran[0]
    given = dict(zip(argv[6::2], argv[7::2], strict=True))
    file = Path(given.pop("-PasswordFile"))
    assert given == {
        "-Product": "demo",
        "-Server": "192.0.2.2",
        "-Repos": str(tmp_path / "respaldos"),
        "-Key": str(tmp_path / "consola_backups"),
        "-Port": "3338",
    }
    assert password == PASSWORD
    assert not file.exists()
    assert (tmp_path / "respaldos").is_dir()

    monkeypatch.setattr(HOST, "system", "Linux")
    task.vps_backups(ctx, "now")
    argv, _ = ran[1]
    assert argv[0] == "sh"
    assert argv[2:5] == ["demo", "192.0.2.2", str(tmp_path / "respaldos")]
    assert argv[6:] == [str(tmp_path / "consola_backups"), "3338"]


def test_only_with_the_backups_on_the_vps_gets_the_key(
    machine: Config, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Off, «Configurar VPS» neither creates it nor passes it."""
    asked: list[str] = []

    def pair(_ctx: TaskContext, name: str) -> Path:
        asked.append(name)
        return Path(name)

    monkeypatch.setattr(ssh, "ensure_local_keypair", pair)
    monkeypatch.setattr(ssh, "public_key", returns("ssh-ed25519 R"))
    ctx = _context(machine)
    assert vps_setup.receiver_key(ctx) == ""
    assert asked == []
    backups.save_mode(backups.MANUAL)
    assert vps_setup.receiver_key(ctx) == "ssh-ed25519 R"
    assert asked == ["consola_backups"]


@pytest.mark.parametrize(
    ("code", "said"), [(255, "demo-receiver@192.0.2.2 no entró"), (1, "código 1")]
)
def test_a_backup_that_fails_says_what_to_do(
    machine: Config, monkeypatch: pytest.MonkeyPatch, code: int, said: str
) -> None:
    """Without entry, that «Configurar VPS» authorizes the machine."""
    _runs(monkeypatch, code)
    backups.save_mode(backups.MANUAL)
    with pytest.raises(TaskError, match=said):
        task.vps_backups(_context(machine), "now")


def test_without_a_tool_or_the_key_nothing_runs(
    machine: Config, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Each one says which button gives what is missing."""
    ran = _runs(monkeypatch)
    backups.save_mode(backups.MANUAL)
    ctx = _context(machine)
    (tmp_path / "consola_backups").unlink()
    with pytest.raises(TaskError, match="Configurar VPS"):
        task.vps_backups(ctx, "now")
    monkeypatch.setattr(shutil, "which", returns(None))
    with pytest.raises(TaskError, match="Preparar este equipo"):
        task.vps_backups(ctx, "now")
    assert ran == []


def test_the_folder_stays_until_another_is_written(machine: Config, tmp_path: Path) -> None:
    """A relative one would hang from wherever Consola started."""
    ctx = _context(machine)
    with pytest.raises(TaskError, match="ruta completa"):
        task.vps_backups(ctx, "configure", "manual", "respaldos")
    assert backups.mode() == backups.OFF
    task.vps_backups(ctx, "configure", "manual")
    assert backups.saved_folder() == str(tmp_path / "respaldos")
    task.vps_backups(ctx, "configure", "manual", str(tmp_path / "otra"))
    assert backups.saved_folder() == str(tmp_path / "otra")
    assert (tmp_path / "otra").is_dir()


def test_without_a_folder_they_do_not_turn_on() -> None:
    """The first time, the folder is written."""
    with pytest.raises(TaskError, match="Falta la carpeta"):
        task.vps_backups(_context(Config({})), "configure", "manual")
    assert backups.mode() == backups.OFF


@pytest.mark.parametrize("mode", ["off", "manual"])
def test_the_panel_offers_the_backup_only_when_on(tmp_path: Path, qtbot: QtBot, mode: str) -> None:
    """Off, the tab opens on «Configurar», in the mode there is."""
    backups.save_mode(mode)
    backups.save_folder(tmp_path / "respaldos")
    load_catalog()
    capability = next(cap for cap in registry.get_all() if cap.id == "vps_backups")
    project = Project("demo", str(tmp_path), next(iter(palettes.THEMES)))
    env_panel = EnvPanel(project)
    qtbot.addWidget(env_panel)
    panel = ParamsPanel(capability, project, env_panel.label_width, env_panel.fields)
    qtbot.addWidget(panel)
    qtbot.waitUntil(lambda: not panel._loading, timeout=10000)
    kwargs = panel.capability.kwargs_from(panel.payload())
    assert kwargs["action"] == ("configure" if mode == "off" else "now")
    if mode == "off":
        assert kwargs["mode"] == "off"
    folder = panel._fields["folder"]
    assert isinstance(folder, QLineEdit)
    assert folder.placeholderText() == str(tmp_path / "respaldos")
    assert folder.isEnabled() == (mode == "off")
    params_store.flush()
