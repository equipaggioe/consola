"""The style, the palette, the sizes and the parts of the app.

The colors come from `colors.py`, generated from `brand/tokens/`.
"""

from __future__ import annotations

from dataclasses import dataclass, fields
from enum import Enum
from typing import TYPE_CHECKING, cast, override

from PySide6.QtCore import QPointF, QRect, QRectF, QSize, Qt
from PySide6.QtGui import QColor, QFont, QIcon, QPainter, QPalette, QPen, QPixmap
from PySide6.QtWidgets import (
    QAbstractScrollArea,
    QApplication,
    QFrame,
    QProxyStyle,
    QPushButton,
    QStyle,
    QStyleHintReturn,
    QStyleOption,
    QStyleOptionButton,
    QStyleOptionComboBox,
    QStyleOptionComplex,
    QStyleOptionFrame,
    QStyleOptionMenuItem,
    QStyleOptionSlider,
    QStyleOptionTab,
    QToolTip,
    QWidget,
)

from app.colors import INITIAL, palette

if TYPE_CHECKING:
    # Only for the annotations: `services/palettes.py` imports this
    # module.
    from app.services.palettes import Palette

# The scheme of the theme without a repo. What is the same in every
# theme, the surfaces, the text and the states, is read from it.
SCHEME = INITIAL.dark

# The dynamic properties that `Style` reads from a widget: the sides of
# a frame it draws, and the colors of a button that the part does not
# give.
EDGES = "edges"
VARIANT = "variant"
# A glyph button whose text changes color under the cursor (`glyph`).
HOVER_INK = "hoverInk"
# A button that reads as text or as a glyph, and shows that it is
# pressed with its own ink (`button`): under the cursor it may not
# change at all.
PRESS_INK = "pressInk"
# A button whose part has an outline (`Paint.dress`).
OUTLINED = "outlined"
# A chip of a header, with `Metrics.CHIP_PADDING` at its sides.
CHIP_BUTTON = "chip"
# A scroll area with no frame that shows the focus of the keyboard
# (`focus_frame`).
FOCUS_FRAME = "focusFrame"
# A table whose cells and column titles keep that many pixels between
# their text and their edges (the explorer's tables).
CELL_MARGIN = "cellMargin"

# The values of the property "variant" of a button.
VARIANTS = ("primary", "danger")


def variant_colors(variant: str, colors: QPalette) -> tuple[QColor, QColor]:
    """Return the fill and the text of a button with a variant.

    `primary` is the accent of its theme, and `danger`, the error.
    """
    if variant == "primary":
        return (
            colors.color(QPalette.ColorRole.Accent),
            colors.color(QPalette.ColorRole.HighlightedText),
        )
    return QColor.fromString(SCHEME["error"]), QColor.fromString(SCHEME["on_error"])


# The opacities of the state layers of Material.
HOVER = 0.08
DISABLED = 0.38
# Not Material's 0.10: on the status bar it did not show.
PRESSED = 0.24


def blend(over: str, base: str, opacity: float) -> str:
    """Return `over` laid on `base` at that opacity, as #rrggbb.

    It is how Material paints a state layer: the color of the content,
    faint, on its container.
    """
    mixed = (
        round(int(over[i : i + 2], 16) * opacity + int(base[i : i + 2], 16) * (1 - opacity))
        for i in (1, 3, 5)
    )
    return "#" + "".join(f"{channel:02x}" for channel in mixed)


class Colors:
    """The roles that are the same in every theme, by their names.

    For what a part does not paint: a text that changes color with its
    state, a line of rich text, a LED. What changes with the theme comes
    from the palette of the widget.
    """

    ON_PRIMARY = SCHEME["on_primary"]
    PRIMARY = SCHEME["primary"]
    ON_SURFACE = SCHEME["on_surface"]
    ON_SURFACE_VARIANT = SCHEME["on_surface_variant"]
    OUTLINE = SCHEME["outline"]
    TERTIARY = SCHEME["tertiary"]
    SUCCESS = SCHEME["success"]
    WARNING = SCHEME["warning"]
    ERROR = SCHEME["error"]
    ON_ERROR = SCHEME["on_error"]


class Fonts:
    """The font families and sizes."""

    FAMILY = '"Inter", "Segoe UI", "Helvetica Neue", sans-serif'
    MONO = '"Cascadia Code", "Fira Code", "Consolas", monospace'
    SIZE_XS = 12
    SIZE_SM = 13
    SIZE_BASE = 15
    SIZE_LG = 17
    SIZE_XL = 21
    SIZE_XXL = 30
    SIZE_MONO = 15
    SIZE_HERO = 54
    # The space between the letters of a caption, in pixels.
    CAPTION_SPACING = 1.2
    # And of the title of the window without repos.
    TITLE_SPACING = 6
    # And of the name of a repo on its welcome.
    REPO_SPACING = 8


class Spacing:
    """The spacing steps."""

    XS = 4
    SM = 8
    MD = 12
    LG = 16
    XL = 24
    XXL = 32


class Radius:
    """The corner radii."""

    SM = 4
    MD = 8
    LG = 12
    XL = 16


def tint(hex_color: str, alpha: float) -> str:
    """Return a #rrggbb at that opacity, as #aarrggbb, for halos."""
    return f"#{round(alpha * 255):02x}{hex_color[1:]}"


def mono(font: QFont) -> QFont:
    """Return `font` with the theme's fixed-width family (`Fonts.MONO`).

    All the families go, in order, with the kind as the last word: on a
    machine that has none of them, such as a Linux without Cascadia or
    Consolas, Qt picks another fixed-width font instead of falling back
    to the default proportional one.
    """
    families = [f.strip().strip('"') for f in Fonts.MONO.split(",")]
    font.setFamilies([f for f in families if f != "monospace"])
    font.setStyleHint(QFont.StyleHint.Monospace)
    return font


class Metrics:
    """The sizes that `Style` gives Fusion."""

    SCROLL_BAR = 8
    SCROLL_HANDLE_MIN = 24
    # A splitter is a line, but what one grabs measures `TARGET`.
    SPLITTER = 24
    CHECK_BOX = 15
    CHECK_SPACING = 9
    TOOL_TIP_MARGIN = Spacing.SM
    MENU_ITEM = 24
    BUTTON_PADDING = 12
    # A chip shares a header with the endpoint and the filters.
    CHIP_PADDING = 8
    # The smallest side of a button with text, WCAG 2.5.8.
    TARGET = 24
    # A splitter's grip across its line (ADR-0230 of canone).
    GRIP = 5
    # The width of the focus of the keyboard.
    FOCUS = 2
    # What a grip or a splitter moves with each arrow key.
    KEY_STEP = 16
    FIELD = 24
    # From the left border of a field to its text, and from its text to
    # the right border: a QLineEdit, a closed or searchable list, a text
    # of several lines, with text or with its watermark.
    FIELD_PADDING = Spacing.SM
    # What Qt puts by itself before the text of a QLineEdit, and Fusion
    # before the text of a closed list: `FIELD_PADDING` counts them.
    LINE_EDIT_INSET = 2
    CLOSED_LIST_INSET = 1
    # The field inside a searchable list has no frame and adds none.
    SEARCH_LIST_INSET = 0
    # The width of the chevron of a closed list.
    CHEVRON = 10
    # The side and the top padding of the menu bar, and of each title.
    MENU_BAR = (2, 3)
    MENU_BAR_ITEM = (13, 5)
    # The side of the icon of a field, such as its clear button: Qt
    # makes the button 6 px wider and 2 px taller, `TARGET` high.
    FIELD_ICON = TARGET - 2


