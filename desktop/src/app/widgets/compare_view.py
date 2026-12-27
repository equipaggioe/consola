"""Two sections of canone, side by side."""

from __future__ import annotations

from collections.abc import Callable
from functools import partial

from PySide6.QtCore import QCoreApplication, Qt, QUrl, Signal, Slot
from PySide6.QtWidgets import (
    QComboBox,
    QFrame,
    QHBoxLayout,
    QLabel,
    QPushButton,
    QStyledItemDelegate,
    QVBoxLayout,
    QWidget,
)

from app import theme
from app.models.conventions_model import section_name
from app.services import conventions
from app.services.conventions import Convention, Library, Section
from app.services.overlaps import Overlaps
from app.services.palettes import NEUTRAL, Palette
from app.theme import Fonts, Metrics, Spacing
from app.widgets.link_browser import LinkBrowser
from app.widgets.splitter import Splitter

# Before a convention that is like one of the other side.
_LIKE = "≈"


class CompareView(QWidget):
    """A section at each side, each with its page and its name.

    The other side opens on what is most like it, or on the same section
    of another page: where two pages may disagree. What looks repeated
    goes with «≈».
    """

    # Back to the reader, and a link that leads out of both sides.
    closed = Signal()
    followed = Signal(str, str)

    def __init__(self, parent: QWidget | None = None) -> None:
        """Build both sides, still empty."""
        super().__init__(parent)
        self.setFont(theme.font(Fonts.SIZE_SM))
        self.pal = NEUTRAL
        self._library: Library | None = None
        self._overlaps: Overlaps | None = None
        column = QVBoxLayout(self)
        column.setContentsMargins(0, 0, 0, 0)
        column.setSpacing(0)
        self._head = QFrame()
        head = QHBoxLayout(self._head)
        head.setContentsMargins(Spacing.MD, 6, Spacing.MD, 6)
        self.back_btn = QPushButton(QCoreApplication.translate("CompareView", "‹ Volver a leer"))
        self.back_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        self.back_btn.setFixedHeight(Metrics.TARGET)
        self.back_btn.setProperty(theme.CHIP_BUTTON, True)
        self.back_btn.setFont(theme.font(Fonts.SIZE_XS))
        self.back_btn.clicked.connect(self.closed)
        self.hint = QLabel()
        self.hint.setFont(theme.font(Fonts.SIZE_XS))
        head.addWidget(self.back_btn)
        head.addWidget(self.hint)
        head.addStretch(1)
        column.addWidget(self._head)

        self._split = Splitter(
            Qt.Orientation.Horizontal,
            QCoreApplication.translate("CompareView", "Ancho de la primera sección"),
        )
        self._split.setChildrenCollapsible(False)
        self._split.setHandleWidth(1)
        self.pages: list[QComboBox] = []
        self.sections: list[QComboBox] = []
        self.texts: list[LinkBrowser] = []
        names = (
            QCoreApplication.translate("CompareView", "Primera"),
            QCoreApplication.translate("CompareView", "Segunda"),
        )
        for side, name in enumerate(names):
            self._split.addWidget(self._build_side(side, name))
        self._split.setSizes([500, 500])
        column.addWidget(self._split, 1)
        self._restyle()

    def _build_side(self, side: int, name: str) -> QWidget:
        box = QWidget()
        column = QVBoxLayout(box)
        column.setContentsMargins(Spacing.SM, Spacing.SM, Spacing.SM, 0)
        column.setSpacing(6)
        row = QHBoxLayout()
        row.setSpacing(6)
        page = self._list(
            QCoreApplication.translate("CompareView", "{0}: página").format(name),
            lambda: self._on_page(side),
        )
        section = self._list(
            QCoreApplication.translate("CompareView", "{0}: sección").format(name), self._show
        )
        row.addWidget(page, 1)
        row.addWidget(section, 1)
        text = LinkBrowser(name, Fonts.SIZE_SM)
        text.anchorClicked.connect(partial(self._follow, side))
        self.pages.append(page)
        self.sections.append(section)
        self.texts.append(text)
        column.addLayout(row)
        column.addWidget(text, 1)
        return box

    def _list(self, name: str, slot: Callable[[], None]) -> QComboBox:
        combo = QComboBox()
        combo.setAccessibleName(name)
        combo.setToolTip(name)
        combo.setFixedHeight(Metrics.FIELD)
        combo.setMaxVisibleItems(18)
        combo.setSizeAdjustPolicy(QComboBox.SizeAdjustPolicy.AdjustToMinimumContentsLengthWithIcon)
        combo.setMinimumContentsLength(7)
        combo.setItemDelegate(QStyledItemDelegate(combo))
        combo.activated.connect(slot)
        return combo

    # --- color ---
    def set_palette(self, pal: Palette) -> None:
        """Repaint with the palette of the repo."""
        self.pal = pal
        self._restyle()

    def _restyle(self) -> None:
        theme.TOOL_BAR.on(self.pal).band(self._head, "bottom")
        theme.HINT.on(self.pal).dress(self.hint)
        theme.CHIP.on(self.pal).dress(self.back_btn, fill=False)
        for text in self.texts:
            text.setPalette(theme.CANVAS.on(self.pal).palette())
        for combo in (*self.pages, *self.sections):
            theme.FIELD.on(self.pal).dress(combo, fill=False)

    # --- what it shows ---
    def set_library(self, library: Library, overlaps: Overlaps) -> None:
        """Take the pages, and stay in the same sections if it can."""
        kept = [(self.pages[s].currentData(), self.sections[s].currentData()) for s in (0, 1)]
        self._library, self._overlaps = library, overlaps
        for side, (name, title) in enumerate(kept):
            self.pages[side].clear()
            for page in library.pages:
                self.pages[side].addItem(page.title, page.name)
            self._choose(side, name or library.pages[0].name, title or "")
        self._show()

    def compare(self, item: Convention, other: Convention | None = None) -> None:
        """Put the section of one beside that of the other.

        Without another, the one of what it is most like, or the same
        section of the next page that has it.
        """
        assert self._library is not None
        assert self._overlaps is not None
        self._choose(0, item.page, item.section)
        like = [other] if other is not None else self._overlaps.of(item)
        names = [
            page.name for page in self._library.pages if self._section(page.name, item.section)
        ]
        after = names.index(item.page) + 1 if item.page in names else 0
        same = [name for name in names[after:] + names[:after] if name != item.page]
        if like:
            self._choose(1, like[0].page, like[0].section)
        elif same and item.section:
            self._choose(1, same[0], item.section)
        self._show()

    def _section(self, page: str, title: str) -> Section | None:
        assert self._library is not None
        found = next((p for p in self._library.pages if p.name == page), None)
        return next((s for s in found.sections if s.title == title), None) if found else None

    def _choose(self, side: int, page: str, title: str) -> None:
        """Set a side; a section that is not there leaves the first."""
        self.pages[side].setCurrentIndex(max(0, self.pages[side].findData(page)))
        self._fill_sections(side)
        self.sections[side].setCurrentIndex(max(0, self.sections[side].findData(title)))

    def _fill_sections(self, side: int) -> None:
        assert self._library is not None
        combo = self.sections[side]
        combo.clear()
        name = self.pages[side].currentData()
        for section in next(p for p in self._library.pages if p.name == name).sections:
            combo.addItem(section_name(section.title), section.title)

    def _on_page(self, side: int) -> None:
        """Change the page, and stay in the section if it has it."""
        self._choose(side, self.pages[side].currentData(), self.sections[side].currentData())
        self._show()

    def _place(self, side: int) -> tuple[str, str]:
        return self.pages[side].currentData(), self.sections[side].currentData()

    @Slot()
    def _show(self) -> None:
        """Write both sections, with what each has like the other."""
        assert self._overlaps is not None
        count = 0
        for side, text in enumerate(self.texts):
            section, there = self._section(*self._place(side)), self._place(1 - side)
            assert section is not None
            written = []
            for item in section.conventions:
                like = any((o.page, o.section) == there for o in self._overlaps.of(item))
                count += like and side == 0
                written.append(self._with_mark(item) if like else item.text)
            text.setMarkdown(self._join(section.conventions, written))
        self.hint.setText(
            QCoreApplication.translate(
                "CompareView", "{0} de la primera se parecen a la segunda ({1})"
            ).format(self.locale().toString(count), _LIKE)
            if count
            else QCoreApplication.translate("CompareView", "Nada parece repetido entre las dos")
        )

    def _with_mark(self, item: Convention) -> str:
        # After the dash or the number, which open the list.
        head, _, rest = item.text.partition(" ")
        listed = item.kind in (conventions.BULLET, conventions.NUMBERED)
        if listed:
            return f"{head} **{_LIKE}** {rest}"
        return f"**{_LIKE}**\n\n{item.text}" if "\n" in item.text else f"**{_LIKE}** {item.text}"

    def _join(self, items: list[Convention], texts: list[str]) -> str:
        """Join them as in the page: the ones of a list, together."""
        out = ""
        heading = items[0].section if items else ""
        listed = False
        for item, text in zip(items, texts, strict=True):
            in_list = item.kind in (conventions.BULLET, conventions.NUMBERED)
            if item.heading not in (heading, item.section):
                out += f"\n\n### {item.heading}"
                listed = False
            heading = item.heading
            out += ("\n" if in_list and listed else "\n\n") + text
            listed = in_list
        return out.strip()

    def _follow(self, side: int, url: QUrl) -> None:
        self.followed.emit(self.pages[side].currentData(), url.toString())
