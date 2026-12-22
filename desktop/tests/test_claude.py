"""Recovering a Claude Code conversation from before its compaction."""

import json
from pathlib import Path

import pytest

from app.services import catalog
from app.services.context import TaskContext
from app.services.projects import Project
from app.services.tasks import claude


def _session(folder: Path, session_id: str, entries: list[dict[str, object]]) -> Path:
    folder.mkdir(parents=True, exist_ok=True)
    path = folder / f"{session_id}.jsonl"
    path.write_text("\n".join(json.dumps(entry) for entry in entries) + "\n", encoding="utf-8")
    return path


def _boundary(when: str) -> dict[str, object]:
    return {"type": "system", "subtype": "compact_boundary", "timestamp": when, "sessionId": "s"}


def _title(text: str) -> dict[str, object]:
    return {"type": "ai-title", "aiTitle": text, "sessionId": "s"}


def test_the_folder_is_the_path_without_case(tmp_path: Path) -> None:
    """The editor writes the drive in lowercase, Windows does not."""
    (tmp_path / "e--Git-repo").mkdir()
    (tmp_path / "e--Git-repo2").mkdir()
    found = claude.project_folders(Path("E:/Git/repo"), tmp_path)
    assert [path.name for path in found] == ["e--Git-repo"]


def test_a_message_that_mentions_the_boundary_is_not_one(tmp_path: Path) -> None:
    """Only the entry's own fields say it is a boundary."""
    source = _session(
        tmp_path,
        "s",
        [
            _title("Primero"),
            {"type": "user", "message": 'hay un "compact_boundary" aquí'},
            _boundary("2026-12-01T10:00:00Z"),
            _title("Segundo"),
            _boundary("2026-12-02T10:00:00Z"),
        ],
    )
    found = claude.compactions(source)
    assert [(c.line, c.title) for c in found] == [(2, "Segundo"), (4, "Segundo")]


def test_the_given_name_wins_even_after_the_boundary(tmp_path: Path) -> None:
    """A fork writes its `/rename` name at the end of the file."""
    source = _session(
        tmp_path,
        "s",
        [
            _title("Generado"),
            _boundary("2026-12-01T10:00:00Z"),
            {"type": "custom-title", "customTitle": "Elegido"},
        ],
    )
    assert [c.title for c in claude.compactions(source)] == ["Elegido"]


def test_without_a_title_it_reads_by_the_first_prompt(tmp_path: Path) -> None:
    """The first prompt the developer wrote, not a command's output."""
    source = _session(
        tmp_path,
        "s",
        [
            {"type": "user", "isMeta": True, "message": {"content": "meta"}},
            {"type": "user", "message": {"content": "<command-name>/model</command-name>"}},
            {
                "type": "user",
                "message": {"content": [{"type": "text", "text": "Arregla  el\nlogin"}]},
            },
            _boundary("2026-12-01T10:00:00Z"),
        ],
    )
    assert [c.title for c in claude.compactions(source)] == ["Arregla el login"]


def test_a_fork_shows_once_under_the_original_name(tmp_path: Path) -> None:
    """Same compaction, same timestamp: the shortest name stays."""
    _session(tmp_path, "a", [_title("Tema"), _boundary("2026-12-01T10:00:00Z")])
    named: dict[str, object] = {"type": "custom-title", "customTitle": "Tema (fork)"}
    _session(tmp_path, "b", [_boundary("2026-12-01T10:00:00Z"), named])
    assert [c.title for c in claude.recent_compactions([tmp_path])] == ["Tema"]


def test_the_newest_compaction_goes_first(tmp_path: Path) -> None:
    """Across sessions, by when they were compacted."""
    _session(tmp_path, "a", [_title("A"), _boundary("2026-12-01T10:00:00Z")])
    _session(tmp_path, "b", [_title("B"), _boundary("2026-12-03T10:00:00Z")])
    _session(tmp_path, "c", [_title("C")])
    assert [c.title for c in claude.recent_compactions([tmp_path])] == ["B", "A"]