class Style(QProxyStyle):
    """Fusion, with frames, check boxes and scroll bars that show.

    Fusion darkens the window color for its frames and grooves, and on a
    dark window they do not show.
    """

    def __init__(self) -> None:
        """Wrap Fusion."""
        super().__init__("Fusion")

    @override
    def drawPrimitive(
        self,
        element: QStyle.PrimitiveElement,
        option: QStyleOption,
        painter: QPainter,
        widget: QWidget | None = None,
    ) -> None:
        """Draw frames in the outline and check boxes in the palette."""
        if (
            element == QStyle.PrimitiveElement.PE_Frame
            and widget is not None
            and widget.property(FOCUS_FRAME)
        ):
            # Only for who moves with the keyboard, as a button's: a
            # click in the console to select text drew a box around it.
            if has(option, QStyle.StateFlag.State_HasFocus) and has(
                option, QStyle.StateFlag.State_KeyboardFocusChange
            ):
                colors = cast(QPalette, option.palette)
                ring(
                    painter,
                    QRectF(cast(QRect, option.rect)),
                    colors.color(QPalette.ColorRole.Highlight),
                )
            return
        if element == QStyle.PrimitiveElement.PE_Frame and widget is not None:
            sides = widget.property(EDGES)
            if sides:
                edges(option, painter, str(sides))
                return
        if element in (
            QStyle.PrimitiveElement.PE_FrameLineEdit,
            QStyle.PrimitiveElement.PE_Frame,
            QStyle.PrimitiveElement.PE_FrameMenu,
        ):
            frame(option, painter)
            return
        if element == QStyle.PrimitiveElement.PE_PanelButtonCommand:
            button(option, painter, widget)
            return
        if element == QStyle.PrimitiveElement.PE_IndicatorCheckBox:
            check_box(option, painter)
            return
        if element in (
            QStyle.PrimitiveElement.PE_FrameTabWidget,
            QStyle.PrimitiveElement.PE_FrameTabBarBase,
        ):
            return
        if element == QStyle.PrimitiveElement.PE_PanelMenu:
            menu_panel(option, painter)
            return
        super().drawPrimitive(element, option, painter, widget)

    @override
    def drawComplexControl(
        self,
        control: QStyle.ComplexControl,
        option: QStyleOptionComplex,
        painter: QPainter,
        widget: QWidget | None = None,
    ) -> None:
        """Draw a thin scroll bar, and frame a spin or a combo box."""
        if control == QStyle.ComplexControl.CC_ScrollBar and isinstance(
            option, QStyleOptionSlider
        ):
            scroll_bar(self, option, painter, widget)
            return
        if control == QStyle.ComplexControl.CC_ComboBox:
            combo_box(self, option, painter, widget)
            return
        super().drawComplexControl(control, option, painter, widget)
        if control == QStyle.ComplexControl.CC_SpinBox:
            frame(option, painter)

    @override
    def drawControl(
        self,
        element: QStyle.ControlElement,
        option: QStyleOption,
        painter: QPainter,
        widget: QWidget | None = None,
    ) -> None:
        """Draw splitters, menu separators and the hovered menu item.

        A splitter and a separator are a line in the outline variant,
        and the item under the cursor a state layer.
        """
        colors = cast(QPalette, option.palette)
        variant = str(widget.property(VARIANT)) if widget is not None else ""
        if isinstance(option, QStyleOptionButton) and variant in VARIANTS:
            option = QStyleOptionButton(option)
            fill, text = variant_colors(variant, colors)
            shown = QPalette(colors)
            for role in (QPalette.ColorRole.Button, QPalette.ColorRole.Midlight):
                shown.setColor(role, fill)
            shown.setColor(QPalette.ColorGroup.Active, QPalette.ColorRole.ButtonText, text)
            shown.setColor(QPalette.ColorGroup.Inactive, QPalette.ColorRole.ButtonText, text)
            option.palette = shown  # pyrefly: ignore[bad-assignment]
        elif (
            isinstance(option, QStyleOptionButton)
            and widget is not None
            and widget.property(HOVER_INK)
            and has(option, QStyle.StateFlag.State_MouseOver)
            and has(option, QStyle.StateFlag.State_Enabled)
        ):
            # A glyph that turns BrightText under the cursor.
            option = QStyleOptionButton(option)
            shown = QPalette(colors)
            shown.setColor(
                QPalette.ColorRole.ButtonText, colors.color(QPalette.ColorRole.BrightText)
            )
            option.palette = shown  # pyrefly: ignore[bad-assignment]
        if element == QStyle.ControlElement.CE_Splitter:
            # A line in the middle of what one grabs, in the outline: it
            # is what shows of the handle (WCAG 1.4.11).
            rect = cast(QRect, option.rect)
            if rect.width() > rect.height():
                line = QRect(rect.left(), rect.center().y(), rect.width(), 1)
            else:
                line = QRect(rect.center().x(), rect.top(), 1, rect.height())
            painter.fillRect(line, colors.color(QPalette.ColorRole.Dark))
            return
        if element == QStyle.ControlElement.CE_HeaderSection:
            header_section(option, painter)
            return
        if element == QStyle.ControlElement.CE_TabBarTabShape:
            if has(option, QStyle.StateFlag.State_Selected):
                rect = cast(QRect, option.rect)
                underline = QRect(rect.left(), rect.bottom() - 1, rect.width(), 2)
                painter.fillRect(underline, colors.color(QPalette.ColorRole.Accent))
            return
        if (
            element == QStyle.ControlElement.CE_TabBarTabLabel
            and isinstance(option, QStyleOptionTab)
            and not has(option, QStyle.StateFlag.State_Selected)
        ):
            # A tab that is not open says its name in the hint's color.
            option = QStyleOptionTab(option)
            shown = QPalette(colors)
            shown.setColor(
                QPalette.ColorRole.WindowText, colors.color(QPalette.ColorRole.PlaceholderText)
            )
            option.palette = shown  # pyrefly: ignore[bad-assignment]
        if element == QStyle.ControlElement.CE_MenuBarEmptyArea:
            painter.fillRect(cast(QRect, option.rect), colors.color(QPalette.ColorRole.Window))
            return
        if element == QStyle.ControlElement.CE_MenuBarItem and isinstance(
            option, QStyleOptionMenuItem
        ):
            menu_bar_item(self, option, painter)
            return
        if element == QStyle.ControlElement.CE_MenuItem and isinstance(
            option, QStyleOptionMenuItem
        ):
            shown = menu_item(option, painter)
            if shown is None:
                return
            option = shown
        super().drawControl(element, option, painter, widget)

    @override
    def sizeFromContents(
        self,
        kind: QStyle.ContentsType,
        option: QStyleOption,
        size: QSize,
        widget: QWidget | None = None,
    ) -> QSize:
        """Give menu items and fields a height, buttons a padding."""
        found = self.baseStyle().sizeFromContents(kind, option, size, widget)
        if kind == QStyle.ContentsType.CT_PushButton:
            chip = widget is not None and bool(widget.property(CHIP_BUTTON))
            padding = Metrics.CHIP_PADDING if chip else Metrics.BUTTON_PADDING
            found.setWidth(size.width() + 2 * padding)
            found.setHeight(max(found.height(), Metrics.TARGET))
        if kind == QStyle.ContentsType.CT_MenuBarItem:
            return QSize(
                size.width() + 2 * Metrics.MENU_BAR_ITEM[0],
                size.height() + 2 * Metrics.MENU_BAR_ITEM[1],
            )
        if kind == QStyle.ContentsType.CT_CheckBox:
            found.setHeight(max(found.height(), Metrics.TARGET))
        if kind in (QStyle.ContentsType.CT_LineEdit, QStyle.ContentsType.CT_ComboBox):
            found.setHeight(max(found.height(), Metrics.FIELD))
        if (
            kind == QStyle.ContentsType.CT_MenuItem
            and isinstance(option, QStyleOptionMenuItem)
            and option.menuItemType != QStyleOptionMenuItem.MenuItemType.Separator
        ):
            found.setHeight(max(found.height(), Metrics.MENU_ITEM))
        return found

    @override
    def subControlRect(
        self,
        control: QStyle.ComplexControl,
        option: QStyleOptionComplex,
        sub: QStyle.SubControl,
        widget: QWidget | None = None,
    ) -> QRect:
        """Lay out a scroll bar with no arrows, and a list's text."""
        if control == QStyle.ComplexControl.CC_ScrollBar and isinstance(
            option, QStyleOptionSlider
        ):
            return scroll_part(option, sub)
        found = self.baseStyle().subControlRect(control, option, sub, widget)
        if (
            control == QStyle.ComplexControl.CC_ComboBox
            and sub == QStyle.SubControl.SC_ComboBoxEditField
        ):
            # The text of a closed list, and that of the field of a
            # searchable one, start `FIELD_PADDING` in, as in a field.
            editable = isinstance(option, QStyleOptionComboBox) and option.editable
            inset = Metrics.SEARCH_LIST_INSET if editable else Metrics.CLOSED_LIST_INSET
            found.setLeft(cast(QRect, option.rect).left() + Metrics.FIELD_PADDING - inset)
        return found

    @override
    def subElementRect(
        self, element: QStyle.SubElement, option: QStyleOption, widget: QWidget | None = None
    ) -> QRect:
        """Start a framed QLineEdit's text `FIELD_PADDING` in.

        Fusion leaves 4 px. One without a frame, such as the field of a
        searchable list, is already placed by its list.
        """
        found = self.baseStyle().subElementRect(element, option, widget)
        if (
            element == QStyle.SubElement.SE_LineEditContents
            and isinstance(option, QStyleOptionFrame)
            and cast(int, option.lineWidth) > 0
        ):
            rect = cast(QRect, option.rect)
            inset = Metrics.FIELD_PADDING - Metrics.LINE_EDIT_INSET
            found.setLeft(rect.left() + inset)
            found.setRight(rect.right() - inset)
        return found

    @override
    def pixelMetric(
        self,
        metric: QStyle.PixelMetric,
        option: QStyleOption | None = None,
        widget: QWidget | None = None,
    ) -> int:
        """Give the sizes of `Metrics`."""
        sizes = {
            QStyle.PixelMetric.PM_ScrollBarExtent: Metrics.SCROLL_BAR,
            QStyle.PixelMetric.PM_ScrollBarSliderMin: Metrics.SCROLL_HANDLE_MIN,
            QStyle.PixelMetric.PM_SplitterWidth: Metrics.SPLITTER,
            QStyle.PixelMetric.PM_IndicatorWidth: Metrics.CHECK_BOX,
            QStyle.PixelMetric.PM_IndicatorHeight: Metrics.CHECK_BOX,
            QStyle.PixelMetric.PM_CheckBoxLabelSpacing: Metrics.CHECK_SPACING,
            QStyle.PixelMetric.PM_ToolTipLabelFrameWidth: Metrics.TOOL_TIP_MARGIN,
            QStyle.PixelMetric.PM_MenuBarVMargin: Metrics.MENU_BAR[1],
            QStyle.PixelMetric.PM_MenuBarHMargin: Metrics.MENU_BAR[0],
            QStyle.PixelMetric.PM_LineEditIconSize: Metrics.FIELD_ICON,
            QStyle.PixelMetric.PM_ToolBarExtensionExtent: Metrics.TARGET,
        }
        if metric in sizes:
            return sizes[metric]
        if metric in (
            QStyle.PixelMetric.PM_FocusFrameHMargin,
            QStyle.PixelMetric.PM_HeaderMargin,
        ) and (widget is not None and widget.property(CELL_MARGIN)):
            return int(widget.property(CELL_MARGIN))
        if (
            metric == QStyle.PixelMetric.PM_DefaultFrameWidth
            and widget is not None
            and widget.property(EDGES)
        ):
            # A band draws its lines over its content.
            return 0
        if (
            metric == QStyle.PixelMetric.PM_DefaultFrameWidth
            and widget is not None
            and widget.property(FOCUS_FRAME)
        ):
            return Metrics.FOCUS
        return super().pixelMetric(metric, option, widget)

    @override
    def standardIcon(
        self,
        standardIcon: QStyle.StandardPixmap,
        option: QStyleOption | None = None,
        widget: QWidget | None = None,
    ) -> QIcon:
        """Draw the «»» of a menu bar in the text of its palette.

        Fusion's is dark and does not show on a dark band (WCAG 1.4.11).
        """
        if (
            standardIcon == QStyle.StandardPixmap.SP_ToolBarHorizontalExtensionButton
            and widget is not None
        ):
            return chevrons(widget.palette().color(QPalette.ColorRole.ButtonText))
        return super().standardIcon(standardIcon, option, widget)

    @override
    def styleHint(
        self,
        hint: QStyle.StyleHint,
        option: QStyleOption | None = None,
        widget: QWidget | None = None,
        returnData: QStyleHintReturn | None = None,
    ) -> int:
        """Draw the grid of a table in the outline variant."""
        if hint == QStyle.StyleHint.SH_Table_GridLineColor and option is not None:
            # An opaque QRgb, as the signed int that styleHint returns.
            mid = cast(QPalette, option.palette).color(QPalette.ColorRole.Mid)
            return mid.rgb() - (1 << 32)
        return super().styleHint(hint, option, widget, returnData)


