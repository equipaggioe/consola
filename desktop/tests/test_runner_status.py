"""Where the repo's jobs run, on the status bar (`runner_status.py`)."""

import json
from pathlib import Path

import pytest
from PySide6.QtCore import QCoreApplication
from pytestqt.qtbot import QtBot

from app.services import canone, own_runners, process, runner_status
from app.services.errors import TaskError
from app.services.tasks import vps_release
from app.widgets.workspace_status_bar import minutes_button, runner_button

OWN_LINUX = '["self-hosted", "linux"]'


def used(repo: str, sku: str, quantity: float, gross: float) -> dict[str, object]:
    """Return an item of the month's billing detail, in minutes."""
    return {
        "product": "actions",
        "sku": sku,
        "unitType": "Minutes",
        "quantity": quantity,
        "grossAmount": gross,
        "netAmount": 0.0,
        "repositoryName": repo,
    }


@pytest.fixture
def github(monkeypatch: pytest.MonkeyPatch) -> dict[str, object]:
    """Answer `gh` with what each test puts here."""
    answers: dict[str, object] = {
        "variable": [],
        "api": [],
        "run": [],
        "plan": "free",
        "repo": [],
        "usage": {"usageItems": []},
    }

    def capture(argv: list[str], **_: object) -> str:
        if argv[1:3] == ["api", "user"]:
            return json.dumps({"login": "owner", "plan": {"name": answers["plan"]}})
        if argv[1] == "api" and "billing/usage" in argv[2]:
            if answers["usage"] is None:
                raise TaskError("gh: Not Found (HTTP 404)")
            return json.dumps(answers["usage"])
        return json.dumps(answers[argv[1]])

    def repo(_root: Path) -> tuple[str, str]:
        return "owner/app", "app"

    def machine(system: str) -> str:
        return "ssh" if system == "linux" else ""

    def variables(_root: Path) -> dict[str, list[str]]:
        return {
            "RUNNER_SERVER": ["server (ci.yml)"],
            "RUNNER_WEB": ["web (ci.yml)"],
            "RUNNER_DESKTOP_WINDOWS": ["desktop windows (release.yml)"],
        }

    monkeypatch.setattr(process, "capture", capture)
    monkeypatch.setattr(vps_release, "_gh", lambda: ["gh"])
    monkeypatch.setattr(vps_release, "_repo", repo)
    monkeypatch.setattr(own_runners, "machine", machine)
    monkeypatch.setattr(canone, "runner_variables", variables)
    answers["variable"] = [
        {"name": "RUNNER_SERVER", "value": OWN_LINUX},
        {"name": "RUNNER_WEB", "value": '"ubuntu-latest"'},
        {"name": "RUNNER_DESKTOP_WINDOWS", "value": '"windows-latest"'},
    ]
    return answers


def test_counts_the_jobs_of_each_system(github: dict[str, object], qtbot: QtBot) -> None:
    """Own and GitHub jobs by system, the runner by label, the queue."""
    github["api"] = [
        {"name": "vps-linux", "status": "online", "busy": True, "labels": [{"name": "Linux"}]}
    ]
    github["run"] = [{"databaseId": 1}, {"databaseId": 2}]
    answer = runner_status.read(Path())
    linux, windows = answer.systems
    # by what they do, not by their key in the workflow
    assert linux.own == {QCoreApplication.translate("canone", "Servidor"): 1}
    assert linux.github == {QCoreApplication.translate("canone", "Web"): 1}
    assert linux.machine == "ssh"
    assert linux.runner is not None
    assert linux.runner["name"] == "vps-linux"
    assert (windows.own, windows.runner) == ({}, None)
    assert answer.queued == 2
    for jobs, text in ((linux, "Linux: SSH 1/2"), (windows, "Windows: GitHub")):
        button = runner_button(jobs)
        qtbot.addWidget(button)
        assert button.accessibleName() == text


def test_only_private_repos_spend_the_included(github: dict[str, object], qtbot: QtBot) -> None:
    """Free: what the plan includes less what the private repos cost."""
    github["repo"] = [
        {"name": "app", "visibility": "PRIVATE"},
        {"name": "open", "visibility": "PUBLIC"},
    ]
    github["usage"] = {
        "usageItems": [
            used("app", "Actions Linux", 1000, 6.0),
            used("app", "Actions Windows", 120, 1.2),
            used("open", "Actions Linux", 500, 3.0),
        ]
    }
    minutes = runner_status.read(Path()).minutes
    assert minutes is not None
    assert (minutes.private, minutes.public, minutes.repo) == (1120, 500, 1120)
    assert minutes.free_minutes == 800
    button = minutes_button(runner_status.read(Path()))
    qtbot.addWidget(button)
    assert button.accessibleName() == "Actions: 800 libres de 2000 min"


def test_runners_show_without_billing(github: dict[str, object]) -> None:
    """Without the user scope billing fails, and the runners show."""
    github["usage"] = None
    answer = runner_status.read(Path())
    assert [s.system for s in answer.systems] == ["linux", "windows"]
    assert answer.minutes is None
    assert answer.why


def test_an_unknown_plan_is_said(github: dict[str, object]) -> None:
    """A plan whose included amount is not known says so."""
    github["plan"] = "team"
    answer = runner_status.read(Path())
    assert answer.minutes is None
    assert "team" in answer.why
