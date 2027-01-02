"""Leaving Consola with a background thread still running."""

import subprocess
import sys

import pytest

# A process of its own: what is tested is how it ends.
_PROGRAM = """
import sys, time
from PySide6.QtCore import QCoreApplication, QThread
from app.services import threads

class Query(QThread):
    def run(self):
        time.sleep({seconds})
        print("terminó", flush=True)

app = QCoreApplication([])
threads.GOODBYE_MS = 1000
query = Query()
if {held}:
    threads.keep(query)
query.start()
threads.leave(3)
"""


def leave(seconds: float, *, held: bool) -> subprocess.CompletedProcess[str]:
    """Run a process that leaves while a thread runs."""
    return subprocess.run(
        [sys.executable, "-X", "utf8", "-c", _PROGRAM.format(seconds=seconds, held=held)],
        capture_output=True,
        text=True,
        encoding="utf-8",
        check=False,
        timeout=20,
    )


@pytest.mark.parametrize("held", [True, False])
def test_a_query_that_does_not_end_is_not_destroyed(held: bool) -> None:
    """Qt aborted the process, with its own exit code."""
    done = leave(60, held=held)
    assert done.returncode == 3, done.stderr
    assert "Destroyed" not in done.stderr


def test_what_ends_in_time_ends() -> None:
    """Like saving a review: it is waited for."""
    done = leave(0.3, held=True)
    assert done.returncode == 3, done.stderr
    assert "terminó" in done.stdout
