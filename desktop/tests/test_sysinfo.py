"""The RAM and disks of the repo's VPS in the status bar.

The VPS is a fake `ssh` that prints the probe's block: what is tested
is reading it, when the bar asks and what it shows, not a real server.
"""

import sys
from collections.abc import Iterator
from pathlib import Path

import pytest
from PySide6.QtCore import QCoreApplication, QLocale, QSettings, Qt, QTimer
from pytestqt.qtbot import QtBot

from app.services import ssh, sysinfo
from app.services.envfile import Config
from app.services.palettes import NEUTRAL
from app.services.ssh import Remote
from app.widgets.workspace_status_bar import WorkspaceStatusBar, amounts, disk_tip, ram_tip

REMOTE = Remote("203.0.113.7", "admin", Path("/home/u/.ssh/vps"), 2222)

MEMINFO = ["MemTotal:        4015840 kB", "MemFree:          201728 kB"]
SAMPLE = [
    "MemTotal:        4015840 kB",
    "MemAvailable:    1945600 kB",
    "Filesystem     Mounted on Type     Avail    1B-blocks",
    "udev           /dev       devtmpfs 1000 2000",
    "tmpfs          /run       tmpfs    1000 2000",
    "/dev/vda1      /          ext4     21474836480 42949672960",
    "/dev/vda15     /boot/efi  vfat     100000 130000",
    "/dev/vdb1      /srv/data files ext4 1073741824000 2147483648000",
    "/dev/vda1      /var/lib/x ext4     21474836480 42949672960",
    "/dev/loop0     /snap/core 1 squashfs 0 100",
]


@pytest.mark.parametrize(
    ("device", "root", "expected"),
    [
        ("/dev/vda1", "/", True),
        ("/dev/sdb1", "/home", True),
        ("/dev/vda15", "/boot/efi", False),
        ("/dev/sda1", "/boot", False),
        ("/dev/loop3", "/snap/core22/1380", False),
        ("tmpfs", "/run", False),
        ("overlay", "/var/lib/docker/overlay2/x/merged", False),
    ],
)
def test_only_the_vps_disks_show(device: str, root: str, expected: bool) -> None:
    """Its disks show; boot, loops and pseudo file systems do not."""
    assert sysinfo.shown(device, root) is expected


def test_a_sample_reads_ram_and_each_disk_once() -> None:
    """A device mounted twice is its shortest mount point."""
    sample = sysinfo.parse(SAMPLE)
    assert sample.ram is not None
    assert sample.ram == pytest.approx((1945600 / 1024**2, 4015840 / 1024**2))
    assert [(d.name, d.file_system) for d in sample.disks] == [
        ("/", "ext4"),
        ("/srv/data files", "ext4"),
    ]
    assert sample.disks[0].available == pytest.approx(20)
    assert sample.disks[0].total == pytest.approx(40)


def test_without_memavailable_there_is_no_ram() -> None:
    """A half answer shows no RAM rather than a wrong one."""
    assert sysinfo.parse(MEMINFO).ram is None


def test_the_probe_uses_the_tasks_connection() -> None:
    """The tasks' ssh, the VPS's port and one query that ends."""
    argv = sysinfo.probe_argv(REMOTE)
    assert argv == REMOTE.argv(sysinfo.PROBE, extra=["-o", "BatchMode=yes"])
    assert "ControlPath=none" not in argv
    assert argv[argv.index("-p") + 1] == "2222"
    assert argv[-2] == "admin@203.0.113.7"
    assert "/proc/meminfo" in argv[-1]
    assert "df -B1" in argv[-1]
    assert "while" not in argv[-1]
    assert "sleep" not in argv[-1]


def test_read_takes_the_block_between_the_marks() -> None:
    """What ssh says around the block is not a disk; no block, none."""
    output = "\n".join(["Warning: added host", "@consola-sample", *SAMPLE, "@consola-end"])
    sample = sysinfo.read(output)
    assert sample is not None
    assert [d.name for d in sample.disks] == ["/", "/srv/data files"]
    assert sysinfo.read("Permission denied (publickey).") is None


