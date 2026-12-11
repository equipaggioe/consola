"""The log view of a task tab."""

from __future__ import annotations

import re
from typing import override

from PySide6.QtCore import QCoreApplication, QDateTime, QLocale, Qt, QTimer, Signal, Slot
from PySide6.QtGui import (
    QAction,
    QBrush,
    QContextMenuEvent,
    QFont,
    QKeySequence,
    QPalette,
    QResizeEvent,
    QShortcut,
    QTextBlockFormat,
    QTextCharFormat,
    QTextCursor,
    QTextDocument,
)
from PySide6.QtWidgets import QLineEdit, QMenu, QTextEdit, QWidget

from app import theme
from app.services import motion
from app.services.palettes import NEUTRAL, Palette
from app.theme import Colors, Fonts, Spacing, mono

# The time zone of a QLocale time format, with its parentheses.
_ZONE = re.compile(r"\s*\(?t+\)?")
# A line break inside a logged text.
_LINE_BREAK = re.compile(r"\r\n|\r|\n")


class ConsoleView(QTextEdit):
    """Console like a terminal: colored levels and a blinking cursor.

    A line that does not fit wraps under its level and text, not under
    its date: the date stays alone at the left. It is a `QTextEdit`
    and not a `QPlainTextEdit` for that, whose layout ignores the
    margins of a paragraph.

    The cursor blinks only while «Animaciones» of the Ver menu is on
    (`services/motion.py`); off, there is none.
    """

    # Each line appended, with its level: the filter chips of the
    # console's header count theirs from here (`widgets/tab_view.py`).
    logged = Signal(str, str)
    # The log was emptied: the chips count from zero again.
    emptied = Signal()

    def __init__(self, parent: QWidget | None = None) -> None:
        """Build the read-only view."""
        super().__init__(parent)
        self.setReadOnly(True)
        self.setAcceptRichText(False)
        self.setUndoRedoEnabled(False)
        theme.focus_frame(self)
        self.setViewportMargins(Spacing.MD, Spacing.MD - 2, Spacing.MD, Spacing.MD - 2)
        self.setAccessibleName(QCoreApplication.translate("ConsoleView", "Consola"))
        self.pal = NEUTRAL
        # Every line, shown or not: the filter rebuilds the view from
        # here. Each is (stamp, level, text).
        self._entries: list[tuple[str, str, str]] = []
        # The levels shown; None shows them all.
        self._levels: frozenset[str] | None = None
        font = mono(QFont())
        font.setPixelSize(Fonts.SIZE_MONO)
        self.setFont(font)

        self.cursor_visible = False
        self.cursor_timer = QTimer(self)
        self.cursor_timer.setInterval(600)
        self.cursor_timer.timeout.connect(self._toggle_cursor)
        motion.notifier.changed.connect(self._blink)
        self._blink()

        # Ctrl+F opens it; it finds as one types, Enter goes to the next
        # match and Shift+Enter to the previous one, both wrapping
        # around, and Escape closes it.
        self.search_bar = QLineEdit(self)
        self.search_bar.setPlaceholderText(QCoreApplication.translate("ConsoleView", "Buscar…"))
        self.search_bar.setAccessibleName(
            QCoreApplication.translate("ConsoleView", "Buscar en la consola")
        )
        self.search_bar.setFont(theme.font(Fonts.SIZE_SM))
        self.search_bar.hide()
        self.search_bar.textChanged.connect(self._find_typed)
        self.search_bar.returnPressed.connect(self._find_next)
        self._missing = False
        for keys, slot, owner, context in (
            ("Ctrl+F", self._toggle_search, self, Qt.ShortcutContext.WidgetWithChildrenShortcut),
            (
                "Shift+Return",
                self._find_previous,
                self.search_bar,
                Qt.ShortcutContext.WidgetShortcut,
            ),
            ("Escape", self._close_search, self.search_bar, Qt.ShortcutContext.WidgetShortcut),
        ):
            shortcut = QShortcut(QKeySequence(keys), owner)
            shortcut.setContext(context)
            shortcut.activated.connect(slot)
        self._restyle()

    def set_palette(self, pal: Palette) -> None:
        """Repaint with the palette of the repo."""
        self.pal = pal
        self._restyle()

    def _restyle(self) -> None:
        console = theme.CONSOLE.on(self.pal)
        colors = console.palette()
        # The selection is the accent, faint, under the same text.
        colors.setColor(QPalette.ColorRole.Highlight, self.pal.glow(0.30))
        colors.setColor(QPalette.ColorRole.HighlightedText, console.fg)
        self.setPalette(colors)
        field = theme.FIELD.on(self.pal)
        search = field.palette()
        # A search with no match turns its text red.
        if self._missing:
            for group in (QPalette.ColorGroup.Active, QPalette.ColorGroup.Inactive):
                search.setColor(group, QPalette.ColorRole.Text, Colors.ERROR)
        self.search_bar.setPalette(search)

    @override
    def resizeEvent(self, event: QResizeEvent) -> None:
        super().resizeEvent(event)
        # It floats over the log: no layout places it, and its size
        # comes from its hint, so it grows with the text.
        hint = self.search_bar.sizeHint()
        w = max(200, hint.width())
        self.search_bar.setGeometry(self.width() - w - 20, 10, w, hint.height())

    @Slot(str, str)
    def append_log(self, text: str, level: str = "info") -> None:
        """Append one line, colored by its level.

        It is kept even if the filter hides it, so it shows when the
        filter changes.
        """
        level = level.lower()
        entry = (self._stamp(), level, text)
        self._entries.append(entry)
        if self._shows(level):
            self._write(*entry)
        self.logged.emit(text, level)

    def set_filter(self, levels: frozenset[str] | None) -> None:
        """Show only the lines of these levels; None shows all."""
        if levels == self._levels:
            return
        self._levels = levels
        self.clear()
        self.cursor_visible = False
        for entry in self._entries:
            if self._shows(entry[1]):
                self._write(*entry)
        self.verticalScrollBar().setValue(self.verticalScrollBar().maximum())

    def _shows(self, level: str) -> bool:
        return self._levels is None or level in self._levels

    def _write(self, now: str, level: str, text: str) -> None:
        """Write one line at the end of the view."""
        fmt = QTextCharFormat()
        color_map = {
            "info": self.pal.accent,
            "ok": Colors.SUCCESS,
            "warn": Colors.WARNING,
            "error": Colors.ERROR,
        }
        level_color = color_map.get(level, Colors.ON_SURFACE_VARIANT)

        cursor = self.textCursor()
        cursor.movePosition(cursor.MoveOperation.End)
        cursor.select(cursor.SelectionType.LineUnderCursor)
        if cursor.selectedText().endswith("▍"):
            cursor.deletePreviousChar()

        cursor = self.textCursor()
        cursor.movePosition(cursor.MoveOperation.End)
        self.setTextCursor(cursor)

        # The date, then the level and the text; what wraps starts at
        # the left margin, which is as wide as the date: a negative
        # first line takes it out of it.
        stamp = f"[{now}] "
        level_str = f"[{level.upper()}]".ljust(7) + " "
        indent = self.fontMetrics().horizontalAdvance(stamp)
        block = QTextBlockFormat()
        block.setLeftMargin(indent)
        block.setTextIndent(-indent)
        cursor.setBlockFormat(block)

        fmt.setForeground(QBrush(Colors.ON_SURFACE_VARIANT))
        cursor.insertText(stamp, fmt)
        fmt.setForeground(QBrush(level_color))
        cursor.insertText(level_str, fmt)
        fmt.setForeground(QBrush(Colors.ON_SURFACE_VARIANT))
        # A line break of the text stays in its paragraph, under it.
        cursor.insertText(_LINE_BREAK.sub("\u2028", text), fmt)
        # The next line, or the cursor, starts with no margin.
        cursor.insertBlock(QTextBlockFormat(), fmt)
        self.setTextCursor(cursor)

        self.verticalScrollBar().setValue(self.verticalScrollBar().maximum())

    def _stamp(self) -> str:
        """Return the date and time of now, in the widget's locale.

        The time takes the long format without its time zone: a log
        needs the seconds, which the short format leaves out.
        """
        locale = self.locale()
        now = QDateTime.currentDateTime()
        clock = _ZONE.sub("", locale.timeFormat(QLocale.FormatType.LongFormat))
        day = locale.toString(now.date(), QLocale.FormatType.ShortFormat)
        return f"{day} {locale.toString(now.time(), clock)}"

    @Slot()
    def clear_console(self) -> None:
        """Empty the view and the lines the filter hides."""
        self._entries.clear()
        self.clear()
        self.cursor_visible = False
        self.emptied.emit()

    def write_stub_message(self, capability_name: str) -> None:
        """Say that the capability has no body yet."""
        self.append_log(f"─── {capability_name} ───", "info")
        self.append_log(
            QCoreApplication.translate("ConsoleView", "Esta capacidad aún no está implementada."),
            "info",
        )
        self.append_log(
            QCoreApplication.translate(
                "ConsoleView", "El esqueleto de UI está funcionando correctamente."
            ),
            "info",
        )
        self.append_log(QCoreApplication.translate("ConsoleView", "Stub ejecutado"), "ok")

    @Slot()
    def _blink(self) -> None:
        """Blink if things may move, or take the cursor out."""
        if motion.animated():
            self.cursor_timer.start()
            return
        self.cursor_timer.stop()
        if self.cursor_visible:
            self._toggle_cursor()

    @Slot()
    def _toggle_cursor(self) -> None:
        cursor = self.textCursor()
        cursor.movePosition(cursor.MoveOperation.End)

        if self.cursor_visible:
            cursor.select(cursor.SelectionType.LineUnderCursor)
            if cursor.selectedText().endswith("▍"):
                cursor.deletePreviousChar()
            self.cursor_visible = False
        else:
            fmt = QTextCharFormat()
            fmt.setForeground(QBrush(self.pal.accent))
            cursor.insertText("▍", fmt)
            self.cursor_visible = True

    @Slot()
    def _toggle_search(self) -> None:
        # Show the search bar and focus it, or hide it.
        if self.search_bar.isVisible():
            self._close_search()
            return
        self.search_bar.show()
        self.search_bar.setFocus()
        self.search_bar.selectAll()

    @Slot()
    def _close_search(self) -> None:
        # Hide the search bar and give the focus back to the log.
        self.search_bar.hide()
        self.setFocus()

    @Slot(str)
    def _find_typed(self, text: str) -> None:
        # Search again from where the current match starts, so the
        # match grows with each letter.
        cursor = self.textCursor()
        cursor.setPosition(cursor.selectionStart())
        self.setTextCursor(cursor)
        self._find(text, backward=False)

    @Slot()
    def _find_next(self) -> None:
        # Go to the next match.
        self._find(self.search_bar.text(), backward=False)

    @Slot()
    def _find_previous(self) -> None:
        # Go to the previous match.
        self._find(self.search_bar.text(), backward=True)

    def _find(self, text: str, *, backward: bool) -> None:
        """Select the next match of `text`, wrapping around the log."""
        flags = QTextDocument.FindFlag.FindBackward if backward else QTextDocument.FindFlag(0)
        found = not text or self.find(text, flags)
        if not found:
            cursor = self.textCursor()
            cursor.movePosition(
                QTextCursor.MoveOperation.End if backward else QTextCursor.MoveOperation.Start
            )
            self.setTextCursor(cursor)
            found = self.find(text, flags)
        if self._missing == (not found):
            return
        self._missing = not found
        # The red says it to the eye; the description, to assistive
        # technology.
        self.search_bar.setAccessibleDescription(
            "" if found else QCoreApplication.translate("ConsoleView", "Sin resultados")
        )
        self._restyle()

    @override
    def contextMenuEvent(self, event: QContextMenuEvent) -> None:
        menu = QMenu(self)
        copy_action = QAction(QCoreApplication.translate("ConsoleView", "Copy"), self)
        copy_action.triggered.connect(self.copy)
        select_all_action = QAction(QCoreApplication.translate("ConsoleView", "Select All"), self)
        select_all_action.triggered.connect(self.selectAll)
        clear_action = QAction(QCoreApplication.translate("ConsoleView", "Clear"), self)
        clear_action.triggered.connect(self.clear_console)

        menu.addAction(copy_action)
        menu.addAction(select_all_action)
        menu.addSeparator()
        menu.addAction(clear_action)

        menu.exec(event.globalPos())
