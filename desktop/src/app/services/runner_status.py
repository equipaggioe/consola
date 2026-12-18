"""Where the open repo's jobs run, for the status bar.

For Linux and Windows: how many of the repo's jobs of that system run
on its own runner and how many there are (`RUNNER_<JOB>`, repositorio.md
of canone, «CI»), the machine of «Máquinas de runners», and what GitHub
says of the repo's runner of that system. How many of the repo's runs
wait in GitHub's queue. And the minutes of GitHub Actions of the month,
of the whole account and of this repo, with what they cost: GitHub's
billing API, which asks for the `user` scope of the token of `gh`.

Six calls to `gh`, in a thread: on entering the repo, on clicking the
bar and when a button of the Runners group ends. Never by itself.
"""

from __future__ import annotations

import json
import threading
from collections.abc import Callable
from dataclasses import dataclass
from datetime import UTC, datetime
from pathlib import Path
from typing import Any, override

from PySide6.QtCore import QCoreApplication, QThread, Signal

from app.services import canone, own_runners, process
from app.services.errors import TaskError

# The systems with a runner of its own; macOS has none in canone.
SYSTEMS = ("linux", "windows")


@dataclass(frozen=True)
class SystemJobs:
    """The repo's jobs of one system and its runner.

    `own` and `github` are the jobs on the runner of its own and on
    GitHub, by what they do, as the boxes of «Jobs propios» read
    (`canone.job_label`), each with how many jobs it moves: a
    variable of `ci.yml` and `release.yml` is one name and two jobs.
    `machine` is the one of «Máquinas de runners», or empty. `runner`
    is what GitHub says of the repo's runner of this system (`status`,
    `busy`, `name`), or None if it has none.
    """

    system: str
    own: dict[str, int]
    github: dict[str, int]
    machine: str
    runner: dict[str, Any] | None


# What each plan of a personal account includes of GitHub Actions a
# month, in USD, and what a minute of Linux 2-core costs: GitHub gives
# the included amount in money, and its API does not say it
# (docs.github.com/en/billing/concepts/product-billing/github-actions,
# read 2026-12-17). Public repos do not spend it.
INCLUDED_USD = {"free": 12.0, "pro": 18.0}
LINUX_USD = 0.006


@dataclass(frozen=True)
class Minutes:
    """The minutes of GitHub Actions of the month, as billing says.

    `plan` and `included` are the account's plan and what it includes,
    in USD. `private` and `public` are the minutes of the account's
    private and public repos, `private_usd` what the private ones spent
    of the included amount, `repo` this repo's minutes and `net` what is
    left to pay.
    """

    month: str
    plan: str
    included: float
    private: float
    private_usd: float
    public: float
    repo: float
    net: float

    @property
    def free_usd(self) -> float:
        """Return what is left of the included amount, never below 0."""
        return max(0.0, self.included - self.private_usd)

    @property
    def free_minutes(self) -> int:
        """Return what is left, in minutes of Linux."""
        return round(self.free_usd / LINUX_USD)

    @property
    def total_minutes(self) -> int:
        """Return what the plan includes, in minutes of Linux."""
        return round(self.included / LINUX_USD)


@dataclass(frozen=True)
class RepoRunners:
    """The systems with jobs, the runs in the queue and the minutes.

    `minutes` is None when billing could not be asked, and `why`
    says why.
    """

    systems: list[SystemJobs]
    queued: int
    minutes: Minutes | None
    why: str


def has_jobs(root: Path) -> bool:
    """Return whether the repo's workflows read a RUNNER_ variable."""
    return bool(canone.runner_variables(root))


def read(root: Path) -> RepoRunners:
    """Ask GitHub where the repo's jobs run; `TaskError` if it fails."""
    # circular: tasks imports the registry
    from app.services.tasks.vps_release import _gh, _repo

    found = canone.runner_variables(root)
    repo, app = _repo(root)
    gh = _gh()

    def ask(*args: str) -> Any:
        return json.loads(process.capture([*gh, *args], timeout=30.0) or "[]")

    listed = ask("variable", "list", "--repo", repo, "--json", "name,value")
    values = {item["name"]: item["value"] for item in listed}
    runners = ask("api", f"repos/{repo}/actions/runners", "--jq", ".runners")
    queued = ask("run", "list", "--repo", repo, "--status", "queued", "--json", "databaseId")
    systems = []
    for system in SYSTEMS:
        own: dict[str, int] = {}
        github: dict[str, int] = {}
        for variable, jobs in found.items():
            value = values.get(variable)
            if not value or canone.runner_system(value) != system:
                continue
            side = own if canone.runner_labels(value) else github
            label = canone.job_label(variable, jobs)
            side[label] = side.get(label, 0) + len(jobs)
        if own or github:
            systems.append(
                SystemJobs(
                    system, own, github, own_runners.machine(system), _runner(runners, system)
                )
            )
    # Billing apart: without the `user` scope the runners still show.
    try:
        minutes, why = _minutes(ask, app), ""
    except (TaskError, ValueError, KeyError) as exc:
        minutes, why = None, str(exc)
    return RepoRunners(systems, len(queued), minutes, why)


def _minutes(ask: Callable[..., Any], app: str) -> Minutes:
    """Return the month's minutes and what is left of the included.

    Billing is of the account of the token, the one `gh api user` says.
    Its detail of the month says the repo of each minute, and the list
    of the account's repos which ones are private.
    """
    user = ask("api", "user")
    login, plan = str(user["login"]), str(user["plan"]["name"])
    if plan not in INCLUDED_USD:
        raise TaskError(
            QCoreApplication.translate(
                "runner_status", "No se sabe cuánto incluye el plan {0} de GitHub."
            ).format(plan)
        )
    listed = ask("repo", "list", login, "--limit", "1000", "--json", "name,visibility")
    private = {repo["name"] for repo in listed if repo["visibility"] != "PUBLIC"}
    now = datetime.now(UTC)
    usage = ask("api", f"users/{login}/settings/billing/usage?year={now.year}&month={now.month}")
    minutes = {"private": 0.0, "public": 0.0, "repo": 0.0}
    private_usd = net = 0.0
    for item in usage.get("usageItems", []):
        if item.get("product") != "actions":
            continue
        net += float(item.get("netAmount", 0))
        if item.get("unitType") != "Minutes":
            continue
        quantity = float(item.get("quantity", 0))
        name = item.get("repositoryName")
        if name in private:
            minutes["private"] += quantity
            private_usd += float(item.get("grossAmount", 0))
        else:
            minutes["public"] += quantity
        if name == app:
            minutes["repo"] += quantity
    return Minutes(
        f"{now.year}-{now.month:02d}",
        plan,
        INCLUDED_USD[plan],
        minutes["private"],
        private_usd,
        minutes["public"],
        minutes["repo"],
        net,
    )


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