def chevrons(color: QColor) -> QIcon:
    """Return «»» drawn in two strokes of `color`."""
    side, ratio = Metrics.CHEVRON + 4, 2
    pixmap = QPixmap(side * ratio, side * ratio)
    pixmap.setDevicePixelRatio(ratio)
    pixmap.fill(Qt.GlobalColor.transparent)
    painter = QPainter(pixmap)
    painter.setRenderHint(QPainter.RenderHint.Antialiasing)
    pen = QPen(color, 1.6)
    pen.setCapStyle(Qt.PenCapStyle.RoundCap)
    pen.setJoinStyle(Qt.PenJoinStyle.RoundJoin)
    painter.setPen(pen)
    middle = side / 2
    for left in (3.0, 7.5):
        painter.drawPolyline(
            [QPointF(left, middle - 3.5), QPointF(left + 3.5, middle), QPointF(left, middle + 3.5)]
        )
    painter.end()
    return QIcon(pixmap)


def folder(color: QColor) -> QIcon:
    """Return an open folder drawn in strokes of `color`."""
    side, ratio = Metrics.FIELD_ICON, 2
    pixmap = QPixmap(side * ratio, side * ratio)
    pixmap.setDevicePixelRatio(ratio)
    pixmap.fill(Qt.GlobalColor.transparent)
    painter = QPainter(pixmap)
    painter.setRenderHint(QPainter.RenderHint.Antialiasing)
    pen = QPen(color, 1.4)
    pen.setCapStyle(Qt.PenCapStyle.RoundCap)
    pen.setJoinStyle(Qt.PenJoinStyle.RoundJoin)
    painter.setPen(pen)
    # Drawn in a box of 14 by 11, centered.
    painter.translate((side - 14) / 2, (side - 11) / 2)
    back = [(1, 10), (1, 1), (5, 1), (6.5, 3), (11, 3), (11, 5)]
    front = [(1, 10), (3.5, 5), (13.5, 5), (11, 10), (1, 10)]
    for stroke in (back, front):
        painter.drawPolyline([QPointF(x, y) for x, y in stroke])
    painter.end()
    return QIcon(pixmap)


