"""The repo's logo as PNG or ICO, and Google Play's feature graphic.

Qt comes in only as an image library (ADR-0055): no widgets and no
signals, and no application but for the font of the feature graphic.
App icons (`images.py`) and the executable's (`builders.py`) use it.
"""

from __future__ import annotations

import io
import math
from collections import Counter
from pathlib import Path

from PIL import Image
from PySide6.QtCore import QBuffer, QCoreApplication, QIODevice, QRect, Qt
from PySide6.QtGui import (
    QColor,
    QFont,
    QFontMetrics,
    QImage,
    QPainter,
    qAlpha,
    qBlue,
    qGreen,
    qRed,
)
from PySide6.QtSvg import QSvgRenderer

from app.services.errors import TaskError

# The sides of an `.ico`: what Windows asks for Explorer, the taskbar
# and shortcuts.
ICO_SIZES = (16, 24, 32, 48, 64, 128, 256)

# The resolution written in the PNG, in dots per meter. Unset, Qt writes
# the monitor's with an open application and 3937 without one: the same
# logo came out with other bytes from the window, and the button rewrote
# icons that had not changed.
_DOTS_PER_METER = 3937


def svg_to_png(svg: Path, side: int) -> bytes:
    """Return the SVG as a square PNG of `side` pixels, antialiased.

    QtSvg implements SVG Tiny 1.2: a logo with filters, masks or CSS
    looks different than in the browser (ADR-0055).
    """
    renderer = QSvgRenderer(str(svg))
    if not renderer.isValid():
        raise TaskError(
            QCoreApplication.translate("raster", "Qt no pudo leer {0} como SVG.").format(svg.name)
        )
    box = renderer.viewBoxF()
    # Qt stretches the viewBox to fill the image: a non-square one comes
    # out distorted.
    if abs(box.width() - box.height()) > 1e-6:
        raise TaskError(
            QCoreApplication.translate(
                "raster", "{0} no es cuadrado: su viewBox mide {1:g}×{2:g}."
            ).format(svg.name, box.width(), box.height())
        )
    image = QImage(side, side, QImage.Format.Format_ARGB32)
    image.fill(Qt.GlobalColor.transparent)
    image.setDotsPerMeterX(_DOTS_PER_METER)
    image.setDotsPerMeterY(_DOTS_PER_METER)
    painter = QPainter(image)
    painter.setRenderHint(QPainter.RenderHint.Antialiasing)
    painter.setRenderHint(QPainter.RenderHint.SmoothPixmapTransform)
    renderer.render(painter)
    painter.end()
    buffer = QBuffer()
    buffer.open(QIODevice.OpenModeFlag.WriteOnly)
    image.save(buffer, "PNG")  # pyrefly: ignore[no-matching-overload]
    return bytes(buffer.data().data())


def feature_graphic(svg: Path, name: str, size: tuple[int, int]) -> bytes:
    """Return Google Play's feature graphic: the logo and the name.

    The logo is a layer that fills its square: the graphic takes the
    color of its corner, so the logo blends into it, and the name takes
    the color of its drawing (`_ink`). The PNG has no alpha channel,
    which Play rejects here.

    The name is drawn with the system's sans-serif font, so it needs the
    application's `QGuiApplication`.
    """
    width, height = size
    side = height // 2
    gap = side // 6
    margin = height // 8
    logo = QImage.fromData(svg_to_png(svg, side))
    background, ink = _ink(svg, logo)

    font = QFont()
    font.setStyleHint(QFont.StyleHint.SansSerif)
    font.setBold(True)
    pixels = side // 2
    font.setPixelSize(pixels)
    room = width - 2 * margin - side - gap
    while QFontMetrics(font).horizontalAdvance(name) > room and pixels > 8:
        pixels -= 2
        font.setPixelSize(pixels)
    text_width = QFontMetrics(font).horizontalAdvance(name)
    left = (width - side - gap - text_width) // 2

    image = QImage(width, height, QImage.Format.Format_RGB32)
    image.fill(background)
    image.setDotsPerMeterX(_DOTS_PER_METER)
    image.setDotsPerMeterY(_DOTS_PER_METER)
    painter = QPainter(image)
    painter.setRenderHint(QPainter.RenderHint.Antialiasing)
    painter.setRenderHint(QPainter.RenderHint.TextAntialiasing)
    painter.drawImage(left, (height - side) // 2, logo)
    painter.setFont(font)
    painter.setPen(QColor.fromRgba(ink))
    painter.drawText(
        QRect(left + side + gap, 0, text_width + 1, height),
        Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignVCenter,
        name,
    )
    painter.end()
    buffer = QBuffer()
    buffer.open(QIODevice.OpenModeFlag.WriteOnly)
    image.save(buffer, "PNG")  # pyrefly: ignore[no-matching-overload]
    return bytes(buffer.data().data())


# How far, as a distance in RGB, a color has to be from the background
# to count as the logo's drawing and not as the antialiased edge.
_INK_DISTANCE = 128


def _ink(svg: Path, logo: QImage) -> tuple[int, int]:
    """Return the logo's background and drawing colors, as ARGB.

    The background is the corner's, and the drawing, the most frequent
    opaque color far from it. A corner that is not opaque, or a logo
    with no drawing apart from its background, stops.
    """
    background = logo.pixel(0, 0)
    if qAlpha(background) != 255:
        raise TaskError(
            QCoreApplication.translate(
                "raster", "La esquina de {0} no es opaca: la capa tiene que llenar su cuadrado."
            ).format(svg.name)
        )
    counts = Counter(logo.pixel(x, y) for y in range(logo.height()) for x in range(logo.width()))
    drawing = [
        (count, argb)
        for argb, count in counts.items()
        if qAlpha(argb) == 255 and math.dist(_rgb(argb), _rgb(background)) >= _INK_DISTANCE
    ]
    if not drawing:
        raise TaskError(
            QCoreApplication.translate(
                "raster", "{0} no tiene un dibujo que se distinga de su fondo."
            ).format(svg.name)
        )
    return background, max(drawing)[1]


def _rgb(argb: int) -> tuple[int, int, int]:
    return qRed(argb), qGreen(argb), qBlue(argb)


def svg_to_ico(svg: Path) -> bytes:
    """Return the SVG as an `.ico` with every side of `ICO_SIZES`.

    Qt writes a one-image ICO; Pillow builds the multi-image one from
    the largest side.
    """
    large = Image.open(io.BytesIO(svg_to_png(svg, max(ICO_SIZES))))
    output = io.BytesIO()
    large.save(output, format="ICO", sizes=[(n, n) for n in ICO_SIZES])
    return output.getvalue()
