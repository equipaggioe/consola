"""The run of release.yml that a tag fires, and what the tag carries."""

import subprocess
from pathlib import Path

import pytest

from app.services.context import TaskContext
from app.services.errors import TaskError
from app.services.projects import Project
from app.services.tasks import vps_release


def test_the_run_is_found_by_the_path_of_its_workflow() -> None:
    """The run of release.yml is the newest with its path."""
    answer = {
        "workflow_runs": [
            {"id": 3, "path": ".github/workflows/ci.yml", "head_sha": "a"},
            {"id": 2, "path": ".github/workflows/release.yml", "head_sha": "a"},
            {"id": 1, "path": ".github/workflows/release.yml", "head_sha": "a"},
        ]
    }
    assert vps_release.release_run(answer, "a") == "2"


def test_without_the_run_it_is_empty() -> None:
    """Before GitHub creates the run there is none."""
    assert vps_release.release_run({"workflow_runs": []}, "a") == ""


def test_the_run_of_an_old_tag_with_the_same_name_is_not_the_run() -> None:
    """The deleted v0.1.3 of 2026-11-02 left a run with that name."""
    old = {"id": 41429889281, "path": ".github/workflows/release.yml", "head_sha": "c2e01ba"}
    assert vps_release.release_run({"workflow_runs": [old]}, "9f00e1d") == ""


def _dirty_repo(tmp_path: Path) -> Path:
    """Return a git repo with a commit and a change not committed."""
    for command in (
        ["git", "init", "-q", "-b", "main"],
        [
            "git",
            "-c",
            "user.name=p",
            "-c",
            "user.email=p@p",
            "commit",
            "-q",
            "--allow-empty",
            "-m",
            "a",
        ],
    ):
        subprocess.run(command, cwd=tmp_path, check=True)
    (tmp_path / "nuevo.txt").write_text("x", encoding="utf-8")
    return tmp_path


def _context(root: Path, answer: str, messages: list[str]) -> TaskContext:
    return TaskContext(
        "publish_release",
        project=Project("repo", str(root), ""),
        log_sink=lambda text, level: messages.append(text),
        ask_sink=lambda question, kind, danger, expect: answer,
    )


def test_uncommitted_changes_stop_without_asking(tmp_path: Path) -> None:
    """Uncommitted changes stop it, with the files, and ask nothing."""
    messages: list[str] = []
    ctx = _context(_dirty_repo(tmp_path), "sí", messages)
    with pytest.raises(TaskError, match="nuevo.txt") as stopped:
        vps_release._pushed(ctx)
    assert "Ignorar cambios sin commitear" in str(stopped.value)


def test_uncommitted_changes_only_warn_if_ignored(tmp_path: Path) -> None:
    """Ignoring them, they warn and it goes on."""
    messages: list[str] = []
    ctx = _context(_dirty_repo(tmp_path), "no", messages)
    # Past the changes, the repo without origin stops at the fetch.
    with pytest.raises(TaskError) as stopped:
        vps_release._pushed(ctx, ignore_changes=True)
    assert "nuevo.txt" not in str(stopped.value)
    assert any("nuevo.txt" in text for text in messages)


def test_force_reset_stops_on_changes_without_asking(tmp_path: Path) -> None:
    """Uncommitted changes stop the reset, unless it discards them."""
    from app.services.tasks import git

    messages: list[str] = []
    ctx = _context(_dirty_repo(tmp_path), "sí", messages)
    with pytest.raises(TaskError, match="nuevo.txt") as stopped:
        git.force_reset(ctx)
    assert "Descartar cambios sin commitear" in str(stopped.value)


def _token_context(
    root: Path, monkeypatch: pytest.MonkeyPatch
) -> tuple[TaskContext, list[tuple[list[str], str]], list[str]]:
    """Return a context with GITHUB_TOKEN, the gh calls and the log."""
    from app.services.envfile import Config

    messages: list[str] = []
    ctx = TaskContext(
        "upload_token",
        project=Project("repo", str(root), ""),
        config=Config({"GITHUB_TOKEN": "gho_token"}),
        log_sink=lambda msg, level: messages.append(msg),
    )
    calls: list[tuple[list[str], str]] = []

    def run(argv: list[str], **kwargs: str) -> int:
        calls.append((list(argv), kwargs["stdin_text"]))
        return 0

    monkeypatch.setattr(ctx, "run", run)
    return ctx, calls, messages


def test_the_token_goes_to_equipaggio_token(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """GITHUB_TOKEN goes by stdin to the secret the workflows read."""
    workflows = tmp_path / ".github" / "workflows"
    workflows.mkdir(parents=True)
    (workflows / "ci.yml").write_text(
        "env:\n  EQUIPAGGIO_TOKEN: ${{ secrets.EQUIPAGGIO_TOKEN }}\n", encoding="utf-8"
    )
    monkeypatch.setattr(vps_release, "_gh", lambda: ["gh"])

    def repo(root: Path) -> tuple[str, str]:
        return "owner/repo", "repo"

    monkeypatch.setattr(vps_release, "_repo", repo)
    ctx, calls, messages = _token_context(tmp_path, monkeypatch)
    vps_release.upload_token(ctx)
    assert calls == [
        (["gh", "secret", "set", "EQUIPAGGIO_TOKEN", "--repo", "owner/repo"], "gho_token")
    ]
    assert not any("gho_token" in message for message in messages)


def test_a_repo_whose_workflows_do_not_read_it_stops(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Without a workflow that reads the secret, nothing goes to gh."""
    workflows = tmp_path / ".github" / "workflows"
    workflows.mkdir(parents=True)
    (workflows / "ci.yml").write_text("jobs: {}\n", encoding="utf-8")
    monkeypatch.setattr(vps_release, "_gh", lambda: ["gh"])
    ctx, calls, _ = _token_context(tmp_path, monkeypatch)
    with pytest.raises(TaskError, match="secrets.EQUIPAGGIO_TOKEN"):
        vps_release.upload_token(ctx)
    assert calls == []
