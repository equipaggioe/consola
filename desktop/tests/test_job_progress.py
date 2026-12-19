"""How far a running job is, by its earlier runs (`job_progress.py`)."""

from datetime import UTC, datetime, timedelta
from typing import Any

from pytestqt.qtbot import QtBot

from app.services import job_progress
from app.widgets.workspace_status_bar import progress_button

START = datetime(2026, 12, 18, 10, 0, tzinfo=UTC)


def _at(seconds: float | None) -> str | None:
    if seconds is None:
        return None
    return (START + timedelta(seconds=seconds)).isoformat().replace("+00:00", "Z")


def step(number: int, name: str, start: float | None, end: float | None) -> dict[str, Any]:
    """Return a step that began and ended at those seconds."""
    if end is not None:
        status = "completed"
    elif start is not None:
        status = "in_progress"
    else:
        status = "queued"
    return {
        "number": number,
        "name": name,
        "status": status,
        "conclusion": "success" if end is not None else None,
        "started_at": _at(start),
        "completed_at": _at(end),
    }


def job(steps: list[dict[str, Any]], runner: str = "vps") -> dict[str, Any]:
    """Return a job of those steps, begun at `START`."""
    return {
        "name": "ci / server",
        "runner_name": runner,
        "status": "in_progress",
        "conclusion": "success",
        "started_at": _at(0),
        "steps": steps,
    }


# Two earlier runs: setup 10 s, tests 60 and 80 s (median 70),
# upload 20 s.
PAST = [
    job([step(1, "setup", 0, 10), step(2, "tests", 10, 70), step(3, "upload", 70, 90)]),
    job([step(1, "setup", 0, 10), step(2, "tests", 10, 90), step(3, "upload", 90, 110)]),
]


def test_the_share_adds_the_medians_of_the_steps() -> None:
    """Setup done and 35 s into tests: (10 + 35) of 100 s."""
    running = job(
        [step(1, "setup", 0, 10), step(2, "tests", 10, None), step(3, "upload", None, None)]
    )
    progress = job_progress.estimate(running, PAST, START + timedelta(seconds=45))
    assert (progress.step, progress.steps, progress.step_name) == (2, 3, "tests")
    assert progress.share == 0.45
    assert progress.left == 55
    assert progress.usual == 100
    assert progress.runs == 2
    assert not progress.slow


def test_a_slow_step_counts_its_median_and_says_so() -> None:
    """Past its median a step adds no more: the share holds."""
    running = job(
        [step(1, "setup", 0, 10), step(2, "tests", 10, None), step(3, "upload", None, None)]
    )
    progress = job_progress.estimate(running, PAST, START + timedelta(seconds=200))
    assert progress.share == 0.8
    assert progress.left == 20
    assert progress.slow


def test_without_history_only_the_step_is_known() -> None:
    """No earlier run on that runner: no share and no time left."""
    running = job([step(1, "setup", 0, None), step(2, "tests", None, None)])
    progress = job_progress.estimate(running, [], START + timedelta(seconds=5))
    assert (progress.step, progress.steps) == (1, 2)
    assert progress.share is None
    assert progress.left is None


def test_github_runners_are_one_runner() -> None:
    """Each GitHub machine has its own name; all are «GitHub»."""
    assert job_progress.runner_of({"runner_name": "GitHub Actions 1000002074"}) == "GitHub"
    assert (
        job_progress.runner_of({"runner_name": "dallas-runners-linux"}) == "dallas-runners-linux"
    )


def test_a_job_reads_by_what_it_does() -> None:
    """The CI the release calls and a matrix's value keep their name."""
    names = {"server": "Servidor", "web": "Web"}
    assert job_progress.label("ci / server", names) == "Servidor"
    assert job_progress.label("web (panel)", names) == "Web (panel)"
    assert job_progress.label("APK de la app", names) == "APK de la app"


def test_the_button_says_the_first_and_how_many_more(qtbot: QtBot) -> None:
    """The first job, how many more, and each one in the tooltip."""
    running = job(
        [step(1, "setup", 0, 10), step(2, "tests", 10, None), step(3, "upload", None, None)]
    )
    first = job_progress.estimate(running, PAST, START + timedelta(seconds=45))
    other = job_progress.estimate(running, [], START + timedelta(seconds=45))
    button = progress_button([first, other])
    qtbot.addWidget(button)
    assert button.accessibleName() == "ci / server: 45 % · faltan ~1 min (+1)"
    tip = button.toolTip()
    assert "Paso 2 de 3: tests." in tip
    assert "solo se sabe el paso" in tip
