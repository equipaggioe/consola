"""The backups of the VPS: off at the start, and canone's program."""

import json
import os
import shutil
import time
from pathlib import Path
from typing import Any

import pytest
from PySide6.QtCore import QCoreApplication, QSettings
from PySide6.QtWidgets import QLineEdit
from pytestqt.qtbot import QtBot

from app.services import (
    backup_schedule,
    backups,
    canone,
    palettes,
    params_store,
    process,
    protection,
    ssh,
)
from app.services.backup_schedule import BackupSchedule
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
from app.widgets.workspace_status_bar import WorkspaceStatusBar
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


def _keep(folder: Path, app: str, hours: float) -> None:
    """Leave a backup of the app from that many hours ago."""
    snapshot = folder / app / "snapshots" / "a1"
    snapshot.parent.mkdir(parents=True)
    snapshot.touch()
    when = time.time() - hours * 3600
    os.utime(snapshot, (when, when))


def test_only_a_repo_with_an_old_backup_is_due(machine: Config, tmp_path: Path) -> None:
    """The first one is by hand, and the other modes ask for none."""
    del machine
    folder = tmp_path / "respaldos"
    _keep(folder, "vieja", 25)
    _keep(folder, "nueva", 23)
    due: dict[str, list[str]] = {mode: [] for mode in backups.MODE_LABELS}
    for mode, found in due.items():
        backups.save_mode(mode)
        found += [app for app in ("vieja", "nueva", "ninguna") if backups.due(app)]
    assert due == {"off": [], "manual": [], "consola": ["vieja"]}


def _schedule(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path, broken: set[str]
) -> tuple[BackupSchedule, list[str]]:
    """Return a schedule of three repos, and the backups it asks for."""
    load_catalog()
    asked: list[str] = []

    def back_up(ctx: TaskContext, action: str) -> None:
        assert action == "now"
        asked.append(ctx.project_name)
        ctx.info(f"respaldo de {ctx.project_name}")
        if ctx.project_name in broken:
            raise TaskError("sin espacio")
        os.utime(tmp_path / "respaldos" / ctx.project_name / "snapshots" / "a1")

    capability = registry.get_capability("vps_backups")
    assert capability is not None
    monkeypatch.setattr(capability, "func", back_up)

    def origin(root: Path) -> tuple[str, str]:
        return "equipaggio", root.name

    monkeypatch.setattr(canone, "origin", origin)
    projects = [Project(name, str(tmp_path / name), "") for name in ("uno", "dos", "tres")]
    return BackupSchedule(lambda: projects), asked


def test_open_consola_backs_up_what_is_due_one_after_another(
    machine: Config, tmp_path: Path, monkeypatch: pytest.MonkeyPatch, qtbot: QtBot
) -> None:
    """One that fails says why, stops no other, and waits an hour."""
    del machine
    _keep(tmp_path / "respaldos", "uno", 30)
    _keep(tmp_path / "respaldos", "dos", 30)
    broken = {"uno"}
    schedule, asked = _schedule(monkeypatch, tmp_path, broken)
    failed: list[tuple[str, list[tuple[str, str]]]] = []

    def on_failed(project: Project, lines: list[tuple[str, str]]) -> None:
        failed.append((project.name, lines))

    schedule.failed.connect(on_failed)

    backups.save_mode(backups.MANUAL)
    schedule.look()
    assert schedule._look is None
    backups.save_mode(backups.CONSOLA)
    with qtbot.waitSignal(schedule.succeeded, timeout=10000) as kept:
        schedule.look()
    assert kept.args is not None
    assert kept.args[0].name == "dos"
    assert asked == ["uno", "dos"]
    assert failed == [("uno", [("respaldo de uno", "info"), ("sin espacio", "error")])]

    qtbot.waitUntil(lambda: schedule._runner is None, timeout=5000)
    schedule.look()
    qtbot.waitUntil(lambda: schedule._look is None, timeout=5000)
    assert asked == ["uno", "dos"]
    broken.clear()
    monkeypatch.setattr(backup_schedule, "AGAIN", 0)
    with qtbot.waitSignal(schedule.succeeded, timeout=10000):
        schedule.look()
    assert asked == ["uno", "dos", "uno"]
    schedule.shutdown()


def test_the_bar_says_which_backups_failed(qtbot: QtBot) -> None:
    """Until each repo gets one."""
    bar = WorkspaceStatusBar(palettes.NEUTRAL)
    qtbot.addWidget(bar)
    one, two = Project("uno", "/uno", ""), Project("dos", "/dos", "")
    assert bar.backup_button.isHidden()
    for project in (one, two, one):
        bar.set_backup(project, ok=False)
    assert bar.backup_button.text() == "Falló el respaldo: dos, uno"
    with qtbot.waitSignal(bar.backup_clicked) as clicked:
        bar.backup_button.click()
    assert clicked.args == [one]
    bar.set_backup(one, ok=True)
    assert bar.backup_button.text() == "Falló el respaldo: dos"
    bar.set_backup(two, ok=True)
    assert bar.backup_button.isHidden()


