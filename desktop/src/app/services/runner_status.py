"""Where the open repo's jobs run, for the status bar.

For Linux and Windows: how many of the repo's jobs of that system run
on its own runner and how many there are (`RUNNER_<JOB>`, repositorio.md
of canone, «CI»), the machine of «Máquinas de runners», and what GitHub
says of the repo's runner of that system. And how many of the repo's
runs wait in GitHub's queue.

Three calls to `gh`, in a thread: on entering the repo, on clicking the
bar and when a button of the Runners group ends. Never by itself.
"""

from __future__ import annotations

import json
import threading
from dataclasses import dataclass
from pathlib import Path
from typing import Any, override

from PySide6.QtCore import QThread, Signal

from app.services import canone, own_runners, process
from app.services.errors import TaskError

# The systems with a runner of its own; macOS has none in canone.
SYSTEMS = ("linux", "windows")


@dataclass(frozen=True)
class SystemJobs:
    """The repo's jobs of one system and its runner.

    `own` and `github` are the jobs, by name, on the runner of its own
    and on GitHub. `machine` is the one of «Máquinas de runners», or
    empty. `runner` is what GitHub says of the repo's runner of this
    system (`status`, `busy`, `name`), or None if it has none.
    """

    system: str
    own: list[str]
    github: list[str]
    machine: str
    runner: dict[str, Any] | None


@dataclass(frozen=True)
class RepoRunners:
    """The systems with jobs, and the repo's runs in the queue."""

    systems: list[SystemJobs]
    queued: int


def has_jobs(root: Path) -> bool:
    """Return whether the repo's workflows read a RUNNER_ variable."""
    return bool(canone.runner_variables(root))


def read(root: Path) -> RepoRunners:
    """Ask GitHub where the repo's jobs run; `TaskError` if it fails."""
    # circular: tasks imports the registry
    from app.services.tasks.vps_release import _gh, _repo

    found = canone.runner_variables(root)
    repo, _ = _repo(root)
    gh = _gh()

    def ask(*args: str) -> Any:
        return json.loads(process.capture([*gh, *args], timeout=30.0) or "[]")

    listed = ask("variable", "list", "--repo", repo, "--json", "name,value")
    values = {item["name"]: item["value"] for item in listed}
    runners = ask("api", f"repos/{repo}/actions/runners", "--jq", ".runners")
    queued = ask("run", "list", "--repo", repo, "--status", "queued", "--json", "databaseId")
    systems = []
    for system in SYSTEMS:
        own: list[str] = []
        github: list[str] = []
        for variable, jobs in found.items():
            value = values.get(variable)
            if not value or canone.runner_system(value) != system:
                continue
            (own if canone.runner_labels(value) else github).extend(jobs)
        if own or github:
            systems.append(
                SystemJobs(
                    system, own, github, own_runners.machine(system), _runner(runners, system)
                )
            )
    return RepoRunners(systems, len(queued))


def _runner(runners: list[dict[str, Any]], system: str) -> dict[str, Any] | None:
    """Return the repo's runner with the label of the system, if any."""
    for runner in runners:
        if system in {str(label.get("name", "")).lower() for label in runner.get("labels", [])}:
            return runner
    return None


# The queries still running. Not children of the bar: closing the
# window while one asks would destroy a running thread, and Qt aborts
# the process. Each leaves when it ends.
_ALIVE: set[RunnersProbe] = set()


class RunnersProbe(QThread):
    """Ask GitHub once in the background.

    `answered` carries the `RepoRunners`; `failed`, why there is none.
    After `stop`, it emits neither. `launch` starts it.
    """

    answered = Signal(object)
    failed = Signal(str)

    def __init__(self, root: Path) -> None:
        """Keep the repo to ask about."""
        super().__init__()
        self.root = root
        self._stop = threading.Event()

    def launch(self) -> None:
        """Start it, held until it ends."""
        _ALIVE.add(self)
        self.finished.connect(lambda: _ALIVE.discard(self))
        self.finished.connect(self.deleteLater)
        self.start()

    def stop(self) -> None:
        """Emit nothing: the bar shows another repo now."""
        self._stop.set()

    @override
    def run(self) -> None:
        try:
            answer = read(self.root)
        except (TaskError, OSError, ValueError) as exc:
            if not self._stop.is_set():
                self.failed.emit(str(exc))
            return
        if not self._stop.is_set():
            self.answered.emit(answer)
