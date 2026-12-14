"""Where each job runs, and the runners of its own it needs."""

from collections.abc import Sequence
from pathlib import Path

import pytest

from app.services import canone
from app.services.context import TaskContext
from app.services.errors import TaskError
from app.services.projects import Project
from app.services.tasks import runners

CI = """jobs:
  canone:
    runs-on: ${{ fromJSON(vars.RUNNER_CANONE) }}
  android:
    runs-on: ${{ fromJSON(vars.RUNNER_ANDROID) }}
"""
RELEASE = """jobs:
  ci:
    uses: ./.github/workflows/ci.yml

  # The installers of desktop/.
  desktop:
    needs: [artifact, systems]
    runs-on: ${{ matrix.os }}
  android:
    runs-on: ${{ fromJSON(vars.RUNNER_ANDROID) }}
"""


def _repo(tmp_path: Path) -> Path:
    workflows = tmp_path / ".github" / "workflows"
    workflows.mkdir(parents=True)
    (workflows / "ci.yml").write_text(CI, encoding="utf-8")
    (workflows / "release.yml").write_text(RELEASE, encoding="utf-8")
    return tmp_path


def test_each_job_names_its_variable_and_the_matrix_one_per_system(tmp_path: Path) -> None:
    """Two jobs with one name share it; the reusable ci job has none."""
    assert canone.runner_variables(_repo(tmp_path)) == {
        "RUNNER_CANONE": ["canone (ci.yml)"],
        "RUNNER_ANDROID": ["android (ci.yml)", "android (release.yml)"],
        "RUNNER_DESKTOP_LINUX": ["desktop linux (release.yml)"],
        "RUNNER_DESKTOP_WINDOWS": ["desktop windows (release.yml)"],
        "RUNNER_DESKTOP_MACOS": ["desktop macos (release.yml)"],
    }


def test_a_machine_of_github_needs_no_labels() -> None:
    """A text is GitHub's; a list, the labels of a runner of its own."""
    assert canone.runner_labels('"ubuntu-latest"') == []
    assert canone.runner_labels('["self-hosted", "linux"]') == ["self-hosted", "linux"]


def _runner(status: str, *labels: str) -> dict[str, object]:
    return {"status": status, "labels": [{"name": label} for label in labels]}


def test_a_job_waits_without_an_online_runner_with_its_labels() -> None:
    """Labels compare in any case; GitHub's jobs never wait."""
    values = {
        "RUNNER_SERVER": '["self-hosted", "linux"]',
        "RUNNER_DESKTOP_WINDOWS": '["self-hosted", "windows"]',
        "RUNNER_WEB": '"ubuntu-latest"',
    }
    connected = [
        _runner("online", "self-hosted", "Linux", "X64"),
        _runner("offline", "self-hosted", "Windows"),
    ]
    assert canone.waiting(values, connected) == ["RUNNER_DESKTOP_WINDOWS"]


class _GitHub:
    """Answer the gh calls of «Dónde corre», and keep what it sets."""

    def __init__(self, private: bool) -> None:
        self.private = private
        self.set: list[Sequence[str]] = []

    def capture(self, argv: Sequence[str], **_: object) -> str:
        if "list" in argv:
            return '[{"name": "RUNNER_CANONE", "value": "\\"ubuntu-latest\\""}]'
        return "true" if self.private else "false"

    def run(self, argv: Sequence[str], **_: object) -> int:
        self.set.append(argv)
        return 0


def _context(
    root: Path, messages: list[str], github: _GitHub, monkeypatch: pytest.MonkeyPatch
) -> TaskContext:
    ctx = TaskContext(
        "runner_jobs",
        project=Project("repo", str(root), ""),
        log_sink=lambda text, level: messages.append(text),
    )
    monkeypatch.setattr(runners, "_gh", lambda: ["gh"])

    def repo(root: Path) -> tuple[str, str]:
        del root
        return "dueno/repo", "repo"

    monkeypatch.setattr(runners, "_repo", repo)
    monkeypatch.setattr(ctx, "capture", github.capture)
    monkeypatch.setattr(ctx, "run", github.run)
    return ctx


def test_a_public_repo_does_not_move_a_job_to_a_runner_of_its_own(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """In it, anyone's pull request would run on the machine."""
    github = _GitHub(private=False)
    ctx = _context(_repo(tmp_path), [], github, monkeypatch)
    with pytest.raises(TaskError, match="público"):
        runners.runner_jobs(ctx, ["RUNNER_CANONE"], '["self-hosted", "linux"]')
    assert github.set == []


def test_a_private_repo_moves_the_chosen_jobs_and_shows_the_missing(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """It sets the value as GitHub stores it, and names the missing."""
    messages: list[str] = []
    github = _GitHub(private=True)
    ctx = _context(_repo(tmp_path), messages, github, monkeypatch)
    runners.runner_jobs(ctx, ["RUNNER_ANDROID"], '["self-hosted", "linux"]')
    assert github.set == [
        [
            "gh",
            "variable",
            "set",
            "RUNNER_ANDROID",
            "--repo",
            "dueno/repo",
            "--body",
            '["self-hosted", "linux"]',
        ]
    ]
    assert any(m.startswith('RUNNER_ANDROID  ["self-hosted", "linux"]') for m in messages)
    assert any(m.startswith("RUNNER_DESKTOP_MACOS  falta") for m in messages)


def test_runner_py_gets_the_jobs_at_a_time(monkeypatch: pytest.MonkeyPatch) -> None:
    """In WSL and by SSH, runner.py takes them with --jobs."""
    called: list[list[str]] = []
    ctx = TaskContext("install_runner")

    def owner(ctx: TaskContext) -> str:
        del ctx
        return "dueno"

    def tokens(ctx: TaskContext, login: str, chosen: list[str], kind: str) -> str:
        del ctx, login, chosen, kind
        return "token\n"

    def in_wsl(ctx: TaskContext, distro: str, arguments: list[str], tokens: str) -> None:
        del ctx, distro, tokens
        called.append(arguments)

    monkeypatch.setattr(runners, "owner", owner)
    monkeypatch.setattr(runners, "_tokens", tokens)
    monkeypatch.setattr(runners, "_in_wsl", in_wsl)
    runners.install_runner(ctx, machine="wsl", distro="Runner", repositories=["repo"], jobs=2)
    assert called == [["install", "dueno", "repo", "--jobs", "2"]]
    with pytest.raises(TaskError, match="al menos un job"):
        runners.install_runner(ctx, machine="wsl", distro="Runner", repositories=["repo"], jobs=0)