def has(option: QStyleOption, flag: QStyle.StateFlag) -> bool:
    """Return whether the state of a style option has that flag."""
    # PySide types the fields of a style option as an ellipsis.
    return bool(cast(QStyle.StateFlag, option.state) & flag)


def frame(option: QStyleOption, painter: QPainter) -> None:
    """Draw a frame in Dark, the outline, or in Highlight with focus."""
    focus = has(option, QStyle.StateFlag.State_HasFocus)
    width = 2 if focus else 1
    role = QPalette.ColorRole.Highlight if focus else QPalette.ColorRole.Dark
    inset = width / 2
    painter.save()
    painter.setRenderHint(QPainter.RenderHint.Antialiasing)
    painter.setPen(QPen(cast(QPalette, option.palette).color(role), width))
    painter.setBrush(Qt.BrushStyle.NoBrush)
    rect = QRectF(cast(QRect, option.rect)).adjusted(inset, inset, -inset, -inset)
    painter.drawRoundedRect(rect, Radius.SM, Radius.SM)
    painter.restore()


def edges(option: QStyleOption, painter: QPainter, sides: str) -> None:
    """Draw only some sides of a frame, as 1 px lines in Dark.

    `sides` names them: `top`, `bottom`, `left` and `right`.
    """
    rect = cast(QRect, option.rect)
    color = cast(QPalette, option.palette).color(QPalette.ColorRole.Dark)
    lines = {
        "top": QRect(rect.left(), rect.top(), rect.width(), 1),
        "bottom": QRect(rect.left(), rect.bottom(), rect.width(), 1),
        "left": QRect(rect.left(), rect.top(), 1, rect.height()),
        "right": QRect(rect.right(), rect.top(), 1, rect.height()),
    }
    for side in sides.split():
        painter.fillRect(lines[side], color)


def button(option: QStyleOption, painter: QPainter, widget: QWidget | None) -> None:
    """Draw a push button from its palette.

    The fill is Button, Midlight under the cursor or pressed, and the
    outline Dark, only if its part has one (`OUTLINED`). With the focus
    of the keyboard, the outline goes in 2 px of Highlight. One with
    `PRESS_INK`, pressed, is filled with its text's color, faint.
    """
    colors = cast(QPalette, option.palette)
    active = has(option, QStyle.StateFlag.State_Enabled) and (
        has(option, QStyle.StateFlag.State_MouseOver) or has(option, QStyle.StateFlag.State_Sunken)
    )
    fill = colors.color(QPalette.ColorRole.Midlight if active else QPalette.ColorRole.Button)
    if (
        widget is not None
        and widget.property(PRESS_INK)
        and has(option, QStyle.StateFlag.State_Sunken)
    ):
        # a copy of the palette's color, faint
        fill = colors.color(QPalette.ColorRole.ButtonText)
        fill.setAlphaF(PRESSED)
    focus = has(option, QStyle.StateFlag.State_HasFocus) and has(
        option, QStyle.StateFlag.State_KeyboardFocusChange
    )
    width = 2 if focus else 1
    outlined = widget is not None and bool(widget.property(OUTLINED))
    edge = colors.color(QPalette.ColorRole.Highlight if focus else QPalette.ColorRole.Dark)
    inset = width / 2
    rect = QRectF(cast(QRect, option.rect)).adjusted(inset, inset, -inset, -inset)
    painter.save()
    painter.setRenderHint(QPainter.RenderHint.Antialiasing)
    painter.setPen(QPen(edge, width) if focus or outlined else Qt.PenStyle.NoPen)
    painter.setBrush(fill)
    painter.drawRoundedRect(rect, Radius.SM + 1, Radius.SM + 1)
    painter.restore()


def check_box(option: QStyleOption, painter: QPainter) -> None:
    """Draw a check box: a field, or filled with Highlight if checked.

    The field is Light, the surface of the fields, which no part
    changes.

    With focus, its outline goes in Highlight and 2 px, like a field's.
    """
    colors = cast(QPalette, option.palette)
    checked = has(option, QStyle.StateFlag.State_On)
    focus = has(option, QStyle.StateFlag.State_HasFocus)
    if checked:
        fill = edge = colors.color(QPalette.ColorRole.Highlight)
    else:
        fill = colors.color(QPalette.ColorRole.Light)
        edge = colors.color(QPalette.ColorRole.Dark)
    if not has(option, QStyle.StateFlag.State_Enabled):
        edge = colors.color(QPalette.ColorGroup.Disabled, QPalette.ColorRole.Text)
        if checked:
            fill = edge
    if focus:
        edge = colors.color(QPalette.ColorRole.Highlight)
    width = 2 if focus else 1
    inset = width / 2
    rect = QRectF(cast(QRect, option.rect)).adjusted(inset, inset, -inset, -inset)
    painter.save()
    painter.setRenderHint(QPainter.RenderHint.Antialiasing)
    painter.setPen(QPen(edge, width))
    painter.setBrush(fill)
    painter.drawRoundedRect(rect, Radius.SM, Radius.SM)
    if checked:
        # The ink of its label. A disabled one is filled with that very
        # ink, so its mark goes in HighlightedText to show over it.
        ink = (
            QPalette.ColorRole.WindowText
            if has(option, QStyle.StateFlag.State_Enabled)
            else QPalette.ColorRole.HighlightedText
        )
        pen = QPen(colors.color(ink), 1.8)
        pen.setCapStyle(Qt.PenCapStyle.RoundCap)
        pen.setJoinStyle(Qt.PenJoinStyle.RoundJoin)
        painter.setPen(pen)
        side = rect.width()
        left, top = rect.left(), rect.top()
        painter.drawPolyline(
            [
                QPointF(left + side * 0.25, top + side * 0.52),
                QPointF(left + side * 0.43, top + side * 0.70),
                QPointF(left + side * 0.76, top + side * 0.32),
            ]
        )
    painter.restore()


