"""The status bar of a repo's workspace, with its padlock."""

from __future__ import annotations

from functools import partial
from pathlib import Path
from typing import Any, override

from PySide6.QtCore import QCoreApplication, QRect, QRectF, QSize, Qt, QTimer, Signal, Slot
from PySide6.QtGui import QGuiApplication, QPainter, QPaintEvent, QPalette, QResizeEvent
from PySide6.QtWidgets import (
    QFrame,
    QHBoxLayout,
    QLabel,
    QPushButton,
    QStyle,
    QStyleOptionButton,
    QStylePainter,
    QWidget,
)

from app import theme
from app.services import (
    canone,
    job_progress,
    own_runners,
    protection,
    runner_status,
    ssh,
    sysinfo,
    toolstatus,
    vps_ports,
)
from app.services.announce import announce
from app.services.envfile import Config
from app.services.errors import TaskError
from app.services.language import QT_TRANSLATE_NOOP
from app.services.palettes import Palette
from app.services.projects import Project
from app.services.settings import names
from app.services.toolstatus import Tool
from app.theme import Colors, Fonts
from app.widgets.dimmer import Dimmer
from app.widgets.led_indicator import LedIndicator


def amounts(available: float, total: float) -> tuple[str, str]:
    """Return free and total space, with a point and one decimal.

    In GB, or both in TB when the total reaches 1000 GB. The point and
    not the locale's comma, in every language.
    """
    if total >= 1000:
        return f"{available / 1024:.1f}", f"{total / 1024:.1f} TB"
    return f"{available:.1f}", f"{total:.1f} GB"


def size(gb: float, total: float) -> str:
    """Return `gb` with its unit: TB when `total` reaches 1000 GB."""
    if total >= 1000:
        return f"{gb / 1024:.1f} TB"
    return f"{gb:.1f} GB"


def ram_tip(available: float, total: float, *, local: bool = False) -> str:
    """Return the tooltip of the RAM, one datum per line.

    Whose it is, this machine's or the VPS's; total, used and free,
    each with its share, as a disk's; and that a click refreshes.
    """
    used = total - available
    whose = (
        QCoreApplication.translate("WorkspaceStatusBar", "RAM de este equipo")
        if local
        else QCoreApplication.translate("WorkspaceStatusBar", "RAM del VPS")
    )
    return "\n".join(
        [
            whose,
            QCoreApplication.translate("WorkspaceStatusBar", "Total: {0}").format(
                size(total, total)
            ),
            QCoreApplication.translate("WorkspaceStatusBar", "Usada: {0} ({1} %)").format(
                size(used, total), f"{used / total * 100:.0f}"
            ),
            QCoreApplication.translate("WorkspaceStatusBar", "Libre: {0} ({1} %)").format(
                size(available, total), f"{available / total * 100:.0f}"
            ),
            QCoreApplication.translate("WorkspaceStatusBar", "Clic para actualizar."),
        ]
    )


def paging_tip(available: float, total: float, *, low: bool) -> str:
    """Return the tooltip of the page files, one datum per line.

    With `low`, that programs can ask for little more memory.
    """
    used = total - available
    lines = [
        QCoreApplication.translate("WorkspaceStatusBar", "Paginación de este equipo"),
        QCoreApplication.translate("WorkspaceStatusBar", "Total: {0}").format(size(total, total)),
        QCoreApplication.translate("WorkspaceStatusBar", "Usada: {0} ({1} %)").format(
            size(used, total), f"{used / total * 100:.0f}"
        ),
        QCoreApplication.translate("WorkspaceStatusBar", "Libre: {0} ({1} %)").format(
            size(available, total), f"{available / total * 100:.0f}"
        ),
    ]
    if low:
        lines.append(
            QCoreApplication.translate(
                "WorkspaceStatusBar",
                "Casi toda está reservada: si se agota, se cierran programas.",
            )
        )
    lines.append(QCoreApplication.translate("WorkspaceStatusBar", "Clic para actualizar."))
    return "\n".join(lines)


def disk_tip(disk: sysinfo.Volume) -> str:
    """Return the tooltip of a disk, one datum per line.

    Its name, file system, mount point, total, used and free, each
    with its share, the same units as the bar; and that a click
    refreshes.
    """
    used = disk.total - disk.available
    lines = [
        disk.device or disk.name,
        QCoreApplication.translate("WorkspaceStatusBar", "Sistema de archivos: {0}").format(
            disk.file_system
        ),
        QCoreApplication.translate("WorkspaceStatusBar", "Montado en: {0}").format(disk.name),
        QCoreApplication.translate("WorkspaceStatusBar", "Total: {0}").format(
            size(disk.total, disk.total)
        ),
        QCoreApplication.translate("WorkspaceStatusBar", "Usado: {0} ({1} %)").format(
            size(used, disk.total), f"{used / disk.total * 100:.0f}"
        ),
        QCoreApplication.translate("WorkspaceStatusBar", "Libre: {0} ({1} %)").format(
            size(disk.available, disk.total), f"{disk.available / disk.total * 100:.0f}"
        ),
        QCoreApplication.translate("WorkspaceStatusBar", "Clic para actualizar."),
    ]
    return "\n".join(lines)


def ports_text(found: vps_ports.Report) -> str:
    """Return «Puertos: 7/7», and what is off: unused open, no firewall.

    Open of the ports used, of how many; «· 2 sin usar» if something
    else listens; «· sin firewall» if canone's is not there or stopped.
    """
    text = QCoreApplication.translate("WorkspaceStatusBar", "Puertos: {0}/{1}").format(
        found.open, len(found.uses)
    )
    if found.unused:
        text += QCoreApplication.translate("WorkspaceStatusBar", " · {0} sin usar").format(
            len(found.unused)
        )
    if not found.guarded:
        text += QCoreApplication.translate("WorkspaceStatusBar", " · sin firewall")
    return text


def _port_line(port: vps_ports.Port | vps_ports.Opening, state: str) -> str:
    """Return «  443/tcp HTTPS: abierto»."""
    what = port.what if isinstance(port, vps_ports.Port) else ""
    name = f"{port} {QCoreApplication.translate('vps_ports', what)}" if what else str(port)
    return f"  {name}: {state}"


def ports_tip(found: vps_ports.Report) -> str:
    """Return the tooltip of the ports, one per line.

    Each port used, open or closed; the ranges, which open while used;
    each port open unused, and whether the firewall stops it; the DHCP
    client apart; the firewall, if it is not running; and that a click
    refreshes.
    """
    opened = QCoreApplication.translate("WorkspaceStatusBar", "abierto")
    lines = [
        QCoreApplication.translate("WorkspaceStatusBar", "Los que deja entrar el firewall:")
        if found.firewall is not None
        else QCoreApplication.translate(
            "WorkspaceStatusBar", "Los que usa el repo; el VPS no tiene el firewall de canone:"
        )
    ]
    closed = QCoreApplication.translate("WorkspaceStatusBar", "cerrado")
    lines += [_port_line(port, opened if is_open else closed) for port, is_open in found.uses]
    lines += [
        _port_line(opening, QCoreApplication.translate("WorkspaceStatusBar", "se abren al usarse"))
        for opening in found.ranges
    ]
    if found.unused:
        lines.append(QCoreApplication.translate("WorkspaceStatusBar", "Abiertos sin usar:"))
        stopped = QCoreApplication.translate("WorkspaceStatusBar", "escucha; el firewall lo frena")
        lines += [
            _port_line(port, stopped if blocked else opened) for port, blocked in found.unused
        ]
    if found.system:
        lines.append(
            QCoreApplication.translate("WorkspaceStatusBar", "Del sistema: {0}, el DHCP.").format(
                ", ".join(str(port) for port in found.system)
            )
        )
    if found.firewall is not None and not found.firewall.active:
        lines.append(
            QCoreApplication.translate(
                "WorkspaceStatusBar",
                "El firewall no está corriendo: lo que escucha queda abierto.",
            )
        )
    lines.append(QCoreApplication.translate("WorkspaceStatusBar", "Clic para actualizar."))
    return "\n".join(lines)


def _active() -> bool:
    """Return whether the window is in use: not minimized or behind."""
    return QGuiApplication.applicationState() == Qt.ApplicationState.ApplicationActive


