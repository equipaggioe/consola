"""What the right column shows of a field and of a panel."""

from PySide6.QtWidgets import QLabel
from pytestqt.qtbot import QtBot

from app.widgets.line_field import LineField
from app.widgets.tab_panel import TabPanel

_LONG = "comienzo " + "x" * 200


def test_a_narrowed_field_shows_the_start(qtbot: QtBot) -> None:
    """Its end is what the column hides, also with the focus."""
    field = LineField()
    qtbot.addWidget(field)
    field.show()
    field.setText(_LONG)
    assert field.cursorPosition() == 0
    field.setFocus()
    field.end(False)
    field.resize(field.width() // 2, field.height())
    assert field.cursorPosition() == 0


def test_the_stack_is_as_tall_as_its_page(qtbot: QtBot) -> None:
    """A tall page in another tab does not stretch the short one."""
    project = TabPanel(None)
    qtbot.addWidget(project)
    stack = project.params_stack
    short, tall = QLabel("a"), QLabel("a\n" * 30)
    short.setWordWrap(True)
    tall.setWordWrap(True)
    stack.add_page(short)
    stack.add_page(tall)
    stack.show_page(short)
    layout = stack.layout()
    assert layout is not None
    assert layout.totalHeightForWidth(300) == short.heightForWidth(300)
    assert stack.sizeHint() == short.sizeHint()