@pytest.mark.parametrize(
    ("available", "total", "expected"),
    [
        (1.855, 3.83, ("1.9", "3.8 GB")),
        (20, 40, ("20.0", "40.0 GB")),
        (1000, 2000, ("1.0", "2.0 TB")),
    ],
)
def test_amounts_use_a_point_and_the_total(
    available: float, total: float, expected: tuple[str, str]
) -> None:
    """A point in every language, and both figures in the same unit."""
    assert amounts(available, total) == expected


def _fake_ssh(monkeypatch: pytest.MonkeyPatch, script: str) -> list[int]:
    """Make the probe a Python that runs `script` instead of `ssh`.

    Return a list that grows by one with each query.
    """
    calls: list[int] = []

    def probe_argv(_remote: Remote) -> list[str]:
        calls.append(1)
        return [sys.executable, "-c", script]

    monkeypatch.setattr(sysinfo, "probe_argv", probe_argv)
    return calls


def _printing(lines: list[str]) -> str:
    return "\n".join(f"print({line!r})" for line in lines)


ANSWER = ["@consola-sample", *SAMPLE, "@consola-end"]


def test_the_probe_emits_one_sample(qtbot: QtBot, monkeypatch: pytest.MonkeyPatch) -> None:
    """One query, one sample, and the thread ends."""
    _fake_ssh(monkeypatch, _printing(ANSWER))
    probe = sysinfo.VpsProbe(REMOTE)
    with qtbot.waitSignal(probe.sampled, timeout=10000) as sampled:
        probe.start()
    assert probe.wait(5000)
    assert sampled.args is not None
    assert [d.name for d in sampled.args[0].disks] == ["/", "/srv/data files"]


def test_the_probe_says_why_there_is_no_sample(
    qtbot: QtBot, monkeypatch: pytest.MonkeyPatch
) -> None:
    """With no block, what ssh said is the reason."""
    _fake_ssh(monkeypatch, _printing(["admin@203.0.113.7: Permission denied (publickey)."]))
    probe = sysinfo.VpsProbe(REMOTE)
    with qtbot.waitSignal(probe.failed, timeout=10000) as failed:
        probe.start()
    assert probe.wait(5000)
    assert failed.args == ["admin@203.0.113.7: Permission denied (publickey)."]


def test_stop_cuts_a_query(qtbot: QtBot, monkeypatch: pytest.MonkeyPatch) -> None:
    """Stopping kills ssh and the thread ends, emitting nothing."""
    _fake_ssh(monkeypatch, "import time\ntime.sleep(60)")
    probe = sysinfo.VpsProbe(REMOTE)
    heard: list[object] = []
    probe.failed.connect(heard.append)
    probe.sampled.connect(heard.append)
    probe.start()
    qtbot.waitUntil(lambda: probe._proc is not None, timeout=10000)
    probe.stop()
    assert probe.wait(10000)
    assert heard == []


@pytest.fixture
def bar(qtbot: QtBot, tmp_path: Path) -> Iterator[WorkspaceStatusBar]:
    """Return a status bar with the RAM and the disks on."""
    QSettings.setDefaultFormat(QSettings.Format.IniFormat)
    QSettings.setPath(QSettings.Format.IniFormat, QSettings.Scope.UserScope, str(tmp_path))
    widget = WorkspaceStatusBar(NEUTRAL)
    qtbot.addWidget(widget)
    widget.resize(1400, 34)
    widget.show()
    yield widget
    widget.shutdown()


@pytest.fixture
def remote(monkeypatch: pytest.MonkeyPatch) -> None:
    """Make every config name `REMOTE`."""

    def resolve_remote(_config: Config, *, user: str = "") -> Remote:
        return REMOTE

    monkeypatch.setattr(ssh, "resolve_remote", resolve_remote)