class _TextButton(QPushButton):
    """A button that reads as text of the bar: it asks the VPS.

    As wide as its text and `_PAD` on each side, not a push button's
    margins, so the figures keep the spacing of the bar; 24 px high,
    the target of WCAG 2.5.8. Tab reaches it and a click does not give
    it the focus.
    """

    _PAD = 3

    def __init__(self, parent: QWidget | None = None) -> None:
        """Build it with no text."""
        super().__init__(parent)
        self.setProperty(theme.PRESS_INK, True)
        self.setFont(theme.font(Fonts.SIZE_XS))
        self.setCursor(Qt.CursorShape.PointingHandCursor)
        self.setFocusPolicy(Qt.FocusPolicy.TabFocus)

    @override
    def sizeHint(self) -> QSize:
        """Return its text's width and the padding, 24 px high."""
        width = self.fontMetrics().horizontalAdvance(self.text())
        return QSize(width + 2 * self._PAD, max(24, self.fontMetrics().height()))

    @override
    def minimumSizeHint(self) -> QSize:
        """Return the same: the text does not shrink."""
        return self.sizeHint()


class _FoldingText(_TextButton):
    """A `_TextButton` the bar hides when it does not fit (`_fit`).

    Its minimum width is zero, as a `_Folding`'s.
    """

    @override
    def minimumSizeHint(self) -> QSize:
        """Return no width: the bar hides it rather than cut it."""
        return QSize(0, self.sizeHint().height())


class _PadlockChip(_TextButton):
    """A protection target on the status bar.

    Its short name with a padlock, closed (protected) or open
    (unprotected). A click, or Space with the focus on it, protects or
    unprotects the target: it is a button, though it looks like a label.
    A `_TextButton`, with no push button's margins: the padlocks keep
    the same gap as the tool indicators (`_ToolButton`).
    """

    def __init__(
        self,
        target_id: str,
        chip: str,
        label: str,
        protected: bool,
        pal: Palette,
        parent: QWidget | None = None,
    ) -> None:
        """Build the chip."""
        super().__init__(parent)
        self.setText(f"{'🔒' if protected else '🔓'} {chip}")
        self.target_id = target_id
        self.setCursor(Qt.CursorShape.PointingHandCursor)
        # Closed = safe (the repo's color); open = exposed to a
        # destructive action with no net, and that is red in every repo.
        color = theme.PADLOCK.on(pal).fg if protected else Colors.ERROR
        self.setFont(theme.font(Fonts.SIZE_XS))
        theme.glyph(self, color, "transparent")
        state = (
            QCoreApplication.translate("_PadlockChip", "protegido")
            if protected
            else QCoreApplication.translate("_PadlockChip", "sin proteger")
        )
        self.setToolTip(
            QCoreApplication.translate("_PadlockChip", "{0}: {1}. Clic para cambiarlo.").format(
                label, state
            )
        )
        # The padlock says its state only to the eye.
        self.setAccessibleName(f"{label}: {state}")
        self.setAccessibleDescription(
            QCoreApplication.translate("_PadlockChip", "Protege o desprotege este objetivo")
        )


class _ToolButton(QPushButton):
    """A tool of this machine: its LED and its name, as text of the bar.

    The LED says what the disk says: green if the binary is there, off
    if not. A click runs the tool once (`toolstatus.ToolCheck`): green
    if it answered, red if not, with what it said in the tooltip. The
    answer holds while the path is the same; a new look at the disk
    with another path forgets it.
    """

    def __init__(self, label: str, parent: QWidget | None = None) -> None:
        """Build it with the LED off."""
        super().__init__(parent)
        self.setProperty(theme.PRESS_INK, True)
        self.setCursor(Qt.CursorShape.PointingHandCursor)
        self.setFocusPolicy(Qt.FocusPolicy.TabFocus)
        theme.glyph(self, Colors.ON_SURFACE_VARIANT, "transparent")
        row = self._row = QHBoxLayout(self)
        row.setContentsMargins(3, 0, 3, 0)
        row.setSpacing(5)
        self.led = LedIndicator(size=8)
        self.led.setAccessibleName(label)
        self.label = QLabel(label)
        self.label.setFont(theme.font(Fonts.SIZE_XS))
        theme.ink(self.label, Colors.ON_SURFACE_VARIANT)
        row.addWidget(self.led)
        row.addWidget(self.label)
        self.setAccessibleName(label)
        # What the last run learned: the path it ran, and its answer.
        self._checked: tuple[str, bool, str] | None = None

    @property
    def checked(self) -> bool:
        """Return whether the tool already ran with its current path."""
        return self._checked is not None

    @override
    def sizeHint(self) -> QSize:
        """Return the row's size, 24 px high: WCAG 2.5.8's target."""
        row = self._row.sizeHint()
        return QSize(row.width(), max(24, row.height()))

    @override
    def minimumSizeHint(self) -> QSize:
        """Return the same: the name does not shrink."""
        return self.sizeHint()

    def show_found(self, tool: Tool) -> None:
        """Show what the disk says, or the last answer for that path."""
        if self._checked is not None and self._checked[0] == tool.path and tool.found:
            self.show_checked(tool, self._checked[1], self._checked[2])
            return
        self._checked = None
        # 'on', not 'green': the pulsing green says «this is running»,
        # and an installed tool is a still fact.
        self.led.set_state("on" if tool.found else "off")
        hint = QCoreApplication.translate("_ToolButton", "Clic para comprobar que corre.")
        tip = f"{tool.label}: {tool.detail}"
        self._tip("\n".join([tip, hint]) if tool.found else tip)

    def show_checking(self, tool: Tool) -> None:
        """Say that the tool is running."""
        self._tip(
            QCoreApplication.translate("_ToolButton", "{0}: comprobando {1}…").format(
                tool.label, tool.path
            )
        )
        self.label.setText(f"{tool.label}…")

    def show_checked(self, tool: Tool, ok: bool, said: str) -> None:
        """Show the answer: green if it ran, red if not."""
        self._checked = (tool.path, ok, said)
        self.label.setText(tool.label)
        self.led.set_state("on" if ok else "red")
        self._tip("\n".join([f"{tool.label}: {said}", tool.path]))

    def _tip(self, text: str) -> None:
        self.setToolTip(text)
        self.setAccessibleDescription(text)


class _RunnerButton(QPushButton):
    """Where the repo's jobs of one system run, as text of the bar.

    Its LED, when the system has jobs on its own runner, says what
    GitHub says of the repo's runner: pulsing while it runs a job, lit
    while it is connected and free, red if it is disconnected or the
    repo has none. A click asks GitHub again.
    """

    def __init__(self, text: str, led: str, color: str, tip: str) -> None:
        """Build it with its text, its LED (empty: none) and its tip."""
        super().__init__()
        self.setProperty(theme.PRESS_INK, True)
        self.setCursor(Qt.CursorShape.PointingHandCursor)
        self.setFocusPolicy(Qt.FocusPolicy.TabFocus)
        theme.glyph(self, color, "transparent")
        row = QHBoxLayout(self)
        row.setContentsMargins(3, 0, 3, 0)
        row.setSpacing(5)
        self._row = row
        if led:
            light = LedIndicator(size=8)
            light.setAccessibleName(text)
            light.set_state(led)
            row.addWidget(light)
        label = QLabel(text)
        label.setFont(theme.font(Fonts.SIZE_XS))
        theme.ink(label, color)
        row.addWidget(label)
        self.setAccessibleName(text)
        self.setToolTip(tip)
        self.setAccessibleDescription(tip)

    @override
    def sizeHint(self) -> QSize:
        """Return the row's size, 24 px high: WCAG 2.5.8's target."""
        row = self._row.sizeHint()
        return QSize(row.width(), max(24, row.height()))

    @override
    def minimumSizeHint(self) -> QSize:
        """Return the same: the text does not shrink."""
        return self.sizeHint()


# How the machine of «Máquinas de runners» reads on the bar.
_PLACES = {
    "wsl": QT_TRANSLATE_NOOP("WorkspaceStatusBar", "Local"),
    "windows": QT_TRANSLATE_NOOP("WorkspaceStatusBar", "Local"),
    "ssh": QT_TRANSLATE_NOOP("WorkspaceStatusBar", "SSH"),
    "windows_ssh": QT_TRANSLATE_NOOP("WorkspaceStatusBar", "SSH"),
}


