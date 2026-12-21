"""A boolean is one box, never two values (ADR-0099)."""

from pathlib import Path

import pytest
from PySide6.QtCore import QCoreApplication, QEvent, QSettings, Qt
from PySide6.QtWidgets import QLabel, QLineEdit
from pytestqt.qtbot import QtBot

from app.services import own_runners, palettes, params_store, protection
from app.services.catalog import load_catalog
from app.services.host import HOST
from app.services.projects import Project
from app.services.registry import Capability, registry
from app.services.settings import names
from app.widgets.env_panel import EnvPanel
from app.widgets.machine_panel import MachinePanel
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
    panel = ParamsPanel(capability(cap_id), project, env_panel.label_width, env_panel.fields)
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


def test_a_written_default_is_a_watermark_and_empty_runs_it(tmp_path: Path, qtbot: QtBot) -> None:
    """The field stays empty; what is written wins; a saved default too.

    A default saved when it was written in the field goes back to the
    watermark.
    """
    panel = opened("install_android_sdk", tmp_path, qtbot)
    folder = panel._fields["install_dir"]
    assert isinstance(folder, QLineEdit)
    assert (folder.text(), folder.placeholderText()) == ("", r"D:\Android")
    kwargs = panel.capability.kwargs_from(panel.payload())
    assert (kwargs["install_dir"], kwargs["api_level"]) == (r"D:\Android", "36")
    folder.setText(r"E:\sdk")
    assert panel.capability.kwargs_from(panel.payload())["install_dir"] == r"E:\sdk"
    panel.apply_state({"fields": {"install_dir": r"D:\Android"}})
    assert folder.text() == ""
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


def test_deleting_the_distro_waits_for_linux_on_another_machine(
    tmp_path: Path, qtbot: QtBot, monkeypatch: pytest.MonkeyPatch
) -> None:
    """«Borrar distro» is off, with why, while Linux is on it."""
    monkeypatch.setattr(own_runners, "exists", lambda distro: True)
    panel = opened("runner_machines", tmp_path, qtbot)
    (drop,) = panel._options["drop"].values()
    panel._options["linux"]["wsl"].setChecked(True)
    qtbot.waitUntil(lambda: "máquina de Linux" in drop.toolTip(), timeout=5000)
    assert not drop.isEnabled()
    panel._options["linux"]["wsl"].setChecked(False)
    qtbot.waitUntil(drop.isEnabled, timeout=5000)
    params_store.flush()


def test_deduced_says_what_each_system_will_do(
    tmp_path: Path, qtbot: QtBot, monkeypatch: pytest.MonkeyPatch
) -> None:
    """One that keeps its machine is not touched, unless prepared again.

    «Preparar de nuevo» is off, with why, while no system keeps it.
    """
    chosen = {"linux": "ssh", "windows": ""}
    monkeypatch.setattr(own_runners, "machine", lambda system: chosen[system])
    panel = opened("runner_machines", tmp_path, qtbot)
    (again,) = panel._options["again"].values()

    def said() -> list[str]:
        # The lines it replaced go with `deleteLater`.
        QCoreApplication.sendPostedEvents(None, QEvent.Type.DeferredDelete)
        return [label.text() for label in panel._plan_box.findChildren(QLabel)][1:]

    qtbot.waitUntil(again.isEnabled, timeout=5000)
    assert said() == [
        "Linux",
        "Sigue en Linux por SSH: no se toca",
        "Windows",
        "Sin máquina: sus jobs, en GitHub",
    ]
    # A linked box unchecks while its check is asked again.
    panel._options["windows"]["windows_ssh"].setChecked(True)
    qtbot.waitUntil(again.isEnabled, timeout=5000)
    again.setChecked(True)
    assert said()[1::2] == [
        "Sigue en Linux por SSH: se prepara de nuevo",
        "Pasa a Windows por SSH: se prepara y registra los runners",
    ]
    panel._options["linux"]["wsl"].setChecked(True)
    qtbot.waitUntil(lambda: "Ningún sistema" in again.toolTip(), timeout=5000)
    assert not again.isEnabled()
    assert not again.isChecked()
    assert said()[1] == "Pasa de Linux por SSH a Linux local: la nueva se prepara"
    panel._options["linux"]["wsl"].click()
    assert said()[1] == "Deja Linux por SSH: sus jobs pasan a GitHub"
    params_store.flush()