def test_the_copy_stops_before_the_chosen_compaction(tmp_path: Path) -> None:
    """The copy has the lines before the boundary, with its own id."""
    source = _session(
        tmp_path,
        "s",
        [
            _title("Tema"),
            {"type": "user", "sessionId": "s"},
            _boundary("2026-12-01T10:00:00Z"),
            {"type": "user", "sessionId": "s"},
        ],
    )
    new_id = claude.copy_before(source, 2)
    lines = (tmp_path / f"{new_id}.jsonl").read_text(encoding="utf-8").splitlines()
    entries = [json.loads(line) for line in lines]
    assert len(entries) == 2
    assert {entry["sessionId"] for entry in entries} == {new_id}
    assert entries[0]["aiTitle"] == "Tema (antes de compactar)"
    assert len(source.read_text(encoding="utf-8").splitlines()) == 4


def test_the_button_copies_the_chosen_one(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    """The axis value names the session and the cut."""
    repo = tmp_path / "repo"
    repo.mkdir()
    folder = tmp_path / "projects" / claude.project_key(repo)
    _session(folder, "s", [_title("Tema"), _boundary("2026-12-01T10:00:00Z")])
    monkeypatch.setattr(claude, "PROJECTS", tmp_path / "projects")
    values, labels = catalog.queried_values(catalog.CLAUDE_COMPACTIONS, root=repo)
    assert values == ["s:1"]
    assert labels["s:1"].endswith("  ·  Tema")
    ctx = TaskContext("recover_session", project=Project("repo", str(repo), "blue"))
    new_id = claude.recover_session(ctx, conversation="s:1")
    assert (folder / f"{new_id}.jsonl").read_text(encoding="utf-8").count("\n") == 1


def test_a_changed_conversation_is_read_again(tmp_path: Path) -> None:
    """One that did not change is not: a compaction added shows."""
    source = _session(tmp_path, "s", [_title("Tema"), _boundary("2026-12-01T10:00:00Z")])
    assert len(claude.compactions(source)) == 1
    with source.open("a", encoding="utf-8") as tail:
        tail.write(json.dumps(_boundary("2026-12-02T10:00:00Z")) + "\n")
    assert len(claude.compactions(source)) == 2


def test_every_repo_goes_by_its_folder(tmp_path: Path) -> None:
    """Both cases of the drive are one repo; its folder, from `cwd`.

    A later `cwd` may be a subfolder: the first that gives the name.
    """
    repo = tmp_path / "Git" / "uno-dos"
    key = claude.project_key(repo)
    projects = tmp_path / "projects"
    _session(
        projects / key,
        "a",
        [
            {"type": "user", "cwd": str(repo / "desktop")},
            {"type": "user", "cwd": str(repo)},
            _title("A"),
            _boundary("2026-12-01T10:00:00Z"),
        ],
    )
    _session(projects / key.lower(), "b", [_title("B"), _boundary("2026-12-03T10:00:00Z")])
    _session(projects / "otro", "c", [_title("C")])
    found = claude.every_compaction(projects)
    assert [(k, path, [c.title for c in recent]) for k, path, recent in found] == [
        (key.lower(), str(repo), ["B", "A"])
    ]


def test_the_machine_button_copies_one_of_any_repo(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """«Repositorio» and «Conversación» are the parts of the value."""
    projects = tmp_path / "projects"
    repos = {name: tmp_path / name for name in ("uno", "dos")}
    for name, when in (("uno", "2026-12-01T10:00:00Z"), ("dos", "2026-12-02T10:00:00Z")):
        folder = projects / claude.project_key(repos[name])
        cwd: dict[str, object] = {"type": "user", "cwd": str(repos[name])}
        entries = [cwd, _title(name), _boundary(when)]
        _session(folder, name, entries)
    monkeypatch.setattr(claude, "PROJECTS", projects)
    values, labels = catalog.queried_values(catalog.CLAUDE_ALL_COMPACTIONS)
    first = claude.project_key(repos["uno"]).lower()
    second = claude.project_key(repos["dos"]).lower()
    assert values == [f"{second};dos:2", f"{first};uno:2"]
    assert labels[first] == str(repos["uno"])
    assert labels["uno:2"].endswith("  ·  uno")
    messages: list[str] = []
    ctx = TaskContext("recover_any_session", log_sink=lambda text, level: messages.append(text))
    new_id = claude.recover_any_session(ctx, conversation=f"{first};uno:2")
    copy = projects / claude.project_key(repos["uno"]) / f"{new_id}.jsonl"
    assert copy.read_text(encoding="utf-8").count("\n") == 2
    assert messages[-2:] == [f"Se abre desde {repos['uno']}:", f"claude --resume {new_id}"]