def header_section(option: QStyleOption, painter: QPainter) -> None:
    """Draw a column title flat in Button, with lines in Dark.

    The lines go right and below, so the titles read as a row of cells.
    """
    colors = cast(QPalette, option.palette)
    rect = cast(QRect, option.rect)
    painter.fillRect(rect, colors.color(QPalette.ColorRole.Button))
    line = colors.color(QPalette.ColorRole.Dark)
    painter.fillRect(QRect(rect.right(), rect.top(), 1, rect.height()), line)
    painter.fillRect(QRect(rect.left(), rect.bottom(), rect.width(), 1), line)


def combo_box(
    style: QStyle, option: QStyleOptionComplex, painter: QPainter, widget: QWidget | None
) -> None:
    """Draw a closed list flat, like a field, with a chevron.

    The fill is Button, the outline Dark, or 2 px of Highlight with
    focus, and the chevron is ButtonText. Its text is drawn apart.
    """
    colors = cast(QPalette, option.palette)
    focus = has(option, QStyle.StateFlag.State_HasFocus)
    width = 2 if focus else 1
    edge = colors.color(QPalette.ColorRole.Highlight if focus else QPalette.ColorRole.Dark)
    inset = width / 2
    rect = QRectF(cast(QRect, option.rect)).adjusted(inset, inset, -inset, -inset)
    painter.save()
    painter.setRenderHint(QPainter.RenderHint.Antialiasing)
    painter.setPen(QPen(edge, width))
    painter.setBrush(colors.color(QPalette.ColorRole.Button))
    painter.drawRoundedRect(rect, Radius.SM, Radius.SM)
    arrow = QRectF(
        style.subControlRect(
            QStyle.ComplexControl.CC_ComboBox, option, QStyle.SubControl.SC_ComboBoxArrow, widget
        )
    )
    half = Metrics.CHEVRON / 2
    pen = QPen(colors.color(QPalette.ColorRole.ButtonText), 1.5)
    # The chevron's ink ends `FIELD_PADDING` from the right border, as
    # the text starts that far from the left one.
    center = arrow.center()
    center.setX(
        cast(QRect, option.rect).right() + 1 - Metrics.FIELD_PADDING - half - pen.widthF() / 2
    )
    pen.setCapStyle(Qt.PenCapStyle.RoundCap)
    pen.setJoinStyle(Qt.PenJoinStyle.RoundJoin)
    painter.setPen(pen)
    painter.setBrush(Qt.BrushStyle.NoBrush)
    painter.drawPolyline(
        [
            QPointF(center.x() - half, center.y() - half / 2),
            QPointF(center.x(), center.y() + half / 2),
            QPointF(center.x() + half, center.y() - half / 2),
        ]
    )
    painter.restore()


def menu_bar_item(style: QStyle, option: QStyleOptionMenuItem, painter: QPainter) -> None:
    """Draw a title of the menu bar on the bar's Window.

    Open or pressed, it takes Midlight, the popup's background in the
    part of the menu bar.
    """
    colors = cast(QPalette, option.palette)
    rect = cast(QRect, option.rect)
    enabled = has(option, QStyle.StateFlag.State_Enabled)
    open_ = enabled and (
        has(option, QStyle.StateFlag.State_Selected) or has(option, QStyle.StateFlag.State_Sunken)
    )
    role = QPalette.ColorRole.Midlight if open_ else QPalette.ColorRole.Window
    painter.fillRect(rect, colors.color(role))
    flags = (
        Qt.AlignmentFlag.AlignCenter
        | Qt.TextFlag.TextShowMnemonic
        | Qt.TextFlag.TextDontClip
        | Qt.TextFlag.TextSingleLine
    )
    style.drawItemText(
        painter,
        rect,
        int(flags),
        colors,
        enabled,
        str(option.text),
        QPalette.ColorRole.WindowText,
    )


def menu_panel(option: QStyleOption, painter: QPainter) -> None:
    """Fill a menu with AlternateBase, framed in Dark, the outline.

    AlternateBase is the body of a section, as in the menus of a repo.
    """
    colors = cast(QPalette, option.palette)
    rect = QRectF(cast(QRect, option.rect)).adjusted(0.5, 0.5, -0.5, -0.5)
    painter.save()
    painter.setRenderHint(QPainter.RenderHint.Antialiasing)
    painter.setPen(QPen(colors.color(QPalette.ColorRole.Dark), 1))
    painter.setBrush(colors.color(QPalette.ColorRole.AlternateBase))
    painter.drawRoundedRect(rect, Radius.SM, Radius.SM)
    painter.restore()


def menu_item(option: QStyleOptionMenuItem, painter: QPainter) -> QStyleOptionMenuItem | None:
    """Draw what Fusion does not show of a menu item.

    A separator is a line in Mid, the outline variant, and there is
    nothing left to draw. The item under the cursor gets a state layer
    of the text, and the option that Fusion draws on it, with the text
    in Highlight and no fill of its own.
    """
    colors = cast(QPalette, option.palette)
    rect = cast(QRect, option.rect)
    if option.menuItemType == QStyleOptionMenuItem.MenuItemType.Separator:
        middle = rect.center().y()
        painter.fillRect(
            QRect(rect.left() + Spacing.SM, middle, rect.width() - 2 * Spacing.SM, 1),
            colors.color(QPalette.ColorRole.Mid),
        )
        return None
    selected = has(option, QStyle.StateFlag.State_Selected)
    if not selected or not has(option, QStyle.StateFlag.State_Enabled):
        return option
    text = colors.color(QPalette.ColorRole.Text).name()
    base = colors.color(QPalette.ColorRole.AlternateBase).name()
    painter.fillRect(rect, blend(text, base, HOVER))
    plain = QStyleOptionMenuItem(option)
    # PySide types the fields of a style option as an ellipsis.
    plain.state = cast(QStyle.StateFlag, option.state) & ~QStyle.StateFlag.State_Selected  # pyrefly: ignore[bad-assignment]
    shown = QPalette(colors)
    for role in (
        QPalette.ColorRole.Text,
        QPalette.ColorRole.WindowText,
        QPalette.ColorRole.ButtonText,
    ):
        shown.setColor(role, colors.color(QPalette.ColorRole.Highlight))
    plain.palette = shown  # pyrefly: ignore[bad-assignment]
    return plain


