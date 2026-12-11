"""The status bar of a repo's workspace, with its padlock."""

from __future__ import annotations

from functools import partial
from typing import Any, override

from PySide6.QtCore import QCoreApplication, QSize, Qt, QTimer, Signal, Slot
from PySide6.QtGui import QResizeEvent
from PySide6.QtWidgets import (
    QFrame,
    QHBoxLayout,
    QLabel,
    QPushButton,
    QWidget,
)

from app import theme
from app.services import (
    motion,
    protection,
    sysinfo,
    toolstatus,
)
from app.services.palettes import Palette
from app.services.toolstatus import Tool
from app.theme import Colors, Fonts
from app.widgets.led_indicator import LedIndicator


class _PadlockChip(QPushButton):
    """A protection target on the status bar.

    Its short name with a padlock, closed (protected) or open
    (unprotected). A click, or Space with the focus on it, protects or
    unprotects the target: it is a button, though it looks like a label.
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
        super().__init__(f"{'🔒' if protected else '🔓'} {chip}", parent)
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


class _DiskRow(QWidget):
    """The disks of the status bar: as many as fit, from the left.

    Its minimum width is zero, so the disks never stop the window from
    narrowing: at 960 px, the width of a 1920 px screen at 200 %
    (`test_text_at_200`), those that do not fit hide, and they come
    back on widening it. The line that separates it from the RAM and
    the «Disco» title show only with at least one disk.
    """

    _GAP = 12  # between the line and the title, as between bar sections
    _SPACING = 8  # between the title and each disk

    def __init__(self, line: QFrame, parent: QWidget | None = None) -> None:
        """Build the row with no disks yet."""
        super().__init__(parent)
        self._line = line
        line.setParent(self)
        self._title = QLabel(QCoreApplication.translate("WorkspaceStatusBar", "Disco"), self)
        self._title.setFont(theme.font(Fonts.SIZE_XS))
        theme.ink(self._title, Colors.ON_SURFACE_VARIANT)
        self.labels: dict[str, QLabel] = {}

    def set_disks(self, disks: list[sysinfo.Volume]) -> None:
        """Show these disks, one label each, remade if they change."""
        names = [disk.name for disk in disks]
        if names != list(self.labels):
            for label in self.labels.values():
                label.deleteLater()
            self.labels = {}
            for name in names:
                label = QLabel(self)
                label.setFont(theme.font(Fonts.SIZE_XS))
                self.labels[name] = label
        for disk in disks:
            label = self.labels[disk.name]
            free = self._amount(disk.available)
            label.setText(f"{disk.name} {free}")
            detail = disk.label if disk.label == disk.name else f"{disk.label} ({disk.name})"
            tip = QCoreApplication.translate(
                "WorkspaceStatusBar", "Disco {0}, {1}: {2} libres de {3}"
            ).format(detail, disk.file_system, free, self._amount(disk.total))
            label.setToolTip(tip)
            label.setAccessibleName(tip)
            low = disk.available < disk.total * 0.10
            theme.ink(label, Colors.WARNING if low else Colors.ON_SURFACE_VARIANT)
        self.updateGeometry()
        self._place()

    def _amount(self, gb: float) -> str:
        """Return a size in whole GB, or in TB from 1000 GB."""
        locale = self.locale()
        if gb >= 1000:
            return f"{locale.toString(gb / 1024, 'f', 1)} TB"
        return f"{locale.toString(gb, 'f', 0)} GB"

    def _items(self) -> list[QWidget]:
        return [self._line, self._title, *self.labels.values()]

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

        The line and the title only go with the first disk.
        """
        x = 0
        placed: list[tuple[QWidget, int, QSize]] = []
        for n, item in enumerate(self._items()):
            size = self._size(item)
            if x + size.width() > self.width():
                break
            placed.append((item, x, size))
            x += size.width() + (self._GAP if n == 0 else self._SPACING)
        if len(placed) < 3:
            placed = []
        shown = {id(item) for item, _, _ in placed}
        for item in self._items():
            item.setVisible(id(item) in shown)
        for item, left, size in placed:
            top = (self.height() - size.height()) // 2
            item.setGeometry(left, top, size.width(), size.height())


