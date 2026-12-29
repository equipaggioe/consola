"""A boolean is one box, never two values (ADR-0099)."""

import os
from pathlib import Path

import pytest
from PySide6.QtCore import QCoreApplication, QEvent, QSettings, Qt
from PySide6.QtGui import QPalette
from PySide6.QtWidgets import QCheckBox, QLabel, QLineEdit
from pytestqt.qtbot import QtBot

from app.services import catalog as catalog_module
from app.services import (
    memory,
    own_runners,
    palettes,
    params_store,
    protection,
    sysinfo,
    toolchain,
)
from app.services.axes_loader import ERRORS, MARKS
from app.services.catalog import load_catalog
from app.services.host import HOST
from app.services.projects import Project
from app.services.registry import AxisDef, Capability, Marks, Step, registry
from app.services.settings import names
from app.services.tasks import database
from app.theme import Colors
from app.widgets.elided_label import ElidedLabel
from app.widgets.env_panel import EnvPanel
from app.widgets.machine_panel import MachinePanel
from app.widgets.params_panel import ParamsPanel
from app.widgets.tab_panel import TabPanel
from app.widgets.workspace_status_bar import WorkspaceStatusBar
from tests.stubs import returns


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


def _with_a_folder() -> Capability:
    """Return an action whose first step takes a written folder."""
    folder = AxisDef("folder", ["sdk"], "field", needs_step="install")
    steps = [Step("install", "Instalar"), Step("check", "Comprobar")]
    return Capability(
        id="with_a_folder", name="Prueba", group="Equipo", kind="once", axes=[folder], steps=steps
    )


def opened(cap_id: str, tmp_path: Path, qtbot: QtBot) -> ParamsPanel:
    """Return the panel of an action, on an empty repo."""
    return shown(capability(cap_id), tmp_path, qtbot)


def shown(cap: Capability, tmp_path: Path, qtbot: QtBot) -> ParamsPanel:
    """Return the panel of any capability, on an empty repo."""
    repo = tmp_path / "demo"
    repo.mkdir(exist_ok=True)
    project = Project("demo", str(repo), next(iter(palettes.THEMES)))
    env_panel = EnvPanel(project)
    qtbot.addWidget(env_panel)
    panel = ParamsPanel(cap, project, env_panel.label_width, env_panel.fields)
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
    panel = shown(_with_a_folder(), tmp_path, qtbot)
    folder = panel._fields["folder"]
    assert isinstance(folder, QLineEdit)
    assert (folder.text(), folder.placeholderText()) == ("", "sdk")
    assert panel.capability.kwargs_from(panel.payload())["folder"] == "sdk"
    folder.setText("otra")
    assert panel.capability.kwargs_from(panel.payload())["folder"] == "otra"
    panel.apply_state({"fields": {"folder": "sdk"}})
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
    monkeypatch.setattr(own_runners, "exists", returns(True))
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
    monkeypatch.setattr(own_runners, "machine", chosen.__getitem__)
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
    monkeypatch.setattr(own_runners, "machine", chosen.__getitem__)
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
    """Their mode, marked as it is, follows «Linux local».

    With the machine elsewhere the mode is not asked: knowing it may
    start the distro.
    """
    monkeypatch.setattr(HOST, "system", "Windows")
    load_catalog()
    machines = {"linux": "wsl", "windows": "windows_ssh"}

    def mode(system: str, distro: str = "") -> str:
        del distro
        assert system == own_runners.WSL
        return "off"

    monkeypatch.setattr(own_runners, "machine", machines.__getitem__)
    monkeypatch.setattr(own_runners, "mode", mode)
    monkeypatch.setattr(own_runners, "saved_mode", returns("always"))
    monkeypatch.setattr(own_runners, "exists", returns(True))
    panel = opened("runner_machines", tmp_path, qtbot)
    qtbot.waitUntil(lambda: not panel._loading, timeout=5000)
    assert panel._options["linux_mode"]["off"].isChecked()
    assert panel._options["windows_mode"]["always"].isChecked()
    assert panel._option_rows["linux_mode"].isEnabled()
    assert not panel._option_rows["windows_mode"].isEnabled()
    assert panel._option_rows["windows_mode"].toolTip() == "Solo con «Windows local»."
    panel._options["linux"]["ssh"].setChecked(True)
    assert not panel._option_rows["linux_mode"].isEnabled()
    params_store.flush()


