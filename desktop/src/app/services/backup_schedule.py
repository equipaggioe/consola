"""The backups that Consola asks for by itself while it is open.

The mode «Solo con Consola abierta» of «Respaldos del VPS»: once a day
each open repo that already has a backup (`backups.due`). Nothing of the
system does it: with Consola closed there is no backup, and the late
ones are asked for when it opens.
"""

from __future__ import annotations

import time
from collections.abc import Callable
from pathlib import Path
from typing import override

from PySide6.QtCore import QObject, QThread, QTimer, Signal, Slot

from app.services import backups, canone
from app.services.errors import TaskError
from app.services.projects import Project
from app.services.registry import registry
from app.services.task_runner import TaskRunner

# How often it looks at which repos are due.
LOOK_MS = 10 * 60 * 1000
# The first look: on opening, the window goes first.
FIRST_MS = 60 * 1000
# How long a repo waits after a backup that failed.
AGAIN = 60 * 60


# The threads that run. Not children of the schedule: destroying one
# with a slot pending aborts the process. Each leaves when it ends.
_RUNNING: set[QThread] = set()


def _keep(thread: QThread) -> None:
    """Hold the thread until it ends, then let it go."""
    _RUNNING.add(thread)
    thread.finished.connect(lambda: _RUNNING.discard(thread))


class _Look(QThread):
    """Find the repos that are due: it asks git for each one's app."""

    def __init__(self, projects: list[Project]) -> None:
        """Keep the repos to look at."""
        super().__init__()
        self._projects = projects
        self.due: list[Project] = []

    @override
    def run(self) -> None:
        self.due = [project for project in self._projects if _due(project)]


def _due(project: Project) -> bool:
    try:
        return backups.due(canone.origin(Path(project.path))[1])
    except TaskError:
        # A repo that is not on GitHub has no VPS.
        return False


class BackupSchedule(QObject):
    """Ask for each backup that is due, one after another."""

    # The repo, and the log of the backup: its lines with their level.
    failed = Signal(object, list)
    succeeded = Signal(object)

    def __init__(
        self, projects: Callable[[], list[Project]], parent: QObject | None = None
    ) -> None:
        """Keep who says the open repos; it looks from `start` on."""
        super().__init__(parent)
        self._projects = projects
        self._timer = QTimer(self)
        self._timer.setInterval(LOOK_MS)
        self._timer.timeout.connect(self.look)
        self._look: _Look | None = None
        self._runner: TaskRunner | None = None
        self._queue: list[Project] = []
        # When each repo failed, by its folder.
        self._failures: dict[str, float] = {}

    def start(self) -> None:
        """Look shortly, and then every `LOOK_MS`."""
        self._timer.start()
        QTimer.singleShot(FIRST_MS, self, self.look)

    @Slot()
    def look(self) -> None:
        """Look at which repos are due, unless it is already at it."""
        if self._look or self._runner or backups.mode() != backups.CONSOLA:
            return
        now = time.monotonic()
        waiting = {path for path, when in self._failures.items() if now - when < AGAIN}
        projects = [project for project in self._projects() if project.path not in waiting]
        self._look = _Look(projects)
        _keep(self._look)
        self._look.finished.connect(self._looked)
        self._look.start()

    @Slot()
    def _looked(self) -> None:
        look, self._look = self._look, None
        if look is not None:
            self._queue = look.due
            self._next()

    def _next(self) -> None:
        """Ask for the next backup of the queue, if the mode stays."""
        capability = registry.get_capability("vps_backups")
        if not self._queue or capability is None or capability.func is None:
            return
        if backups.mode() != backups.CONSOLA:
            self._queue.clear()
            return
        project = self._queue.pop(0)
        lines: list[tuple[str, str]] = []
        runner = TaskRunner(capability.id, project, capability.func, {"action": "now"})
        _keep(runner)

        def on_logged(text: str, level: str) -> None:
            lines.append((text, level))

        def on_done(ok: bool) -> None:
            if ok:
                self._failures.pop(project.path, None)
                self.succeeded.emit(project)
            else:
                self._failures[project.path] = time.monotonic()
                self.failed.emit(project, lines)

        def on_finished() -> None:
            self._runner = None
            self._next()

        runner.logged.connect(on_logged)
        runner.finished_ok.connect(on_done)
        runner.finished.connect(on_finished)
        self._runner = runner
        runner.start()

    def shutdown(self, timeout_ms: int = 5000) -> None:
        """Stop the backup in progress: Consola is closing."""
        self._timer.stop()
        self._queue.clear()
        if self._look is not None:
            self._look.finished.disconnect()
            self._look.wait(timeout_ms)
        if self._runner is not None:
            # Cut by the closing, it did not fail.
            self._runner.finished_ok.disconnect()
            self._runner.cancel(quitting=True)
            self._runner.wait(timeout_ms)
