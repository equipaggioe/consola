"""A boolean is one box, never two values (ADR-0099)."""

from pathlib import Path

import pytest
from PySide6.QtCore import QSettings
from PySide6.QtWidgets import QLabel, QLineEdit
from pytestqt.qtbot import QtBot

from app.services import axes_loader, own_runners, palettes, params_store, protection
from app.services.catalog import load_catalog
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


def test_uninstalling_the_machine_waits_for_every_repo(tmp_path: Path, qtbot: QtBot) -> None:
    """«Desinstalar máquina» is off until «todos los repos» is on."""
    panel = opened("remove_runner", tmp_path, qtbot)
    (every,) = panel._options["every"].values()
    (uninstall,) = panel._options["uninstall"].values()
    assert not uninstall.isEnabled()
    every.setChecked(True)
    assert uninstall.isEnabled()
    uninstall.setChecked(True)
    every.setChecked(False)
    assert not uninstall.isEnabled()
    assert not uninstall.isChecked()
    params_store.flush()


def test_uninstalling_the_machine_alone_when_no_other_repo_has_a_runner(
    tmp_path: Path, qtbot: QtBot, monkeypatch: pytest.MonkeyPatch
) -> None:
    """The check of the machine enables it without «todos los repos»."""

    def alone(check: str, kwargs: dict[str, object], **_: object) -> str:
        del check, kwargs
        return ""

    monkeypatch.setattr(axes_loader, "box_check", alone)
    panel = opened("remove_runner", tmp_path, qtbot)
    (uninstall,) = panel._options["uninstall"].values()
    qtbot.waitUntil(uninstall.isEnabled, timeout=5000)
    params_store.flush()


@pytest.mark.parametrize("missing", [True, False])
def test_creating_the_distro_shows_with_linux_here_enabled_if_it_is_missing(
    tmp_path: Path, qtbot: QtBot, monkeypatch: pytest.MonkeyPatch, missing: bool
) -> None:
    """Hidden for another machine; disabled, with why, if it exists."""

    def check(name: str, kwargs: dict[str, object], **_: object) -> str:
        assert name == "distro_missing"
        del kwargs
        return "" if missing else "La distro «runner» ya existe."

    monkeypatch.setattr(axes_loader, "box_check", check)
    panel = opened("install_runner", tmp_path, qtbot)
    (create,) = panel._options["create"].values()
    panel._options["machine"]["ssh"].setChecked(True)
    assert panel._option_rows["create"].isHidden()
    panel._options["machine"]["wsl"].setChecked(True)
    assert not panel._option_rows["create"].isHidden()
    if missing:
        qtbot.waitUntil(create.isEnabled, timeout=5000)
    else:
        qtbot.waitUntil(lambda: "ya existe" in create.toolTip(), timeout=5000)
        assert not create.isEnabled()
    params_store.flush()


def test_deleting_the_distro_waits_for_uninstalling_linux_here(
    tmp_path: Path, qtbot: QtBot, monkeypatch: pytest.MonkeyPatch
) -> None:
    """«Borrar distro» is off until «Desinstalar máquina»."""

    def queried(source: str, **_: object) -> tuple[list[str], dict[str, str]]:
        del source
        return ["wsl", "ssh"], {}

    def others(check: str, kwargs: dict[str, object], **_: object) -> str:
        del check, kwargs
        return "Quedan los runners de otro."

    monkeypatch.setattr(axes_loader, "queried_values", queried)
    monkeypatch.setattr(axes_loader, "box_check", others)
    panel = opened("remove_runner", tmp_path, qtbot)
    qtbot.waitUntil(lambda: "wsl" in panel._options["machine"], timeout=5000)
    (every,) = panel._options["every"].values()
    (uninstall,) = panel._options["uninstall"].values()
    (drop,) = panel._options["drop"].values()
    panel._options["machine"]["wsl"].setChecked(True)
    assert not panel._option_rows["drop"].isHidden()
    assert not drop.isEnabled()
    every.setChecked(True)
    uninstall.setChecked(True)
    assert drop.isEnabled()
    panel._options["machine"]["ssh"].setChecked(True)
    assert panel._option_rows["drop"].isHidden()
    params_store.flush()