def _runner_led(jobs: runner_status.SystemJobs) -> tuple[str, str]:
    """Return the LED of a system's runner and what it says."""
    runner = jobs.runner
    if runner is None:
        return "red", QCoreApplication.translate(
            "WorkspaceStatusBar", "el repo no tiene runner de este sistema"
        )
    if runner.get("status") != "online":
        return "red", QCoreApplication.translate("WorkspaceStatusBar", "desconectado")
    if runner.get("busy"):
        return "green", QCoreApplication.translate("WorkspaceStatusBar", "corriendo un job")
    return "on", QCoreApplication.translate("WorkspaceStatusBar", "conectado y libre")


def _check_lines(check: runner_status.MachineCheck) -> tuple[str, list[str]]:
    """Return what the button adds for what the machine said.

    The words after its text («no responde», «runner detenido»), empty
    when the machine is fine, and the lines of the tooltip.
    """
    if not check.reached:
        return QCoreApplication.translate("WorkspaceStatusBar", "no responde"), [
            QCoreApplication.translate(
                "WorkspaceStatusBar", "La máquina no responde por SSH: {0}"
            ).format(check.said),
            QCoreApplication.translate(
                "WorkspaceStatusBar",
                "Si acepta la conexión y no contesta, puede estar sin memoria o colgada.",
            ),
        ]
    figures: list[str] = []
    if check.free_mb is not None and check.load is not None and check.cpus is not None:
        figures = [
            QCoreApplication.translate(
                "WorkspaceStatusBar", "RAM libre: {0} MB · carga {1:.1f} con {2} CPU."
            ).format(check.free_mb, check.load, check.cpus)
        ]
    if check.service == "active":
        return "", [
            QCoreApplication.translate(
                "WorkspaceStatusBar",
                "La máquina responde y el servicio del runner corre: todavía no se conectó.",
            ),
            *figures,
        ]
    if check.service:
        return QCoreApplication.translate("WorkspaceStatusBar", "runner detenido"), [
            QCoreApplication.translate(
                "WorkspaceStatusBar", "La máquina responde, pero el servicio del runner está {0}."
            ).format(check.service),
            *figures,
        ]
    if check.free_mb is None:
        # a Windows machine: only whether it answers
        return "", [
            QCoreApplication.translate("WorkspaceStatusBar", "La máquina responde por SSH.")
        ]
    return QCoreApplication.translate("WorkspaceStatusBar", "runner detenido"), [
        QCoreApplication.translate(
            "WorkspaceStatusBar",
            "La máquina responde, pero no tiene el servicio del runner de este repo.",
        ),
        *figures,
    ]


def runner_button(jobs: runner_status.SystemJobs) -> _RunnerButton:
    """Return the button of a system: «Linux: SSH 3/5», or «GitHub»."""
    # circular: tasks imports the registry
    from app.services.tasks.runners import MACHINE_LABELS

    name = QCoreApplication.translate("canone", canone.SYSTEM_NAMES[jobs.system])
    count = sum(jobs.own.values())
    total = count + sum(jobs.github.values())
    again = QCoreApplication.translate("WorkspaceStatusBar", "Clic para actualizar.")
    lines: list[str] = []
    if not jobs.own:
        text = QCoreApplication.translate("WorkspaceStatusBar", "{0}: GitHub").format(name)
        led, color = "", Colors.ON_SURFACE_VARIANT
        lines.append(
            QCoreApplication.translate(
                "WorkspaceStatusBar", "{0}: sus jobs corren en GitHub ({1})."
            ).format(name, total)
        )
    else:
        place = _PLACES.get(jobs.machine, "")
        where = (
            QCoreApplication.translate("WorkspaceStatusBar", place)
            if place
            else QCoreApplication.translate("WorkspaceStatusBar", "Sin máquina")
        )
        text = f"{name}: {where} {count}/{total}"
        led, said = _runner_led(jobs)
        color = Colors.ON_SURFACE_VARIANT if place else Colors.WARNING
        machine = (
            QCoreApplication.translate("catalog", MACHINE_LABELS[jobs.machine])
            if place
            else QCoreApplication.translate(
                "WorkspaceStatusBar", "ninguna: se elige en «Máquinas de runners»"
            )
        )
        lines.append(
            QCoreApplication.translate(
                "WorkspaceStatusBar", "{0}: {1} de {2} jobs en el runner propio. Máquina: {3}."
            ).format(name, count, total, machine)
        )
        runner = jobs.runner.get("name", "") if jobs.runner else ""
        lines.append(f"{runner}: {said}" if runner else said[:1].upper() + said[1:] + ".")
        if jobs.check is not None:
            suffix, told = _check_lines(jobs.check)
            lines += told
            if suffix:
                text = f"{text} · {suffix}"
                color = Colors.WARNING
        if led == "red" and jobs.machine in ("wsl", "windows"):
            system = own_runners.WSL if jobs.system == "linux" else own_runners.WINDOWS
            mode = own_runners.MODE_LABELS[own_runners.saved_mode(system)]
            lines.append(
                QCoreApplication.translate("WorkspaceStatusBar", "Runners locales: {0}.").format(
                    QCoreApplication.translate("catalog", mode)
                )
            )
        lines.append(
            QCoreApplication.translate("WorkspaceStatusBar", "En el runner propio: {0}").format(
                ", ".join(jobs.own)
            )
        )
    if jobs.github and jobs.own:
        lines.append(
            QCoreApplication.translate("WorkspaceStatusBar", "En GitHub: {0}").format(
                ", ".join(jobs.github)
            )
        )
    lines.append(again)
    return _RunnerButton(text, led, color, "\n".join(lines))


def minutes_button(answer: runner_status.RepoRunners) -> _RunnerButton:
    """Return the button of the month's minutes, or of why not."""
    again = QCoreApplication.translate("WorkspaceStatusBar", "Clic para actualizar.")
    minutes = answer.minutes
    if minutes is None:
        return _RunnerButton(
            QCoreApplication.translate("WorkspaceStatusBar", "Minutos sin respuesta"),
            "",
            Colors.WARNING,
            "\n".join(
                [
                    answer.why,
                    QCoreApplication.translate(
                        "WorkspaceStatusBar",
                        "La facturación de GitHub pide el permiso user del token: "
                        "gh auth refresh -h github.com -s user",
                    ),
                    again,
                ]
            ),
        )
    plan = minutes.plan.capitalize()
    lines = [
        QCoreApplication.translate("WorkspaceStatusBar", "GitHub Actions, {0}.").format(
            minutes.month
        ),
        QCoreApplication.translate(
            "WorkspaceStatusBar", "El plan {0} incluye {1:.2f} USD al mes; quedan {2:.2f} USD."
        ).format(plan, minutes.included, minutes.free_usd),
        *_spent_lines(minutes.private, indent=""),
    ]
    if not minutes.repo_private:
        lines.append(
            QCoreApplication.translate(
                "WorkspaceStatusBar", "Este repo es público: no gasta lo incluido."
            )
        )
    elif minutes.repo:
        lines.append(QCoreApplication.translate("WorkspaceStatusBar", "Este repo:"))
        lines.extend(_spent_lines(minutes.repo))
    else:
        lines.append(QCoreApplication.translate("WorkspaceStatusBar", "Este repo: nada este mes."))
    if minutes.net > 0:
        lines.append(
            QCoreApplication.translate("WorkspaceStatusBar", "A pagar: {0:.2f} USD.").format(
                minutes.net
            )
        )
    lines.append(again)
    spent = minutes.free_usd == 0 or minutes.net > 0
    return _RunnerButton(
        QCoreApplication.translate(
            "WorkspaceStatusBar", "Actions: {0:.2f} libres de {1:.2f} USD"
        ).format(minutes.free_usd, minutes.included),
        "",
        Colors.WARNING if spent else Colors.ON_SURFACE_VARIANT,
        "\n".join(lines),
    )


def _spent_lines(spent: dict[str, runner_status.Spent], indent: str = "    ") -> list[str]:
    """Return each system and what it spent, after `indent`.

    «Linux: 9.32 USD.», in USD as what is included: a minute of Windows
    spends 1.67 of Linux, and in minutes the two would not add up to
    what is left.
    """
    return [
        indent
        + QCoreApplication.translate("WorkspaceStatusBar", "{0}: {1:.2f} USD.").format(
            system, used.usd
        )
        for system, used in runner_status.by_system(spent)
    ]


def _short(text: str, size: int = 60) -> str:
    """Return `text` cut to `size` characters, with an ellipsis."""
    return text if len(text) <= size else text[: size - 1] + "…"


