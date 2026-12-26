"""«Secretos» and «Secretos delicados», with the real panel and form.

One box per secret of the repo that Consola gets (ADR-0098).
"""

from collections.abc import Iterator
from pathlib import Path

import pytest
from PySide6.QtCore import QPoint, QSettings
from PySide6.QtWidgets import QLabel, QWidget
from pytestqt.qtbot import QtBot

from app.services import envfile, fields, palettes, params_store
from app.services.catalog import load_catalog
from app.services.projects import Project
from app.services.registry import registry
from app.widgets.env_panel import EnvPanel
from app.widgets.machine_panel import MachinePanel
from app.widgets.params_panel import ParamsPanel

CONFIG_PY = """
class Settings(BaseSettings):
    contact: str
    health_token: str
    refresh_key: str
    vapid_key: str
"""


NOTHING: dict[str, object] = {
    "generate": [],
    "replace": False,
    "delicate": [],
    "replace_delicate": False,
}


@pytest.fixture
def project(tmp_path: Path) -> Iterator[Project]:
    """Return a repo whose `health_token` has a value."""
    QSettings.setDefaultFormat(QSettings.Format.IniFormat)
    QSettings.setPath(QSettings.Format.IniFormat, QSettings.Scope.UserScope, str(tmp_path))
    load_catalog()
    repo = tmp_path / "demo"
    folder = repo / "server" / "src" / "app"
    folder.mkdir(parents=True)
    (folder / "config.py").write_text(CONFIG_PY, encoding="utf-8")
    write(repo, HEALTH_TOKEN="mine")
    yield Project("demo", str(repo), next(iter(palettes.THEMES)))
    params_store.flush()
    QSettings().clear()


def write(repo: Path, **values: str) -> None:
    """Write `config.env` as the form does."""
    envfile.save_config(str(repo), values, fields.field_settings(repo / "server"))


def with_form(project: Project, qtbot: QtBot) -> tuple[ParamsPanel, EnvPanel]:
    """Return the panel of «Cargar credenciales», its query answered.

    With the repo's form it takes its fields from.
    """
    capability = registry.get_capability("load_credentials")
    assert capability is not None
    env_panel = EnvPanel(project)
    qtbot.addWidget(env_panel)
    panel = ParamsPanel(capability, project, env_panel.label_width, env_panel.fields)
    qtbot.addWidget(panel)
    qtbot.waitUntil(lambda: not panel._loading, timeout=10000)
    return panel, env_panel


def opened(project: Project, qtbot: QtBot) -> ParamsPanel:
    """Return the panel of «Cargar credenciales», its query answered."""
    return with_form(project, qtbot)[0]


def test_each_random_secret_has_its_box_with_its_state(project: Project, qtbot: QtBot) -> None:
    """All of them, unchecked; its state goes in the tooltip."""
    panel = opened(project, qtbot)
    boxes = panel._checks["generate"]
    assert list(boxes) == ["health_token", "refresh_key", "vapid_key"]
    assert boxes["health_token"].text() == "Token de salud"
    assert boxes["health_token"].toolTip() == "Con valor.\nhealth_token"
    assert boxes["refresh_key"].toolTip() == "Vacío.\nrefresh_key"
    assert panel.selection("generate") == []
    (replace,) = panel._options["replace"].values()
    assert not replace.isChecked()
    # The box says it all: no label above.
    assert panel._option_rows["replace"].findChildren(QLabel) == []
    chosen = panel.capability.kwargs_from(panel.payload())
    assert chosen == NOTHING


def test_what_is_chosen_runs_and_is_not_remembered(project: Project, qtbot: QtBot) -> None:
    """It reaches the function, survives a reread, and not a reopen."""
    panel = opened(project, qtbot)
    panel._checks["generate"]["vapid_key"].setChecked(True)
    panel._options["replace"]["replace"].setChecked(True)
    chosen = NOTHING | {"generate": ["vapid_key"], "replace": True}
    assert panel.capability.kwargs_from(panel.payload()) == chosen
    panel._options["replace"]["replace"].setChecked(False)
    assert panel.capability.kwargs_from(panel.payload())["replace"] is False
    panel._options["replace"]["replace"].setChecked(True)
    panel.reload_catalogs()
    qtbot.waitUntil(lambda: not panel._loading, timeout=10000)
    assert panel.capability.kwargs_from(panel.payload()) == chosen
    again = opened(project, qtbot)
    assert again.capability.kwargs_from(again.payload()) == NOTHING


def test_the_title_and_replacing_renew_all(project: Project, qtbot: QtBot) -> None:
    """The title checks every box: there is no third one for it."""
    panel = opened(project, qtbot)
    panel._group_titles["generate"].clicked.emit()
    panel._options["replace"]["replace"].setChecked(True)
    assert panel.capability.kwargs_from(panel.payload()) == NOTHING | {
        "generate": ["health_token", "refresh_key", "vapid_key"],
        "replace": True,
    }