def _tr(text: str) -> str:
    return QCoreApplication.translate("WorkspaceStatusBar", text)


CONFIG = Config({"VPS_IP": REMOTE.host}, repo_name="demo")


def test_the_bar_says_when_the_repo_has_no_vps(bar: WorkspaceStatusBar, qtbot: QtBot) -> None:
    """A repo without VPS_IP says so; with no repo, nothing shows."""
    bar.set_vps(Config({}, repo_name="demo"))
    qtbot.waitUntil(bar.vps_button.isVisible, timeout=3000)
    assert bar.vps_button.text() == _tr("Sin VPS")
    assert not bar.ram_label.isVisible()
    assert not bar.storage_box.isVisible()
    bar.set_vps(None)
    qtbot.waitUntil(lambda: not bar.vps_button.isVisible(), timeout=3000)


@pytest.mark.usefixtures("remote")
def test_the_bar_shows_free_and_total_with_a_point(
    bar: WorkspaceStatusBar, qtbot: QtBot, monkeypatch: pytest.MonkeyPatch
) -> None:
    """RAM and each disk: used in the bar, free and total in words."""
    bar.setLocale(QLocale(QLocale.Language.Spanish, QLocale.Country.Argentina))
    _fake_ssh(monkeypatch, _printing(ANSWER))
    bar.set_vps(CONFIG)
    qtbot.waitUntil(bar.ram_label.isVisible, timeout=10000)
    # with figures, no title: they say it
    assert not bar.vps_button.isVisible()
    free_of = _tr("{0} libres de {1}")
    assert bar.ram_label.text() == f"{_tr('RAM:')} {free_of.format('1.9', '3.8 GB')}"
    assert bar.ram_label.used == pytest.approx(1 - 1945600 / 4015840)
    labels = bar.storage_box.labels
    assert list(labels) == ["/", "/srv/data files"]
    assert labels["/"].text() == f"vda1: {free_of.format('20.0', '40.0 GB')}"
    assert labels["/"].used == pytest.approx(0.5)
    assert labels["/srv/data files"].text() == f"vdb1: {free_of.format('1.0', '2.0 TB')}"


def test_a_disk_tooltip_has_one_datum_per_line() -> None:
    """Name, file system, mount, total, used with its share, free."""
    disk = sysinfo.Volume("/srv", "ext4", 1500, 2000, "vdb1")
    lines = disk_tip(disk).splitlines()
    assert lines[0] == "vdb1"
    assert lines[1].endswith("ext4")
    assert lines[2].endswith("/srv")
    assert lines[3].endswith("2.0 TB")
    assert lines[4].endswith("0.5 TB (25 %)")
    assert lines[5].endswith("1.5 TB (75 %)")


def test_the_ram_tooltip_has_one_datum_per_line() -> None:
    """Total, used with its share, and free, as a disk's."""
    lines = ram_tip(1.0, 4.0).splitlines()
    assert lines[1].endswith("4.0 GB")
    assert lines[2].endswith("3.0 GB (75 %)")
    assert lines[3].endswith("1.0 GB (25 %)")


