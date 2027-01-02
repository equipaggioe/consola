"""The RAM and disks of the repo's VPS in the status bar.

The VPS is a fake `ssh` that prints the probe's block: what is tested
is reading it, when the bar asks and what it shows, not a real server.
"""

import sys
from collections.abc import Iterator
from pathlib import Path

import pytest
from PySide6.QtCore import QCoreApplication, QLocale, QSettings, Qt, QTimer
from PySide6.QtGui import QColor
from pytestqt.qtbot import QtBot

from app.services import ssh, sysinfo, vps_ports
from app.services.envfile import Config
from app.services.palettes import NEUTRAL
from app.services.ssh import Remote
from app.theme import Colors
from app.widgets.workspace_status_bar import (
    WorkspaceStatusBar,
    amounts,
    disk_tip,
    ports_text,
    ram_tip,
)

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
    # GitHub is asked by itself (ADR-0134); the VPS is not
    repeating = [t for t in bar.findChildren(QTimer) if t.isActive() and not t.isSingleShot()]
    assert repeating == [bar._github_timer]

    bar.set_vps(CONFIG, ask=False)
    qtbot.wait(1200)
    assert len(calls) == 1

    qtbot.mouseClick(bar.vps_button, Qt.MouseButton.LeftButton)
    qtbot.waitUntil(lambda: not bar.vps_button.isVisible() and len(calls) == 2, timeout=10000)

    # Asking on entering does not dim; a click does, until the answer.
    qtbot.waitUntil(lambda: not bar._vps_dim.dimmed, timeout=10000)
    qtbot.mouseClick(bar.ram_label, Qt.MouseButton.LeftButton)
    assert bar.ram_label.graphicsEffect() is not None
    qtbot.waitUntil(lambda: len(calls) == 3, timeout=10000)
    qtbot.waitUntil(lambda: bar.ram_label.graphicsEffect() is None, timeout=10000)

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
    if sample.paging is not None:
        assert 0 <= sample.paging[0] <= sample.paging[1]
    assert sample.disks
    assert all(0 <= disk.available <= disk.total for disk in sample.disks)


LOCAL = sysinfo.Sample(
    (6.0, 16.0),
    [sysinfo.Volume("C:\\", "NTFS", 50.0, 500.0, "C:")],
    commit=(2.0, 32.0),
    paging=(13.0, 16.0),
)


def test_the_brand_tab_shows_this_machine(
    bar: WorkspaceStatusBar, qtbot: QtBot, monkeypatch: pytest.MonkeyPatch
) -> None:
    """No title; the RAM says whose; a drive keeps one colon."""
    monkeypatch.setattr(sysinfo, "local_sample", lambda: LOCAL)
    bar.set_local()
    qtbot.waitUntil(bar.ram_label.isVisible, timeout=10000)
    assert not bar.vps_button.isVisible()
    assert bar.ram_label.toolTip().startswith(_tr("RAM de este equipo"))
    assert bar.paging_label.text().endswith(_tr("{0} libres de {1}").format("13.0", "16.0 GB"))
    # Free, yet reserved: it warns, and the RAM does not.
    warning = QColor(Colors.WARNING)
    assert bar.paging_label.palette().buttonText().color() == warning
    assert bar.ram_label.palette().buttonText().color() != warning
    free_of = _tr("{0} libres de {1}")
    assert bar.storage_box.labels["C:\\"].text() == f"C: {free_of.format('50.0', '500.0 GB')}"
    # entering a repo leaves this machine's figures behind
    bar.set_vps(Config({}, repo_name="demo"))
    qtbot.waitUntil(bar.vps_button.isVisible, timeout=3000)
    assert not bar.ram_label.isVisible()
    assert not bar.paging_label.isVisible()
    assert not bar.storage_box.isVisible()


def test_narrowing_hides_the_tools_then_the_padlocks(
    bar: WorkspaceStatusBar, qtbot: QtBot, monkeypatch: pytest.MonkeyPatch
) -> None:
    """First all the tools, then the padlocks; the RAM stays."""
    monkeypatch.setattr(sysinfo, "local_sample", lambda: LOCAL)
    bar.set_local()
    bar.set_protection({})
    bar.show_tools({"git", "gh", "python"})
    qtbot.waitUntil(bar.ram_label.isVisible, timeout=10000)
    bar.resize(3000, 34)
    qtbot.waitUntil(bar.tools_box.isVisible, timeout=3000)
    assert bar.security_box.isVisible()
    everything = bar._row.sizeHint().width()

    bar.resize(everything - 1, 34)
    qtbot.waitUntil(lambda: not bar.tools_box.isVisible(), timeout=3000)
    assert bar.security_box.isVisible()

    bar.resize(bar._row.sizeHint().width() - 1, 34)
    qtbot.waitUntil(lambda: not bar.security_box.isVisible(), timeout=3000)
    assert bar.ram_label.isVisible()
    qtbot.waitUntil(bar.storage_box.labels["C:\\"].isVisible, timeout=3000)

    bar.resize(3000, 34)
    qtbot.waitUntil(bar.tools_box.isVisible, timeout=3000)
    assert bar.security_box.isVisible()


