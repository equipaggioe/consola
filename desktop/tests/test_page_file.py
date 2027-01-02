"""«Paginación de Windows»: what goes in the registry, and when not."""

from pathlib import Path

import pytest
from PySide6.QtCore import QSettings
from pytestqt.qtbot import QtBot

from app.services import memory, page_file, palettes, sysinfo
from app.services.catalog import load_catalog
from app.services.context import TaskContext
from app.services.envfile import Config
from app.services.errors import TaskError
from app.services.host import HOST
from app.services.projects import Project
from app.services.registry import registry as capabilities
from app.services.tasks import workstation
from app.widgets.env_panel import EnvPanel
from app.widgets.params_panel import ParamsPanel
from tests.stubs import returns

ON_D = ["C:\\pagefile.sys 0 0", "D:\\pagefile.sys 4096 8192"]
D_SIZES = {"D:initial": "4G", "D:maximum": "8 GB"}


@pytest.fixture
def registry(monkeypatch: pytest.MonkeyPatch) -> list[list[str]]:
    """Return what the registry holds, last; D: has 17.5 GB."""
    values = [page_file.AUTOMATIC]
    disks = [
        sysinfo.Volume("C:\\", "NTFS", 10.0, 128.0),
        sysinfo.Volume("E:\\", "NTFS", 8.8, 894.3),
        sysinfo.Volume("F:\\", "exFAT", 90.0, 100.0),
        sysinfo.Volume("D:\\", "NTFS", 17.5, 109.8),
        sysinfo.Volume("G:\\", "NTFS", 1.5, 500.0),
    ]
    monkeypatch.setenv("SystemDrive", "C:")
    monkeypatch.setattr(memory, "total_ram", lambda: 16 * 2**30)
    monkeypatch.setattr(page_file, "_taken", returns(0))
    monkeypatch.setattr(sysinfo, "local_sample", lambda: sysinfo.Sample((1.0, 16.0), disks))
    monkeypatch.setattr(page_file, "stored", lambda: values[-1])

    def as_admin(_ctx: TaskContext, argv: list[str], *, text: str = "") -> int:
        assert argv[0] == "powershell"
        values.append(text.split("@(")[1].split(")")[0].replace("'", "").split(","))
        return 0

    monkeypatch.setattr(workstation, "as_admin", as_admin)
    return values


def _context() -> TaskContext:
    return TaskContext("set_page_file", config=Config())


def test_only_other_fixed_ntfs_drives_take_one(registry: list[list[str]]) -> None:
    """Not that of Windows, in the order of their letter."""
    del registry
    assert page_file.drives() == {"D:": 17.5, "E:": 8.8, "G:": 1.5}


def test_the_recommended_size_is_the_ram_or_half_the_room(registry: list[list[str]]) -> None:
    """In whole GB; 0 where not even one fits."""
    del registry
    assert [page_file.recommended(room) for room in (100.0, 17.5, 1.5)] == [16, 8, 0]


def test_one_left_unused_counts_as_space(
    registry: list[list[str]], monkeypatch: pytest.MonkeyPatch
) -> None:
    """Windows leaves the file there; the new one takes its place."""
    del registry
    left = {"E:": int(13.5 * 2**30)}

    def taken(drive: str) -> int:
        return left.get(drive, 0)

    monkeypatch.setattr(page_file, "_taken", taken)
    assert round(page_file.drives()["E:"], 1) == 22.3


def test_each_drive_has_its_sizes_and_goes_back(registry: list[list[str]]) -> None:
    """C: stays; asked once if the same; an unchecked drive leaves."""
    workstation.set_page_file(_context(), "add", ["D:"], D_SIZES)
    workstation.set_page_file(_context(), "add", ["D:"], D_SIZES)
    assert registry == [page_file.AUTOMATIC, ON_D]
    assert page_file.second_drives() == {"D:"}
    sizes = {**D_SIZES, "E:initial": "2G", "E:maximum": "2G"}
    workstation.set_page_file(_context(), "add", ["D:", "E:"], sizes)
    assert registry[-1] == [*ON_D, "E:\\pagefile.sys 2048 2048"]
    workstation.set_page_file(_context(), "add", ["E:"], sizes)
    assert page_file.second_drives() == {"E:"}
    workstation.set_page_file(_context(), "automatic")
    assert registry[-1] == page_file.AUTOMATIC
    assert page_file.second_drives() == set()


