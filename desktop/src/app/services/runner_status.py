"""Where the open repo's jobs run, for the status bar.

For Linux and Windows: how many of the repo's jobs of that system run
on its own runner and how many there are (`RUNNER_<JOB>`, repositorio.md
of canone, «CI»), the machine of «Máquinas de runners», and what GitHub
says of the repo's runner of that system. How many of the repo's runs
wait in GitHub's queue. And the minutes of GitHub Actions of the month,
of the whole account and of this repo, with what they cost: GitHub's
billing API, which asks for the `user` scope of the token of `gh`.

Six requests to GitHub's API, in a thread, that cost no quota when
nothing changed (`api/github.py`): on entering the repo, on coming back
to the window, on clicking the bar, when a button that sends work to
GitHub ends, and every `POLL_MS` while the window is active. When
GitHub says the runner of a machine by SSH is not connected, a short
`ssh` to that machine says why: it does not answer, its service is
stopped, or it answers and the runner has not connected yet
(`check_machine`), at most once each `CHECK_AGAIN` seconds.
"""

from __future__ import annotations

import threading
import time
from dataclasses import dataclass
from datetime import UTC, datetime
from pathlib import Path
from typing import Any, override

from PySide6.QtCore import QCoreApplication, QThread, Signal

from app.api import github as api
from app.services import canone, own_runners, process
from app.services.errors import TaskError

# The systems with a runner of its own; macOS has none in canone.
SYSTEMS = ("linux", "windows")

# How often the bar asks GitHub again while the window is active, in ms.
POLL_MS = 10_000

_TOKEN_LOCK = threading.Lock()
# The token of `gh`, asked once per session.
_TOKEN: list[str] = []


def token() -> str:
    """Return the token of `gh`, asked once; `TaskError` without it."""
    with _TOKEN_LOCK:
        if _TOKEN:
            return _TOKEN[0]
    # circular: tasks imports the registry
    from app.services.tasks.vps_release import _gh

    found = process.capture([*_gh(), "auth", "token"], timeout=30.0).strip()
    if not found:
        raise TaskError(
            QCoreApplication.translate("runner_status", "gh no tiene sesión: corre gh auth login.")
        )
    with _TOKEN_LOCK:
        _TOKEN[:] = [found]
    return found


@dataclass(frozen=True)
class SystemJobs:
    """The repo's jobs of one system and its runner.

    `own` and `github` are the jobs on the runner of its own and on
    GitHub, by what they do, as the boxes of «Jobs propios» read
    (`canone.job_label`), each with how many jobs it moves: a
    variable of `ci.yml` and `release.yml` is one name and two jobs.
    `machine` is the one of «Máquinas de runners», or empty. `runner`
    is what GitHub says of the repo's runner of this system (`status`,
    `busy`, `name`), or None if it has none. `check` is what the
    machine said, only when it is by SSH and its runner is not
    connected.
    """

    system: str
    own: dict[str, int]
    github: dict[str, int]
    machine: str
    runner: dict[str, Any] | None
    check: MachineCheck | None = None


# The machines that `check_machine` reaches: those by SSH.
CHECKED = ("ssh", "windows_ssh")

# How long the `ssh` of `check_machine` waits for the whole answer.
CHECK_TIMEOUT = 25.0


@dataclass(frozen=True)
class MachineCheck:
    """What a runner's machine said when GitHub said it is offline.

    `reached` is whether `ssh` got in; if not, `said` is what `ssh`
    said last. `service` is the state of the repo's runner service on
    a Linux machine («active», «inactive»…), empty if it has none or it
    is a Windows one; `free_mb`, `load` and `cpus` are its available
    RAM, its load of the last minute and its processors.
    """

    reached: bool
    said: str = ""
    service: str = ""
    free_mb: int | None = None
    load: float | None = None
    cpus: int | None = None


# Seconds a machine's answer holds: the bar asks GitHub every
# `POLL_MS`, and an `ssh` that does not answer takes `CHECK_TIMEOUT`.
CHECK_AGAIN = 60
# (machine, repo) -> (when it was asked, what it said)
_CHECKS: dict[tuple[str, str], tuple[float, MachineCheck]] = {}


def _checked(machine: str, repo: str) -> MachineCheck:
    """Return what the machine said, asking again past `CHECK_AGAIN`."""
    kept = _CHECKS.get((machine, repo))
    if kept is not None and time.monotonic() - kept[0] < CHECK_AGAIN:
        return kept[1]
    answer = check_machine(machine, repo)
    _CHECKS[(machine, repo)] = (time.monotonic(), answer)
    return answer


def check_machine(machine: str, repo: str) -> MachineCheck:
    """Ask the machine by SSH why its runner of `repo` is offline.

    `repo` is `owner/name`: `runner.py` names the service
    `actions.runner.<owner>-<name>.<runner>.service`.
    """
    # circular: tasks imports the registry
    from app.services import params_store, ssh
    from app.services.envfile import Config
    from app.services.tasks.runners import remote_of

    try:
        remote = remote_of(Config(params_store.machine_env()), machine)
    except TaskError as exc:
        return MachineCheck(False, str(exc))
    if machine == "windows_ssh":
        command = "echo ok"
    else:
        unit = "actions.runner." + repo.replace("/", "-") + ".*"
        command = (
            f"systemctl list-units --all --plain --no-legend '{unit}'; echo ---; "
            "awk '/MemAvailable/{print int($2/1024)}' /proc/meminfo; "
            "cut -d' ' -f1 /proc/loadavg; nproc"
        )
    try:
        out = ssh.capture(remote, command, timeout=CHECK_TIMEOUT)
    except TaskError as exc:
        lines = str(exc).strip().splitlines()
        return MachineCheck(False, lines[-1] if lines else "")
    return parse_check(out, windows=machine == "windows_ssh")


