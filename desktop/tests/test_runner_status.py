"""Where the repo's jobs run, on the status bar (`runner_status.py`)."""

import json
from pathlib import Path

import pytest
from pytestqt.qtbot import QtBot

from app.services import canone, own_runners, process, runner_status
from app.services.errors import TaskError
from app.services.tasks import vps_release
from app.widgets.workspace_status_bar import minutes_button, runner_button

OWN_LINUX = '["self-hosted", "linux"]'


def minutes(sku: str, quantity: float, gross: float, net: float) -> dict[str, object]:
    """Return an item of the billing summary, in minutes."""
    return {
        "product": "Actions",
        "sku": sku,
        "unitType": "minutes",
        "grossQuantity": quantity,
        "grossAmount": gross,
        "netAmount": net,
    }


@pytest.fixture
def github(monkeypatch: pytest.MonkeyPatch) -> dict[str, object]:
    """Answer `gh` with what each test puts here."""
    answers: dict[str, object] = {
        "variable": [],
        "api": [],
        "run": [],
        "summary": {"usageItems": []},
        "usage": {"usageItems": []},
    }

    def capture(argv: list[str], **_: object) -> str:
        if argv[1:3] == ["api", "user"]:
            return json.dumps({"login": "owner"})
        if argv[1] == "api" and "billing/usage/summary" in argv[2]:
            if answers["summary"] is None:
                raise TaskError("gh: Not Found (HTTP 404)")
            return json.dumps(answers["summary"])
        if argv[1] == "api" and "billing/usage" in argv[2]:
            return json.dumps(answers["usage"])
        return json.dumps(answers[argv[1]])

    def repo(_root: Path) -> tuple[str, str]:
        return "owner/app", "app"

    def machine(system: str) -> str:
        return "ssh" if system == "linux" else ""

    monkeypatch.setattr(process, "capture", capture)
    monkeypatch.setattr(vps_release, "_gh", lambda: ["gh"])
    monkeypatch.setattr(vps_release, "_repo", repo)
    monkeypatch.setattr(own_runners, "machine", machine)
    return answers


def test_counts_the_jobs_of_each_system(
    github: dict[str, object], monkeypatch: pytest.MonkeyPatch, qtbot: QtBot
) -> None:
    """Own and GitHub jobs by system, the runner by label, the queue."""

    def variables(_root: Path) -> dict[str, list[str]]:
        return {
            "RUNNER_SERVER": ["server (ci.yml)"],
            "RUNNER_WEB": ["web (ci.yml)"],
            "RUNNER_DESKTOP_WINDOWS": ["desktop windows (release.yml)"],
        }

    monkeypatch.setattr(canone, "runner_variables", variables)
    github["variable"] = [
        {"name": "RUNNER_SERVER", "value": OWN_LINUX},
        {"name": "RUNNER_WEB", "value": '"ubuntu-latest"'},
        {"name": "RUNNER_DESKTOP_WINDOWS", "value": '"windows-latest"'},
    ]
    github["api"] = [
        {"name": "vps-linux", "status": "online", "busy": True, "labels": [{"name": "Linux"}]}
    ]
    github["run"] = [{"databaseId": 1}, {"databaseId": 2}]
    github["summary"] = {
        "usageItems": [
            minutes("actions_linux", 100, 0.6, 0.0),
            minutes("actions_windows", 20, 0.2, 0.0),
        ]
    }
    github["usage"] = {
        "usageItems": [
            {"product": "actions", "unitType": "Minutes", "quantity": 7, "repositoryName": "app"},
            {"product": "actions", "unitType": "Minutes", "quantity": 9, "repositoryName": "x"},
        ]
    }
    answer = runner_status.read(Path())
    linux, windows = answer.systems
    assert linux.own == ["server (ci.yml)"]
    assert linux.github == ["web (ci.yml)"]
    assert linux.machine == "ssh"
    assert linux.runner is not None
    assert linux.runner["name"] == "vps-linux"
    assert (windows.own, windows.runner) == ([], None)
    assert answer.queued == 2
    assert answer.minutes is not None
    assert answer.minutes.by_system == {"linux": 100, "windows": 20}
    assert answer.minutes.repo == 7
    assert minutes_button(answer).accessibleName() == "Actions: 120 min"
    for jobs, text in ((linux, "Linux: SSH 1/2"), (windows, "Windows: GitHub")):
        button = runner_button(jobs)
        qtbot.addWidget(button)
        assert button.accessibleName() == text


def test_runners_show_without_billing(
    github: dict[str, object], monkeypatch: pytest.MonkeyPatch
) -> None:
    """Without the user scope billing fails, and the runners show."""

    def variables(_root: Path) -> dict[str, list[str]]:
        return {"RUNNER_SERVER": ["server (ci.yml)"]}

    monkeypatch.setattr(canone, "runner_variables", variables)
    github["variable"] = [{"name": "RUNNER_SERVER", "value": OWN_LINUX}]
    github["summary"] = None
    answer = runner_status.read(Path())
    assert [s.system for s in answer.systems] == ["linux"]
    assert answer.minutes is None
    assert answer.why