@pytest.mark.parametrize(
    ("drive", "initial", "maximum", "why"),
    [
        ("E:", "1G", "12G", "no caben 12.0 GB: hay 8.8"),
        ("D:", "8G", "4G", "pasa del máximo"),
        ("C:", "1G", "1G", "no es otro disco"),
        ("D:", "1G", "mucha", "no es un tope"),
        ("D:", "", "4G", "no es un tope"),
    ],
)
def test_what_does_not_fit_changes_nothing(
    registry: list[list[str]], drive: str, initial: str, maximum: str, why: str
) -> None:
    """It stops before asking for the administrator."""
    sizes = {f"{drive}initial": initial, f"{drive}maximum": maximum}
    with pytest.raises(TaskError, match=why):
        workstation.set_page_file(_context(), "add", [drive], sizes)
    assert registry == [page_file.AUTOMATIC]


def test_a_registry_left_as_it_was_is_an_error(
    registry: list[list[str]], monkeypatch: pytest.MonkeyPatch
) -> None:
    """PowerShell ends with 0 though it wrote nothing."""
    del registry
    monkeypatch.setattr(workstation, "as_admin", returns(0))
    with pytest.raises(TaskError, match="no cambió"):
        workstation.set_page_file(_context(), "add", ["D:"], D_SIZES)


@pytest.mark.skipif(HOST.system != "Windows", reason="only Windows has the button")
def test_the_panel_asks_the_sizes_of_the_checked_drives(
    registry: list[list[str]], tmp_path: Path, qtbot: QtBot
) -> None:
    """Checked as it is now; only its sizes are on, and required."""
    registry.append(ON_D)
    QSettings.setDefaultFormat(QSettings.Format.IniFormat)
    QSettings.setPath(QSettings.Format.IniFormat, QSettings.Scope.UserScope, str(tmp_path))
    load_catalog()
    capability = next(cap for cap in capabilities.get_all() if cap.id == "set_page_file")
    project = Project("demo", str(tmp_path), next(iter(palettes.THEMES)))
    env = EnvPanel(project)
    qtbot.addWidget(env)
    panel = ParamsPanel(capability, project, env.label_width, env.fields)
    qtbot.addWidget(panel)
    panel.set_env({})
    qtbot.waitUntil(lambda: not panel._loading, timeout=10000)
    boxes = panel._checks["drives"]
    lines = panel._field_groups["sizes"]
    assert {drive for drive, box in boxes.items() if box.isChecked()} == {"D:"}
    assert not boxes["G:"].isEnabled()
    assert "8G" in boxes["D:"].text()
    assert {name for name, line in lines.items() if line.isEnabled()} == {"D:initial", "D:maximum"}
    assert not panel.run_btn.isEnabled()
    lines["D:initial"].setText("4G")
    assert not panel.run_btn.isEnabled()
    lines["D:maximum"].setText("8G")
    assert panel.run_btn.isEnabled()
    kwargs = panel.capability.kwargs_from(panel.payload())
    assert (kwargs["action"], kwargs["drives"]) == ("add", ["D:"])
    assert kwargs["sizes"]["D:maximum"] == "8G"
    panel._options["action"]["automatic"].setChecked(True)
    assert not any(line.isEnabled() for line in lines.values())
    assert panel.run_btn.isEnabled()


@pytest.mark.skipif(HOST.system != "Windows", reason="only Windows has a registry")
def test_this_windows_says_its_page_files() -> None:
    """The real reading, which needs no administrator."""
    assert all("pagefile.sys" in entry for entry in page_file.stored())