class _Vps:
    """A VPS that takes a backup: what reaches it, in order."""

    def __init__(self, monkeypatch: pytest.MonkeyPatch, *, restores: bool = True) -> None:
        self.did: list[str] = []
        self.code = 0
        remote = ssh.Remote("192.0.2.2", "operador", Path("llave"))
        monkeypatch.setattr(vps_setup, "admin", returns(vps_setup.Access(remote, "sudo")))
        listed = [
            {"id": "old", "time": "2026-12-01T10:00:00.123456789-05:00"},
            {"id": "new", "time": "2026-12-02T10:00:00.123456789-05:00"},
        ]
        monkeypatch.setattr(process, "capture", returns(json.dumps(listed)))
        monkeypatch.setattr(ssh, "capture", returns("/home/operador/consola-x"))

        def succeeds(_remote: ssh.Remote, command: str) -> bool:
            self.did.append(command.split()[0])
            return restores

        def upload(_ctx: TaskContext, _remote: ssh.Remote, _file: Path, there: str) -> str:
            self.did.append("scp")
            return there

        def run(_ctx: TaskContext, argv: list[str], **options: Any) -> int:
            assert PASSWORD not in " ".join(argv)
            if argv[0] == "ssh":
                self.did.append(argv[-1])
                if self.code:
                    raise TaskError("no quedó en uso")
                return 0
            assert options["env"] == {"RESTIC_PASSWORD": PASSWORD}
            self.did.append(f"dump {argv[-2]} {argv[-1]}")
            return 0

        monkeypatch.setattr(ssh, "succeeds", succeeds)
        monkeypatch.setattr(ssh, "upload", upload)
        monkeypatch.setattr(TaskContext, "run", run)


@pytest.mark.parametrize(("chosen", "taken"), [("", "new"), ("old", "old")])
def test_it_restores_the_backup_chosen_also_off(
    machine: Config, tmp_path: Path, monkeypatch: pytest.MonkeyPatch, chosen: str, taken: str
) -> None:
    """The newest without one, and its copy goes also if it fails."""
    _keep(tmp_path / "respaldos", "demo", 1)
    vps = _Vps(monkeypatch)
    task.vps_backups(_context(machine), "restore", snapshot=chosen)
    *before, restored, after = vps.did
    assert before == ["grep", f"dump {taken} /", "scp"]
    assert "/usr/local/sbin/demo-database restore /home/operador/consola-x/backup.tar" in restored
    assert after == "rm"
    vps.code = 1
    with pytest.raises(TaskError, match="no quedó en uso"):
        task.vps_backups(_context(machine), "restore", snapshot=chosen)
    assert vps.did[-1] == "rm"


@pytest.mark.parametrize("kept", [False, True])
def test_the_panel_restores_only_what_there_is(
    machine: Config, tmp_path: Path, monkeypatch: pytest.MonkeyPatch, qtbot: QtBot, kept: bool
) -> None:
    """Also off, with the newest chosen; without one, disabled."""
    del machine
    if kept:
        _keep(tmp_path / "respaldos", "demo", 1)
    _Vps(monkeypatch)
    (tmp_path / ".consola").mkdir()
    (tmp_path / ".consola" / "config.env").write_text(
        f"RESTIC_PASSWORD={PASSWORD}\n", encoding="utf-8"
    )
    load_catalog()
    capability = registry.get_capability("vps_backups")
    assert capability is not None
    project = Project("demo", str(tmp_path), next(iter(palettes.THEMES)))
    env_panel = EnvPanel(project)
    qtbot.addWidget(env_panel)
    panel = ParamsPanel(capability, project, env_panel.label_width, env_panel.fields)
    qtbot.addWidget(panel)
    qtbot.waitUntil(lambda: not panel._loading, timeout=10000)
    box = panel._options["action"]["restore"]
    assert box.isEnabled() == kept
    if kept:
        box.click()
        kwargs = panel.capability.kwargs_from(panel.payload())
        assert (kwargs["action"], kwargs["snapshot"]) == ("restore", "new")
    params_store.flush()


def test_what_cannot_be_restored_does_not_reach_the_vps(
    machine: Config, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Without backups, with one that is gone, or an old install.py."""
    vps = _Vps(monkeypatch, restores=False)
    with pytest.raises(TaskError, match="No hay ese respaldo"):
        task.vps_backups(_context(machine), "restore")
    _keep(tmp_path / "respaldos", "demo", 1)
    with pytest.raises(TaskError, match="No hay ese respaldo"):
        task.vps_backups(_context(machine), "restore", snapshot="otro")
    assert vps.did == []
    with pytest.raises(TaskError, match="Configurar VPS"):
        task.vps_backups(_context(machine), "restore")
    assert vps.did == ["grep"]


def test_only_restoring_asks_for_the_guards() -> None:
    """It breaks the VPS and its database; backing up breaks nothing."""
    broken = {
        action: [
            target.id
            for target in protection.targets_of("vps_backups", {"options": {"action": action}})
        ]
        for action in ("now", "restore", "configure")
    }
    assert broken == {"now": [], "restore": ["vps", "db"], "configure": []}
