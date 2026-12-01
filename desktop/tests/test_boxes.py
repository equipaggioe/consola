"""A boolean is one box, never two values (ADR-0099)."""

from pathlib import Path

import pytest
from PySide6.QtCore import QSettings
from PySide6.QtWidgets import QLabel
from pytestqt.qtbot import QtBot

from app.services import palettes, params_store, protection
from app.services.catalog import load_catalog
from app.services.projects import Project
from app.services.registry import Capability, registry
from app.widgets.env_panel import EnvPanel
from app.widgets.params_panel import ParamsPanel


@pytest.fixture(autouse=True)
def catalog(tmp_path: Path) -> None:
    """Load the catalog with a QSettings of its own."""
    QSettings.setDefaultFormat(QSettings.Format.IniFormat)
    QSettings.setPath(QSettings.Format.IniFormat, QSettings.Scope.UserScope, str(tmp_path))
    load_catalog()


def capability(cap_id: str) -> Capability:
    """Return a capability of the catalog."""
    found = registry.get_capability(cap_id)
    assert found is not None
    return found


def opened(cap_id: str, tmp_path: Path, qtbot: QtBot) -> ParamsPanel:
    """Return the panel of an action, on an empty repo."""
    repo = tmp_path / "demo"
    repo.mkdir(exist_ok=True)
    project = Project("demo", str(repo), next(iter(palettes.THEMES)))
    env_panel = EnvPanel(project)
    qtbot.addWidget(env_panel)
    panel = ParamsPanel(capability(cap_id), project, env_panel)
    qtbot.addWidget(panel)
    qtbot.waitUntil(lambda: not panel._loading, timeout=10000)
    return panel


def test_no_axis_is_a_boolean_of_two_values() -> None:
    """Every `truthy` is a box: one value, combined with itself."""
    for cap in registry.get_all():
        for axis in cap.axes:
            if axis.truthy:
                assert axis.is_box, f"{cap.id}.{axis.name}"


def test_a_box_starts_as_declared_and_reaches_the_function(tmp_path: Path, qtbot: QtBot) -> None:
    """«Seguir en vivo» starts checked; unchecked, it is False."""
    panel = opened("view_logs", tmp_path, qtbot)
    (follow,) = panel._options["follow"].values()
    assert follow.isChecked()
    assert panel._option_rows["follow"].findChildren(QLabel) == []
    assert panel.capability.kwargs_from(panel.payload())["follow"] is True
    follow.setChecked(False)
    assert panel.capability.kwargs_from(panel.payload())["follow"] is False
    params_store.flush()


def test_a_box_reads_what_the_two_values_saved() -> None:
    """A run saved with the old two values keeps its meaning."""
    cap = capability("backend")
    assert cap.kwargs_from({"options": {"reload": "no_reload"}})["reload"] is False
    assert cap.kwargs_from({"options": {"reload": "reload"}})["reload"] is True
    assert cap.kwargs_from({"options": {}})["reload"] is True
    assert cap.kwargs_from({"options": {"reload": []}})["reload"] is False


def test_only_the_simulacro_button_asks_for_a_dry_run(tmp_path: Path, qtbot: QtBot) -> None:
    """No box: Run is real, Simulacro is dry, and nothing is asked."""
    assert protection.targets_of("clean_artifacts", {"dry_run": True}) == []
    real = protection.targets_of("clean_artifacts", {"dry_run": False})
    assert [t.id for t in real] == ["local"]
    panel = opened("clean_artifacts", tmp_path, qtbot)
    assert "dry_run" not in panel._options
    assert panel.dry_btn is not None
    sent: list[dict[str, object]] = []
    panel.execute_requested.connect(sent.append)
    panel._emit_execute()
    assert panel.capability.kwargs_from(sent[-1])["dry_run"] is False
    panel._emit_execute(dry_run=True)
    assert panel.capability.kwargs_from(sent[-1])["dry_run"] is True
    params_store.flush()


def test_two_alternatives_stay_two_values() -> None:
    """Build binario: a file or a folder, a console or a window."""
    cap = capability("build_binary")
    axes = {a.name: a for a in cap.axes}
    assert axes["packaging"].values == ["single_file", "folder"]
    assert axes["runs_in"].values == ["console", "window"]
    chosen = cap.kwargs_from({"options": {"packaging": "folder", "runs_in": "window"}})
    assert chosen["packaging"] == "folder"
    assert chosen["runs_in"] == "window"