@pytest.mark.usefixtures("remote")
def test_the_bar_asks_on_entering_and_on_clicking_only(
    bar: WorkspaceStatusBar, qtbot: QtBot, monkeypatch: pytest.MonkeyPatch
) -> None:
    """No timer asks: entering and clicking do, saving the same not."""
    calls = _fake_ssh(monkeypatch, _printing(ANSWER))
    bar.set_vps(CONFIG)
    qtbot.waitUntil(bar.ram_label.isVisible, timeout=10000)
    assert len(calls) == 1
    assert not [t for t in bar.findChildren(QTimer) if t.isActive() and not t.isSingleShot()]

    bar.set_vps(CONFIG, ask=False)
    qtbot.wait(1200)
    assert len(calls) == 1

    qtbot.mouseClick(bar.vps_button, Qt.MouseButton.LeftButton)
    qtbot.waitUntil(lambda: not bar.vps_button.isVisible() and len(calls) == 2, timeout=10000)

    qtbot.mouseClick(bar.ram_label, Qt.MouseButton.LeftButton)
    qtbot.waitUntil(lambda: len(calls) == 3, timeout=10000)

    disk = bar.storage_box.labels["/"]
    qtbot.waitUntil(disk.isVisible, timeout=10000)
    qtbot.mouseClick(disk, Qt.MouseButton.LeftButton)
    qtbot.waitUntil(lambda: len(calls) == 4, timeout=10000)

    bar.set_vps(CONFIG)
    qtbot.waitUntil(lambda: len(calls) == 5, timeout=10000)


@pytest.mark.usefixtures("remote")
def test_a_vps_that_does_not_answer_leaves_no_old_figures(
    bar: WorkspaceStatusBar, qtbot: QtBot, monkeypatch: pytest.MonkeyPatch
) -> None:
    """With no answer, the title says so and its tooltip says why."""
    _fake_ssh(monkeypatch, _printing(ANSWER))
    bar.set_vps(CONFIG)
    qtbot.waitUntil(bar.ram_label.isVisible, timeout=10000)
    _fake_ssh(monkeypatch, _printing(["Connection to 203.0.113.7 closed."]))
    bar.refresh_vps()
    qtbot.waitUntil(lambda: bar.vps_button.text() == _tr("VPS sin respuesta"), timeout=10000)
    assert bar.vps_button.toolTip().startswith("Connection to 203.0.113.7 closed.")
    assert not bar.ram_label.isVisible()
    assert not bar.storage_box.isVisible()


def test_this_machine_reports_its_ram_and_disks() -> None:
    """The real reading: RAM, and at least the system's disk."""
    sample = sysinfo.local_sample()
    assert sample.ram is not None
    assert 0 < sample.ram[0] <= sample.ram[1]
    assert sample.disks
    assert all(0 <= disk.available <= disk.total for disk in sample.disks)


LOCAL = sysinfo.Sample((6.0, 16.0), [sysinfo.Volume("C:\\", "NTFS", 50.0, 500.0, "C:")])


def test_the_brand_tab_shows_this_machine(
    bar: WorkspaceStatusBar, qtbot: QtBot, monkeypatch: pytest.MonkeyPatch
) -> None:
    """No title; the RAM says whose; a drive keeps one colon."""
    monkeypatch.setattr(sysinfo, "local_sample", lambda: LOCAL)
    bar.set_local()
    qtbot.waitUntil(bar.ram_label.isVisible, timeout=10000)
    assert not bar.vps_button.isVisible()
    assert bar.ram_label.toolTip().startswith(_tr("RAM de esta máquina"))
    free_of = _tr("{0} libres de {1}")
    assert bar.storage_box.labels["C:\\"].text() == f"C: {free_of.format('50.0', '500.0 GB')}"
    # entering a repo leaves this machine's figures behind
    bar.set_vps(Config({}, repo_name="demo"))
    qtbot.waitUntil(bar.vps_button.isVisible, timeout=3000)
    assert not bar.ram_label.isVisible()
    assert not bar.storage_box.isVisible()


def test_this_machine_without_figures_says_so(
    bar: WorkspaceStatusBar, qtbot: QtBot, monkeypatch: pytest.MonkeyPatch
) -> None:
    """A reading with nothing in it is a warning, not an empty bar."""
    monkeypatch.setattr(sysinfo, "local_sample", lambda: sysinfo.Sample(None, []))
    bar.set_local()
    qtbot.waitUntil(bar.vps_button.isVisible, timeout=10000)
    assert bar.vps_button.text() == _tr("Sin datos de esta máquina")
    assert not bar.ram_label.isVisible()