def test_removing_shows_only_the_machines_with_a_runner(
    tmp_path: Path, qtbot: QtBot, monkeypatch: pytest.MonkeyPatch
) -> None:
    """The machine axis is what the query says, not the four."""

    def queried(source: str, **_: object) -> tuple[list[str], dict[str, str]]:
        assert source == "runner_machines"
        return ["wsl"], {"wsl": "Linux en esta PC"}

    monkeypatch.setattr(axes_loader, "queried_values", queried)
    panel = opened("remove_runner", tmp_path, qtbot)
    qtbot.waitUntil(lambda: list(panel._options["machine"]) == ["wsl"], timeout=5000)
    params_store.flush()


@pytest.mark.parametrize(
    ("error", "said"),
    [("", "no hay ninguno con el runner de este repo"), ("gh falló", "gh falló")],
)
def test_an_empty_machine_axis_says_why_once_read(
    tmp_path: Path, qtbot: QtBot, monkeypatch: pytest.MonkeyPatch, error: str, said: str
) -> None:
    """Once read, it says there is none, or the error."""

    def queried(source: str, **_: object) -> tuple[list[str], dict[str, str]]:
        del source
        if error:
            raise axes_loader.TaskError(error)
        return [], {}

    monkeypatch.setattr(axes_loader, "queried_values", queried)
    panel = opened("remove_runner", tmp_path, qtbot)
    qtbot.waitUntil(lambda: not panel._loading, timeout=5000)
    assert panel._empty_notes["machine"].text() == said
    params_store.flush()


def test_the_runners_of_this_pc_are_chosen_with_no_runner(
    tmp_path: Path, qtbot: QtBot, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Each system shows its modes, marked in the one it is in."""
    monkeypatch.setattr(own_runners, "installed", lambda system, distro: False)
    monkeypatch.setattr(own_runners, "mode", lambda system, distro="": "off")
    panel = opened("runners_power", tmp_path, qtbot)
    qtbot.waitUntil(lambda: not panel._loading, timeout=5000)
    assert not panel._option_rows["wsl"].isHidden()
    assert panel._options["wsl"]["off"].isChecked()
    assert panel.blockers() == []
    assert panel.capability.kwargs_from(panel.payload())["wsl"] == "off"
    params_store.flush()


def test_the_machines_go_under_their_own_title(tmp_path: Path, qtbot: QtBot) -> None:
    """«Máquinas» goes in its own section, once."""
    panel = opened("install_runner", tmp_path, qtbot)
    titles = [label.text() for label in panel.findChildren(QLabel)]
    assert "MÁQUINAS" in titles
    assert titles.count("MÁQUINAS") == 1
    assert panel._option_rows["machine"].findChildren(QLabel) == []
    params_store.flush()


def test_the_machine_keys_follow_the_chosen_machine(tmp_path: Path, qtbot: QtBot) -> None:
    """Like the repo's: only what the chosen machine reads, or all."""
    panel = opened("install_runner", tmp_path, qtbot)
    machine = MachinePanel(palettes.NEUTRAL, 160)
    qtbot.addWidget(machine)

    def shown() -> set[str]:
        return {key for key, row in machine.rows.items() if not row.isHidden()}

    panel._options["machine"]["ssh"].setChecked(True)
    machine.filter_for(panel.relevant_keys())
    assert shown() == {
        "CANONE_DIR",
        "LINUX_RUNNER_HOST",
        "LINUX_RUNNER_PORT",
        "LINUX_RUNNER_USER",
        "LINUX_RUNNER_KEY",
        "LINUX_RUNNER_JOBS",
    }
    panel._options["machine"]["wsl"].setChecked(True)
    machine.filter_for(panel.relevant_keys())
    assert shown() == {"CANONE_DIR", "WSL_RUNNER_DISTRO", "WSL_RUNNER_DIR", "WSL_RUNNER_JOBS"}
    panel._options["machine"]["windows"].setChecked(True)
    machine.filter_for(panel.relevant_keys())
    assert shown() == {"CANONE_DIR"}
    machine.filter_for(None)
    assert shown() == set(machine.rows)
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
    assert names(["WSL_RUNNER_DISTRO"]) == "Distro de esta PC"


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