def test_this_machine_without_figures_says_so(
    bar: WorkspaceStatusBar, qtbot: QtBot, monkeypatch: pytest.MonkeyPatch
) -> None:
    """A reading with nothing in it is a warning, not an empty bar."""
    monkeypatch.setattr(sysinfo, "local_sample", lambda: sysinfo.Sample(None, []))
    bar.set_local()
    qtbot.waitUntil(bar.vps_button.isVisible, timeout=10000)
    assert bar.vps_button.text() == _tr("Sin datos de este equipo")
    assert not bar.ram_label.isVisible()


# What `ss -Htuln` printed in the Testing distro (iproute2 6.15) for
# each way of binding, plus a VPS's usual services.
SS = [
    "tcp LISTEN 0      128                            0.0.0.0:22    0.0.0.0:*",
    "tcp LISTEN 0      128                               [::]:22       [::]:*",
    "tcp LISTEN 0      4096                                 *:443         *:*",
    "udp UNCONN 0      0                                    *:443         *:*",
    "tcp LISTEN 0      200                          127.0.0.1:5432  0.0.0.0:*",
    "tcp LISTEN 0      511                              [::1]:6379     [::]:*",
    "tcp LISTEN 0      128                        0.0.0.0%lo:18084  0.0.0.0:*",
    "tcp LISTEN 0      128                 [::ffff:127.0.0.1]:18087       *:*",
    "udp UNCONN 0      0                        127.0.0.53%lo:53    0.0.0.0:*",
    "udp UNCONN 0      0                              0.0.0.0:68    0.0.0.0:*",
    "tcp LISTEN 0      128                      0.0.0.0%eth0:8000   0.0.0.0:*",
    "tcp LISTEN 0      128    [fe80::215:5dff:fe90:b6b5]%eth0:8000     [::]:*",
]


def test_ports_are_what_listens_off_the_loopback() -> None:
    """Each port once; the loopback, by address or by `lo`, does not."""
    found = sysinfo.parse_ports(SS)
    assert found is not None
    assert [str(p) for p in found] == ["22/tcp", "68/udp", "443/tcp", "443/udp", "8000/tcp"]
    assert [p.dhcp for p in found] == [False, True, False, False, False]


def test_without_ss_there_are_no_ports() -> None:
    """No line of `ss` is no answer, not «nothing listens»."""
    assert sysinfo.parse_ports([]) is None
    output = "\n".join(["@consola-sample", *SAMPLE, "@consola-ports", "@consola-end"])
    sample = sysinfo.read(output)
    assert sample is not None
    assert sample.ports is None
    assert [d.name for d in sample.disks] == ["/", "/srv/data files"]


def test_the_probe_asks_the_ports_in_the_same_ssh() -> None:
    """One query: the ports go between their mark and the end."""
    assert "ss -Htuln" in sysinfo.PROBE
    output = "\n".join(["@consola-sample", *SAMPLE, "@consola-ports", *SS, "@consola-end"])
    sample = sysinfo.read(output)
    assert sample is not None
    assert sample.ram is not None
    assert sample.ports is not None
    assert len(sample.ports) == 5


def _server(root: Path, *fields_: str) -> None:
    """Write a `Settings` that declares those fields."""
    config = root / "server" / "src" / "app" / "config.py"
    config.parent.mkdir(parents=True)
    lines = "".join(f"    {name}: str\n" for name in fields_)
    config.write_text(f"class Settings:\n{lines or '    pass\n'}", encoding="utf-8")


def test_the_ports_used_follow_what_the_repo_deploys(tmp_path: Path) -> None:
    """Always SSH and the web; TURN and mail by their `Settings`."""
    plain = Config({"SERVER_DIR": "server"}, repo_name="demo")
    assert [str(p) for p in vps_ports.used(tmp_path, plain)] == [
        "22/tcp",
        "80/tcp",
        "443/tcp",
        "443/udp",
    ]
    _server(tmp_path, "turn_secret", "mail_secret")
    found = [str(p) for p in vps_ports.used(tmp_path, plain)]
    assert found[4:] == ["3478/tcp", "3478/udp", "25/tcp"]


