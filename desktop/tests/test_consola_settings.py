"""Exporting and importing what Consola keeps on this machine."""

from __future__ import annotations

from pathlib import Path

import pytest
from PySide6.QtCore import QSettings

from app.services import readings
from app.services.context import TaskContext
from app.services.errors import TaskError
from app.services.tasks import consola


@pytest.fixture
def settings_dir(tmp_path: Path) -> Path:
    """Point QSettings to an INI file in a temporary folder."""
    folder = tmp_path / "settings"
    QSettings.setDefaultFormat(QSettings.Format.IniFormat)
    QSettings.setPath(QSettings.Format.IniFormat, QSettings.Scope.UserScope, str(folder))
    QSettings().clear()
    return folder


def _context(answer: str, messages: list[str]) -> TaskContext:
    return TaskContext(
        "import_settings",
        log_sink=lambda text, level: messages.append(text),
        ask_sink=lambda question, kind, danger, expect: answer,
    )


def test_export_and_import_bring_back_the_keys(settings_dir: Path, tmp_path: Path) -> None:
    """What was exported comes back, and what was added after goes."""
    QSettings().setValue("machine/env/TEST_DIR", r"D:\_testing")
    QSettings().setValue("favorites/ids", ["backend", "serve_vite"])
    copy = consola.export_settings(_context("", []), folder=str(tmp_path / "copias"))
    assert copy.is_file()

    QSettings().setValue("machine/env/TEST_DIR", "otra")
    QSettings().setValue("machine/env/NEW", "sobra")
    assert consola.import_settings(_context("IMPORTAR", []), file=str(copy)) > 0
    assert QSettings().value("machine/env/TEST_DIR") == r"D:\_testing"
    assert QSettings().value("favorites/ids") == ["backend", "serve_vite"]
    assert QSettings().value("machine/env/NEW") is None


def test_import_without_typing_it_changes_nothing(settings_dir: Path, tmp_path: Path) -> None:
    """Without IMPORTAR typed, nothing is replaced."""
    QSettings().setValue("machine/env/TEST_DIR", "antes")
    copy = consola.export_settings(_context("", []), folder=str(tmp_path))
    QSettings().setValue("machine/env/TEST_DIR", "ahora")
    messages: list[str] = []
    assert consola.import_settings(_context("no", messages), file=str(copy)) == 0
    assert QSettings().value("machine/env/TEST_DIR") == "ahora"


def test_a_relative_folder_stops(settings_dir: Path) -> None:
    """The folder has to be a full path."""
    with pytest.raises(TaskError, match="ruta completa"):
        consola.export_settings(_context("", []), folder="copias")


def test_the_conventions_read_go_in_the_copy(settings_dir: Path, tmp_path: Path) -> None:
    """The marks come back, and are no key of the INI."""
    keys = [
        ("plataformas/qt.md", "Widgets", '- Con «comillas», "comas", `código`;\n  y otra línea.')
    ]
    QSettings().setValue("favorites/ids", ["backend"])
    readings.save(keys)
    readings.save(keys, readings.DISCUSS)
    copy = consola.export_settings(_context("", []), folder=str(tmp_path / "copias"))
    readings.save([])
    readings.save([], readings.DISCUSS)
    consola.import_settings(_context("IMPORTAR", []), file=str(copy))
    assert readings.load() == readings.load(readings.DISCUSS) == keys
    assert QSettings().allKeys() == ["favorites/ids"]


def test_a_copy_without_marks_leaves_those_here(settings_dir: Path, tmp_path: Path) -> None:
    """A copy of before the marks does not lose them."""
    QSettings().setValue("favorites/ids", ["backend"])
    copy = consola.export_settings(_context("", []), folder=str(tmp_path / "copias"))
    readings.save([("a.md", "", "- Una.")])
    consola.import_settings(_context("IMPORTAR", []), file=str(copy))
    assert readings.load() == [("a.md", "", "- Una.")]