def test_the_delicate_ones_have_their_list_and_their_box(project: Project, qtbot: QtBot) -> None:
    """The tooltip says what breaks; each box goes under its list."""
    config_py = Path(project.path) / "server" / "src" / "app" / "config.py"
    config_py.write_text(CONFIG_PY + "    biometric_key: str\n", encoding="utf-8")
    panel = opened(project, qtbot)
    panel.resize(400, 800)
    panel.show()
    assert "biometric_key" not in panel._checks["generate"]
    boxes = panel._checks["delicate"]
    assert boxes["biometric_key"].text() == "Clave de imágenes biométricas"
    assert (
        "Al reemplazarlo, no se leen las imágenes guardadas." in boxes["biometric_key"].toolTip()
    )
    (replace,) = panel._options["replace"].values()
    (delicate,) = panel._options["replace_delicate"].values()

    def top(widget: QWidget) -> int:
        return widget.mapTo(panel, QPoint(0, 0)).y()

    tops = [
        top(panel._group_titles["generate"]),
        top(panel._checks["generate"]["vapid_key"]),
        top(replace),
        top(panel._group_titles["delicate"]),
        top(boxes["restic_password"]),
        top(delicate),
    ]
    assert tops == sorted(set(tops))
    # Each follows its own list.
    panel._group_titles["delicate"].clicked.emit()
    assert not replace.isEnabled()
    assert delicate.isEnabled()
    delicate.setChecked(True)
    panel.reload_catalogs()
    qtbot.waitUntil(lambda: not panel._loading, timeout=10000)
    assert panel.capability.kwargs_from(panel.payload()) == NOTHING | {
        "delicate": ["biometric_key", "restic_password"],
        "replace_delicate": True,
    }


def test_the_api_key_shows_with_nothing_checked(project: Project, qtbot: QtBot) -> None:
    """Whoever opens the action sees where to write it."""
    panel = opened(project, qtbot)
    machine = MachinePanel(palettes.get(project.theme), panel.label_width)
    qtbot.addWidget(machine)
    machine.filter_for(panel.relevant_keys())
    assert panel.selection("generate") == []
    assert not machine.rows["EQUIPAGGIO_API_KEY"].isHidden()
    assert not any("Equipaggio" in reason for reason in panel.blockers())


def test_the_key_of_equipaggio_needs_its_api_key(project: Project, qtbot: QtBot) -> None:
    """Without it Equipaggio does not know who asks."""
    config_py = Path(project.path) / "server" / "src" / "app" / "config.py"
    config_py.write_text(CONFIG_PY + "    equipaggio_key: str\n", encoding="utf-8")
    panel = opened(project, qtbot)
    assert not any("Equipaggio" in reason for reason in panel.blockers())
    panel._checks["generate"]["equipaggio_key"].setChecked(True)
    assert any("Clave de API de Equipaggio" in reason for reason in panel.blockers())


def test_a_repo_without_them_does_not_block(project: Project, qtbot: QtBot) -> None:
    """Without Settings the axis says so, and asks for nothing."""
    config_py = Path(project.path) / "server" / "src" / "app" / "config.py"
    config_py.unlink()
    panel = opened(project, qtbot)
    assert "Settings" in panel._empty_notes["generate"].text()
    assert not any("secretos" in reason for reason in panel.blockers())


def test_the_form_shows_the_fields_it_loads(project: Project, qtbot: QtBot) -> None:
    """With the tab open, each field of Settings shows its row."""
    panel, form = with_form(project, qtbot)
    form.filter_for(panel.relevant_keys())
    for key in ("CONTACT", "HEALTH_TOKEN", "REFRESH_KEY", "VAPID_KEY"):
        assert form.rows[key].isVisibleTo(form)


def test_fields_read_by_their_label(project: Project, qtbot: QtBot) -> None:
    """The row and the box say what it is, not the field's name."""
    panel, form = with_form(project, qtbot)
    assert form.rows["HEALTH_TOKEN"].label.text() == "Token de salud"
    assert form.rows["HEALTH_TOKEN"].label.toolTip() == "HEALTH_TOKEN"
    assert panel._checks["generate"]["health_token"].text() == "Token de salud"


def test_the_form_takes_what_a_failed_task_wrote(project: Project, qtbot: QtBot) -> None:
    """New and replaced values come, and an unsaved edit stays."""
    repo = Path(project.path)
    write(repo, HEALTH_TOKEN="mine", VAPID_KEY="old")
    form = EnvPanel(project)
    qtbot.addWidget(form)
    form.rows["HEALTH_TOKEN"].set_value("unsaved")
    write(repo, HEALTH_TOKEN="mine", VAPID_KEY="new", REFRESH_KEY="generated")
    form.take_written()
    values = form.values()
    assert values["REFRESH_KEY"] == "generated"
    assert values["VAPID_KEY"] == "new"
    assert values["HEALTH_TOKEN"] == "unsaved"