def progress_button(jobs: list[job_progress.JobProgress]) -> _RunnerButton:
    """Return the button of the jobs running: the first, and the rest.

    «Servidor 62 % · ~1 min», or «Servidor · paso 4 de 9» with no
    earlier run on its runner. Its LED pulses: something runs now. The
    tooltip says each job.
    """
    first = jobs[0]
    if first.share is not None and first.left is not None:
        text = QCoreApplication.translate("WorkspaceStatusBar", "{0} {1} % · ~{2} min").format(
            first.name, round(first.share * 100), job_progress.minutes(first.left)
        )
    else:
        text = QCoreApplication.translate("WorkspaceStatusBar", "{0} · paso {1} de {2}").format(
            first.name, first.step, first.steps
        )
    if len(jobs) > 1:
        text += f" (+{len(jobs) - 1})"
    lines: list[str] = []
    for job in jobs:
        if lines:
            lines.append("")
        lines += [
            QCoreApplication.translate("WorkspaceStatusBar", "{0}, en {1}.").format(
                job.name, job.runner
            ),
            QCoreApplication.translate("WorkspaceStatusBar", "Paso {0} de {1}: {2}.").format(
                job.step, job.steps, _short(job.step_name)
            ),
        ]
        if job.usual is not None:
            lines.append(
                QCoreApplication.translate(
                    "WorkspaceStatusBar", "{0} de ~{1} min ({2} corridas)."
                ).format(
                    job_progress.minutes(job.elapsed), job_progress.minutes(job.usual), job.runs
                )
            )
            if job.slow:
                lines.append(
                    QCoreApplication.translate(
                        "WorkspaceStatusBar", "Este paso ya tarda más de lo usual."
                    )
                )
        else:
            lines.append(
                QCoreApplication.translate(
                    "WorkspaceStatusBar",
                    "Sin corridas exitosas anteriores en este runner: solo se sabe el paso.",
                )
            )
    lines += [
        "",
        QCoreApplication.translate(
            "WorkspaceStatusBar",
            "Se actualiza cada {0} s con la ventana activa. Clic para actualizar.",
        ).format(runner_status.POLL_MS // 1000),
    ]
    return _RunnerButton(text, "green", Colors.ON_SURFACE_VARIANT, "\n".join(lines))


def idle_button() -> _RunnerButton:
    """Return the button of no job running: «Sin jobs»."""
    return _RunnerButton(
        QCoreApplication.translate("WorkspaceStatusBar", "Sin jobs"),
        "",
        Colors.ON_SURFACE_VARIANT,
        QCoreApplication.translate("WorkspaceStatusBar", "Clic para actualizar."),
    )


class _MeterButton(_TextButton):
    """A figure of the VPS: its name, a bar of what is used, and words.

    «RAM: ▕████░░░░▏ 1.9 libres de 3.8 GB»: the bar says the used part
    at a glance, and the words the free part and the total. The bar
    goes in the color of the text, faint for what is free. Its text,
    which the screen reader and the tests read, is the name and the
    words; the bar is painted between them.
    """

    _BAR = QSize(36, 6)
    _GAP = 6  # between the bar and each text

    def __init__(self, parent: QWidget | None = None) -> None:
        """Build it with no figure."""
        super().__init__(parent)
        self._head = ""
        self._tail = ""
        self.used = 0.0

    def set_meter(self, head: str, used: float, tail: str, color: str) -> None:
        """Show `head`, a bar `used` full (0 to 1) and `tail`."""
        self._head, self._tail = head, tail
        self.used = min(1.0, max(0.0, used))
        self.setText(f"{head} {tail}")
        theme.glyph(self, color, "transparent")
        self.updateGeometry()
        self.update()

    @override
    def sizeHint(self) -> QSize:
        """Return the two texts, the bar, the gaps and the padding."""
        metrics = self.fontMetrics()
        width = metrics.horizontalAdvance(self._head) + metrics.horizontalAdvance(self._tail)
        width += self._BAR.width() + 2 * self._GAP + 2 * self._PAD
        return QSize(width, max(24, metrics.height()))

    @override
    def paintEvent(self, event: QPaintEvent) -> None:
        """Paint the button with no text, then the texts and the bar."""
        painter = QStylePainter(self)
        option = QStyleOptionButton()
        self.initStyleOption(option)
        option.text = ""  # pyrefly: ignore[bad-assignment]
        painter.drawControl(QStyle.ControlElement.CE_PushButton, option)
        ink = self.palette().color(QPalette.ColorRole.ButtonText)
        metrics = self.fontMetrics()
        height = self.height()
        middle = Qt.AlignmentFlag.AlignVCenter | Qt.AlignmentFlag.AlignLeft
        x = self._PAD
        painter.setPen(ink)
        head = metrics.horizontalAdvance(self._head)
        painter.drawText(QRect(x, 0, head, height), middle, self._head)
        x += head + self._GAP
        bar = QRectF(x, (height - self._BAR.height()) / 2, self._BAR.width(), self._BAR.height())
        radius = self._BAR.height() / 2
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)
        painter.setPen(Qt.PenStyle.NoPen)
        # a copy of the palette's color, faint
        track = self.palette().color(QPalette.ColorRole.ButtonText)
        track.setAlphaF(0.25)
        painter.setBrush(track)
        painter.drawRoundedRect(bar, radius, radius)
        if self.used > 0:
            painter.setBrush(ink)
            painter.drawRoundedRect(
                QRectF(bar.x(), bar.y(), bar.width() * self.used, bar.height()), radius, radius
            )
        x += self._BAR.width() + self._GAP
        painter.setPen(ink)
        tail = metrics.horizontalAdvance(self._tail)
        painter.drawText(QRect(x, 0, tail, height), middle, self._tail)


def _free_of(free: str, total: str) -> str:
    """Return «1.9 libres de 3.8 GB»."""
    return QCoreApplication.translate("WorkspaceStatusBar", "{0} libres de {1}").format(
        free, total
    )


class _DiskRow(QWidget):
    """The disks of the status bar: as many as fit, from the left.

    Its minimum width is zero, so the disks never stop the window from
    narrowing: at 960 px, the width of a 1920 px screen at 200 %
    (`test_text_at_200`), those that do not fit hide, and they come
    back on widening it. The line that separates it from the RAM shows
    only with at least one disk. Each disk is its name and a colon, as
    «RAM:», and a button that looks like text: a click, or Space with
    the focus on it, asks the VPS again (`clicked`).
    """

    clicked = Signal()

    _GAP = 12  # between the line and the first disk, as between sections
    # between two disks; each adds its padding
    _SPACING = 6

    def __init__(self, line: QFrame, parent: QWidget | None = None) -> None:
        """Build the row with no disks yet."""
        super().__init__(parent)
        self._line = line
        line.setParent(self)
        self.labels: dict[str, _MeterButton] = {}

    def set_disks(self, disks: list[sysinfo.Volume]) -> None:
        """Show these disks, one label each, remade if they change."""
        names = [disk.name for disk in disks]
        if names != list(self.labels):
            for label in self.labels.values():
                label.deleteLater()
            self.labels = {}
            for name in names:
                label = _MeterButton(self)
                label.clicked.connect(self.clicked)
                self.labels[name] = label
        for disk in disks:
            label = self.labels[disk.name]
            free, total = amounts(disk.available, disk.total)
            # The name is the text of the button; the tooltip, its
            # description.
            tip = disk_tip(disk)
            label.setToolTip(tip)
            label.setAccessibleDescription(tip)
            low = disk.available < disk.total * 0.10
            # A Windows drive already ends in its colon: «C:».
            name = disk.device or disk.name
            label.set_meter(
                name if name.endswith(":") else f"{name}:",
                1 - disk.available / disk.total,
                _free_of(free, total),
                Colors.WARNING if low else Colors.ON_SURFACE_VARIANT,
            )
        self.updateGeometry()
        self._place()

    def _items(self) -> list[QWidget]:
        return [self._line, *self.labels.values()]

    def _size(self, item: QWidget) -> QSize:
        # The line has a fixed size and no size hint of its own.
        return item.maximumSize() if item is self._line else item.sizeHint()

    @override
    def sizeHint(self) -> QSize:
        """Return the width of all, though not all of it shows."""
        items = self._items()
        width = sum(self._size(item).width() for item in items)
        width += self._GAP + self._SPACING * (len(items) - 2)
        height = max(self._size(item).height() for item in items)
        return QSize(width, height)

    @override
    def minimumSizeHint(self) -> QSize:
        """Return no width: the disks give way to the rest."""
        return QSize(0, self.sizeHint().height())

    @override
    def resizeEvent(self, event: QResizeEvent) -> None:
        """Show again the disks that fit in the new width."""
        super().resizeEvent(event)
        self._place()

    def _place(self) -> None:
        """Place from the left what fits, and hide the rest.

        The line only goes with the first disk.
        """
        x = 0
        placed: list[tuple[QWidget, int, QSize]] = []
        for n, item in enumerate(self._items()):
            size = self._size(item)
            if x + size.width() > self.width():
                break
            placed.append((item, x, size))
            x += size.width() + (self._GAP if n == 0 else self._SPACING)
        if len(placed) < 2:
            placed = []
        shown = {id(item) for item, _, _ in placed}
        for item in self._items():
            item.setVisible(id(item) in shown)
        for item, left, size in placed:
            top = (self.height() - size.height()) // 2
            item.setGeometry(left, top, size.width(), size.height())


