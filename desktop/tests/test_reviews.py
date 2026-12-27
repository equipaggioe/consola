"""What a person says of a convention, from the map to canone."""

from __future__ import annotations

import json
import sys
from collections.abc import Iterator
from pathlib import Path

import pytest
from PySide6.QtCore import Qt
from pytestqt.qtbot import QtBot

from app.dialogs.review_dialog import ReviewDialog
from app.services import compliance, conventions, reviews, toolchain
from app.services.compliance import Cell, Detail, Report, Review
from app.services.conventions import Convention
from app.services.errors import TaskError
from app.services.palettes import NEUTRAL
from app.widgets.compliance_view import ComplianceView
from tests.stubs import make_canone, make_report, returns

QT = "plataformas/qt.md"
SAID = {
    "estado": "sigue",
    "autor": "Claude",
    "ia": True,
    "fecha": "2026-12-27",
    "evidencia": [{"archivo": "src/a b.py", "texto": "def <x>():\\n    pass"}],
    "archivos": ["src/a b.py"],
    "comprobable": "ruff",
    "vencida": False,
}


@pytest.fixture
def canone(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Path:
    """Return a canone whose `revisar.py` keeps what it is given.

    It refuses a review without a file.
    """
    monkeypatch.setattr(toolchain, "python_cmd", returns([sys.executable]))
    root = make_canone(tmp_path / "canone")
    (root / "scripts").mkdir()
    (root / "scripts" / "revisar.py").write_text(
        "import json, pathlib, sys\n"
        "text = sys.stdin.read()\n"
        "if not json.loads(text)[0]['evidencia'] and 'quitar' not in text:\n"
        "    sys.exit('No se guarda nada:\\n  - falta el archivo')\n"
        "pathlib.Path(sys.argv[1], 'kept.json').write_text(text, encoding='utf-8')\n",
        encoding="utf-8",
    )
    return root


def _widgets(canone: Path) -> list[Convention]:
    pages = conventions.load(canone)
    return next(s for p in pages for s in p.sections if s.title == "Widgets").conventions


def _reviewed(tmp_path: Path, details: list[dict[str, object]], state: str) -> Report:
    """Return the report of «Widgets» of a repo, as canone gives it."""
    pages = conventions.load(make_canone(tmp_path / "canone"))
    sections = {(s.page, s.title): s for page in pages for s in page.sections}
    entry = {"pagina": QT, "seccion": "Widgets", "estado": state, "detalles": details}
    text = json.dumps([{"repo": "uno", "secciones": [entry]}])
    return compliance.decode(text, tmp_path / "canone", tmp_path / "uno", sections)


@pytest.fixture
def view(tmp_path: Path, qtbot: QtBot) -> Iterator[ComplianceView]:
    """Show a repo with a check, two reviews and one out of date."""
    first = "La interfaz se construye"
    details: list[dict[str, object]] = [
        {"estado": "sigue", "texto": "a", "citas": [first]},
        {
            "estado": "dice_que_sigue",
            "texto": "Solo en <x>.",
            "citas": ["Un atajo es"],
            "revision": SAID,
        },
        {
            "estado": "por_revisar",
            "texto": "",
            "motivo": "cambió a.py",
            "citas": ["El que flota"],
            "revision": {**SAID, "ia": False, "vencida": True},
        },
    ]
    result = ComplianceView(reads=True)
    qtbot.addWidget(result)
    result.set_report(_reviewed(tmp_path, details, "sigue"))
    yield result
    result.shutdown()


def test_a_review_has_its_own_mark(view: ComplianceView) -> None:
    """It counts with the checks, and the tooltip tells them apart."""
    index = view.model.index(0, 0)
    assert index.data() == "✓ 2"
    said = index.data(Qt.ItemDataRole.AccessibleTextRole)
    assert "en lo comprobado: 1 de" in said
    assert "según una revisión: 1 de" in said
    view.table.activated.emit(index)
    marks = {view.model.index(row, 0).data() for row in range(view.model.rowCount())}
    assert {"✓", "(✓)", "↻"} <= marks


def test_the_detail_says_who_and_where(view: ComplianceView) -> None:
    """With the piece of the file as it is, and why it is out."""
    view.table.activated.emit(view.model.index(0, 0))
    rows = [view.model.index(row, 0) for row in range(view.model.rowCount())]
    view.table.setCurrentIndex(next(row for row in rows if row.data() == "(✓)"))
    text = view.detail.toPlainText()
    for part in ("Claude, una IA", "2026-12-27", "Solo en <x>.", "src/a b.py", "def <x>():"):
        assert part in text
    view.table.setCurrentIndex(next(row for row in rows if row.data() == "↻"))
    assert "cambió a.py" in view.detail.toPlainText()
    view.shown.setCurrentIndex(view.shown.findData("stale"))
    view._fill()
    assert view.model.rowCount() == 1


def test_one_that_does_not_apply_is_not_left_unchecked(tmp_path: Path) -> None:
    """Though a tool that cannot look at it says so too."""
    quoted = ["Un atajo es"]
    details: list[dict[str, object]] = [
        {"estado": "sin_comprobar", "texto": "a", "citas": quoted},
        {"estado": "no_aplica", "texto": "x", "citas": quoted, "revision": SAID},
    ]
    report = _reviewed(tmp_path, details, "sin_comprobar")
    states = [rule.state for rule in report.cells[QT, "Widgets"].rules]
    assert states.count("no_aplica") == 1


def test_what_is_missing_says_who_says_it() -> None:
    """A review is not told as something a tool found."""
    review = Review("falta", "Ana", False, "2026-12-27", "no hay")
    details = (
        Detail(compliance.SAID_MISSING, "no hay", review=review),
        Detail(compliance.MISSING, "x"),
    )
    assert compliance.missing_texts(details) == ["x", "no hay (según Ana)"]


def test_what_canone_refuses_stays_to_correct(canone: Path, tmp_path: Path, qtbot: QtBot) -> None:
    """Its reason shows, without the command that ran."""
    root = tmp_path / "uno"
    (root / "src").mkdir(parents=True)
    items = _widgets(canone)
    dialog = ReviewDialog(canone, root, items[0], reviews.quote(items[0], items), None, NEUTRAL)
    qtbot.addWidget(dialog)
    dialog.save_btn.click()
    qtbot.waitUntil(dialog.save_btn.isEnabled, timeout=10000)
    assert dialog.error.text().startswith("No se guarda nada")
    assert not dialog.remove_btn.isVisibleTo(dialog)

    dialog.set_file(str(root / "src" / "a.py"))
    dialog.piece.setPlainText("def a():")
    with qtbot.waitSignal(dialog.accepted, timeout=10000):
        dialog.save_btn.click()
    (kept,) = json.loads((root / "kept.json").read_text(encoding="utf-8"))
    assert kept["evidencia"] == [{"archivo": "src/a.py", "texto": "def a():"}]
    assert kept["cita"] in items[0].text
    assert (kept["estado"], kept["seccion"]) == ("sigue", "Widgets")


def test_the_one_there_was_is_there_to_correct(canone: Path, tmp_path: Path, qtbot: QtBot) -> None:
    """And it can be taken out."""
    root = tmp_path / "uno"
    root.mkdir()
    before = Review("falta", "Ana", False, "2026-12-27", "no hay", (("a.py", "x"),))
    item = _widgets(canone)[0]
    dialog = ReviewDialog(canone, root, item, "La interfaz", before, NEUTRAL)
    qtbot.addWidget(dialog)
    assert dialog.verdict.currentData() == "falta"
    assert (dialog.file.text(), dialog.note.toPlainText()) == ("a.py", "no hay")
    with qtbot.waitSignal(dialog.accepted, timeout=10000):
        dialog.remove_btn.click()
    (kept,) = json.loads((root / "kept.json").read_text(encoding="utf-8"))
    assert kept["estado"] == "quitar"


def test_an_old_canone_is_said(tmp_path: Path) -> None:
    """Without `revisar.py` it stops before running anything."""
    with pytest.raises(TaskError, match=r"revisar\.py"):
        reviews.save(tmp_path, tmp_path, "[]")


def test_each_convention_has_a_line_of_its_own(tmp_path: Path) -> None:
    """What canone finds it by, in every section."""
    for page in conventions.load(make_canone(tmp_path / "canone")):
        for section in page.sections:
            for item in section.conventions:
                line = reviews.quote(item, section.conventions)
                assert sum(line in other.text for other in section.conventions) == 1


def test_only_the_reviewed_repo_is_asked_again(
    canone: Path, tmp_path: Path, qtbot: QtBot, monkeypatch: pytest.MonkeyPatch
) -> None:
    """The rest keep what they answered."""
    asked: list[str] = []

    def read(folder: Path, root: Path) -> Report:
        asked.append(root.name)
        report = make_report(root)
        return Report(folder, root, report.cells)

    monkeypatch.setattr(compliance, "read", read)
    roots = [tmp_path / "uno", tmp_path / "dos"]
    for root in roots:
        root.mkdir()
    view = ComplianceView(reads=False)
    qtbot.addWidget(view)
    with qtbot.waitSignal(view.done, timeout=10000):
        view.verify(canone, roots)
    view.table.activated.emit(view.model.index(0, 1))
    assert view.review_btn.isEnabled()
    asked.clear()
    view.review_btn.click()
    dialog = view.findChild(ReviewDialog)
    assert dialog is not None
    dialog.set_file(str(roots[1] / "a.py"))
    with qtbot.waitSignal(view.done, timeout=10000):
        dialog.save_btn.click()
    assert asked == ["dos"]
    assert set(view.reports) == set(roots)
    assert isinstance(view.reports[roots[1]].cells[QT, "Widgets"], Cell)