# What equipaggio's VPS answered on 2026-12-21: `systemctl is-active
# nftables`, then `/etc/nftables.conf` and its `/etc/nftables.d/`, cut.
FIREWALL = [
    "active",
    "#!/usr/sbin/nft -f",
    "\t\ttcp dport { 22, 80, 443 } accept",
    "\t\t# The HTTP/3 of Caddy.",
    "\t\tudp dport 443 accept",
    "add rule inet filter input udp dport 51820 accept",
    'add rule inet filter input iifname "central" tcp dport 19532 accept',
    "add rule inet filter input ip6 saddr { 2001::/32 } "
    "meta l4proto { tcp, udp } th dport 3478 drop",
    "add rule inet filter input udp dport { 3478, 49152-65535 } accept",
]


def test_the_firewall_says_what_comes_in() -> None:
    """Only the rules that accept: a port, a set or a range."""
    firewall = vps_ports.parse_firewall(FIREWALL)
    assert firewall is not None
    assert firewall.active
    assert [str(o) for o in firewall.openings] == [
        "22/tcp",
        "80/tcp",
        "443/tcp",
        "443/udp",
        "51820/udp",
        "19532/tcp",
        "3478/udp",
        "49152-65535/udp",
    ]
    assert vps_ports.parse_firewall([]) is None
    stopped = vps_ports.parse_firewall(["inactive"])
    assert stopped is not None
    assert not stopped.active
    assert not stopped.openings


def test_the_report_says_closed_and_unused() -> None:
    """The ports used are the firewall's; the rest listening, unused.

    A range opens while it is used; the DHCP client is apart; an unused
    port says whether the firewall stops it.
    """
    firewall = vps_ports.parse_firewall(FIREWALL)
    tcp = [vps_ports.Port(n, "tcp") for n in (22, 443, 5355)]
    udp = [vps_ports.Port(n, "udp") for n in (68, 443, 50000, 51820)]
    found = vps_ports.report(tuple(sorted([*tcp, *udp])), firewall, vps_ports.BASE)
    assert [(str(p), is_open) for p, is_open in found.uses] == [
        ("22/tcp", True),
        ("80/tcp", False),
        ("443/tcp", True),
        ("443/udp", True),
        ("51820/udp", True),
        ("19532/tcp", False),
        ("3478/udp", False),
    ]
    assert [str(r) for r in found.ranges] == ["49152-65535/udp"]
    assert [(str(p), blocked) for p, blocked in found.unused] == [("5355/tcp", True)]
    assert [str(p) for p in found.system] == ["68/udp"]
    assert found.guarded
    assert not found.fine
    assert ports_text(found) == _tr("Puertos: {0}/{1}").format(4, 7) + _tr(
        " · {0} sin usar"
    ).format(1)


def test_with_no_firewall_the_repo_says_what_is_used() -> None:
    """A VPS without canone's firewall: what the repo deploys, open."""
    listening = (vps_ports.Port(22, "tcp"), vps_ports.Port(5355, "udp"))
    found = vps_ports.report(listening, None, vps_ports.BASE)
    assert [str(p) for p, _ in found.uses] == ["22/tcp", "80/tcp", "443/tcp", "443/udp"]
    assert [(str(p), blocked) for p, blocked in found.unused] == [("5355/udp", False)]
    assert not found.guarded
    assert ports_text(found).endswith(_tr(" · sin firewall"))


@pytest.mark.usefixtures("remote")
def test_the_bar_shows_the_ports_before_the_ram(
    bar: WorkspaceStatusBar, qtbot: QtBot, monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    """Each port used, open or closed, and the rest open, in warning."""
    answer = [
        "@consola-sample",
        *SAMPLE,
        "@consola-ports",
        *SS,
        "@consola-firewall",
        *FIREWALL[:5],
        "@consola-end",
    ]
    _fake_ssh(monkeypatch, _printing(answer))
    bar.set_vps(CONFIG, root=tmp_path)
    qtbot.waitUntil(bar.ports_button.isVisible, timeout=10000)
    layout = bar.layout()
    assert layout is not None
    assert layout.indexOf(bar.ports_button) == layout.indexOf(bar.ram_label) - 1
    assert bar.ports_button.text() == _tr("Puertos: {0}/{1}").format(3, 4) + _tr(
        " · {0} sin usar"
    ).format(1)
    tip = bar.ports_button.toolTip()
    assert f"80/tcp HTTP: {_tr('cerrado')}" in tip
    assert f"443/udp HTTP/3: {_tr('abierto')}" in tip
    assert f"8000/tcp: {_tr('escucha; el firewall lo frena')}" in tip
    assert "68/udp" in tip


def test_this_machine_shows_no_ports(
    bar: WorkspaceStatusBar, qtbot: QtBot, monkeypatch: pytest.MonkeyPatch
) -> None:
    """The ports are the VPS's: the brand's tab has none."""
    monkeypatch.setattr(sysinfo, "local_sample", lambda: LOCAL)
    bar.set_local()
    qtbot.waitUntil(bar.ram_label.isVisible, timeout=10000)
    assert not bar.ports_button.isVisible()