class WorkspaceStatusBar(QFrame):
    """The window's bottom bar: the repo at left, the machine at right.

    At left, what belongs to the active repo: its guards, and the
    background services when someone reports them. At right, what
    belongs to this machine and holds for every repo: the tools, the
    RAM and the disks.
    """

    # a padlock was clicked: the id of its target
    padlock_clicked = Signal(str)

    def __init__(self, pal: Palette, parent: QWidget | None = None) -> None:
        """Build the bar."""
        super().__init__(parent)
        self.pal = pal
        # What the padlocks last showed: on changing color they have to
        # be repainted, and the repo holds the state, not the bar.
        self._protection: dict[str, Any] = {}
        self.setFixedHeight(34)
        layout = QHBoxLayout(self)
        layout.setContentsMargins(16, 0, 16, 0)
        layout.setSpacing(12)

        # --- the repo ---
        #
        # The active repo's protection targets
        # (`services/protection.py`), each with its open or closed
        # padlock, always in view whichever action is open above
        # (`ADR-0018` §4). A click on one protects or unprotects it.
        self.security_box = QWidget()
        self._security_row = QHBoxLayout(self.security_box)
        self._security_row.setContentsMargins(0, 0, 0, 0)
        self._security_row.setSpacing(9)
        layout.addWidget(self.security_box)

        self.services_layout = QHBoxLayout()
        self.services_layout.setSpacing(10)
        layout.addLayout(self.services_layout)

        layout.addStretch()

        # --- the machine ---
        #
        # Environment state: it checks itself, not with a button.
        self.tools_layout = QHBoxLayout()
        self.tools_layout.setSpacing(10)
        layout.addLayout(self.tools_layout)
        self._tools: dict[str, tuple[LedIndicator, QLabel]] = {}
        self.refresh_tools()

        self._sep_ram = self._divider()
        layout.addWidget(self._sep_ram)

        # Available RAM: unlike the SDKs, it changes all the time and
        # not only after an install, so it has its own timer. It hides
        # with «RAM disponible» of the Ver menu: what refreshes by
        # itself can be hidden (`services/motion.py`).
        self.ram_label = QLabel()
        self.ram_label.setFont(theme.font(Fonts.SIZE_XS))
        layout.addWidget(self.ram_label)
        self._ram_timer = QTimer(self)
        self._ram_timer.setInterval(5000)
        self._ram_timer.timeout.connect(self.refresh_ram)
        motion.notifier.changed.connect(self._show_ram)
        self._show_ram()

        # The space left on each disk of the machine, one label per
        # disk: a build or an emulator image can fill one and not the
        # others. It changes slower than the RAM, so its timer is
        # longer, and it hides with «Almacenamiento disponible» of Ver.
        self._sep_storage = self._divider()
        self.storage_box = _DiskRow(self._sep_storage)
        layout.addWidget(self.storage_box)
        self._storage_timer = QTimer(self)
        self._storage_timer.setInterval(30000)
        self._storage_timer.timeout.connect(self.refresh_storage)
        motion.notifier.changed.connect(self._show_storage)
        self._show_storage()

        self._restyle()

    def _divider(self) -> QFrame:
        """Return a thin vertical line between two bar sections."""
        line = QFrame()
        line.setFixedWidth(1)
        theme.STATUS_BAR.on(self.pal).band(line, "left")
        line.setFixedHeight(16)
        return line

    @Slot()
    def refresh_tools(self) -> None:
        """Look at the disk again and repaint the environment's LEDs.

        It is called on building the bar and after each machine action,
        such as installing an SDK: since the install leaves its
        variables in the process's `os.environ`, the LED turns green
        without restarting anything.
        """
        for tool in toolstatus.detect():
            if tool.key not in self._tools:
                self._tools[tool.key] = self._build_tool(tool)
            led, label = self._tools[tool.key]
            # 'on', not 'green': the pulsing green says «this is
            # running», and an installed tool is a still fact.
            led.set_state("on" if tool.found else "off")
            tip = f"{tool.label}: {tool.detail}"
            led.setToolTip(tip)
            label.setToolTip(tip)
            label.setFont(theme.font(Fonts.SIZE_XS))
            theme.ink(
                label, Colors.ON_SURFACE_VARIANT if tool.found else Colors.ON_SURFACE_VARIANT
            )

    @Slot()
    def _show_ram(self) -> None:
        """Show the RAM and refresh it, or hide it and stop asking."""
        if motion.ram_shown():
            self.refresh_ram()
            self._ram_timer.start()
            return
        self._ram_timer.stop()
        self.ram_label.setVisible(False)
        self._sep_ram.setVisible(False)

    @Slot()
    def refresh_ram(self) -> None:
        """Show available and total RAM, rounded to the GB.

        Enough to see at a glance whether to close something before
        launching a heavy build.
        """
        ram = sysinfo.available_ram()
        self.ram_label.setVisible(ram is not None)
        self._sep_ram.setVisible(ram is not None)
        if ram is None:
            return
        available, total = ram
        locale = self.locale()
        free, size = locale.toString(available, "f", 1), locale.toString(total, "f", 1)
        self.ram_label.setText(
            QCoreApplication.translate("WorkspaceStatusBar", "RAM {0}/{1} GB").format(free, size)
        )
        threshold = total * 0.15
        color = Colors.ON_SURFACE_VARIANT if available > threshold else Colors.WARNING
        theme.ink(self.ram_label, color)

    @Slot()
    def _show_storage(self) -> None:
        """Show the disks and refresh them, or hide them and stop."""
        if motion.storage_shown():
            self.refresh_storage()
            self._storage_timer.start()
            return
        self._storage_timer.stop()
        self.storage_box.setVisible(False)

    @Slot()
    def refresh_storage(self) -> None:
        """Show the free space of each disk; its total, on hovering it.

        Only the free space, so that more disks fit beside the tools
        (`_DiskRow`). A disk plugged in or removed since the last look
        appears or goes. One with less than a tenth free is painted as
        a warning: it is where Windows starts to warn too.
        """
        disks = sysinfo.volumes()
        self.storage_box.setVisible(bool(disks))
        self.storage_box.set_disks(disks)

    def _build_tool(self, tool: Tool) -> tuple[LedIndicator, QLabel]:
        container = QWidget()
        clayout = QHBoxLayout(container)
        clayout.setContentsMargins(0, 0, 0, 0)
        clayout.setSpacing(5)

        led = LedIndicator(size=8)
        led.setAccessibleName(tool.label)
        label = QLabel(tool.label)
        clayout.addWidget(led)
        clayout.addWidget(label)

        self.tools_layout.addWidget(container)
        return led, label

    def add_service(self, name: str) -> None:
        """Add a service indicator."""
        container = QWidget()
        container.setObjectName(f"service_{name}")
        clayout = QHBoxLayout(container)
        clayout.setContentsMargins(0, 0, 0, 0)
        clayout.setSpacing(5)

        led = LedIndicator(size=9)
        led.setAccessibleName(name)
        led.set_state("green")
        clayout.addWidget(led)

        label = QLabel(name)
        label.setFont(theme.font(Fonts.SIZE_XS))
        theme.ink(label, Colors.ON_SURFACE_VARIANT)
        clayout.addWidget(label)

        self.services_layout.addWidget(container)

    def clear(self) -> None:
        """Show no guards: no repository is open.

        See `windows/main_window.py::_show_empty_state`.
        """
        self.security_box.setVisible(False)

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

        self.security_box.setVisible(True)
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
        self._restyle()

    def set_palette(self, pal: Palette) -> None:
        """Repaint with the palette of the repo."""
        self.pal = pal
        self._restyle()
        # Padlocks paint in the accent when closed, so they have to be
        # redone; with an empty bar there are none to redo.
        if self.security_box.isVisible():
            self.set_protection(self._protection)

    def _restyle(self) -> None:
        bar = theme.STATUS_BAR.on(self.pal)
        bar.band(self, "top")
        bar.band(self._sep_ram, "left")
        bar.band(self._sep_storage, "left")