class _Folding(QWidget):
    """A part of the bar that hides when it does not fit.

    Its minimum width is zero, so it never stops the window from
    narrowing: the bar decides whether it shows
    (`WorkspaceStatusBar._fit`).
    """

    @override
    def minimumSizeHint(self) -> QSize:
        """Return no width: the bar hides it rather than cut it."""
        return QSize(0, super().minimumSizeHint().height())


class WorkspaceStatusBar(QFrame):
    """The window's bottom bar: from the repo, at left, to this PC.

    At left, the active repo's padlocks, the tools of this machine its
    buttons use, and where its jobs run. At right, the ports, the RAM
    and the disks of the active repo's VPS, or the RAM and the disks of
    this machine in the brand's tab.

    When it does not all fit, parts hide in the order of `_fit`, not of
    their place: first the tools, then the VPS's ports, then the
    padlocks; the runners, the minutes, the RAM and the disks stay, and
    the disks that do not fit hide last (`_DiskRow`).
    """

    # a padlock was clicked: the id of its target
    padlock_clicked = Signal(str)
    # the RAM of the active repo's VPS, in bytes, or None while it is
    # not known: the watermark of «Memoria de Valkey»
    # (`EnvPanel.set_vps_memory`)
    vps_memory = Signal(object)
    # the notice of a backup that failed was clicked: its repo
    backup_clicked = Signal(object)

    def __init__(self, pal: Palette, parent: QWidget | None = None) -> None:
        """Build the bar."""
        super().__init__(parent)
        self.pal = pal
        # What the padlocks last showed: on changing color they have to
        # be repainted, and the repo holds the state, not the bar.
        self._protection: dict[str, Any] = {}
        self.setFixedHeight(34)
        layout = self._row = QHBoxLayout(self)
        layout.setContentsMargins(16, 0, 16, 0)
        layout.setSpacing(12)

        # A backup that Consola asked for by itself and failed, of any
        # open repo (`services/backup_schedule.py`): first and in every
        # tab, since nobody was looking. It goes when that repo gets
        # one.
        self.backup_button = _TextButton()
        self.backup_button.clicked.connect(self._on_backup_clicked)
        self.backup_button.hide()
        layout.addWidget(self.backup_button)
        self._unsaved: list[Project] = []

        # --- the repo ---
        #
        # The active repo's protection targets
        # (`services/protection.py`), each with its open or closed
        # padlock, always in view whichever action is open above
        # (`ADR-0018` §4). A click on one protects or unprotects it.
        self.security_box = _Folding()
        self._security_row = QHBoxLayout(self.security_box)
        self._security_row.setContentsMargins(0, 0, 0, 0)
        self._security_row.setSpacing(10)
        layout.addWidget(self.security_box)
        # Whether the repo's padlocks are there to show: the brand's tab
        # has none (`clear`). Whether they show is `_fit`'s.
        self._padlocks = False

        # Where the repo's jobs run, past a line: one button per system
        # with jobs, and the runs that wait in GitHub's queue
        # (`services/runner_status.py`). It asks on entering the repo,
        # on a click and when a button of the Runners group ends.
        self._sep_runners = self._divider()
        layout.addWidget(self._sep_runners)
        self.runners_box = QWidget()
        self._runners_row = QHBoxLayout(self.runners_box)
        self._runners_row.setContentsMargins(0, 0, 0, 0)
        self._runners_row.setSpacing(10)
        layout.addWidget(self.runners_box)
        # From a click until GitHub answers. The box and not its
        # buttons, which are made again with each answer.
        self._runners_dim = Dimmer(self)
        self._runners_root: Path | None = None
        self._runners_probe: runner_status.RunnersProbe | None = None
        # off (no repo, or no RUNNER_ variable), asking, failed, live
        self._runners_state = "off"
        self._runners_reason = ""
        self._runners: runner_status.RepoRunners | None = None
        # The jobs running now and how far they are
        # (`services/job_progress.py`): asked after each answer of the
        # runners.
        self._progress: list[job_progress.JobProgress] = []
        # unknown (not answered yet), live, failed
        self._progress_state = "unknown"
        self._progress_reason = ""
        self._progress_probe: job_progress.ProgressProbe | None = None
        # All of GitHub is asked again every `POLL_MS` while the window
        # is in use, and at once on coming back to it (`poll_github`):
        # what did not change costs no quota (`api/github.py`).
        self._github_timer = QTimer(self)
        self._github_timer.setInterval(runner_status.POLL_MS)
        self._github_timer.timeout.connect(self.poll_github)
        self._github_timer.start()
        application = QGuiApplication.instance()
        if isinstance(application, QGuiApplication):
            application.applicationStateChanged.connect(self._on_application_state)

        layout.addStretch()

        # --- the VPS, and this machine ---
        #
        # In a repo's tab, the repo's VPS, not this machine: what fills
        # up while deploying is the server. In the brand's tab, this
        # machine (`set_local`). A title says the state it is in when
        # there are no figures («Sin VPS», asking, no answer); with an
        # answer, the available RAM and, past another line, the space
        # left on each disk, free and total (`services/sysinfo.py`).
        # It asks on entering the tab and on clicking the title, the
        # RAM or a disk; never by itself.
        self.vps_button = _TextButton()
        self.vps_button.clicked.connect(self.refresh_vps)
        layout.addWidget(self.vps_button)
        # The ports the repo uses on its VPS, open or not, and those
        # open it does not use, before its RAM: in the same answer
        # (`sysinfo.parse_ports`, `vps_ports.report`). Not on this
        # machine.
        self.ports_button = _FoldingText()
        self.ports_button.clicked.connect(self.refresh_vps)
        layout.addWidget(self.ports_button)
        # Whether the ports are there to show; whether they show is
        # `_fit`'s.
        self._ports = False
        self.ram_label = _MeterButton()
        self.ram_label.clicked.connect(self.refresh_vps)
        layout.addWidget(self.ram_label)
        # The page files of this Windows, after its RAM.
        self.paging_label = _MeterButton()
        self.paging_label.clicked.connect(self.refresh_vps)
        layout.addWidget(self.paging_label)
        self._sep_storage = self._divider()
        self.storage_box = _DiskRow(self._sep_storage)
        self.storage_box.clicked.connect(self.refresh_vps)
        layout.addWidget(self.storage_box)
        # From a click until the VPS, or this machine, answers.
        self._vps_dim = Dimmer(self)

        # The tools of this machine the active tab's buttons use: right
        # after the padlocks, past a line that shows only with them
        # before.
        self.tools_box = _Folding()
        tools_row = QHBoxLayout(self.tools_box)
        tools_row.setContentsMargins(0, 0, 0, 0)
        tools_row.setSpacing(12)
        self._sep_tools = self._divider()
        tools_row.addWidget(self._sep_tools)
        self.tools_layout = QHBoxLayout()
        self.tools_layout.setSpacing(10)
        tools_row.addLayout(self.tools_layout)
        layout.insertWidget(layout.indexOf(self._sep_runners), self.tools_box)
        self._tools: dict[str, _ToolButton] = {}
        # The checks a click started, by tool: one at a time each.
        self._checks: dict[str, toolstatus.ToolCheck] = {}
        # The tools the active tab's buttons use: none until it is set.
        self._shown: set[str] = set()
        # Whether the VPS's part shows something (`_paint_vps`).
        self._vps_shown = False
        self.refresh_tools()

        self._config: Config | None = None
        self._root: Path | None = None
        self._remote: ssh.Remote | None = None
        self._probe: sysinfo.VpsProbe | sysinfo.LocalProbe | None = None
        # Whether the figures are this machine's, not a VPS's.
        self._local = False
        # Whether the next look at the config asks the VPS even if it
        # is the same: entering the repo asks, saving the config not.
        self._ask = False
        # off (no repo), none, asking, failed, live
        self._vps_state = "off"
        self._vps_reason = ""
        self._sample: sysinfo.Sample | None = None
        # Each keystroke in the repo's config saves it: the burst
        # looks at it once.
        self._vps_timer = QTimer(self)
        self._vps_timer.setSingleShot(True)
        self._vps_timer.setInterval(800)
        self._vps_timer.timeout.connect(self._update_vps)
        self._paint_vps()
        self._paint_runners()

        self._restyle()

    def set_backup(self, project: Project, *, ok: bool) -> None:
        """Show that a repo's backup failed, or no longer."""
        self._unsaved = [p for p in self._unsaved if p.path != project.path]
        if not ok:
            self._unsaved.append(project)
        self.backup_button.setVisible(bool(self._unsaved))
        if self._unsaved:
            text = QCoreApplication.translate(
                "WorkspaceStatusBar", "Falló el respaldo: {0}"
            ).format(", ".join(p.name for p in self._unsaved))
            self.backup_button.setText(text)
            tip = QCoreApplication.translate(
                "WorkspaceStatusBar",
                "Consola vuelve a intentarlo en una hora. Clic para ver el motivo.",
            )
            self.backup_button.setToolTip(tip)
            self.backup_button.setAccessibleDescription(tip)
            theme.glyph(self.backup_button, Colors.ERROR, "transparent")
            self.backup_button.updateGeometry()
            if not ok:
                announce(self, text, urgent=True)
        self._fit()

    @Slot()
    def _on_backup_clicked(self) -> None:
        self.backup_clicked.emit(self._unsaved[-1])

    def _divider(self) -> QFrame:
        """Return a thin vertical line between two bar sections."""
        line = QFrame()
        line.setFixedWidth(1)
        theme.STATUS_BAR.on(self.pal).band(line, "left")
        line.setFixedHeight(16)
        return line

    @Slot()
    def refresh_tools(self) -> list[Tool]:
        """Look at the disk again and repaint the environment's LEDs.

        It is called on building the bar, on changing tab and after each
        machine action, such as installing an SDK: since the install
        leaves its variables in the process's `os.environ`, the LED
        turns green without restarting anything. Only the tools of
        `show_tools` show.
        """
        tools = toolstatus.detect()
        for tool in tools:
            if tool.key not in self._tools:
                button = _ToolButton(tool.label)
                button.clicked.connect(partial(self._check_tool, tool.key))
                self.tools_layout.addWidget(button)
                self._tools[tool.key] = button
            button = self._tools[tool.key]
            button.show_found(tool)
            button.setVisible(tool.key in self._shown)
        self._sync_tools_line()
        return tools

    def _sync_tools_line(self) -> None:
        """Show the line before the tools only after the padlocks."""
        self._sep_tools.setVisible(self._padlocks)
        self._fit()

    def _wanted(self, widget: QWidget) -> bool:
        """Return whether a part of the bar has something to show."""
        if widget is self.tools_box:
            return any(key in self._shown for key in self._tools)
        if widget is self.security_box:
            return self._padlocks
        if widget is self.ports_button:
            return self._ports
        if widget is self._sep_runners:
            before = self._padlocks or any(key in self._shown for key in self._tools)
            return before and not self.runners_box.isHidden()
        return not widget.isHidden()

    def _fit(self) -> None:
        """Show what fits in the bar's width, and hide the rest.

        What hides first is what says least while working in the repo:
        first the tools, all at once, then the VPS's ports, then the
        padlocks with their line. It goes by these parts, not by their
        place in the bar. The disks hide last, on their own
        (`_DiskRow`).
        """
        layout = self._row
        margins = layout.contentsMargins()
        items = [layout.itemAt(n) for n in range(layout.count())]
        parts = [item.widget() for item in items if item is not None]
        wanted = [part for part in parts if part is not None and self._wanted(part)]
        folds = [{self.tools_box}, {self.ports_button}, {self.security_box, self._sep_runners}]
        dropped: set[QWidget] = set()

        def need() -> int:
            kept = [part for part in wanted if part not in dropped]
            width = sum(part.sizeHint().width() for part in kept)
            return (
                width + layout.spacing() * max(0, len(kept) - 1) + margins.left() + margins.right()
            )

        for fold in folds:
            if need() <= self.width():
                break
            dropped |= fold
        for part in (self.tools_box, self.ports_button, self.security_box, self._sep_runners):
            part.setVisible(self._wanted(part) and part not in dropped)

    @override
    def resizeEvent(self, event: QResizeEvent) -> None:
        """Show again what fits in the new width, or hide what not."""
        super().resizeEvent(event)
        self._fit()

    def show_tools(self, keys: set[str], *, check: bool = False) -> None:
        """Show only the tools the active tab's buttons use.

        `keys` comes from their `Capability.tools`. With `check`, each
        shown tool that is on the disk and was not run yet with that
        path runs once in the background, as a click would: on entering
        a repo, only what that repo uses. Only what fails is announced.
        """
        self._shown = set(keys)
        for tool in self.refresh_tools():
            button = self._tools[tool.key]
            if check and tool.key in self._shown and tool.found and not button.checked:
                self._start_check(tool, quiet=True)

    def _check_tool(self, key: str) -> None:
        """Run the clicked tool once, in the background.

        It looks at the disk first: a tool installed by hand since the
        last look is checked too. One that is not there has nothing to
        run, and its tooltip already says what to do.
        """
        if key in self._checks:
            return
        tool = next(t for t in self.refresh_tools() if t.key == key)
        if not tool.found:
            announce(
                self,
                QCoreApplication.translate("WorkspaceStatusBar", "{0}: {1}").format(
                    tool.label, tool.detail
                ),
            )
            return
        self._start_check(tool, quiet=False)

    def _start_check(self, tool: Tool, *, quiet: bool) -> None:
        """Run it in the background; with `quiet`, say only a fault."""
        if tool.key in self._checks:
            return
        self._tools[tool.key].show_checking(tool)
        check = toolstatus.ToolCheck(tool, self)
        check.done.connect(partial(self._on_checked, quiet=quiet))
        check.finished.connect(check.deleteLater)
        self._checks[tool.key] = check
        check.start()

    def _on_checked(self, tool: Tool, ok: bool, said: str, *, quiet: bool = False) -> None:
        self._checks.pop(tool.key, None)
        button = self._tools.get(tool.key)
        if button is None:
            return
        button.show_checked(tool, ok, said)
        if not (quiet and ok):
            announce(self, f"{tool.label}: {said}", urgent=not ok)

    def set_vps(
        self, config: Config | None, *, ask: bool = True, root: Path | None = None
    ) -> None:
        """Show the VPS the active repo's config names.

        `None` is no repo open: nothing of a VPS shows. With `ask`, the
        VPS is asked again even if it is the same; without it, only if
        the config now names another. `root` is the repo's folder: the
        ports it uses come from it (`vps_ports.used`).
        """
        if self._local:
            self._leave_source()
        self._config = config
        self._root = root
        self._ask = self._ask or ask
        self._vps_timer.start()

    def set_local(self) -> None:
        """Show this machine's RAM and disks: the brand's tab.

        It asks again each time, as entering a repo asks its VPS.
        """
        if not self._local:
            self._leave_source()
            self._local = True
        self._config = None
        self._ask = True
        self._vps_timer.start()

    def _leave_source(self) -> None:
        """Forget the figures of the source shown: another comes."""
        self._stop_probe()
        self._local = False
        self._remote, self._sample = None, None

    def set_runners(self, root: Path | None) -> None:
        """Show where the jobs of the repo at `root` run; None: none.

        A repo whose workflows read no RUNNER_ variable shows nothing,
        and GitHub is not asked.
        """
        self._stop_runners()
        self._stop_progress()
        self._progress = []
        self._progress_state = "unknown"
        self._runners_root = root if root is not None and runner_status.has_jobs(root) else None
        self._runners = None
        self.refresh_runners()

    @Slot()
    def refresh_runners(self) -> None:
        """Ask GitHub again: a click, a button that sends work ended.

        With an answer already, it stays in view until the new one
        comes: «Consultando runners» shows only the first time.
        """
        if self._runners_root is None:
            self._runners_state = "off"
            self._paint_runners()
            return
        self._stop_runners()
        if self._runners_state != "live":
            self._runners_state = "asking"
        probe = runner_status.RunnersProbe(self._runners_root)
        probe.answered.connect(self._on_runners)
        probe.failed.connect(self._on_runners_failed)
        self._runners_probe = probe
        probe.launch()
        self._paint_runners()

    @Slot()
    def _on_runners_clicked(self) -> None:
        """Ask GitHub again, dimming the runners until it answers."""
        self._runners_dim.start([self.runners_box])
        self.refresh_runners()

    @Slot()
    def poll_github(self) -> None:
        """Ask GitHub again by itself, if the window is in use.

        Every `runner_status.POLL_MS` and on coming back to the window;
        not while minimized or behind another, nor while a query runs.
        """
        if self._runners_root is None or not _active():
            return
        if self._runners_probe is not None or self._progress_probe is not None:
            return
        self.refresh_runners()

    @Slot(Qt.ApplicationState)
    def _on_application_state(self, state: Qt.ApplicationState) -> None:
        """Ask at once on coming back to the window."""
        if state == Qt.ApplicationState.ApplicationActive:
            self.poll_github()

    def _stop_runners(self) -> runner_status.RunnersProbe | None:
        """Make the query in progress emit nothing, and return it."""
        probe, self._runners_probe = self._runners_probe, None
        if probe is not None:
            probe.stop()
        return probe

    @Slot(object)
    def _on_runners(self, answer: runner_status.RepoRunners) -> None:
        if self.sender() is not self._runners_probe:
            return
        self._runners_probe = None
        self._runners_state, self._runners = "live", answer
        self._paint_runners()
        self._ask_progress()

    @Slot()
    def _ask_progress(self) -> None:
        """Ask GitHub how far the repo's running jobs are."""
        self._stop_progress()
        if self._runners_root is None:
            return
        probe = job_progress.ProgressProbe(self._runners_root)
        probe.answered.connect(self._on_progress)
        probe.failed.connect(self._on_progress_failed)
        self._progress_probe = probe
        probe.launch()

    def _stop_progress(self) -> job_progress.ProgressProbe | None:
        """Make the query in progress emit nothing, and return it."""
        probe, self._progress_probe = self._progress_probe, None
        if probe is not None:
            probe.stop()
        return probe

    @Slot(object)
    def _on_progress(self, jobs: list[job_progress.JobProgress]) -> None:
        """Show the jobs running, or none; the runners, if they ended.

        A job that ended leaves the runner free and spends minutes:
        the rest of the bar is asked again at once.
        """
        if self.sender() is not self._progress_probe:
            return
        self._progress_probe = None
        ended = bool(self._progress) and not jobs
        self._progress, self._progress_state = jobs, "live"
        self._paint_runners()
        if ended:
            self.refresh_runners()

    @Slot(str)
    def _on_progress_failed(self, reason: str) -> None:
        """Say that the progress did not answer; the tooltip says why.

        The runners' own answer still holds. A click asks again.
        """
        if self.sender() is not self._progress_probe:
            return
        self._progress_probe = None
        self._progress = []
        self._progress_state, self._progress_reason = "failed", reason
        self._paint_runners()

    @Slot(str)
    def _on_runners_failed(self, reason: str) -> None:
        if self.sender() is not self._runners_probe:
            return
        self._runners_probe = None
        self._runners_state, self._runners_reason, self._runners = "failed", reason, None
        self._paint_runners()

    def _paint_runners(self) -> None:
        """Show each system's button and the queue, or why not yet."""
        if self._runners_probe is None:
            self._runners_dim.end()
        while self._runners_row.count():
            item = self._runners_row.takeAt(0)
            widget = item.widget() if item else None
            if widget:
                widget.deleteLater()
        state = self._runners_state
        again = QCoreApplication.translate("WorkspaceStatusBar", "Clic para actualizar.")
        buttons: list[QPushButton] = []
        if state == "live" and self._runners is not None:
            buttons = [runner_button(jobs) for jobs in self._runners.systems]
            if self._progress:
                buttons.append(progress_button(self._progress))
            elif self._progress_state == "live":
                buttons.append(idle_button())
            elif self._progress_state == "failed":
                buttons.append(
                    _RunnerButton(
                        QCoreApplication.translate("WorkspaceStatusBar", "Jobs: error"),
                        "",
                        Colors.WARNING,
                        f"{self._progress_reason} {again}".strip(),
                    )
                )
            if self._runners.queued:
                buttons.append(
                    _RunnerButton(
                        QCoreApplication.translate("WorkspaceStatusBar", "En cola: {0}").format(
                            self._runners.queued
                        ),
                        "",
                        Colors.WARNING,
                        "\n".join(
                            [
                                QCoreApplication.translate(
                                    "WorkspaceStatusBar",
                                    "Runs de este repo que esperan un runner en GitHub.",
                                ),
                                again,
                            ]
                        ),
                    )
                )
            buttons.append(minutes_button(self._runners))
        elif state == "asking":
            buttons = [
                _RunnerButton(
                    QCoreApplication.translate("WorkspaceStatusBar", "Consultando runners"),
                    "",
                    Colors.ON_SURFACE_VARIANT,
                    QCoreApplication.translate(
                        "WorkspaceStatusBar", "Preguntándole a GitHub dónde corren los jobs."
                    ),
                )
            ]
        elif state == "failed":
            buttons = [
                _RunnerButton(
                    QCoreApplication.translate("WorkspaceStatusBar", "Runners sin respuesta"),
                    "",
                    Colors.WARNING,
                    f"{self._runners_reason} {again}".strip(),
                )
            ]
        for button in buttons:
            button.clicked.connect(self._on_runners_clicked)
            self._runners_row.addWidget(button)
        self.runners_box.setVisible(bool(buttons))
        self._fit()

    def shutdown(self) -> None:
        """Cut a query in progress: Consola is closing."""
        self._vps_timer.stop()
        self._github_timer.stop()
        runners = self._stop_runners()
        if runners is not None:
            runners.wait(3000)
        progress = self._stop_progress()
        if progress is not None:
            progress.wait(3000)
        probe = self._stop_probe()
        if probe is not None:
            probe.wait(3000)
        for check in list(self._checks.values()):
            check.stop()
            check.wait(3000)
        self._checks.clear()

    @Slot()
    def refresh_vps(self) -> None:
        """Ask the VPS again: its title, RAM or a disk was clicked."""
        self._vps_dim.start([self.vps_button, self.ports_button, self.ram_label, self.storage_box])
        self._ask = True
        self._vps_timer.stop()
        self._update_vps()

    def _resolve_vps(self) -> tuple[str, ssh.Remote | None, str]:
        """Return the VPS's state, its `Remote` and why it has none."""
        config = self._config
        if config is None:
            return "off", None, ""
        if not config.get("VPS_IP"):
            return "none", None, ""
        try:
            return "asking", ssh.resolve_remote(config), ""
        except TaskError as exc:
            return "failed", None, str(exc)

    @Slot()
    def _update_vps(self) -> None:
        """Ask the VPS the config names, if it must, or show why not."""
        ask, self._ask = self._ask, False
        if self._local:
            self._update_local(ask)
            return
        state, remote, reason = self._resolve_vps()
        if remote is None:
            self._stop_probe()
            self._remote = None
            self._vps_state, self._vps_reason, self._sample = state, reason, None
            self._paint_vps()
            return
        if remote != self._remote:
            self._remote, self._sample, ask = remote, None, True
        if not ask:
            self._paint_vps()
            return
        # The figures of the same VPS stay until the answer replaces
        # them; those of another went above.
        self._stop_probe()
        self._vps_state = "asking"
        self._probe = sysinfo.VpsProbe(remote, self, root=self._root, config=self._config)
        self._probe.sampled.connect(self._on_sample)
        self._probe.failed.connect(self._on_failed)
        self._probe.finished.connect(self._probe.deleteLater)
        self._probe.start()
        self._paint_vps()

    def _update_local(self, ask: bool) -> None:
        """Ask this machine if it must."""
        if not ask:
            self._paint_vps()
            return
        self._stop_probe()
        self._vps_state = "asking"
        self._probe = sysinfo.LocalProbe(self)
        self._probe.sampled.connect(self._on_sample)
        self._probe.failed.connect(self._on_failed)
        self._probe.finished.connect(self._probe.deleteLater)
        self._probe.start()
        self._paint_vps()

    def _stop_probe(self) -> sysinfo.VpsProbe | sysinfo.LocalProbe | None:
        """Cut the query in progress, if any, and return it."""
        probe, self._probe = self._probe, None
        if probe is not None:
            probe.stop()
        return probe

    @Slot(object)
    def _on_sample(self, sample: sysinfo.Sample) -> None:
        # A query already cut may still have one queued.
        if self.sender() is not self._probe:
            return
        self._probe = None
        self._vps_state, self._sample = "live", sample
        self._paint_vps()

    @Slot(str)
    def _on_failed(self, reason: str) -> None:
        if self.sender() is not self._probe:
            return
        self._probe = None
        self._vps_state, self._vps_reason, self._sample = "failed", reason, None
        self._paint_vps()

    def _paint_vps(self) -> None:
        """Show the VPS's state and, with an answer, its RAM and disks.

        No old figure stays when the VPS does not answer: the title says
        so, and its tooltip, why.
        """
        if self._probe is None:
            self._vps_dim.end()
        state = self._vps_state
        target = self._remote.target if self._remote else ""
        again = QCoreApplication.translate("WorkspaceStatusBar", "Clic para actualizar.")
        color = Colors.ON_SURFACE_VARIANT
        if self._local and state == "failed":
            title = QCoreApplication.translate("WorkspaceStatusBar", "Sin datos de este equipo")
            tip = f"{self._vps_reason} {again}".strip()
            color = Colors.WARNING
        elif self._local:
            # Reading this machine takes no time to wait for: no title.
            title = tip = ""
        elif state == "none":
            title = QCoreApplication.translate("WorkspaceStatusBar", "Sin VPS")
            tip = QCoreApplication.translate(
                "WorkspaceStatusBar", "La configuración del repo no tiene {0}."
            ).format(names(["VPS_IP"]))
        elif state == "asking":
            title = QCoreApplication.translate("WorkspaceStatusBar", "Consultando el VPS")
            tip = target
        elif state == "failed":
            title = QCoreApplication.translate("WorkspaceStatusBar", "VPS sin respuesta")
            tip = f"{self._vps_reason} {again}".strip()
            color = Colors.WARNING
        else:
            # live, or off: the figures say it
            title = tip = ""
        sample = self._sample if state in ("live", "asking") else None
        ram = sample.ram if sample else None
        disks = sample.disks if sample else []
        # While asking again the same VPS, its figures stay and so does
        # the title that says it is asking.
        self.vps_button.setVisible(bool(title))
        self._vps_shown = bool(title) or ram is not None or bool(disks)
        self._sync_tools_line()
        self.vps_button.setText(title)
        self.vps_button.setToolTip(tip)
        self.vps_button.setAccessibleName(title)
        self.vps_button.setAccessibleDescription(tip)
        theme.glyph(self.vps_button, color, "transparent")

        self._paint_ports(None if self._local else sample)
        self._paint_ram(ram)
        self._paint_paging(sample)
        # Each time, for the repo just entered, which may have the same
        # VPS. Exact: bytes over a power of two stay a float.
        self.vps_memory.emit(None if self._local or ram is None else round(ram[1] * sysinfo.GB))
        self.storage_box.setVisible(bool(disks))
        self.storage_box.set_disks(disks)
        self._fit()

    def _paint_ports(self, sample: sysinfo.Sample | None) -> None:
        """Show the ports used, open or not, and those open unused.

        In warning if one used is closed, something else is open or
        canone's firewall is not running.
        """
        self._ports = sample is not None and sample.ports is not None
        if sample is None or sample.ports is None:
            return
        repo = sample.repo if sample.repo is not None else vps_ports.BASE
        found = vps_ports.report(sample.ports, sample.firewall, repo)
        text, tip = ports_text(found), ports_tip(found)
        self.ports_button.setText(text)
        self.ports_button.setToolTip(tip)
        self.ports_button.setAccessibleName(text)
        self.ports_button.setAccessibleDescription(tip)
        color = Colors.ON_SURFACE_VARIANT if found.fine else Colors.WARNING
        theme.glyph(self.ports_button, color, "transparent")
        self.ports_button.updateGeometry()

    def _paint_ram(self, ram: tuple[float, float] | None) -> None:
        """Show the available and total RAM, to a tenth of a GB.

        Enough to see at a glance whether the server, or this machine,
        is short of it.
        """
        self.ram_label.setVisible(ram is not None)
        if ram is None:
            return
        free, total = amounts(*ram)
        # The name is the text of the button; the tooltip, its
        # description.
        tip = ram_tip(*ram, local=self._local)
        self.ram_label.setToolTip(tip)
        self.ram_label.setAccessibleDescription(tip)
        available, size = ram
        color = Colors.ON_SURFACE_VARIANT if available > size * 0.15 else Colors.WARNING
        self.ram_label.set_meter(
            QCoreApplication.translate("WorkspaceStatusBar", "RAM:"),
            1 - available / size,
            _free_of(free, total),
            color,
        )

    def _paint_paging(self, sample: sysinfo.Sample | None) -> None:
        """Show the page files of this Windows, used and in all.

        In the warning color when programs can ask for little more
        memory (`Sample.commit`): Windows reserves it before using it,
        so it runs out with page files that look free.
        """
        paging = sample.paging if sample else None
        commit = sample.commit if sample else None
        self.paging_label.setVisible(paging is not None)
        if paging is None:
            return
        available, total = paging
        low = commit is not None and commit[0] <= commit[1] * 0.15
        tip = paging_tip(available, total, low=low)
        self.paging_label.setToolTip(tip)
        self.paging_label.setAccessibleDescription(tip)
        self.paging_label.set_meter(
            QCoreApplication.translate("WorkspaceStatusBar", "Paginación:"),
            1 - available / total,
            _free_of(*amounts(available, total)),
            Colors.WARNING if low else Colors.ON_SURFACE_VARIANT,
        )

    def clear(self) -> None:
        """Show no guards: the brand's tab, which has no repo.

        See `windows/main_window.py::_on_brand_selected`.
        """
        self._padlocks = False
        self._sync_tools_line()

    def set_protection(self, state: dict[str, Any]) -> None:
        """Refresh the padlocks with the state of EACH target.

        From `services/protection.TARGETS`, not only the protected ones:
        a target with no guard is also a datum, and its open padlock
        shows at a glance. `state` is `{target_id: bool}`
        (`widgets/security_panel.py`). It is called on changing repo and
        each time a switch is touched.
        """
        self._protection = dict(state)
        # The chip is rebuilt on each click: the keyboard focus goes to
        # the new one of the same target.
        focused = next(
            (c.target_id for c in self.security_box.findChildren(_PadlockChip) if c.hasFocus()),
            None,
        )
        while self._security_row.count():
            item = self._security_row.takeAt(0)
            widget = item.widget() if item else None
            if widget:
                widget.deleteLater()

        self._padlocks = True
        for target in protection.TARGETS:
            protected = protection.is_protected(state, target)
            chip = _PadlockChip(
                target.id,
                QCoreApplication.translate("protection", target.chip),
                QCoreApplication.translate("protection", target.label),
                protected,
                self.pal,
            )
            chip.clicked.connect(partial(self.padlock_clicked.emit, target.id))
            self._security_row.addWidget(chip)
            if target.id == focused:
                chip.setFocus(Qt.FocusReason.OtherFocusReason)
        self._sync_tools_line()
        self._restyle()

    def set_palette(self, pal: Palette) -> None:
        """Repaint with the palette of the repo."""
        self.pal = pal
        self._restyle()
        # Padlocks paint in the accent when closed, so they have to be
        # redone; with an empty bar there are none to redo.
        if self._padlocks:
            self.set_protection(self._protection)

    def _restyle(self) -> None:
        bar = theme.STATUS_BAR.on(self.pal)
        bar.band(self, "top")
        bar.band(self._sep_tools, "left")
        bar.band(self._sep_runners, "left")
        bar.band(self._sep_storage, "left")
