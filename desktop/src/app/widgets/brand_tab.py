"""The brand on the title row: the tab of the machine buttons."""

from __future__ import annotations

from typing import override

from PySide6.QtCore import QCoreApplication, QEvent, QObject, QPointF, QRectF, Qt, Signal
from PySide6.QtGui import (
    QAccessible,
    QAccessibleActionInterface,
    QAccessibleInterface,
    QAccessibleStateChangeEvent,
    QBrush,
    QContextMenuEvent,
    QEnterEvent,
    QFocusEvent,
    QFont,
    QKeyEvent,
    QMouseEvent,
    QPainter,
    QPainterPath,
    QPaintEvent,
    QPen,
    QPolygonF,
)
from PySide6.QtWidgets import QAccessibleWidget, QHBoxLayout, QLabel, QWidget

from app import theme
from app.services.palettes import NEUTRAL, Palette
from app.theme import Colors, Fonts
from app.widgets.project_tab import ProjectTab
from app.widgets.reorderable_tab import pressed


class _Diamond(QWidget):
    """The brand's diamond, painted.

    As a character (`◇`) it is a one-pixel stroke lost against the
    accent at this scale, and bold does not thicken it: it is a
    geometric symbol, not a letter. Painted, it can have the weight the
    brand needs.
    """

    SIZE = 17
    STROKE = 2.2

    def __init__(self, parent: QWidget | None = None) -> None:
        """Build the diamond."""
        super().__init__(parent)
        self.setFixedSize(self.SIZE + 4, self.SIZE + 4)
        self._color = Colors.ON_PRIMARY

    def set_color(self, color: str) -> None:
        """Change its color."""
        self._color = color
        self.update()

    @override
    def paintEvent(self, event: QPaintEvent) -> None:
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        pen = QPen(self._color)
        pen.setWidthF(self.STROKE)
        pen.setJoinStyle(Qt.PenJoinStyle.MiterJoin)
        p.setPen(pen)
        p.setBrush(Qt.BrushStyle.NoBrush)
        c = QRectF(self.rect()).center()
        h = self.SIZE / 2 - self.STROKE / 2
        diamond = QPolygonF(
            [
                QPointF(c.x(), c.y() - h),
                QPointF(c.x() + h, c.y()),
                QPointF(c.x(), c.y() + h),
                QPointF(c.x() - h, c.y()),
            ]
        )
        p.drawPolygon(diamond)
        p.end()