def test_each_system_is_marked_in_its_machine(
    tmp_path: Path, qtbot: QtBot, monkeypatch: pytest.MonkeyPatch
) -> None:
    """None checked is none; Windows here only on Windows.

    One is checked at a time, and the checked one unchecks, also when
    it is the only one.
    """
    chosen = {"linux": "ssh", "windows": ""}
    monkeypatch.setattr(own_runners, "machine", lambda system: chosen[system])
    panel = opened("runner_machines", tmp_path, qtbot)
    linux, windows = panel._options["linux"], panel._options["windows"]
    assert list(linux) == ["wsl", "ssh"]
    assert linux["ssh"].isChecked()
    assert not any(check.isChecked() for check in windows.values())
    assert ("windows" in windows) == (HOST.system == "Windows")
    kwargs = panel.capability.kwargs_from(panel.payload())
    assert (kwargs["linux"], kwargs["windows"]) == ("ssh", "")
    linux["wsl"].setChecked(True)
    assert not linux["ssh"].isChecked()
    linux["wsl"].click()
    assert panel.capability.kwargs_from(panel.payload())["linux"] == ""
    windows["windows_ssh"].click()
    assert not panel._option_rows["windows"].isHidden()
    assert panel.capability.kwargs_from(panel.payload())["windows"] == "windows_ssh"
    params_store.flush()