def test_each_system_goes_under_its_own_title(
    tmp_path: Path, qtbot: QtBot, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Each once, with its mode after it; every box in «Opciones»."""
    monkeypatch.setattr(HOST, "system", "Windows")
    load_catalog()
    monkeypatch.setattr(own_runners, "machine", returns(own_runners.NONE))
    panel = opened("runner_machines", tmp_path, qtbot)
    titles = [label.text() for label in panel.findChildren(QLabel)]
    assert [titles.count(title) for title in ("LINUX", "WINDOWS", "OPCIONES")] == [1, 1, 1]
    assert [names for _, names in panel._options_boxes] == [
        ["linux"],
        ["linux_mode"],
        ["windows"],
        ["windows_mode"],
        ["again", "restart", "drop"],
    ]
    # The note «leyendo el catálogo…» goes with `deleteLater`: until
    # then it is still a child.
    QCoreApplication.sendPostedEvents(None, QEvent.Type.DeferredDelete)
    assert panel._option_rows["linux"].findChildren(QLabel) == []
    params_store.flush()


def test_restarting_wsl_is_not_remembered(monkeypatch: pytest.MonkeyPatch) -> None:
    """Checked once, the next run does not shut WSL down again."""
    monkeypatch.setattr(HOST, "system", "Windows")
    load_catalog()
    restart = next(axis for axis in capability("runner_machines").axes if axis.name == "restart")
    assert not restart.remembered


def test_restoring_needs_the_copy_where_its_folder_says(
    tmp_path: Path, qtbot: QtBot, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Off with no copy, and why; the folder always in view."""
    copies = tmp_path / "copias"
    copies.mkdir()
    monkeypatch.setattr(
        params_store,
        "machine_env",
        lambda: {"TEST_DIR": str(tmp_path), "TEST_COPY_DIR": str(copies)},
    )
    panel = opened("manage_test_distro", tmp_path, qtbot)
    assert "TEST_COPY_DIR" in panel.relevant_keys()
    actions = panel._options["action"]
    assert actions["prepare"].isChecked()
    assert not actions["restore"].isEnabled()
    assert "No hay copia para restauración" in actions["restore"].toolTip()
    (copies / "clean.tar.gz").write_bytes(b"")
    panel.refresh_machine()
    qtbot.waitUntil(lambda: panel._options["action"]["restore"].isEnabled(), timeout=5000)
    # What only preparing reads goes off with another action.
    (copy,) = panel._options["copy"].values()
    assert copy.isEnabled()
    panel._options["action"]["drop"].setChecked(True)
    assert not copy.isEnabled()
    params_store.flush()


def test_the_machine_keys_follow_the_chosen_machines(
    tmp_path: Path, qtbot: QtBot, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Like the repo's: only what the chosen machines read, or all."""
    monkeypatch.setattr(own_runners, "machine", returns(own_runners.NONE))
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
        *(["WSL_MEMORY"] if HOST.system == "Windows" else []),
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

    def folder(distro: str) -> str:
        return folders.get(distro, "")

    monkeypatch.setattr(own_runners, "folder", folder)
    panel = MachinePanel(palettes.NEUTRAL, 160)
    qtbot.addWidget(panel)
    field = panel.rows["WSL_RUNNER_DIR"].field
    assert field.placeholderText() == ""
    panel.rows["WSL_RUNNER_DISTRO"].set_value("Testing")
    assert field.placeholderText() == r"D:\_testing\wsl"


def test_the_memory_of_wsl_shows_the_size_it_takes_empty(
    qtbot: QtBot, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Half of the RAM, as it is written: never a phrase."""
    monkeypatch.setattr("app.widgets.machine_panel.HOST.system", "Windows")
    monkeypatch.setattr(memory, "total_ram", lambda: 32 * 2**30)
    # On Linux, where `winreg` does not exist.
    monkeypatch.setattr(own_runners, "folder", returns(""))
    panel = MachinePanel(palettes.NEUTRAL, 160)
    qtbot.addWidget(panel)
    assert panel.rows["WSL_MEMORY"].field.placeholderText() == "16G"


def test_the_memory_of_valkey_shows_its_share_of_the_vps(tmp_path: Path, qtbot: QtBot) -> None:
    """What «Configurar VPS» would give it, with the RAM the bar read.

    Nothing while that RAM is not known.
    """
    repo = tmp_path / "demo"
    repo.mkdir()
    env = EnvPanel(Project("demo", str(repo), next(iter(palettes.THEMES))))
    qtbot.addWidget(env)
    field = env.rows["VALKEY_MEMORY"].field
    assert field.placeholderText() == ""
    env.set_vps_memory(4 * 2**30)
    assert field.placeholderText() == "512mb"
    env.rows["VALKEY_PERCENT"].set_value("25")
    assert field.placeholderText() == "1024mb"
    env.set_vps_memory(None)
    assert field.placeholderText() == ""


def _flutter_app(repo: Path, name: str) -> None:
    (repo / name).mkdir(parents=True)
    (repo / name / "pubspec.yaml").write_text(f"name: {name}\n", encoding="utf-8")


def _flet_app(repo: Path, name: str) -> None:
    (repo / name).mkdir(parents=True)
    (repo / name / "pyproject.toml").write_text(
        '[project]\ndependencies = ["flet"]\n', encoding="utf-8"
    )
    (repo / name / "main.py").write_text("", encoding="utf-8")


def test_each_framework_leaves_its_build_in_a_folder(monkeypatch: pytest.MonkeyPatch) -> None:
    """The folder as the key would hold it: a file lies inside it."""
    monkeypatch.setattr(toolchain, "_ARCH", "x64")
    folders = {
        platform_id: (platform.folder(toolchain.FLUTTER), platform.folder(toolchain.FLET))
        for platform_id, platform in toolchain.BUILD_PLATFORMS.items()
    }
    assert folders == {
        "apk": ("build/app/outputs/flutter-apk", "build/apk"),
        "aab": ("build/app/outputs/bundle/release", "build/aab"),
        "web": ("build/web", "build/web"),
        "windows": ("build/windows/x64/runner/Release", "build/windows"),
        "linux": ("build/linux/x64/release/bundle", "build/linux"),
        "macos": ("build/macos/Build/Products/Release", "build/macos"),
        "ipa": ("build/ios/ipa", "build/ipa"),
    }


def test_the_build_folders_show_where_the_framework_leaves_them(
    tmp_path: Path, qtbot: QtBot
) -> None:
    """That of the repo's apps; with both frameworks, of the one chosen.

    Nothing while it is not one folder.
    """
    repo = tmp_path / "demo"
    _flutter_app(repo, "mobile")
    env = EnvPanel(Project("demo", str(repo), next(iter(palettes.THEMES))))
    qtbot.addWidget(env)
    apk = env.rows["BUILD_OUT_APK"].field
    assert apk.placeholderText() == "build/app/outputs/flutter-apk"
    assert env.rows["BUILD_OUT_WEB"].field.placeholderText() == "build/web"
    _flet_app(repo, "desktop")
    env.reload()
    assert apk.placeholderText() == ""
    env.set_apps(["desktop"])
    assert apk.placeholderText() == "build/apk"
    env.set_apps(["mobile"])
    assert apk.placeholderText() == "build/app/outputs/flutter-apk"


def test_the_build_folders_follow_the_app_of_the_open_tab(tmp_path: Path, qtbot: QtBot) -> None:
    """«Compilar app Flutter» passes the app it compiles to the form."""
    repo = tmp_path / "demo"
    _flutter_app(repo, "mobile")
    _flet_app(repo, "desktop")
    workspace = TabPanel(Project("demo", str(repo), next(iter(palettes.THEMES))))
    qtbot.addWidget(workspace)
    workspace.open_tab(capability("build_flutter"))
    panel = workspace.current_params()
    assert panel is not None
    assert workspace.env_panel is not None
    qtbot.waitUntil(lambda: not panel._loading, timeout=10000)
    apk = workspace.env_panel.rows["BUILD_OUT_APK"].field
    panel._options["directory"]["desktop"].setChecked(True)
    assert apk.placeholderText() == "build/apk"
    panel._options["directory"]["mobile"].setChecked(True)
    assert apk.placeholderText() == "build/app/outputs/flutter-apk"
    params_store.flush()


def test_the_bar_says_the_ram_of_the_vps_it_read(qtbot: QtBot) -> None:
    """In bytes; none for this machine or while it is not known."""
    bar = WorkspaceStatusBar(palettes.NEUTRAL)
    qtbot.addWidget(bar)
    said: list[int | None] = []
    bar.vps_memory.connect(said.append)
    bar._vps_state, bar._sample = "live", sysinfo.Sample((1.5, 3.75), [])
    bar._paint_vps()
    bar._vps_state, bar._sample = "failed", None
    bar._paint_vps()
    assert said == [int(3.75 * 2**30), None]
    bar.shutdown()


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


def test_a_step_and_its_options_follow_the_step_they_need(tmp_path: Path, qtbot: QtBot) -> None:
    """«Compilar ejecutable»: bumping needs compiling; options, steps.

    The step held does not run, and what it had is what is saved.
    """
    panel = opened("build_binary", tmp_path, qtbot)
    build, bump = panel._step_checks["build"], panel._step_checks["bump"]
    assert bump.isChecked()
    build.setChecked(False)
    assert not bump.isEnabled()
    assert not bump.isChecked()
    assert build.text() in bump.toolTip()
    assert "bump" not in [s.id for s in panel.active_steps()]
    assert "bump" in panel.state()["steps"]
    assert not panel._option_rows["runs_in"].isEnabled()
    assert not panel._option_rows["bump_mode"].isEnabled()
    build.setChecked(True)
    assert bump.isChecked()
    assert panel._option_rows["runs_in"].isEnabled()
    bump.setChecked(False)
    assert not panel._option_rows["bump_mode"].isEnabled()
    assert bump.text() in panel._option_rows["bump_mode"].toolTip()
    assert panel._option_rows["packaging"].isEnabled()
    params_store.flush()


def test_the_lists_of_a_step_go_off_and_ask_for_nothing(tmp_path: Path, qtbot: QtBot) -> None:
    """«Capturar y publicar»: developing alone does not ask for apps.

    A list held shows unchecked and keeps what it had.
    """
    panel = opened("screenshots", tmp_path, qtbot)
    shoot, render = panel._step_checks["shoot"], panel._step_checks["render"]
    landing = panel._checks["destinations"]["landing"]
    assert landing.isChecked()
    render.setChecked(False)
    assert not landing.isEnabled()
    assert not landing.isChecked()
    assert panel.state()["variants"]["destinations"] == ["landing"]
    render.setChecked(True)
    assert landing.isChecked()
    shoot.setChecked(False)
    assert not panel._picks["avd"].isEnabled()
    assert not any("apps" in reason or "temas" in reason for reason in panel.blockers())
    params_store.flush()


def test_a_field_of_a_step_goes_off_and_runs_empty(tmp_path: Path, qtbot: QtBot) -> None:
    """What is written stays, and the function does not get it."""
    panel = shown(_with_a_folder(), tmp_path, qtbot)
    folder = panel._fields["folder"]
    assert isinstance(folder, QLineEdit)
    folder.setText("otra")
    panel._step_checks["install"].setChecked(False)
    assert not folder.isEnabled()
    assert panel.payload()["fields"]["folder"] == ""
    assert panel.state()["fields"]["folder"] == "otra"
    params_store.flush()


def test_a_field_follows_the_option_that_reads_it(tmp_path: Path, qtbot: QtBot) -> None:
    """«Otra IP» only with «Otra»."""
    panel = opened("update_cloudflare", tmp_path, qtbot)
    custom = panel._fields["custom_ip"]
    panel._options["ip_mode"]["detect"].setChecked(True)
    assert not custom.isEnabled()
    assert custom.toolTip() == "Solo con «Otra»."
    panel._options["ip_mode"]["static"].setChecked(True)
    assert custom.isEnabled()
    assert custom.toolTip() == ""
    params_store.flush()


def test_cancelling_needs_a_job_checked_on_either_list(
    tmp_path: Path, qtbot: QtBot, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Either may stay empty, not both; with no jobs, it says so."""
    run: dict[str, object] = {
        "repository": "a",
        "workflowName": "CI",
        "headBranch": "main",
        "databaseId": 1,
        "startedAt": "2026-12-16T10:00:00Z",
    }
    broken = {**run, "databaseId": 2}
    runs: dict[str, dict[str, dict[str, object]]] = {
        "in_progress": {"a#1": run},
        "queued": {},
        "failed": {"a#2": broken},
    }
    monkeypatch.setattr(catalog_module, "_found_runs", runs.__getitem__)
    panel = opened("manage_runs", tmp_path, qtbot)
    box = panel._checks["running"]["a#1"]
    assert (box.text(), box.toolTip()) == ("a · CI · main · 1", "desde 2026-12-16 10:00:00")
    assert panel._options["action"]["first"].isChecked()
    assert panel.blockers() == [
        "selecciona al menos un valor en corriendo o en espera o con fallas"
    ]
    panel._checks["running"]["a#1"].setChecked(True)
    assert panel.blockers() == []
    # Each action takes the runs of its lists.
    failed = panel._checks["failed"]["a#2"]
    assert not failed.isEnabled()
    panel._options["action"]["log"].setChecked(True)
    assert failed.isEnabled()
    assert not panel._checks["running"]["a#1"].isEnabled()
    assert panel.blockers() != []
    failed.setChecked(True)
    assert panel.payload()["variants"] == {"running": [], "queued": [], "failed": ["a#2"]}
    panel._options["action"]["cancel"].setChecked(True)
    assert panel.payload()["variants"] == {"running": ["a#1"], "queued": [], "failed": []}
    runs["in_progress"] = runs["failed"] = runs["queued"]
    panel.refresh_btn.click()
    assert panel.refresh_btn.graphicsEffect() is not None
    assert panel._checks["running"]["a#1"].graphicsEffect() is not None
    qtbot.waitUntil(lambda: not panel._checks["running"], timeout=5000)
    qtbot.waitUntil(lambda: panel.refresh_btn.graphicsEffect() is None, timeout=5000)
    assert panel.blockers() == ["no hay ninguno en GitHub"]
    params_store.flush()


def test_the_logs_offered_are_of_the_avd_checked(
    tmp_path: Path, qtbot: QtBot, monkeypatch: pytest.MonkeyPatch
) -> None:
    """«Ver log del emulador»: the AVD first, and its logs under it."""
    logs = tmp_path / "logs"
    for age, name in enumerate(
        ("pixel/emulator-5554", "pixel/emulator-5556", "tablet/emulator-5554")
    ):
        path = logs / f"{name}.log"
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text("", encoding="utf-8")
        os.utime(path, (1_700_000_000 - age, 1_700_000_000 - age))
    monkeypatch.setattr(catalog_module.android, "logs_folder", lambda: logs)
    panel = opened("view_emulator_log", tmp_path, qtbot)
    combo = panel._picks["log"]

    def offered() -> list[str]:
        return [combo.itemData(i) for i in range(combo.count())]

    assert list(panel._options["avd"]) == ["pixel", "tablet"]
    assert offered() == ["pixel/emulator-5554", "pixel/emulator-5556"]
    panel._options["avd"]["tablet"].setChecked(True)
    assert offered() == ["tablet/emulator-5554"]
    assert panel.pick_value("log") == "tablet/emulator-5554"
    assert panel.blockers() == []
    params_store.flush()


def test_a_chosen_log_stays_until_the_avd_has_a_newer_one(
    tmp_path: Path, qtbot: QtBot, monkeypatch: pytest.MonkeyPatch
) -> None:
    """A newer log of another AVD does not move the one chosen."""
    logs = tmp_path / "logs"

    def write(name: str, when: int) -> None:
        path = logs / f"{name}.log"
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text("", encoding="utf-8")
        os.utime(path, (1_700_000_000 + when, 1_700_000_000 + when))

    write("pixel/emulator-5554", 2)
    write("pixel/emulator-5556", 1)
    monkeypatch.setattr(catalog_module.android, "logs_folder", lambda: logs)
    panel = opened("view_emulator_log", tmp_path, qtbot)
    combo = panel._picks["log"]
    combo.setCurrentIndex(combo.findData("pixel/emulator-5556"))
    write("tablet/emulator-5554", 3)
    panel = opened("view_emulator_log", tmp_path, qtbot)
    assert panel.option_value("avd") == "pixel"
    assert panel.pick_value("log") == "pixel/emulator-5556"
    write("pixel/emulator-5558", 4)
    panel = opened("view_emulator_log", tmp_path, qtbot)
    assert panel.pick_value("log") == "pixel/emulator-5558"
    params_store.flush()


def test_a_chosen_backup_stays_until_a_newer_one(
    tmp_path: Path, qtbot: QtBot, monkeypatch: pytest.MonkeyPatch
) -> None:
    """An old backup is not restored by mistake after a new one."""
    backups = [tmp_path / "demo-2.dump", tmp_path / "demo-1.dump"]
    for path in backups:
        path.touch()
    monkeypatch.setattr(database, "list_backups", returns(backups))
    panel = opened("restore_db", tmp_path, qtbot)
    combo = panel._picks["dump"]
    combo.setCurrentIndex(combo.findData("demo-1.dump"))
    assert opened("restore_db", tmp_path, qtbot).pick_value("dump") == "demo-1.dump"
    backups.insert(0, tmp_path / "demo-3.dump")
    backups[0].touch()
    assert opened("restore_db", tmp_path, qtbot).pick_value("dump") == "demo-3.dump"
    params_store.flush()


def test_the_minimum_version_stays_the_one_chosen(
    tmp_path: Path, qtbot: QtBot, monkeypatch: pytest.MonkeyPatch
) -> None:
    """A new release does not raise it: it would shut clients out."""
    found = ["v0.1.2", "v0.1.1"]
    monkeypatch.setattr(catalog_module, "_releases", returns((found, {})))
    monkeypatch.setattr(catalog_module, "_published_pieces", returns((["desktop"], {})))
    panel = opened("load_min_version", tmp_path, qtbot)
    combo = panel._picks["version"]
    combo.setCurrentIndex(combo.findData("v0.1.1"))
    found.insert(0, "v0.1.3")
    assert opened("load_min_version", tmp_path, qtbot).pick_value("version") == "v0.1.1"
    params_store.flush()


def test_remote_is_only_of_a_server_without_canone(tmp_path: Path, qtbot: QtBot) -> None:
    """A repo of canone runs its backend only against the local base."""
    server = tmp_path / "demo" / "server"
    (server / "src" / "app").mkdir(parents=True)
    (server / "src" / "app" / "main.py").write_text(
        "from fastapi import FastAPI\napp = FastAPI()\n", encoding="utf-8"
    )
    (server / "pyproject.toml").write_text("[project]\nname = 's'\n", encoding="utf-8")
    panel = opened("backend", tmp_path, qtbot)
    assert list(panel._options["scope"]) == ["local", "remote"]
    params_store.flush()
    (server / "src" / "app" / "config.py").write_text(
        "class Settings:\n    domain: str\n", encoding="utf-8"
    )
    panel = opened("backend", tmp_path, qtbot)
    assert list(panel._options["scope"]) == ["local"]
    assert panel._option_rows["scope"].isHidden()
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


def test_a_warning_goes_after_the_text_of_its_box(tmp_path: Path, qtbot: QtBot) -> None:
    """In its own color; asked again without it, only the box stays."""
    panel = opened("runner_jobs", tmp_path, qtbot)

    def answer(warnings: dict[str, str]) -> QCheckBox:
        panel._on_machine_ready(
            {
                "ci": (["RUNNER_WEB"], {"RUNNER_WEB": "Web"}),
                ERRORS: {},
                MARKS: {"ci": Marks(warnings=warnings)},
            }
        )
        return panel._checks["ci"]["RUNNER_WEB"]

    check = answer({"RUNNER_WEB": "falta"})
    (row,) = panel._warned_rows["ci"]
    label = row.findChild(ElidedLabel)
    assert label is not None
    assert (check.text(), label.full, check.accessibleDescription()) == ("Web", "· falta", "falta")
    assert label.palette().color(QPalette.ColorRole.WindowText) == Colors.WARNING
    check = answer({})
    assert not panel._warned_rows.get("ci")
    assert check.accessibleDescription() == ""
    params_store.flush()
