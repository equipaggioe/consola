"""Where the repo's jobs run, on the status bar (`runner_status.py`)."""

import json
from pathlib import Path

import pytest
from pytestqt.qtbot import QtBot

from app.services import canone, own_runners, process, runner_status
from app.services.tasks import vps_release
from app.widgets.workspace_status_bar import runner_button

OWN_LINUX = '["self-hosted", "linux"]'


@pytest.fixture
def github(monkeypatch: pytest.MonkeyPatch) -> dict[str, object]:
    """Answer `gh` with what each test puts here."""
    answers: dict[str, object] = {"variable": [], "api": [], "run": []}

    def capture(argv: list[str], **_: object) -> str:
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
    answer = runner_status.read(Path())
    linux, windows = answer.systems
    assert linux.own == ["server (ci.yml)"]
    assert linux.github == ["web (ci.yml)"]
    assert linux.machine == "ssh"
    assert linux.runner is not None
    assert linux.runner["name"] == "vps-linux"
    assert (windows.own, windows.runner) == ([], None)
    assert answer.queued == 2
    for jobs, text in ((linux, "Linux: SSH 1/2"), (windows, "Windows: GitHub")):
        button = runner_button(jobs)
        qtbot.addWidget(button)
        assert button.accessibleName() == text
