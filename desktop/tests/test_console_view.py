"""Console lines: what wraps goes under the level, not the date."""

from typing import cast

import pytest
from pytestqt.qtbot import QtBot

from app.widgets.console_view import ConsoleView


def test_a_long_line_wraps_under_its_level(qtbot: QtBot) -> None:
    """The date stays alone at the left of each line."""
    console = ConsoleView()
    qtbot.addWidget(console)
    console.resize(420, 300)
    console.show()
    console.append_log("palabra " * 60, "info")
    console.append_log("corta", "ok")

    block = console.document().firstBlock()
    layout = block.layout()
    lines = [layout.lineAt(n) for n in range(layout.lineCount())]
    assert len(lines) > 1
    # PySide returns (x, position), and its stubs say `object`
    x_and_position = cast(tuple[float, int], lines[0].cursorToX(block.text().index("[INFO]")))
    level_x = x_and_position[0]
    assert level_x > 0
    assert lines[0].x() == pytest.approx(0, abs=1)
    for line in lines[1:]:
        assert line.x() == pytest.approx(level_x, abs=1)
    # the next line has its own date at the left
    assert block.next().layout().lineAt(0).x() == pytest.approx(0, abs=1)


def test_a_line_break_stays_under_the_level(qtbot: QtBot) -> None:
    """A text of two lines is one paragraph, the second indented."""
    console = ConsoleView()
    qtbot.addWidget(console)
    console.append_log("uno\ndos", "info")
    block = console.document().firstBlock()
    assert "uno dos" in block.text()
    margin = block.blockFormat().leftMargin()
    assert margin > 0
    assert block.blockFormat().textIndent() == -margin