class BrandTab(QWidget):
    """The diamond and `CONSOLA`: the tab of the machine buttons.

    Selected, the window shows what belongs to no repo: the menus only
    carry the `scope='machine'` buttons, and their runs open in a
    workspace of their own (ADR-0107). It goes first and stays there:
    it does not close, move or change color.

    Selected it looks like a selected repo tab. Not selected it has no
    outline, so it does not read as one more repo: its ink sits on the
    bar, and the cursor raises a state layer under it.

    It is where Windows puts the icon that opens the menu of a window,
    and the right click or the menu key opens Consola's
    (`WindowMenu`). A left press selects it and goes on to the bar,
    which drags the window and maximizes it on a double click.
    """

    clicked = Signal()
    menu_requested = Signal()

    def __init__(self, parent: QWidget | None = None) -> None:
        """Build the tab, not selected."""
        super().__init__(parent)
        self.is_active = False
        # The palette of the bar it rests on: the active repo's, or the
        # theme without a repo while it is selected.
        self.pal = NEUTRAL
        self._hovered = False
        self._by_keyboard = False
        self.setFixedHeight(ProjectTab.HEIGHT)
        self.setCursor(Qt.CursorShape.PointingHandCursor)
        self.setFocusPolicy(Qt.FocusPolicy.TabFocus)
        self.setAccessibleName("Consola")
        self.setAccessibleDescription(
            QCoreApplication.translate(
                "BrandTab",
                "Los botones de esta máquina. El menú de la ventana se abre con el clic "
                "derecho o la tecla de menú",
            )
        )
        self.setToolTip(QCoreApplication.translate("BrandTab", "Los botones de esta máquina"))

        layout = QHBoxLayout(self)
        layout.setContentsMargins(14, 0, 14, 0)
        layout.setSpacing(9)
        self.diamond = _Diamond()
        self.title = QLabel("CONSOLA")
        self.title.setAlignment(Qt.AlignmentFlag.AlignVCenter | Qt.AlignmentFlag.AlignLeft)
        title = theme.font(Fonts.SIZE_SM, QFont.Weight.Black)
        title.setLetterSpacing(QFont.SpacingType.AbsoluteSpacing, 3)
        self.title.setFont(title)
        layout.addWidget(self.diamond)
        layout.addWidget(self.title)
        self._sync()

    # --- state ---
    def set_palette(self, pal: Palette) -> None:
        """Repaint over the bar of that palette."""
        self.pal = pal
        self._sync()

    def set_active(self, active: bool) -> None:
        """Set whether it is the selected tab."""
        if active == self.is_active:
            return
        self.is_active = active
        self._sync()
        changed = QAccessible.State()
        # The stubs of PySide6 6.12 declare each state `...` with a
        # type comment, which Pyrefly does not read.
        changed.selected = True  # pyrefly: ignore[bad-assignment]
        QAccessible.updateAccessibility(QAccessibleStateChangeEvent(self, changed))

    def _paint(self) -> theme.Paint:
        part = theme.REPO_TAB_SELECTED if self.is_active else theme.BRAND_TAB
        return part.on(self.pal)

    def _sync(self) -> None:
        color = self._paint().fg
        self.diamond.set_color(color)
        theme.ink(self.title, color)
        self.update()

    # --- interaction ---
    @override
    def enterEvent(self, event: QEnterEvent) -> None:
        self._hovered = True
        self.update()
        super().enterEvent(event)

    @override
    def leaveEvent(self, event: QEvent) -> None:
        self._hovered = False
        self.update()
        super().leaveEvent(event)

    @override
    def mousePressEvent(self, event: QMouseEvent) -> None:
        # Ignored after selecting: the press goes on to `TitleBar`,
        # which moves the window when it turns into a drag.
        if event.button() == Qt.MouseButton.LeftButton:
            self.clicked.emit()
        event.ignore()

    @override
    def mouseDoubleClickEvent(self, event: QMouseEvent) -> None:
        # It goes on to `TitleBar`, which maximizes.
        event.ignore()

    @override
    def keyPressEvent(self, event: QKeyEvent) -> None:
        if pressed(event):
            self.clicked.emit()
            return
        super().keyPressEvent(event)

    @override
    def contextMenuEvent(self, event: QContextMenuEvent) -> None:
        self.menu_requested.emit()

    @override
    def focusInEvent(self, event: QFocusEvent) -> None:
        # The ring is for who moves with the keyboard: the window giving
        # it the focus when it opens must not frame the brand.
        self._by_keyboard = event.reason() in (
            Qt.FocusReason.TabFocusReason,
            Qt.FocusReason.BacktabFocusReason,
            Qt.FocusReason.ShortcutFocusReason,
        )
        self.update()
        super().focusInEvent(event)

    @override
    def focusOutEvent(self, event: QFocusEvent) -> None:
        self.update()
        super().focusOutEvent(event)

    # --- paint ---
    @override
    def paintEvent(self, event: QPaintEvent) -> None:
        """Paint the selected fill, or the hover's, and the focus.

        The same shape as a repo tab (`ProjectTab.paintEvent`).
        """
        paint = self._paint()
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        r = QRectF(self.rect()).adjusted(1.5, 4.0, -1.5, -4.0)
        path = QPainterPath()
        path.addRoundedRect(r, 7, 7)
        if self.is_active:
            p.fillPath(path, QBrush(paint.bg))
        elif self._hovered:
            p.fillPath(path, QBrush(paint.hover))
        if self.hasFocus() and self._by_keyboard:
            theme.ring(p, r, paint.fg, 7)
        p.end()


class _Accessible(QAccessibleWidget):
    """The diamond as decoration: assistive technology does not see it.

    `CONSOLA`, next to it, already names the tab.
    """

    def __init__(self, diamond: _Diamond) -> None:
        """Give the diamond the graphic role."""
        super().__init__(diamond, QAccessible.Role.Graphic)

    @override
    def state(self) -> QAccessible.State:
        state = super().state()
        # The stubs of PySide6 6.12 declare each state `...` with a
        # type comment, which Pyrefly does not read.
        state.invisible = True  # pyrefly: ignore[bad-assignment]
        return state


class _TabAccessible(QAccessibleWidget):
    """The brand as a page tab, which also opens the window's menu."""

    def __init__(self, tab: BrandTab) -> None:
        """Give the brand the page tab role."""
        super().__init__(tab, QAccessible.Role.PageTab)
        self.tab = tab

    @override
    def state(self) -> QAccessible.State:
        state = super().state()
        # The stubs of PySide6 6.12 declare each state `...` with a
        # type comment, which Pyrefly does not read.
        state.selectable = True  # pyrefly: ignore[bad-assignment]
        state.selected = self.tab.is_active  # pyrefly: ignore[bad-assignment]
        return state

    @override
    def actionNames(self) -> list[str]:
        return [
            QAccessibleActionInterface.pressAction(),
            QAccessibleActionInterface.showMenuAction(),
            *super().actionNames(),
        ]

    @override
    def doAction(self, actionName: str) -> None:
        if actionName == QAccessibleActionInterface.pressAction():
            self.tab.clicked.emit()
        elif actionName == QAccessibleActionInterface.showMenuAction():
            self.tab.menu_requested.emit()
        else:
            super().doAction(actionName)


def _interface(key: str, obj: QObject) -> QAccessibleInterface | None:
    """Return the interface of the diamond or the brand."""
    if isinstance(obj, _Diamond):
        return _Accessible(obj)
    return _TabAccessible(obj) if isinstance(obj, BrandTab) else None


QAccessible.installFactory(_interface)
