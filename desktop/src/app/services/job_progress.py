"""How far the open repo's running jobs are, and what they have left.

For each job in progress (`actions/runs/{id}/jobs`), its steps with
their times; and for the same job on the same runner, the median time
of each step over the last successful runs of its workflow. What is
done is the medians of the steps that ended plus the time of the step
running, up to its median, over the medians of all its steps. What is
left is the rest of those medians. With no earlier run on that runner,
only the step it is on: a job on GitHub and on the VPS take two or
three times apart, and mixing them would say nothing.

The jobs of a run that ended do not change: they are kept for the
session, by run. What runs now is asked each time.
"""

from __future__ import annotations

import json
import math
import statistics
import threading
from collections.abc import Callable
from dataclasses import dataclass, replace
from datetime import datetime
from pathlib import Path
from typing import Any, override

from PySide6.QtCore import QThread, Signal

from app.services import canone, process
from app.services.errors import TaskError

# How many of the workflow's last successful runs make the history.
HISTORY_RUNS = 10

# How often the bar asks again while a job runs, in ms.
POLL_MS = 15_000

# What GitHub names its own runners: «GitHub Actions 1000002074».
_GITHUB_RUNNER = "GitHub Actions"
GITHUB = "GitHub"

Ask = Callable[..., Any]


@dataclass(frozen=True)
class JobProgress:
    """A job in progress and how far it is.

    `step` is the number of the step running among its `steps`, and
    `step_name` its name. `elapsed` is the seconds since the job began.
    `share` (0 to 1), `left` and `usual` (seconds) are None with no
    history on that runner; `runs` is how many runs the history has.
    `slow` says the step running already took more than it usually does.
    """

    name: str
    runner: str
    step: int
    steps: int
    step_name: str
    elapsed: float
    share: float | None
    left: float | None
    usual: float | None
    runs: int
    slow: bool


def _time(stamp: str | None) -> datetime | None:
    return datetime.fromisoformat(stamp.replace("Z", "+00:00")) if stamp else None


def _seconds(start: str | None, end: str | None) -> float | None:
    begun, ended = _time(start), _time(end)
    return None if begun is None or ended is None else (ended - begun).total_seconds()


def runner_of(job: dict[str, Any]) -> str:
    """Return the job's runner: its name, or «GitHub» for GitHub's."""
    name = str(job.get("runner_name") or "")
    return GITHUB if name.startswith(_GITHUB_RUNNER) else name


def medians(history: list[dict[str, Any]]) -> dict[str, float]:
    """Return the median seconds of each step name over `history`."""
    times: dict[str, list[float]] = {}
    for job in history:
        for step in job.get("steps", []):
            took = _seconds(step.get("started_at"), step.get("completed_at"))
            if took is not None and step.get("conclusion") in ("success", "skipped"):
                times.setdefault(str(step["name"]), []).append(took)
    return {name: statistics.median(values) for name, values in times.items()}


def estimate(job: dict[str, Any], history: list[dict[str, Any]], now: datetime) -> JobProgress:
    """Return how far `job` is, by `history`: earlier runs of it."""
    steps = sorted(job.get("steps", []), key=lambda s: int(s.get("number", 0)))
    running = next((s for s in steps if s.get("status") == "in_progress"), None)
    if running is None:
        # between two steps: the next one that has not ended
        running = next((s for s in steps if s.get("status") != "completed"), None)
    index = steps.index(running) if running is not None else len(steps)
    begun = _time(job.get("started_at"))
    elapsed = (now - begun).total_seconds() if begun else 0.0
    usual = medians(history)
    share = left = total = None
    slow = False
    if usual:
        total = sum(usual.get(str(s["name"]), 0.0) for s in steps)
        done = sum(usual.get(str(s["name"]), 0.0) for s in steps[:index])
        if running is not None:
            typical = usual.get(str(running["name"]), 0.0)
            started = _time(running.get("started_at"))
            took = (now - started).total_seconds() if started else 0.0
            slow = took > typical > 0
            done += min(took, typical)
        if total > 0:
            share = min(done / total, 0.99)
            left = max(0.0, total - done)
    return JobProgress(
        str(job.get("name", "")),
        runner_of(job),
        index + 1 if running is not None else len(steps),
        len(steps),
        str(running.get("name", "")) if running is not None else "",
        elapsed,
        share,
        left,
        total,
        len(history),
        slow,
    )


