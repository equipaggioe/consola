"""The background threads: holding them while they run, and leaving.

Qt aborts the process if a `QThread` that runs is destroyed. `keep`
holds each one until it ends, and `leave` ends the process without
destroying the ones a query of up to a minute still keeps alive.
"""

from __future__ import annotations

import os
import sys
import time
from typing import NoReturn

from PySide6.QtCore import QThread

_running: set[QThread] = set()
# How long Consola waits, already closed, for what still runs: saving a
# review or making the key of the vault ends in this time.
GOODBYE_MS = 3000


def keep(thread: QThread) -> None:
    """Hold the thread until it ends, then let it go.

    For a thread that is no child of a widget: closing the tab or the
    window that asked would destroy it running.
    """
    _running.add(thread)
    thread.finished.connect(lambda: _running.discard(thread))


def leave(code: int) -> NoReturn:
    """End the process: the window is closed and its tasks stopped.

    It waits `GOODBYE_MS` for the threads held. The end of Python would
    then destroy the ones still running, a query to a machine that does
    not answer, and Qt would abort: `os._exit` destroys nothing.
    """
    deadline = time.monotonic() + GOODBYE_MS / 1000
    for thread in list(_running):
        thread.wait(max(0, int((deadline - time.monotonic()) * 1000)))
    # Without a console, as in the installed app, there is none.
    for stream in (sys.stdout, sys.stderr):
        if stream is not None:
            stream.flush()
    os._exit(code)
