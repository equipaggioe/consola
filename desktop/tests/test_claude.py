"""Recovering a Claude Code conversation from before its compaction."""

import json
from pathlib import Path

import pytest
from PySide6.QtCore import QSettings
from pytestqt.qtbot import QtBot

from app.services import catalog, params_store
from app.services.context import TaskContext
from app.services.errors import TaskError
from app.services.projects import Project
from app.services.registry import registry
from app.services.tasks import claude
from app.widgets.params_panel import ParamsPanel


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
    new_id = claude.recover_any_session(ctx, which="listed", conversation=f"{first};uno:2")
    copy = projects / claude.project_key(repos["uno"]) / f"{new_id}.jsonl"
    assert copy.read_text(encoding="utf-8").count("\n") == 2
    assert messages[-2:] == [f"Se abre desde {repos['uno']}:", f"claude --resume {new_id}"]


def _two_repos(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> dict[str, Path]:
    """Return the conversation of two repos, «dos» the newest."""
    projects = tmp_path / "projects"
    monkeypatch.setattr(claude, "PROJECTS", projects)
    found: dict[str, Path] = {}
    for name, when in (("uno", "2026-12-01T10:00:00Z"), ("dos", "2026-12-02T10:00:00Z")):
        repo = tmp_path / name
        cwd: dict[str, object] = {"type": "user", "cwd": str(repo)}
        found[name] = _session(
            projects / claude.project_key(repo), name, [cwd, _title(name), _boundary(when)]
        )
    return found


def test_by_default_it_copies_the_latest_compacted(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Of every repo of this machine."""
    sessions = _two_repos(tmp_path, monkeypatch)
    new_id = claude.recover_any_session(TaskContext("recover_any_session"))
    assert (sessions["dos"].parent / f"{new_id}.jsonl").is_file()


def test_a_file_gives_its_latest_compaction(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """As the file explorer copies it, between quotes."""
    sessions = _two_repos(tmp_path, monkeypatch)
    messages: list[str] = []
    ctx = TaskContext("recover_any_session", log_sink=lambda text, level: messages.append(text))
    new_id = claude.recover_any_session(ctx, which="file", file=f'"{sessions["uno"]}"')
    copy = sessions["uno"].parent / f"{new_id}.jsonl"
    assert len(copy.read_text(encoding="utf-8").splitlines()) == 2
    assert messages[-2] == f"Se abre desde {tmp_path / 'uno'}:"


def test_a_file_out_of_the_conversations_is_refused(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Its copy would go where `claude --resume` does not look."""
    sessions = _two_repos(tmp_path, monkeypatch)
    loose = tmp_path / "suelta.jsonl"
    loose.write_bytes(sessions["uno"].read_bytes())
    ctx = TaskContext("recover_any_session")
    with pytest.raises(TaskError, match="no es una conversación"):
        claude.recover_any_session(ctx, which="file", file=str(loose))
    with pytest.raises(TaskError, match="No existe"):
        claude.recover_any_session(ctx, which="file", file=str(tmp_path / "no.jsonl"))
    plain = _session(sessions["uno"].parent, "sin", [_title("Sin")])
    with pytest.raises(TaskError, match="no se compactó"):
        claude.recover_any_session(ctx, which="file", file=str(plain))


def test_the_lists_and_the_file_follow_which(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, qtbot: QtBot
) -> None:
    """Off with «Última compactada»: the function gets nothing."""
    QSettings.setDefaultFormat(QSettings.Format.IniFormat)
    QSettings.setPath(QSettings.Format.IniFormat, QSettings.Scope.UserScope, str(tmp_path))
    catalog.load_catalog()
    _two_repos(tmp_path, monkeypatch)
    capability = registry.get_capability("recover_any_session")
    assert capability is not None
    panel = ParamsPanel(capability, None, 140, ())
    qtbot.addWidget(panel)
    qtbot.waitUntil(lambda: not panel._loading, timeout=10000)
    combos = panel._facets["conversation"]
    file = panel._fields["file"]
    assert panel.option_value("which") == "latest"
    assert not any(c.isEnabled() for c in combos.values())
    assert not file.isEnabled()
    assert file.toolTip() == "Solo con «De archivo»."
    kwargs = capability.kwargs_from(panel.payload())
    assert (kwargs["conversation"], kwargs["file"]) == ("", "")
    assert panel.blockers() == []
    panel._options["which"]["listed"].setChecked(True)
    assert all(c.isEnabled() for c in combos.values())
    assert capability.kwargs_from(panel.payload())["conversation"].endswith(";dos:2")
    panel._options["which"]["file"].setChecked(True)
    assert file.isEnabled()
    assert panel.blockers() == ["escribe archivo"]
    params_store.flush()