# The jobs of the runs that ended, by repo and run: they never change.
_ENDED: dict[tuple[str, int], list[dict[str, Any]]] = {}
_LOCK = threading.Lock()


def _jobs(ask: Ask, repo: str, run: int) -> list[dict[str, Any]]:
    return list(ask("api", f"repos/{repo}/actions/runs/{run}/jobs?per_page=100", "--jq", ".jobs"))


def _ended_jobs(ask: Ask, repo: str, run: int) -> list[dict[str, Any]]:
    with _LOCK:
        if (repo, run) in _ENDED:
            return _ENDED[(repo, run)]
    jobs = _jobs(ask, repo, run)
    with _LOCK:
        _ENDED[(repo, run)] = jobs
    return jobs


def history(ask: Ask, repo: str, workflow: int, name: str, runner: str) -> list[dict[str, Any]]:
    """Return the job `name` on `runner` in the workflow's last runs.

    Only the successful ones: a job that failed halfway says nothing of
    how long it takes.
    """
    runs = ask(
        "api",
        f"repos/{repo}/actions/workflows/{workflow}/runs?status=success&per_page={HISTORY_RUNS}",
        "--jq",
        "[.workflow_runs[].id]",
    )
    found = []
    for run in runs:
        for job in _ended_jobs(ask, repo, int(run)):
            if (
                job.get("name") == name
                and runner_of(job) == runner
                and job.get("conclusion") == "success"
            ):
                found.append(job)
    return found


def job_names(root: Path) -> dict[str, str]:
    """Return how each job of the workflows reads, by its name.

    A job reads by what it does, as in «Jobs propios»
    (`canone.job_label`); one canone does not name, by its own name.
    """
    names: dict[str, str] = {}
    for variable, jobs in canone.runner_variables(root).items():
        for job in jobs:
            names[job.rsplit(" (", 1)[0]] = canone.job_name(variable, [job])
    return names


def label(api_name: str, names: dict[str, str]) -> str:
    """Return how a job of the API reads.

    «ci / server» is the job `server` of the CI that the release
    calls, and «web (panel)» the matrix's `web` for `panel`.
    """
    base = api_name.rsplit(" / ", 1)[-1]
    key, _, variant = base.partition(" (")
    readable = names.get(base) or names.get(key)
    if readable is None:
        return api_name
    return f"{readable} ({variant}" if variant else readable


def read(root: Path) -> list[JobProgress]:
    """Return the repo's jobs in progress; `TaskError` if `gh` fails."""
    # circular: tasks imports the registry
    from app.services.tasks.vps_release import _gh, _repo

    repo, _ = _repo(root)
    gh = _gh()

    def ask(*args: str) -> Any:
        return json.loads(process.capture([*gh, *args], timeout=30.0) or "[]")

    names = job_names(root)
    runs = ask(
        "run", "list", "--repo", repo, "--status", "in_progress",
        "--json", "databaseId,workflowDatabaseId",
    )  # fmt: skip
    found = []
    now = datetime.now().astimezone()
    for run in runs:
        for job in _jobs(ask, repo, int(run["databaseId"])):
            if job.get("status") != "in_progress":
                continue
            past = history(
                ask, repo, int(run["workflowDatabaseId"]), str(job["name"]), runner_of(job)
            )
            progress = estimate(job, past, now)
            found.append(replace(progress, name=label(progress.name, names)))
    return found


def minutes(seconds: float) -> int:
    """Return `seconds` in whole minutes, at least 1."""
    return max(1, math.ceil(seconds / 60))


# The queries still running: as `runner_status._ALIVE`.
_ALIVE: set[ProgressProbe] = set()


class ProgressProbe(QThread):
    """Ask GitHub once, in the background, how far the jobs are.

    `answered` carries the list of `JobProgress`; `failed`, why there
    is none. After `stop`, it emits neither. `launch` starts it.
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
        except (TaskError, OSError, ValueError, KeyError) as exc:
            if not self._stop.is_set():
                self.failed.emit(str(exc))
            return
        if not self._stop.is_set():
            self.answered.emit(answer)
