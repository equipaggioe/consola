"""The journal of a VPS: the section «Registro», below the console.

Its filters go in the header of its section (`widgets/tab_view.py`):
the service, the level and the period ask the VPS again, through
`JournalFeed`, because an older error may not be among the lines already
here; the text filters what is here at once.
"""

from __future__ import annotations

from typing import override

from PySide6.QtCore import QCoreApplication, Signal, Slot
from PySide6.QtGui import QTextCursor
from PySide6.QtWidgets import QComboBox, QLineEdit, QPushButton, QStyledItemDelegate, QWidget

from app import theme
from app.services import vps
from app.services.journal import LEVELS, LIMIT, PERIODS, JournalFeed, Line, with_query
from app.services.palettes import Palette
from app.theme import Fonts, Metrics
from app.widgets.console_view import ConsoleView

# How many lines the section keeps, following: the oldest ones go.
KEPT = 5000


def _text(line: Line) -> str:
    """Return a line's text, after its service if it says one."""
    return f"{line.service}: {line.text}" if line.service else line.text


class JournalView(ConsoleView):
    """The lines of the journal, and the fields that filter them.

    It is a console that writes many lines at once, each with its own
    date and service, and that stays where one is reading: it follows
    the end only while the end shows.
    """

    # What the header sums up: the text, its tooltip and whether it
    # warns.
    said = Signal(str, str, bool)

    def __init__(self, parent: QWidget | None = None) -> None:
        """Build the view and its fields, with no feed yet."""
        super().__init__(parent)
        self.setAccessibleName(QCoreApplication.translate("JournalView", "Registro"))
        # The console's cursor says that a program may still write; here
        # the button says it.
        self.cursor_timer.stop()
        self.document().setMaximumBlockCount(KEPT)
        self._feed: JournalFeed | None = None
        self._live = False

        self.service = self._list(QCoreApplication.translate("JournalView", "Servicio"))
        self.level = self._list(QCoreApplication.translate("JournalView", "Nivel"))
        self.period = self._list(QCoreApplication.translate("JournalView", "Período"))
        self.queries = (self.service, self.level, self.period)
        for combo, texts in ((self.level, LEVELS), (self.period, PERIODS)):
            for value, text in texts.items():
                combo.addItem(QCoreApplication.translate("journal", text), value)
        for combo in self.queries:
            combo.activated.connect(self._ask)

        self.needle = QLineEdit()
        self.needle.setPlaceholderText(QCoreApplication.translate("JournalView", "Filtrar texto…"))
        self.needle.setAccessibleName(
            QCoreApplication.translate("JournalView", "Filtrar el registro por texto")
        )
        self.needle.setClearButtonEnabled(True)
        self.needle.setFixedHeight(Metrics.FIELD)
        self.needle.setMinimumWidth(64)
        self.needle.setMaximumWidth(180)
        self.needle.setFont(theme.font(Fonts.SIZE_XS))
        self.needle.textChanged.connect(self._rebuild)

        self.follow_btn = QPushButton()
        self.follow_btn.setFixedHeight(Metrics.TARGET)
        self.follow_btn.setProperty(theme.CHIP_BUTTON, True)
        self.follow_btn.setFont(theme.font(Fonts.SIZE_XS))
        self.follow_btn.clicked.connect(self._toggle_follow)
        self._on_following(False)
        self._enable(False)
        self._dress_fields()

    def _list(self, name: str) -> QComboBox:
        """Return a closed list of the header."""
        combo = QComboBox()
        combo.setAccessibleName(name)
        combo.setToolTip(name)
        combo.setFixedHeight(Metrics.FIELD)
        combo.setMaxVisibleItems(18)
        combo.setSizeAdjustPolicy(QComboBox.SizeAdjustPolicy.AdjustToMinimumContentsLengthWithIcon)
        combo.setMinimumContentsLength(9)
        # Less than it asks for: the header does not hold the column
        # wider than the console's own.
        combo.setMinimumWidth(64)
        combo.setItemDelegate(QStyledItemDelegate(combo))
        combo.setFont(theme.font(Fonts.SIZE_XS))
        return combo

    # --- the task ---
    def read_from(self, feed: JournalFeed) -> None:
        """Show what this feed reads, from its first query on."""
        self._feed = feed
        labels = vps.service_labels(feed.services)
        self.service.clear()
        for value in feed.services:
            self.service.addItem(labels.get(value, value), value)
        query = feed.query
        for combo, value in zip(
            self.queries, (query.service, query.level, query.period), strict=True
        ):
            combo.setCurrentIndex(combo.findData(value))
        feed.started.connect(self._on_started)
        feed.received.connect(self._on_received)
        feed.loaded.connect(self._on_loaded)
        feed.following.connect(self._on_following)
        feed.ended.connect(self._on_ended)
        self._enable(True)

    @Slot()
    def _ask(self) -> None:
        """Ask the VPS what the closed lists say."""
        if self._feed is None:
            return
        query = with_query(
            self._feed.query,
            service=self.service.currentData(),
            level=self.level.currentData(),
            period=self.period.currentData(),
        )
        if query != self._feed.query:
            self._feed.ask(query)

    @Slot()
    def _toggle_follow(self) -> None:
        if self._feed is not None:
            self._feed.set_follow(not self._live)

    @Slot(bool)
    def _on_started(self, fresh: bool) -> None:
        if fresh:
            self.clear_console()
            self.said.emit(QCoreApplication.translate("JournalView", "Leyendo…"), "", False)

    @Slot(object)
    def _on_received(self, lines: list[Line]) -> None:
        """Add the lines, and forget the oldest ones past `KEPT`."""
        new = [(self._stamp(x.when), x.level, _text(x)) for x in lines]
        self._entries += new
        del self._entries[:-KEPT]
        self._add(new)

    @Slot(int)
    def _on_loaded(self, count: int) -> None:
        """Say when there were more lines than those shown, or none."""
        locale = self.locale()
        if count > LIMIT:
            shown = locale.toString(LIMIT)
            everything = self._feed is not None and self._feed.query.level == "all"
            self.said.emit(
                QCoreApplication.translate("JournalView", "Últimas {0}").format(shown)
                if everything
                else QCoreApplication.translate("JournalView", "{0} de {1}").format(
                    shown, locale.toString(count)
                ),
                QCoreApplication.translate(
                    "JournalView",
                    "Se muestran las líneas más nuevas. Para ver las demás, elige un servicio, "
                    "un nivel o un período menor.",
                ),
                True,
            )
        elif not self._entries:
            self.said.emit(QCoreApplication.translate("JournalView", "Sin líneas"), "", False)
        else:
            self.said.emit("", "", False)

    @Slot(bool)
    def _on_following(self, live: bool) -> None:
        self._live = live
        if live:
            text = QCoreApplication.translate("JournalView", "Pausar")
            tip = QCoreApplication.translate("JournalView", "Dejar de seguir el registro")
        else:
            text = QCoreApplication.translate("JournalView", "Seguir")
            tip = QCoreApplication.translate(
                "JournalView", "Seguir en vivo desde la última línea leída"
            )
        self.follow_btn.setText(text)
        self.follow_btn.setToolTip(tip)

    @Slot()
    def _on_ended(self) -> None:
        # A run that ended after another one started is not this one.
        if self.sender() is self._feed:
            self._on_following(False)
            self._enable(False)

    def _enable(self, value: bool) -> None:
        """Enable the fields that need the task, or disable them."""
        for field in (*self.queries, self.follow_btn):
            field.setEnabled(value)

    # --- the lines ---
    def _matches(self, entry: tuple[str, str, str]) -> bool:
        return self.needle.text().casefold() in entry[2].casefold()

    def _add(self, entries: list[tuple[str, str, str]]) -> None:
        """Write the lines that match, without moving who is reading."""
        bar = self.verticalScrollBar()
        at_end = bar.value() == bar.maximum()
        cursor = QTextCursor(self.document())
        cursor.movePosition(QTextCursor.MoveOperation.End)
        cursor.beginEditBlock()
        for entry in entries:
            if self._matches(entry):
                self._insert(cursor, *entry)
        cursor.endEditBlock()
        if at_end:
            bar.setValue(bar.maximum())

    @Slot()
    def _rebuild(self) -> None:
        """Show again what is here, with the text just typed."""
        self.clear()
        self._add(self._entries)
        self.verticalScrollBar().setValue(self.verticalScrollBar().maximum())

    # --- color ---
    @override
    def set_palette(self, pal: Palette) -> None:
        super().set_palette(pal)
        self._dress_fields()

    def _dress_fields(self) -> None:
        for field in (*self.queries, self.needle):
            theme.FIELD.on(self.pal).dress(field, fill=False)
        theme.CHIP.on(self.pal).dress(self.follow_btn, fill=False)
