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
    checked: list[tuple[str, str]] = []

    def check(machine: str, repo: str) -> runner_status.MachineCheck:
        checked.append((machine, repo))
        return runner_status.MachineCheck(False, "Connection timed out during banner exchange")

    monkeypatch.setattr(runner_status, "check_machine", check)
    answers["checked"] = checked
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
    assert minutes.private == {
        "Linux": runner_status.Spent(1000, 6.0),
        "Windows": runner_status.Spent(120, 1.2),
    }
    assert minutes.repo == minutes.private
    assert minutes.repo_private
    assert minutes.free_usd == pytest.approx(4.8)
    button = minutes_button(runner_status.read(Path()))
    qtbot.addWidget(button)
    assert button.accessibleName() == "Actions: 4.80 libres de 12.00 USD"


def test_the_tip_splits_linux_and_windows(github: dict[str, object], qtbot: QtBot) -> None:
    """What spends the included, by system; nothing of public repos."""
    github["repo"] = [
        {"name": "app", "visibility": "PRIVATE"},
        {"name": "open", "visibility": "PUBLIC"},
    ]
    github["usage"] = {
        "usageItems": [
            used("app", "Actions Windows", 120, 1.2),
            used("app", "Actions Linux", 1000, 6.0),
            used("open", "Actions Linux", 500, 3.0),
        ]
    }
    button = minutes_button(runner_status.read(Path()))
    qtbot.addWidget(button)
    tip = button.toolTip().splitlines()
    # Linux before Windows, whatever order billing gives
    assert tip[:6] == [
        "GitHub Actions, " + tip[0].removeprefix("GitHub Actions, "),
        "El plan Free incluye 12.00 USD al mes; quedan 4.80 USD.",
        "Linux: 6.00 USD.",
        "Windows: 1.20 USD.",
        "Este repo:",
        "    Linux: 6.00 USD.",
    ]
    # nothing to pay: no line
    assert not any(line.startswith("A pagar") for line in tip)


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


def test_an_offline_runner_asks_its_machine(github: dict[str, object], qtbot: QtBot) -> None:
    """GitHub says offline: the machine by SSH is asked, and says so."""
    github["api"] = [
        {"name": "vps-linux", "status": "offline", "busy": False, "labels": [{"name": "Linux"}]}
    ]
    answer = runner_status.read(Path())
    assert github["checked"] == [("ssh", "owner/app")]
    linux = answer.systems[0]
    button = runner_button(linux)
    qtbot.addWidget(button)
    assert button.accessibleName() == "Linux: SSH 1/2 · no responde"
    assert "banner exchange" in button.toolTip()


def test_an_online_runner_does_not_ask_its_machine(github: dict[str, object]) -> None:
    """Connected, nothing to explain: no ssh."""
    github["api"] = [
        {"name": "vps-linux", "status": "online", "busy": False, "labels": [{"name": "Linux"}]}
    ]
    runner_status.read(Path())
    assert github["checked"] == []


def test_the_machine_says_its_service_and_figures() -> None:
    """The unit's state, the free RAM, the load and the processors."""
    out = (
        "actions.runner.owner-app.vps-linux.service loaded inactive dead GitHub Actions Runner\n"
        "---\n1110\n1.67\n2"
    )
    check = runner_status.parse_check(out)
    assert check == runner_status.MachineCheck(True, "", "inactive", 1110, 1.67, 2)
    assert runner_status.parse_check("---\n900\n0.10\n2").service == ""
