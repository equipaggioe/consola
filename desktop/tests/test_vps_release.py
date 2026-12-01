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


def test_uncommitted_changes_ask_and_a_no_stops(tmp_path: Path) -> None:
    """Uncommitted changes show and ask; a no stops it."""
    messages: list[str] = []
    ctx = _context(_dirty_repo(tmp_path), "no", messages)
    with pytest.raises(TaskError, match="cancelada"):
        vps_release._pushed(ctx)
    assert any("nuevo.txt" in text for text in messages)


def test_uncommitted_changes_go_on_with_a_warning_if_the_axis_says_so(tmp_path: Path) -> None:
    """With «Seguir sin ellos» it warns and goes on, without asking."""
    messages: list[str] = []
    ctx = _context(_dirty_repo(tmp_path), "no", messages)
    # Past the changes, the repo without origin stops at the fetch.
    with pytest.raises(TaskError) as stopped:
        vps_release._pushed(ctx, ignore_changes=True)
    assert "cancelada" not in str(stopped.value)
    assert any("nuevo.txt" in text for text in messages)