def parse_check(out: str, *, windows: bool = False) -> MachineCheck:
    """Read what `check_machine`'s command printed."""
    if windows:
        return MachineCheck(True)
    units, _, figures = out.partition("---")
    states = [line.split()[2] for line in units.splitlines() if len(line.split()) > 2]
    numbers = figures.split()
    try:
        free, load, cpus = int(numbers[0]), float(numbers[1]), int(numbers[2])
    except (IndexError, ValueError):
        free = load = cpus = None
    return MachineCheck(True, "", states[0] if states else "", free, load, cpus)


# What each plan of a personal account includes of GitHub Actions a
# month, in USD: GitHub gives the included amount in money, and its API
# does not say it
# (docs.github.com/en/billing/concepts/product-billing/github-actions,
# read 2026-12-17). Public repos do not spend it.
INCLUDED_USD = {"free": 12.0, "pro": 18.0}

# The order of the systems in the tooltip; one billing names that is
# not here goes after them.
SYSTEM_ORDER = ("Linux", "Windows", "macOS")


@dataclass(frozen=True)
class Spent:
    """The minutes of one system and what they cost at list price."""

    minutes: float = 0.0
    usd: float = 0.0


def _add(spent: dict[str, Spent], system: str, minutes: float, usd: float) -> None:
    """Add `minutes` and `usd` to what `system` already has."""
    old = spent.get(system, Spent())
    spent[system] = Spent(old.minutes + minutes, old.usd + usd)


def by_system(spent: dict[str, Spent]) -> list[tuple[str, Spent]]:
    """Return the systems as `SYSTEM_ORDER` says, then the rest."""

    def rank(system: str) -> tuple[int, str]:
        known = system in SYSTEM_ORDER
        return (SYSTEM_ORDER.index(system) if known else len(SYSTEM_ORDER), system)

    return [(system, spent[system]) for system in sorted(spent, key=rank)]


@dataclass(frozen=True)
class Minutes:
    """What GitHub Actions spent this month, as billing says.

    `plan` and `included` are the account's plan and what it includes,
    in USD. `private` and `repo` are the minutes of the account's
    private repos and of this repo, by system («Linux», «Windows», what
    billing's SKU says after «Actions »), each with what it costs at
    GitHub's price: only the private ones spend the included amount.
    `repo_private` says whether this repo is one of them, and `net`
    what is left to pay.
    """

    month: str
    plan: str
    included: float
    private: dict[str, Spent]
    repo: dict[str, Spent]
    repo_private: bool
    net: float

    @property
    def private_usd(self) -> float:
        """Return what the private repos spent of what is included."""
        return sum(spent.usd for spent in self.private.values())

    @property
    def free_usd(self) -> float:
        """Return what is left of the included amount, never below 0."""
        return max(0.0, self.included - self.private_usd)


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
    from app.services.tasks.vps_release import _repo

    found = canone.runner_variables(root)
    repo, app = _repo(root)
    key = token()
    values = api.variables(key, repo)
    runners = api.runners(key, repo)
    queued = api.queued(key, repo)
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
            machine = own_runners.machine(system)
            runner = _runner(runners, system)
            offline = runner is None or runner.get("status") != "online"
            check = _checked(machine, repo) if own and offline and machine in CHECKED else None
            systems.append(SystemJobs(system, own, github, machine, runner, check))
    # Billing apart: without the `user` scope the runners still show.
    try:
        minutes, why = _minutes(key, app), ""
    except (TaskError, OSError, ValueError, KeyError) as exc:
        minutes, why = None, str(exc)
    return RepoRunners(systems, queued, minutes, why)


def _minutes(key: str, app: str) -> Minutes:
    """Return the month's minutes and what is left of the included.

    Billing is of the account of the token, the one `user` says.
    Its detail of the month says the repo of each minute, and the list
    of the account's repos which ones are private.
    """
    user = api.user(key)
    login, plan = user.login, user.plan.name
    if plan not in INCLUDED_USD:
        raise TaskError(
            QCoreApplication.translate(
                "runner_status", "No se sabe cuánto incluye el plan {0} de GitHub."
            ).format(plan)
        )
    private = {repo.name for repo in api.owned_repos(key) if repo.private}
    now = datetime.now(UTC)
    usage = api.usage(key, login, now.year, now.month)
    spent: dict[str, dict[str, Spent]] = {"private": {}, "repo": {}}
    net = 0.0
    for item in usage:
        if item.get("product") != "actions":
            continue
        net += float(item.get("netAmount", 0))
        if item.get("unitType") != "Minutes":
            continue
        system = str(item.get("sku", "")).removeprefix("Actions ").strip() or "?"
        quantity = float(item.get("quantity", 0))
        usd = float(item.get("grossAmount", 0))
        name = item.get("repositoryName")
        if name in private:
            _add(spent["private"], system, quantity, usd)
        if name == app:
            _add(spent["repo"], system, quantity, usd)
    return Minutes(
        f"{now.year}-{now.month:02d}",
        plan,
        INCLUDED_USD[plan],
        spent["private"],
        spent["repo"],
        app in private,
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