def scroll_part(option: QStyleOptionSlider, sub: QStyle.SubControl) -> QRect:
    """Return a part of a scroll bar with no arrows.

    The handle, and the track on each side of it.
    """
    rect = cast(QRect, option.rect)
    horizontal = cast(Qt.Orientation, option.orientation) == Qt.Orientation.Horizontal
    length = rect.width() if horizontal else rect.height()
    if sub in (QStyle.SubControl.SC_ScrollBarAddLine, QStyle.SubControl.SC_ScrollBarSubLine):
        return QRect()
    if sub == QStyle.SubControl.SC_ScrollBarGroove:
        return rect
    minimum, maximum = cast(int, option.minimum), cast(int, option.maximum)
    span = maximum - minimum
    page = cast(int, option.pageStep)
    handle = (
        length if span <= 0 else max(Metrics.SCROLL_HANDLE_MIN, length * page // (span + page))
    )
    handle = min(handle, length)
    start = QStyle.sliderPositionFromValue(
        minimum,
        maximum,
        cast(int, option.sliderPosition),
        length - handle,
        cast(bool, option.upsideDown),
    )
    if sub == QStyle.SubControl.SC_ScrollBarSlider:
        first, size = start, handle
    elif sub == QStyle.SubControl.SC_ScrollBarSubPage:
        first, size = 0, start
    elif sub == QStyle.SubControl.SC_ScrollBarAddPage:
        first, size = start + handle, length - start - handle
    else:
        return QRect()
    if horizontal:
        return QRect(rect.left() + first, rect.top(), size, rect.height())
    return QRect(rect.left(), rect.top() + first, rect.width(), size)


def scroll_bar(
    style: QStyle, option: QStyleOptionSlider, painter: QPainter, widget: QWidget | None
) -> None:
    """Draw only the handle of a scroll bar.

    In Dark, the outline, and in PlaceholderText under the cursor.
    """
    if cast(int, option.maximum) <= cast(int, option.minimum):
        return
    handle = style.subControlRect(
        QStyle.ComplexControl.CC_ScrollBar, option, QStyle.SubControl.SC_ScrollBarSlider, widget
    )
    hovered = has(option, QStyle.StateFlag.State_MouseOver) and bool(
        cast(QStyle.SubControl, option.activeSubControls) & QStyle.SubControl.SC_ScrollBarSlider
    )
    role = QPalette.ColorRole.PlaceholderText if hovered else QPalette.ColorRole.Dark
    painter.save()
    painter.setRenderHint(QPainter.RenderHint.Antialiasing)
    painter.setPen(Qt.PenStyle.NoPen)
    painter.setBrush(cast(QPalette, option.palette).color(role))
    painter.drawRoundedRect(QRectF(handle), Radius.SM, Radius.SM)
    painter.restore()


def workspace(widget: QWidget, pal: Palette) -> None:
    """Give a repo's workspace the palette of its theme.

    Its children take it: the accent as Highlight, the surfaces, the
    text.
    """
    widget.setPalette(palette(pal.colors))


def ink(widget: QWidget, color: str) -> None:
    """Paint the text of a widget in a color, but not the disabled."""
    colors = QPalette(widget.palette())
    for group in (QPalette.ColorGroup.Active, QPalette.ColorGroup.Inactive):
        for role in (
            QPalette.ColorRole.WindowText,
            QPalette.ColorRole.Text,
            QPalette.ColorRole.ButtonText,
        ):
            colors.setColor(group, role, color)
    widget.setPalette(colors)


def glyph(button: QPushButton, color: str, hover: str, ink: str | None = None) -> None:
    """Paint a button that is only a glyph or a word.

    No fill and no outline: the glyph in `color`, on `hover` under the
    cursor and, with `ink`, in that color there, and the disabled one in
    the theme's disabled text. The focus of the keyboard goes in
    `color` too: the glyph reads over its background, and the accent
    may be that background, as on the title bar.
    """
    colors = QPalette(button.palette())
    none = Qt.GlobalColor.transparent
    for role in (QPalette.ColorRole.Button, QPalette.ColorRole.Dark, QPalette.ColorRole.Window):
        colors.setColor(role, none)
    colors.setColor(QPalette.ColorRole.Midlight, hover)
    colors.setColor(QPalette.ColorRole.Highlight, color)
    for group in (QPalette.ColorGroup.Active, QPalette.ColorGroup.Inactive):
        colors.setColor(group, QPalette.ColorRole.ButtonText, color)
    if ink is not None:
        colors.setColor(QPalette.ColorRole.BrightText, ink)
    button.setProperty(HOVER_INK, ink is not None)
    button.setPalette(colors)
    button.setAutoFillBackground(False)


def focus_frame(area: QAbstractScrollArea) -> None:
    """Give a scroll area no frame but the focus of the keyboard.

    `Style` draws it in 2 px of Highlight while the area has the focus
    that Tab gave, and nothing with the mouse's or none (WCAG 2.4.7).
    """
    area.setFrameShape(QFrame.Shape.StyledPanel)
    area.setProperty(FOCUS_FRAME, True)


def ring(painter: QPainter, rect: QRectF, color: QColor | str, radius: float = Radius.SM) -> None:
    """Draw the focus of the keyboard on a widget that paints itself.

    `Metrics.FOCUS` px inside `rect`, as `Style` draws it on a field or
    a button.
    """
    inset = Metrics.FOCUS / 2
    painter.save()
    painter.setRenderHint(QPainter.RenderHint.Antialiasing)
    pen = QPen(color)
    pen.setWidth(Metrics.FOCUS)
    painter.setPen(pen)
    painter.setBrush(Qt.BrushStyle.NoBrush)
    painter.drawRoundedRect(rect.adjusted(inset, inset, -inset, -inset), radius, radius)
    painter.restore()


def font(size: int, weight: QFont.Weight = QFont.Weight.Normal) -> QFont:
    """Return the font of the app at a size in pixels and a weight."""
    result = QFont(QApplication.font())
    result.setPixelSize(size)
    result.setWeight(weight)
    return result


def caption() -> QFont:
    """Return the font of a caption: small, bold, spaced out."""
    result = font(Fonts.SIZE_XS, QFont.Weight.Bold)
    result.setLetterSpacing(QFont.SpacingType.AbsoluteSpacing, Fonts.CAPTION_SPACING)
    return result


def apply(app: QApplication) -> None:
    """Set the style, the fonts and the palette of the initial theme."""
    app.setStyle(Style())
    app.setPalette(palette(SCHEME))
    font = QFont()
    font.setFamilies([f.strip().strip('"') for f in Fonts.FAMILY.split(",")][:-1])
    font.setPixelSize(Fonts.SIZE_BASE)
    app.setFont(font)
    small = QFont(font)
    small.setPixelSize(Fonts.SIZE_SM)
    # The stubs type the class name as bytes; PySide only takes a str.
    app.setFont(small, "QCheckBox")  # pyrefly: ignore[bad-argument-type]
    QToolTip.setFont(small)


# --- The parts of the window -----------------------------------------
#
# Which role of the color scheme paints each part of the window.
#
# The ONE place to change it. A widget never names a role: it asks for
# its part (`theme.SECTION_HEADER.on(pal)`) and reads the slot it paints
# (`.bg`, `.fg`, `.border`, `.hover`, `.focus`). To repaint a part,
# change the role here.
#
# The roles are those of the ColorScheme of Material, the names of
# `colors.py`, and a `Role` member and not a loose string: typing
# `Role.` the editor lists them, and a role that does not exist fails on
# import, not on screen. A slot can also take a `Layer`: a role laid
# faint on another, as Material paints the hover.
#
# Slots:
#
# - `bg`: the background.
# - `fg`: the text (or the glyph) over that background.
# - `border`: the outline or the dividing line.
# - `hover`: the background under the cursor (for a list, the selected
#   row).
# - `focus`: the border with focus (for the window, its outline while
#   active).
#
# A part declares only the slots it paints; asking for another raises.
# `tests/test_palettes.py` checks that every part resolves in every
# theme and that its text reads over its background.


class Role(Enum):
    """A role of the color scheme that the parts take.

    `primary` and the two containers change with the theme; the others
    are the same in all of them.
    """

    PRIMARY = "primary"
    ON_PRIMARY = "on_primary"
    PRIMARY_CONTAINER = "primary_container"
    ON_PRIMARY_CONTAINER = "on_primary_container"
    SECONDARY_CONTAINER = "secondary_container"
    ON_SECONDARY_CONTAINER = "on_secondary_container"
    SURFACE = "surface"
    SURFACE_CONTAINER_LOW = "surface_container_low"
    SURFACE_CONTAINER = "surface_container"
    SURFACE_CONTAINER_HIGH = "surface_container_high"
    SURFACE_CONTAINER_HIGHEST = "surface_container_highest"
    ON_SURFACE = "on_surface"
    ON_SURFACE_VARIANT = "on_surface_variant"
    OUTLINE = "outline"
    OUTLINE_VARIANT = "outline_variant"
    ERROR = "error"
    WARNING = "warning"


@dataclass(frozen=True)
class Layer:
    """A role laid on another at an opacity, as a state layer."""

    over: Role
    base: Role
    opacity: float = HOVER


def color(slot: Role | Layer, pal: Palette) -> str:
    """Return the hex of that role, or that layer, in that palette."""
    if isinstance(slot, Layer):
        return blend(pal.colors[slot.over.value], pal.colors[slot.base.value], slot.opacity)
    return pal.colors[slot.value]


@dataclass(frozen=True)
class Look:
    """The roles of one part, slot by slot."""

    bg: Role | Layer | None = None
    fg: Role | Layer | None = None
    border: Role | Layer | None = None
    hover: Role | Layer | None = None
    focus: Role | Layer | None = None

    def on(self, pal: Palette) -> Paint:
        """Return this part's colors in that palette."""
        return Paint(self, pal)

    def slots(self) -> dict[str, Role | Layer]:
        """Return the slots it declares."""
        return {f.name: role for f in fields(self) if (role := getattr(self, f.name)) is not None}


@dataclass(frozen=True)
class Paint:
    """A part's colors already resolved against one palette."""

    look: Look
    pal: Palette

    def _slot(self, slot: str) -> str:
        role = getattr(self.look, slot)
        if role is None:
            raise LookupError(f"{self.look} does not declare «{slot}»")
        return color(role, self.pal)

    @property
    def bg(self) -> str:
        """Return the background."""
        return self._slot("bg")

    @property
    def fg(self) -> str:
        """Return the text."""
        return self._slot("fg")

    @property
    def border(self) -> str:
        """Return the outline."""
        return self._slot("border")

    @property
    def hover(self) -> str:
        """Return the background under the cursor."""
        return self._slot("hover")

    @property
    def focus(self) -> str:
        """Return the border with focus."""
        return self._slot("focus")

    def palette(self) -> QPalette:
        """Return the palette of the theme with this part's colors.

        The background goes in Window, Base and Button, the text in
        WindowText, Text and ButtonText, the outline in Dark, which
        `Style` draws, the background under the cursor in Midlight and
        the outline with focus in Highlight. A background the part does
        not declare is transparent, an outline stays the theme's for
        what is inside, and the disabled text stays the theme's.
        """
        result = palette(self.pal.colors)
        slots = self.look.slots()
        none = Qt.GlobalColor.transparent
        fill = self.bg if "bg" in slots else none
        for role in (
            QPalette.ColorRole.Window,
            QPalette.ColorRole.Base,
            QPalette.ColorRole.Button,
        ):
            result.setColor(role, fill)
        if "fg" in slots:
            for group in (QPalette.ColorGroup.Active, QPalette.ColorGroup.Inactive):
                for role in (
                    QPalette.ColorRole.WindowText,
                    QPalette.ColorRole.Text,
                    QPalette.ColorRole.ButtonText,
                ):
                    result.setColor(group, role, self.fg)
        if "border" in slots:
            result.setColor(QPalette.ColorRole.Dark, self.border)
        result.setColor(QPalette.ColorRole.Midlight, self.hover if "hover" in slots else fill)
        if "focus" in slots:
            result.setColor(QPalette.ColorRole.Highlight, self.focus)
        return result

    def band(self, frame: QFrame, sides: str) -> None:
        """Make a frame a band of this part, with lines on some sides.

        `sides` names them, as `Style` draws them: `top`, `bottom`,
        `left` and `right`, in the outline of the part.
        """
        self.dress(frame)
        frame.setFrameShape(QFrame.Shape.StyledPanel)
        frame.setProperty(EDGES, sides)

    def dress(self, widget: QWidget, *, fill: bool = True) -> None:
        """Give a widget this part's palette, filling its background.

        `fill=False` leaves the background to `Style`, as a button's.
        """
        widget.setPalette(self.palette())
        widget.setAutoFillBackground(fill and "bg" in self.look.slots())
        # A button draws its outline only if its part has one.
        widget.setProperty(OUTLINED, "border" in self.look.slots())


# Bands and headers carry the repo's color: the title bar, the menu row
# and the section headers. The bodies where one reads and types
# (console, section bodies, menus, fields, tables, footers, status bar)
# go in the surfaces, gray in every theme, so the window does not read
# as one tinted wash. A divider goes in `OUTLINE_VARIANT`, and the
# outline of a control, which has to show, in `OUTLINE`.

# --- top of the window ------------------------------------------------

# The whole first row: the brand, the window buttons.
TITLE_BAR = Look(bg=Role.PRIMARY, fg=Role.ON_PRIMARY)
# The repo tabs that are not selected, painted with the ACTIVE repo's
# palette.
REPO_TAB = Look(bg=Role.PRIMARY, fg=Role.ON_PRIMARY, border=Role.ON_PRIMARY)
# The selected repo tab, with its own palette: it joins the menu row
# (`MENU_BAR`, below).
REPO_TAB_SELECTED = Look(bg=Role.SECONDARY_CONTAINER, fg=Role.PRIMARY)
# The «+» that adds a repo.
ADD_TAB = Look(fg=Role.ON_PRIMARY, border=Role.ON_PRIMARY)
# The brand, the tab of the machine buttons (ADR-0107), not selected:
# no outline, the ink over the bar and, under the cursor, the ink at the
# hover of the window buttons. Selected it is `REPO_TAB_SELECTED`.
BRAND_TAB = Look(fg=Role.ON_PRIMARY, hover=Layer(Role.ON_PRIMARY, Role.PRIMARY, 0.16))

# What is behind everything, and the outline of the frameless window.
WINDOW = Look(bg=Role.SURFACE, border=Role.OUTLINE_VARIANT, focus=Role.PRIMARY)
# The menu row; `hover` is the title of the open menu, in the popup's
# color.
MENU_BAR = Look(
    bg=REPO_TAB_SELECTED.bg,
    fg=Role.ON_SECONDARY_CONTAINER,
    border=Role.OUTLINE_VARIANT,
    hover=Role.SURFACE_CONTAINER_LOW,
)
# A popup of the menu bar; `border` is also its separators.
MENU = Look(bg=Role.SURFACE_CONTAINER_LOW, fg=Role.ON_SURFACE, border=Role.OUTLINE)
# The item under the cursor in a menu.
MENU_ITEM = Look(bg=Layer(Role.ON_SURFACE, Role.SURFACE_CONTAINER_LOW), fg=Role.PRIMARY)
# The action search's field, on the menu row: in the repo's color, not
# in the gray of the other fields.
SEARCH_FIELD = Look(
    bg=Role.SECONDARY_CONTAINER,
    fg=Role.ON_SECONDARY_CONTAINER,
    border=Role.OUTLINE,
    focus=Role.PRIMARY,
)
# The action search's list; `border` is also its scroll bar.
SEARCH_LIST = Look(bg=Role.SURFACE_CONTAINER_LOW, border=Role.OUTLINE)

# --- headers ----------------------------------------------------------

# The clickable bar with a section's name. «CONSOLA» is the same part.
SECTION_HEADER = Look(
    bg=Role.PRIMARY_CONTAINER,
    fg=Role.ON_PRIMARY_CONTAINER,
    border=Role.OUTLINE_VARIANT,
    hover=Layer(Role.ON_PRIMARY_CONTAINER, Role.PRIMARY_CONTAINER),
)
# The bar under the run tabs that names the view («CONSOLA») and
# carries the endpoint the task published.
CONSOLE_HEADER = SECTION_HEADER

# --- left: runs -------------------------------------------------------

# The bar with the run tabs.
RUN_BAR = Look(bg=Role.SURFACE_CONTAINER_LOW, border=Role.OUTLINE_VARIANT)
# A run tab that is not active: its outline sets it apart from the bar.
RUN_TAB = Look(bg=Role.SURFACE_CONTAINER_LOW, fg=Role.ON_SURFACE_VARIANT, border=Role.OUTLINE)
# The active run tab, open into the header below it: the same `bg`.
RUN_TAB_ACTIVE = Look(
    bg=CONSOLE_HEADER.bg, fg=Role.ON_PRIMARY_CONTAINER, border=Role.OUTLINE_VARIANT
)
# Behind the console and the second view.
CANVAS = Look(bg=Role.SURFACE)
# The output of a run.
CONSOLE = Look(bg=Role.SURFACE, fg=Role.ON_SURFACE_VARIANT)
# The strip above the browser and the database.
TOOL_BAR = Look(bg=Role.SURFACE_CONTAINER, border=Role.OUTLINE_VARIANT)
# The small buttons of those bars.
CHIP = Look(bg=Role.SURFACE_CONTAINER_HIGHEST, fg=Role.ON_SURFACE_VARIANT)
# A chip that is on, such as a filter of the console: filled with the
# accent. Its focus goes in the text's color, which shows on the fill.
CHIP_ON = Look(bg=Role.PRIMARY, fg=Role.ON_PRIMARY, focus=Role.ON_PRIMARY)

# --- left: database ---------------------------------------------------

# The grid and the tree; `border` is the grid lines, `hover` the
# selected row.
TABLE = Look(
    bg=Role.SURFACE,
    fg=Role.ON_SURFACE,
    border=Role.SURFACE_CONTAINER,
    hover=Role.SECONDARY_CONTAINER,
)
# Every other row of the grid.
TABLE_ALT_ROW = Look(bg=Role.SURFACE_CONTAINER_LOW)
# The column titles.
TABLE_HEADER = Look(
    bg=Role.SURFACE_CONTAINER, fg=Role.ON_SURFACE_VARIANT, border=Role.OUTLINE_VARIANT
)
# The tree's column, left of the grid.
TABLE_TREE = Look(bg=Role.SURFACE, border=Role.OUTLINE_VARIANT)
# The tab of the explorer that is open (Datos, Columnas…).
TABLE_TAB = Look(fg=Role.ON_SURFACE, border=Role.PRIMARY)

# --- right: sections --------------------------------------------------

# What a section holds.
SECTION_BODY = Look(bg=Role.SURFACE_CONTAINER_LOW)
# The bottom strip of a panel: Limpiar · Ejecutar, Guardar · Recargar.
FOOTER = Look(bg=Role.SURFACE_CONTAINER, border=Role.OUTLINE_VARIANT)
# Text fields and closed lists.
FIELD = Look(
    bg=Role.SURFACE_CONTAINER_HIGHEST,
    fg=Role.ON_SURFACE,
    border=Role.OUTLINE,
    focus=Role.PRIMARY,
)
# A field of «Configuración del repo» whose key has no value: an outline
# lighter than a field's.
FIELD_EMPTY = Look(border=Role.ON_SURFACE_VARIANT)
# The open list of a combo; `hover` is the selected entry.
COMBO_LIST = Look(
    bg=Role.SURFACE_CONTAINER_HIGHEST,
    fg=Role.ON_SURFACE,
    border=Role.OUTLINE,
    hover=Role.PRIMARY,
)
# The fill of a marked check box.
CHECK = Look(bg=Role.PRIMARY, border=Role.PRIMARY)
# Ejecutar, when it can run.
RUN_BUTTON = Look(bg=Role.PRIMARY, fg=Role.ON_PRIMARY, focus=Role.ON_PRIMARY)
# Ejecutar, when it cannot: disabled text.
RUN_BUTTON_OFF = Look(
    bg=Role.SURFACE_CONTAINER_HIGHEST,
    fg=Layer(Role.ON_SURFACE, Role.SURFACE_CONTAINER_HIGHEST, DISABLED),
)
# Outlined buttons: Limpiar, Simulacro, Cancelar.
BUTTON = Look(
    fg=Role.ON_SURFACE_VARIANT,
    border=Role.OUTLINE,
    hover=Layer(Role.ON_SURFACE_VARIANT, Role.SURFACE_CONTAINER),
)
# Outlined buttons in the accent: Crear, Importar, Guardar, Recargar.
ACCENT_BUTTON = Look(
    fg=Role.PRIMARY,
    border=Role.PRIMARY,
    hover=Layer(Role.PRIMARY, Role.SURFACE_CONTAINER),
)
# Filled buttons: «Entendido», «Abrir en el navegador del sistema».
FILLED_BUTTON = Look(
    bg=Role.SURFACE_CONTAINER_HIGHEST,
    fg=Role.ON_SURFACE,
    border=Role.OUTLINE,
    hover=Layer(Role.ON_SURFACE, Role.SURFACE_CONTAINER_HIGHEST),
)

# --- text -------------------------------------------------------------

# Hints, summaries and paths, on whatever background they rest.
HINT = Look(fg=Role.ON_SURFACE_VARIANT)
# Text and glyphs in the accent of the repo.
ACCENT_TEXT = Look(fg=Role.PRIMARY)
# An error said in text.
ERROR_TEXT = Look(fg=Role.ERROR)
# A warning said in text.
WARNING_TEXT = Look(fg=Role.WARNING)

# --- bottom and dialogs -----------------------------------------------

# The bottom bar with padlocks, tools and RAM.
STATUS_BAR = Look(bg=Role.SURFACE_CONTAINER_HIGH, border=Role.OUTLINE_VARIANT)
# A closed padlock (the open one is red in every theme).
PADLOCK = Look(fg=Role.PRIMARY)
# The notices of the destructive guard.
DIALOG = Look(bg=Role.SURFACE_CONTAINER_LOW, fg=Role.ON_SURFACE)
# The repo's card in those notices: the one tinted plate in them.
REPO_CARD = Look(bg=Role.SECONDARY_CONTAINER, fg=Role.PRIMARY, border=Role.PRIMARY)
