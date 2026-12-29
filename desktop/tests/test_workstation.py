"""This machine: canone's `setup.ps1`, its boxes and its environment."""

import os
from pathlib import Path
from typing import Any

import pytest
from pytestqt.qtbot import QtBot

from app.services import android, palettes, params_store, userenv, workstation
from app.services.catalog import load_catalog
from app.services.context import TaskContext
from app.services.envfile import Config
from app.services.errors import TaskError
from app.services.host import HOST
from app.services.projects import Project
from app.services.registry import registry
from app.services.tasks import workstation as task
from app.widgets.env_panel import EnvPanel
from app.widgets.params_panel import ParamsPanel
from tests.stubs import returns

STATUS = """git\tok\t2.56.1.2\t2.56.1.2
node\tdifferent\t26.13.1\t22.19.0
ssh\tok\t-\t9.5p1
android\tdifferent\t23.0\t23.0, without emulator
restic\tmissing\t0.18.0\t-
"""
LISTED = """Installed packages:
  platform-tools                              37.0.3    Android SDK Platform-Tools
  system-images/android-36/google_apis/x86_64 7.0.0     Google APIs Intel x86_64 Atom System Image
Available packages:
  add-ons/addon-google_apis-google-10         2.0.0     Google APIs
  system-images/android-36/google_apis/x86_64 7.0.0     Google APIs Intel x86_64 Atom System Image
  system-images/android-35/default/x86_64     9.0.0     Intel x86_64 Atom System Image
"""


@pytest.fixture
def canone_dir(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Path:
    """Return a canone with its `setup.ps1`, on Windows."""
    folder = tmp_path / "canone" / "plantilla" / "equipo"
    folder.mkdir(parents=True)
    (folder / "setup.ps1").touch()
    monkeypatch.setattr(HOST, "system", "Windows")
    return tmp_path / "canone"


def test_each_line_of_status_is_a_tool() -> None:
    """Its label has the version of canone; its warning, the found."""
    tools = {tool.key: tool for tool in workstation.parse(STATUS)}
    assert [tool.label for tool in tools.values()] == [
        "Git 2.56.1.2",
        "Node 26.13.1",
        "OpenSSH",
        "SDK de Android 23.0",
        "restic 0.18.0",
    ]
    assert tools["git"].warning == ""
    assert tools["node"].warning == "tiene 22.19.0"
    assert tools["restic"].warning == "falta"


@pytest.mark.parametrize("said", ["", "something else\n", "git\tok\n"])
def test_another_answer_of_status_stops(said: str) -> None:
    """What is not its four columns is not read as no tools."""
    with pytest.raises(TaskError, match=r"setup\.ps1 contestó otra cosa"):
        workstation.parse(said)


def test_without_its_program_it_says_so(canone_dir: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    """A wrong folder of canone, and a system canone does not cover."""
    config = Config({"CANONE_DIR": str(canone_dir / "otra")})
    with pytest.raises(TaskError, match="Carpeta de canone"):
        workstation.command(config, "status")
    monkeypatch.setattr(HOST, "system", "Linux")
    with pytest.raises(TaskError, match="Linux"):
        workstation.command(config, "status")


def test_the_boxes_say_how_each_tool_is(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, qtbot: QtBot
) -> None:
    """What differs is checked and warned; what is right, off."""
    monkeypatch.setattr(workstation, "tools", returns(workstation.parse(STATUS)))
    load_catalog()
    capability = next(cap for cap in registry.get_all() if cap.id == "prepare_machine")
    project = Project("demo", str(tmp_path), next(iter(palettes.THEMES)))
    env_panel = EnvPanel(project)
    qtbot.addWidget(env_panel)
    panel = ParamsPanel(capability, project, env_panel.label_width, env_panel.fields)
    qtbot.addWidget(panel)
    qtbot.waitUntil(lambda: not panel._loading, timeout=10000)
    boxes = panel._checks["tools"]
    assert {key for key, box in boxes.items() if box.isChecked()} == {"node", "android", "restic"}
    assert {key for key, box in boxes.items() if not box.isEnabled()} == {"git", "ssh"}
    assert boxes["node"].accessibleDescription() == "tiene 22.19.0"
    assert "Ya está: 9.5p1" in boxes["ssh"].toolTip()
    boxes["android"].setChecked(False)
    kwargs = panel.capability.kwargs_from(panel.payload())
    assert kwargs["tools"] == ["node", "restic"]
    params_store.flush()


def test_it_runs_the_program_and_rereads_the_environment(
    canone_dir: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Also when a tool fails: those before it stay installed."""
    ran: list[list[str]] = []
    reread: list[dict[str, str]] = []

    def run(_ctx: TaskContext, argv: list[str], **_options: Any) -> int:
        ran.append(argv)
        raise TaskError("git falló")

    monkeypatch.setattr(TaskContext, "run", run)
    monkeypatch.setattr(userenv, "stored", lambda: {"PATH": "antes"})
    monkeypatch.setattr(userenv, "reload", reread.append)
    ctx = TaskContext("prueba", config=Config({"CANONE_DIR": str(canone_dir)}))
    with pytest.raises(TaskError, match="git falló"):
        task.prepare_machine(ctx, ["git", "node"], flutter_dir=r"D:\flutter")
    expected = ["install", "-Tools", "git,node", "-Flutter", r"D:\flutter"]
    assert ran[0][-len(expected) :] == expected
    assert reread == [{"PATH": "antes"}]
    with pytest.raises(TaskError, match="No se eligió"):
        task.prepare_machine(ctx, [])


def test_the_environment_keeps_its_own_and_drops_the_old(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """The venv stays first, and the PATH of the JDK before goes."""

    def path(*entries: str) -> str:
        return os.pathsep.join(entries)

    monkeypatch.setenv("PATH", path("venv", "jdk-21", "git"))
    monkeypatch.setenv("JAVA_HOME", "jdk-21")
    monkeypatch.setenv("ANDROID_SDK_ROOT", "sdk")
    now = {"PATH": path("git", "jdk-25"), "JAVA_HOME": "jdk-25"}
    monkeypatch.setattr(userenv, "stored", lambda: now)
    userenv.reload({"PATH": path("jdk-21", "git"), "JAVA_HOME": "jdk-21"})
    assert os.environ["PATH"] == path("venv", "git", "jdk-25")
    assert os.environ["JAVA_HOME"] == "jdk-25"
    assert "ANDROID_SDK_ROOT" not in os.environ


def test_the_images_come_from_the_android_cli(monkeypatch: pytest.MonkeyPatch) -> None:
    """With the semicolons `avdmanager` takes, and each one once."""
    asked: list[list[str]] = []

    def capture(argv: list[str], **_options: Any) -> str:
        asked.append(argv)
        return LISTED

    monkeypatch.setattr(android, "capture", capture)
    monkeypatch.setattr(android.Sdk, "tool", returns("android"))
    sdk = android.Sdk(Path("sdk"))
    assert android.list_images(sdk) == [
        "system-images;android-36;google_apis;x86_64",
        "system-images;android-35;default;x86_64",
    ]
    assert asked == [["android", "--no-metrics", "--sdk=sdk", "sdk", "list"]]