def test_the_runners_of_this_pc_are_chosen_with_no_runner(
    tmp_path: Path, qtbot: QtBot, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Each system shows its modes, marked in the one it is in."""
    monkeypatch.setattr(own_runners, "here", lambda system: True)
    monkeypatch.setattr(own_runners, "installed", lambda system, distro: False)
    monkeypatch.setattr(own_runners, "mode", lambda system, distro="": "off")
    panel = opened("runners_power", tmp_path, qtbot)
    qtbot.waitUntil(lambda: not panel._loading, timeout=5000)
    assert not panel._option_rows["wsl"].isHidden()
    assert panel._options["wsl"]["off"].isChecked()
    assert panel.blockers() == []
    assert panel.capability.kwargs_from(panel.payload())["wsl"] == "off"
    params_store.flush()


def test_the_modes_of_a_system_on_another_machine_are_disabled(
    tmp_path: Path, qtbot: QtBot, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Marked in its mode, with why in the tooltip."""
    monkeypatch.setattr(own_runners, "installed", lambda system, distro: False)
    monkeypatch.setattr(own_runners, "mode", lambda system, distro="": "off")
    monkeypatch.setattr(own_runners, "here", lambda system: False)
    panel = opened("runners_power", tmp_path, qtbot)
    qtbot.waitUntil(lambda: not panel._loading, timeout=5000)
    modes = panel._options["wsl"]
    assert modes["off"].isChecked()
    assert not any(check.isEnabled() for check in modes.values())
    assert "no es este equipo" in modes["always"].toolTip()
    params_store.flush()


def test_each_system_goes_under_its_own_title(tmp_path: Path, qtbot: QtBot) -> None:
    """Linux and Windows, each once; the distro's box under Linux.

    «Preparar de nuevo», of both, under «Opciones».
    """
    panel = opened("runner_machines", tmp_path, qtbot)
    titles = [label.text() for label in panel.findChildren(QLabel)]
    assert [titles.count(title) for title in ("LINUX", "WINDOWS", "OPCIONES")] == [1, 1, 1]
    sections = [names for _, names in panel._options_boxes]
    assert sections == [["linux", "drop"], ["windows"], ["again"]]
    # The note «leyendo el catálogo…» goes with `deleteLater`: until
    # then it is still a child.
    QCoreApplication.sendPostedEvents(None, QEvent.Type.DeferredDelete)
    assert panel._option_rows["linux"].findChildren(QLabel) == []
    params_store.flush()


def test_the_copy_folder_shows_only_to_restore(tmp_path: Path, qtbot: QtBot) -> None:
    """«Borrar distro de pruebas» reads it only from the copy."""
    panel = opened("drop_test_distro", tmp_path, qtbot)
    assert "TEST_COPY_DIR" not in panel.relevant_keys()
    panel._options["again"]["again"].setChecked(True)
    assert "TEST_COPY_DIR" in panel.relevant_keys()
    params_store.flush()


def test_the_machine_keys_follow_the_chosen_machines(
    tmp_path: Path, qtbot: QtBot, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Like the repo's: only what the chosen machines read, or all."""
    monkeypatch.setattr(own_runners, "machine", lambda system: own_runners.NONE)
    panel = opened("runner_machines", tmp_path, qtbot)
    machine = MachinePanel(palettes.NEUTRAL, 160)
    qtbot.addWidget(machine)

    def shown() -> set[str]:
        return {key for key, row in machine.rows.items() if not row.isHidden()}

    panel._options["linux"]["ssh"].setChecked(True)
    machine.filter_for(panel.relevant_keys())
    assert shown() == {
        "CANONE_DIR",
        "LINUX_RUNNER_HOST",
        "LINUX_RUNNER_PORT",
        "LINUX_RUNNER_USER",
        "LINUX_RUNNER_KEY",
        "LINUX_RUNNER_JOBS",
        "LINUX_RUNNER_MEMORY",
    }
    panel._options["linux"]["wsl"].setChecked(True)
    panel._options["windows"]["windows_ssh"].setChecked(True)
    machine.filter_for(panel.relevant_keys())
    assert shown() == {
        "CANONE_DIR",
        "WSL_RUNNER_DISTRO",
        "WSL_RUNNER_DIR",
        "WSL_RUNNER_JOBS",
        "WSL_RUNNER_MEMORY",
        "WINDOWS_RUNNER_HOST",
        "WINDOWS_RUNNER_PORT",
        "WINDOWS_RUNNER_USER",
        "WINDOWS_RUNNER_KEY",
        "WINDOWS_RUNNER_JOBS",
        "WINDOWS_RUNNER_MEMORY",
    }
    machine.filter_for(None)
    assert shown() == set(machine.rows)
    params_store.flush()


def test_the_title_checks_or_unchecks_every_box_of_its_axis(tmp_path: Path, qtbot: QtBot) -> None:
    """With some unchecked it checks them all; with all, none."""
    panel = opened("clean_artifacts", tmp_path, qtbot)
    title = panel._group_titles["families"]
    checks = list(panel._checks["families"].values())
    assert title.active
    assert title.cursor().shape() == Qt.CursorShape.PointingHandCursor
    for check in checks:
        check.setChecked(True)
    checks[0].setChecked(False)
    qtbot.mouseClick(title, Qt.MouseButton.LeftButton)
    assert all(check.isChecked() for check in checks)
    qtbot.mouseClick(title, Qt.MouseButton.LeftButton)
    assert not any(check.isChecked() for check in checks)
    params_store.flush()


def test_the_title_leaves_a_box_that_cannot_change(tmp_path: Path, qtbot: QtBot) -> None:
    """Only the enabled boxes count and change."""
    panel = opened("clean_artifacts", tmp_path, qtbot)
    title = panel._group_titles["families"]
    checks = list(panel._checks["families"].values())
    for check in checks:
        check.setChecked(False)
    checks[0].setEnabled(False)
    qtbot.mouseClick(title, Qt.MouseButton.LeftButton)
    assert not checks[0].isChecked()
    assert all(check.isChecked() for check in checks[1:])
    params_store.flush()


def test_the_folder_of_the_distro_shows_the_real_one_or_nothing(
    qtbot: QtBot, monkeypatch: pytest.MonkeyPatch
) -> None:
    """The folder the distro uses, by its name; none if not known."""
    folders = {"runner": "", "Testing": r"D:\_testing\wsl"}
    monkeypatch.setattr(own_runners, "folder", lambda distro: folders.get(distro, ""))
    panel = MachinePanel(palettes.NEUTRAL, 160)
    qtbot.addWidget(panel)
    field = panel.rows["WSL_RUNNER_DIR"].field
    assert field.placeholderText() == ""
    panel.rows["WSL_RUNNER_DISTRO"].set_value("Testing")
    assert field.placeholderText() == r"D:\_testing\wsl"


def test_the_machine_keys_go_under_their_groups(qtbot: QtBot) -> None:
    """General, Runner de Linux and Runner de Windows, short labels."""
    panel = MachinePanel(palettes.NEUTRAL, 160)
    qtbot.addWidget(panel)
    titles = [label.text() for label in panel.findChildren(QLabel)]
    assert {"GENERAL", "RUNNER DE LINUX", "RUNNER DE WINDOWS"} <= set(titles)
    assert names(["WINDOWS_RUNNER_HOST"]) == "Runner de Windows: Host SSH"
    assert names(["WSL_RUNNER_DISTRO"]) == "Distro local"


def test_the_folder_of_a_skeleton_follows_its_kind(tmp_path: Path, qtbot: QtBot) -> None:
    """«Carpeta» shows the kind's default dim; what is written stays."""
    panel = opened("create_skeleton", tmp_path, qtbot)
    folder = panel._fields["folder"]
    assert isinstance(folder, QLineEdit)
    assert (panel.field_value("folder"), folder.placeholderText()) == ("", "web")
    panel._options["kind"]["qt"].setChecked(True)
    assert (panel.field_value("folder"), folder.placeholderText()) == ("", "desktop")
    folder.setText("mobile-driver")
    panel._options["kind"]["flet"].setChecked(True)
    assert (panel.field_value("folder"), folder.placeholderText()) == ("mobile-driver", "mobile")


def test_the_options_of_a_step_follow_its_box(tmp_path: Path, qtbot: QtBot) -> None:
    """Without «Crear tag», «Sube» goes gray and its boxes off.

    A box off shows unchecked, and what it had is what is saved.
    """
    panel = opened("publish_release", tmp_path, qtbot)
    tag = panel._step_checks["tag"]
    part = panel._option_rows["part"]
    (ignore,) = panel._options["ignore_changes"].values()
    (unpushed,) = panel._options["ignore_unpushed"].values()
    panel._options["part"]["minor"].setChecked(True)
    ignore.setChecked(True)

    tag.setChecked(False)
    assert not part.isEnabled()
    assert not ignore.isEnabled()
    assert not unpushed.isEnabled()
    assert not ignore.isChecked()
    assert tag.text() in ignore.toolTip()
    assert tag.text() in part.toolTip()
    assert panel._options["part"]["minor"].isChecked()
    assert panel.state()["options"]["ignore_changes"] == ["ignore_changes"]
    assert panel.capability.kwargs_from(panel.payload())["ignore_changes"] is False

    tag.setChecked(True)
    assert part.isEnabled()
    assert ignore.isEnabled()
    assert ignore.isChecked()
    assert not unpushed.isChecked()
    assert ignore.toolTip() == ""
    params_store.flush()


def test_a_step_of_the_other_scope_goes_off(tmp_path: Path, qtbot: QtBot) -> None:
    """In view, disabled and unchecked; back in its scope, as it was."""
    panel = opened("rebuild_db", tmp_path, qtbot)
    scope = panel._options["scope"]
    if len(scope) < 2:
        pytest.skip("the repo offers one scope")
    scope["local"].setChecked(True)
    empty = panel._step_checks["empty"]
    drop = panel._step_checks["drop"]
    assert not empty.isEnabled()
    assert not empty.isChecked()
    assert not panel._step_rows["empty"].isHidden()
    assert drop.isEnabled()

    scope["remote"].setChecked(True)
    assert empty.isEnabled()
    assert empty.isChecked()
    assert not drop.isEnabled()
    assert "drop" in panel.state()["steps"]
    params_store.flush()