WINDOWS = [
    "@consola-sample",
    "ram 6442450944 17179869184",
    "disk D: NTFS 53687091200 536870912000",
    "disk C: NTFS 10737418240 274877906944",
    "disk E:  0 0",
    "@consola-end",
]


def test_a_windows_pc_reads_its_ram_and_fixed_disks() -> None:
    """In bytes, by drive, and a disk with no size is left out."""
    sample = sysinfo.read("\r\n".join(WINDOWS) + "\r\n", windows=True)
    assert sample is not None
    assert sample.ram == (6.0, 16.0)
    assert [(d.name, d.available, d.total) for d in sample.disks] == [
        ("C:", 10.0, 256.0),
        ("D:", 50.0, 500.0),
    ]


def test_the_runner_machines_are_those_the_settings_name() -> None:
    """Linux needs its host and key; Windows, its account too."""
    linux = {"LINUX_RUNNER_HOST": "198.51.100.4", "LINUX_RUNNER_KEY": "runner"}
    windows = {"WINDOWS_RUNNER_HOST": "198.51.100.5", "WINDOWS_RUNNER_KEY": "runner"}
    assert sysinfo.runner_machines(Config(linux)) == ["linux"]
    assert sysinfo.runner_machines(Config(windows)) == []
    named = Config({**linux, **windows, "WINDOWS_RUNNER_USER": "admin"})
    assert sysinfo.runner_machines(named) == ["linux", "windows"]


def test_the_brand_tab_goes_from_this_machine_to_the_runners(
    bar: WorkspaceStatusBar, qtbot: QtBot, monkeypatch: pytest.MonkeyPatch
) -> None:
    """A click shows the next machine; Windows asks in PowerShell."""
    monkeypatch.setattr(sysinfo, "local_sample", lambda: LOCAL)
    settings = QSettings()
    for key, value in (
        ("WINDOWS_RUNNER_HOST", REMOTE.host),
        ("WINDOWS_RUNNER_USER", "admin"),
        ("WINDOWS_RUNNER_KEY", "runner"),
    ):
        settings.setValue(f"machine/{key}", value)

    def runner_remote(_config: Config, _machine: str) -> Remote:
        return REMOTE

    monkeypatch.setattr(sysinfo, "runner_remote", runner_remote)
    asked: list[Remote] = []

    def windows_probe_argv(remote: Remote) -> list[str]:
        asked.append(remote)
        return [sys.executable, "-c", _printing(WINDOWS)]

    monkeypatch.setattr(sysinfo, "windows_probe_argv", windows_probe_argv)
    bar.set_local()
    qtbot.waitUntil(bar.ram_label.isVisible, timeout=10000)
    assert bar.machine_button.isVisible()
    assert bar.machine_button.text() == _tr("Esta máquina")
    bar.machine_button.click()
    qtbot.waitUntil(lambda: "C:" in bar.storage_box.labels, timeout=10000)
    assert asked == [REMOTE]
    assert bar.machine_button.text() == _tr("Runner de Windows")
    assert bar.ram_label.toolTip().startswith(_tr("RAM de {0}").format(_tr("Runner de Windows")))
    bar.machine_button.click()
    qtbot.waitUntil(lambda: "C:\\" in bar.storage_box.labels, timeout=10000)
    assert bar.machine_button.text() == _tr("Esta máquina")


def test_without_runners_the_brand_tab_names_no_machine(
    bar: WorkspaceStatusBar, qtbot: QtBot, monkeypatch: pytest.MonkeyPatch
) -> None:
    """With no runner by SSH there is nothing to go to."""
    monkeypatch.setattr(sysinfo, "local_sample", lambda: LOCAL)
    bar.set_local()
    qtbot.waitUntil(bar.ram_label.isVisible, timeout=10000)
    assert not bar.machine_button.isVisible()
