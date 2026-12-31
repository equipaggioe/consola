"""The window with the vault: a repo that does not open says why."""

from collections.abc import Iterator
from pathlib import Path

import pytest
from PySide6.QtCore import QSettings
from pytestqt.qtbot import QtBot

from app.api import http
from app.dialogs.key_dialog import KeyDialog
from app.services import (
    catalog,
    command_docs,
    dev_credentials,
    envfile,
    palettes,
    process,
    readiness,
    vault,
)
from app.services.catalog import load_catalog, queried_marks, queried_values
from app.services.projects import Project
from app.services.registry import Registry, registry
from app.services.tasks import bind_all
from app.widgets.env_panel import EnvPanel
from app.widgets.locked_view import LockedView
from app.widgets.tab_panel import TabPanel
from app.windows.main_window import MainWindow
from tests.stubs import use_keyring, write_config

PASSWORD = "caballo batería grapa"
CONFIG_PY = "class Settings(BaseSettings):\n    health_token: str\n"


@pytest.fixture(autouse=True)
def connected(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Iterator[None]:
    """Have Consola use the vault, with nothing of the user."""
    for variable in ("APPDATA", "LOCALAPPDATA", "XDG_CACHE_HOME", "XDG_CONFIG_HOME"):
        monkeypatch.setenv(variable, str(tmp_path / variable.lower()))
    QSettings.setDefaultFormat(QSettings.Format.IniFormat)
    QSettings.setPath(QSettings.Format.IniFormat, QSettings.Scope.UserScope, str(tmp_path))
    monkeypatch.setattr(vault, "CONNECTED", True)
    monkeypatch.setattr(http, "_network", None)
    http.start()
    before = dict(registry._capabilities)
    load_catalog()
    bind_all()
    yield
    # Its two buttons are not of the next test.
    registry._capabilities = before


@pytest.fixture
def window(qtbot: QtBot) -> MainWindow:
    """Return the window, with no repo."""
    window = MainWindow()
    qtbot.addWidget(window)
    window.show()
    return window


def _repo(tmp_path: Path, name: str = "repo", config: str = "") -> Path:
    repo = tmp_path / name
    repo.mkdir()
    if config:
        write_config(repo, config)
    return repo


def _locked(window: MainWindow) -> LockedView:
    view = window.workspace_stack.currentWidget()
    assert isinstance(view, LockedView)
    return view


def test_without_a_key_it_offers_to_make_it_or_bring_it(
    window: MainWindow, qtbot: QtBot, tmp_path: Path
) -> None:
    """The first time: with the key made, the repo opens."""
    use_keyring(key=False)
    window.project_tabs.open_path(str(_repo(tmp_path)))
    view = _locked(window)
    assert "Falta la clave" in view.reason.text()
    assert "primera vez" in view.hint.text()
    assert view.create_btn.isVisible()
    assert view.bring_btn.isVisible()
    # The shortcuts of a run have nowhere to go.
    window._press_run(dry_run=False)
    window._cycle_tab(1)

    view.create_btn.click()
    dialog = view.dialog
    assert dialog is not None
    copies = tmp_path / "copias"
    dialog.place.setText(str(copies))
    dialog.go()
    assert "No existe" in dialog.said.text()
    copies.mkdir()
    dialog.password.setText(PASSWORD)
    dialog.again.setText("otra cosa")
    dialog.go()
    assert "no son iguales" in dialog.said.text()
    dialog.again.setText(PASSWORD)
    dialog.go()
    # Closing it now would hide how it ended.
    dialog.reject()
    assert dialog.isVisible()
    qtbot.waitUntil(
        lambda: isinstance(window.workspace_stack.currentWidget(), TabPanel), timeout=20000
    )
    assert (copies / vault.COPY_NAME).is_file()
    qtbot.waitUntil(lambda: not window.workspace_stack.findChildren(LockedView))


def test_a_new_key_does_not_open_what_there_is(window: MainWindow, tmp_path: Path) -> None:
    """On another machine, the repo asks for the copy and says why."""
    repo = _repo(tmp_path, config="VPS_IP=203.0.113.5\n")
    use_keyring(key=False)
    window.project_tabs.open_path(str(repo))
    view = _locked(window)
    assert "una clave nueva no lo abre" in view.hint.text()
    assert view.bring_btn.isVisible()


def test_a_file_of_another_key_offers_only_its_copy(window: MainWindow, tmp_path: Path) -> None:
    """Making a key would not help, and would close the rest."""
    repo = _repo(tmp_path, config="VPS_IP=203.0.113.5\n")
    use_keyring()
    window.project_tabs.open_path(str(repo))
    view = _locked(window)
    assert "otra clave" in view.reason.text()
    assert view.bring_btn.isVisible()
    assert not view.create_btn.isVisible()


def test_a_damaged_file_opens_once_it_is_whole_again(window: MainWindow, tmp_path: Path) -> None:
    """The key is right: it only has to be put back."""
    repo = _repo(tmp_path, config="VPS_IP=203.0.113.5\n")
    path = Path(envfile.config_path(str(repo)))
    whole = path.read_bytes()
    path.write_bytes(whole[:-3])
    window.project_tabs.open_path(str(repo))
    view = _locked(window)
    assert "está dañado" in view.reason.text()
    assert not view.bring_btn.isVisible()
    view.retry_btn.click()
    path.write_bytes(whole)
    _locked(window).retry_btn.click()
    panel = window.current_workspace.env_panel
    assert panel is not None
    assert panel.values()["VPS_IP"] == "203.0.113.5"


def test_the_other_repos_and_the_brand_go_on(window: MainWindow, tmp_path: Path) -> None:
    """One that does not open closes only its own tab."""
    good = _repo(tmp_path, "bueno", "VPS_IP=203.0.113.5\n")
    bad = _repo(tmp_path, "malo", "VPS_IP=203.0.113.6\n")
    Path(envfile.config_path(str(bad))).write_bytes(b"roto")
    window.project_tabs.open_path(str(good))
    window.project_tabs.open_path(str(bad))
    view = _locked(window)
    window.project_tabs.project_retinted.emit(view.project)
    project = window.project_tabs.active_project
    machine = readiness.ready_ids(None)
    assert readiness.ready_ids(project) == machine
    window.project_tabs.select_brand()
    assert window.current_workspace is window.brand_workspace
    window.project_tabs.select_tab(window.project_tabs.tabs[0])
    assert isinstance(window.workspace_stack.currentWidget(), TabPanel)


def test_a_workspace_goes_when_its_file_stops_opening(window: MainWindow, tmp_path: Path) -> None:
    """Its form would save over what cannot be read."""
    repo = _repo(tmp_path, config="VPS_IP=203.0.113.5\n")
    window.project_tabs.open_path(str(repo))
    assert isinstance(window.workspace_stack.currentWidget(), TabPanel)
    window.project_tabs.select_brand()
    Path(envfile.config_path(str(repo))).write_bytes(b"roto")
    window.project_tabs.select_tab(window.project_tabs.tabs[0])
    _locked(window)
    assert not window.workspaces


def test_the_window_makes_and_deletes_the_credentials(
    window: MainWindow, qtbot: QtBot, tmp_path: Path
) -> None:
    """On opening the repo, and on closing Consola."""
    repo = _repo(tmp_path, config="HEALTH_TOKEN=uno\n")
    process.capture(["git", "init", "-q", str(repo)])
    (repo / ".gitignore").write_text("credentials/\n", encoding="utf-8")
    config_py = repo / "server" / "src" / "app" / "config.py"
    config_py.parent.mkdir(parents=True)
    config_py.write_text(CONFIG_PY, encoding="utf-8")
    window.project_tabs.open_path(str(repo))
    server = repo / "server"
    qtbot.waitUntil(lambda: dev_credentials.exists(server), timeout=10000)
    panel = window.current_workspace.env_panel
    assert panel is not None
    panel.rows["HEALTH_TOKEN"].set_value("dos")
    panel.save()
    token = server / "credentials" / "app_health_token"
    assert token.read_text(encoding="utf-8") == "dos"
    window.close()
    assert not (server / "credentials").exists()


def test_the_form_does_not_save_over_what_it_cannot_read(qtbot: QtBot, tmp_path: Path) -> None:
    """If the file stops opening with the form in view, it says so."""
    repo = _repo(tmp_path, config="VPS_IP=203.0.113.5\n")
    panel = EnvPanel(Project("repo", str(repo), next(iter(palettes.THEMES))))
    qtbot.addWidget(panel)
    path = Path(envfile.config_path(str(repo)))
    path.write_bytes(b"roto")
    said: list[tuple[str, str]] = []

    def on_notice(text: str, level: str) -> None:
        said.append((text, level))

    panel.notice.connect(on_notice)
    panel.rows["VPS_IP"].set_value("203.0.113.9")
    panel.save()
    assert path.read_bytes() == b"roto"
    assert said[0][0].startswith("No se guardó")
    assert said[0][1] == "error"


def test_bringing_the_key_needs_its_copy(qtbot: QtBot, tmp_path: Path) -> None:
    """What fails shows in the dialog, which stays open."""
    use_keyring(key=False)
    copy = vault.create(PASSWORD, tmp_path)
    use_keyring(key=False)
    dialog = KeyDialog(palettes.NEUTRAL, new=False)
    qtbot.addWidget(dialog)
    dialog.show()
    assert not dialog.again.isVisible()
    dialog.place.setText(str(copy))
    dialog.go()
    assert "Falta la contraseña" in dialog.said.text()
    dialog.password.setText("otra contraseña")
    dialog.go()
    qtbot.waitUntil(lambda: "no es la suya" in dialog.said.text(), timeout=20000)
    dialog.password.setText(PASSWORD)
    with qtbot.waitSignal(dialog.accepted, timeout=20000):
        dialog.go()
    assert vault.key() is not None


# --- its buttons ---


def test_its_buttons_come_with_it(monkeypatch: pytest.MonkeyPatch) -> None:
    """Without the vault connected, neither is anywhere."""
    for wanted in (True, False):
        fresh = Registry()
        monkeypatch.setattr(catalog, "registry", fresh)
        monkeypatch.setattr(vault, "CONNECTED", wanted)
        load_catalog()
        found = {cap.id for cap in fresh.get_all()}
        assert ({"dev_credentials", "test_server"} <= found) is wanted
        assert not ({"dev_credentials", "test_server"} & found) or wanted


def test_its_buttons_say_what_they_do() -> None:
    """As `test_command_docs.py` asks of every other."""
    for capability_id in ("dev_credentials", "test_server"):
        cap = registry.get_capability(capability_id)
        assert cap is not None
        assert not cap.stub
        assert cap.description.endswith(".")
        assert ". " not in cap.description
        assert len(cap.description) <= 100
        doc = command_docs.get(capability_id)
        assert doc is not None
        assert doc.steps


def test_the_button_offers_what_can_be_done(tmp_path: Path) -> None:
    """Deleting, only if it is there; and why it could not be made."""
    repo = _repo(tmp_path)
    config_py = repo / "server" / "src" / "app" / "config.py"
    config_py.parent.mkdir(parents=True)
    config_py.write_text(CONFIG_PY, encoding="utf-8")
    assert queried_values(catalog.CREDENTIAL_ACTIONS)[0] == ["create", "drop", "configure"]
    dev_credentials.start([str(repo)]).join()
    marks = queried_marks(catalog.CREDENTIAL_ACTIONS, root=str(repo), config=envfile.Config())
    assert marks is not None
    assert marks.checked == {"create"}
    assert marks.disabled == {"drop"}
    assert "Faltan en config" in marks.warnings["create"]
    (repo / "server" / "credentials").mkdir()
    (repo / "server" / "credentials" / "app_health_token").write_text("t", encoding="utf-8")
    marks = queried_marks(catalog.CREDENTIAL_ACTIONS, root=str(repo), config=envfile.Config())
    assert marks is not None
    assert marks.checked == {"drop"}
    marks = queried_marks(catalog.CREDENTIAL_MODES)
    assert marks is not None
    assert marks.checked == {dev_credentials.CONSOLA}
