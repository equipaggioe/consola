"""Claude Code conversations of the open repo.

Claude Code keeps each conversation as a `.jsonl` under
`~/.claude/projects/<folder>/`, where the folder is the repo's path
with every character that is not a letter or a digit turned into `-`.
A compaction leaves a `compact_boundary` entry in it, and the lines
before that entry are the conversation as it was before being
summarized.

`recover_session` copies a conversation of the open repo up to one of
those entries as a new one, so `claude --resume` opens it without the
summary. `recover_any_session` does the same with any repo of this
machine. The original is not touched.
"""

from __future__ import annotations

import itertools
import json
import re
import uuid
from dataclasses import dataclass
from pathlib import Path

from PySide6.QtCore import QCoreApplication

from app.services.context import TaskContext
from app.services.errors import TaskError
from app.services.registry import registry

PROJECTS = Path.home() / ".claude" / "projects"
# How many compactions the button offers: the latest are the ones that
# get recovered, and an older one is still reachable by its session.
RECENT = 15
# What `compactions` found in each file, by its modification and size:
# a conversation that did not change is not read again. The machine's
# button reads every conversation of this machine each time it shows.
_read: dict[Path, tuple[tuple[int, int], list[Compaction]]] = {}
# The folder of each repo, by its key, once a conversation said it
# (`repo_path`): it does not change.
_paths: dict[str, str] = {}


@dataclass(frozen=True)
class Compaction:
    """A compaction of a conversation, and what it is called."""

    session: Path
    line: int  # the boundary's line: the copy keeps the lines before it
    when: str  # the boundary's ISO timestamp
    title: str

    @property
    def value(self) -> str:
        """Return the axis value: the session's id and the cut."""
        return f"{self.session.stem}:{self.line}"


def project_key(root: Path) -> str:
    """Return the name of the repo's folder under `PROJECTS`."""
    return re.sub(r"[^A-Za-z0-9]", "-", str(root))


def project_folders(root: Path, projects: Path | None = None) -> list[Path]:
    """Return the folders where Claude Code keeps the repo's sessions.

    The drive letter's case depends on who opened the session (the
    editor writes it in lowercase, the terminal as Windows has it), so
    the name is compared without case and both folders count.
    """
    projects = projects or PROJECTS
    key = project_key(root).lower()
    if not projects.is_dir():
        return []
    return [path for path in projects.iterdir() if path.is_dir() and path.name.lower() == key]


def _entries(lines: list[str], *words: str) -> list[tuple[int, dict[str, object]]]:
    """Return the entries whose line contains one of the words.

    Only those are parsed: reading every entry of a long conversation
    is what makes the panel slow.
    """
    found: list[tuple[int, dict[str, object]]] = []
    for number, line in enumerate(lines):
        if not any(word in line for word in words):
            continue
        try:
            found.append((number, json.loads(line)))
        except json.JSONDecodeError:
            continue
    return found


def _first_prompt(lines: list[str]) -> str:
    """Return the start of the first thing the developer wrote."""
    for _, entry in _entries(lines, '"user"'):
        if entry.get("type") != "user":
            continue
        message = entry.get("message")
        content = message.get("content") if isinstance(message, dict) else None
        if isinstance(content, list):
            content = next(
                (p.get("text") for p in content if isinstance(p, dict) and p.get("text")), None
            )
        if entry.get("isMeta") or not isinstance(content, str):
            continue
        text = " ".join(content.split())
        if text and not text.startswith("<"):
            return text if len(text) <= 60 else text[:59] + "…"
    return ""


def title_of(lines: list[str]) -> str:
    """Return the conversation's name, the one `claude --resume` shows.

    A name given with `/rename` wins over the generated one. Both are
    written when they change, and a fork writes its name at the end, so
    it is the last one of the whole file and not the one before a
    compaction. A conversation without either reads by its first
    prompt.
    """
    custom = ai = ""
    for _, entry in _entries(lines, "custom-title", "ai-title"):
        if entry.get("type") == "custom-title" and entry.get("customTitle"):
            custom = str(entry["customTitle"])
        elif entry.get("type") == "ai-title" and entry.get("aiTitle"):
            ai = str(entry["aiTitle"])
    return custom or ai or _first_prompt(lines)


def compactions(path: Path) -> list[Compaction]:
    """Return the conversation's compactions, oldest first.

    A file without the word is not decoded, and one that did not change
    since it was read is not read again (`_read`).
    """
    stat = path.stat()
    stamp = (stat.st_mtime_ns, stat.st_size)
    kept = _read.get(path)
    if kept is not None and kept[0] == stamp:
        return kept[1]
    data = path.read_bytes()
    found = _boundaries(path, data.decode("utf-8")) if b"compact_boundary" in data else []
    _read[path] = (stamp, found)
    return found


def _boundaries(path: Path, text: str) -> list[Compaction]:
    """Return the compactions the conversation's text has.

    The word also appears inside messages that talk about it: only the
    entry's own fields say it is a boundary.
    """
    lines = text.splitlines()
    found = [
        (number, str(entry.get("timestamp", "")))
        for number, entry in _entries(lines, "compact_boundary")
        if entry.get("type") == "system" and entry.get("subtype") == "compact_boundary"
    ]
    if not found:
        return []
    title = title_of(lines) or path.stem[:8]
    return [Compaction(path, number, when, title) for number, when in found]


def recent_compactions(folders: list[Path], limit: int = RECENT) -> list[Compaction]:
    """Return the latest compactions of the folders, newest first.

    A fork copies the compactions of its original with the same
    timestamp, and the lines before them are the same conversation: it
    shows once, under the shortest name, which is the original's and
    not «… (fork)».
    """
    unique: dict[str, Compaction] = {}
    for folder in folders:
        for path in folder.glob("*.jsonl"):
            for compaction in compactions(path):
                seen = unique.get(compaction.when)
                if seen is None or len(compaction.title) < len(seen.title):
                    unique[compaction.when] = compaction
    return sorted(unique.values(), key=lambda c: c.when, reverse=True)[:limit]


def every_compaction(projects: Path | None = None) -> list[tuple[str, str, list[Compaction]]]:
    """Return each repo with compacted conversations, and the latest.

    Each goes with its key, the name of its folders under `PROJECTS` in
    lowercase (`project_folders`), and its folder (`repo_path`).
    """
    projects = projects or PROJECTS
    if not projects.is_dir():
        return []
    folders: dict[str, list[Path]] = {}
    for path in sorted(projects.iterdir()):
        if path.is_dir():
            folders.setdefault(path.name.lower(), []).append(path)
    found: list[tuple[str, str, list[Compaction]]] = []
    for key, same in folders.items():
        recent = recent_compactions(same)
        if recent:
            found.append((key, repo_path(key, same), recent))
    return found


def any_value(key: str, compaction: Compaction) -> str:
    """Return the value of the machine's axis: the repo, and the cut.

    «Repositorio» and «Conversación» are its two parts
    (`catalog.CLAUDE_FACETS`).
    """
    return f"{key};{compaction.value}"


def repo_path(key: str, folders: list[Path]) -> str:
    """Return the repo's folder, as its conversations recorded it.

    The name under `PROJECTS` cannot be read back: every character that
    is not a letter or a digit became `-`. The first `cwd` that gives
    that name is the folder; a later one may be a subfolder the session
    moved to. With none, the name as it is, until one says it.
    """
    if key in _paths:
        return _paths[key]
    found = folders[0].name if folders else key
    for path in sorted(p for folder in folders for p in folder.glob("*.jsonl")):
        with path.open(encoding="utf-8", errors="replace") as lines:
            cwd = next(
                (
                    each
                    for line in itertools.islice(lines, 50)
                    if '"cwd"' in line
                    and isinstance(each := _cwd(line), str)
                    and project_key(Path(each)).lower() == key
                ),
                None,
            )
        if cwd is not None:
            _paths[key] = cwd
            return cwd
    return found


def _cwd(line: str) -> object:
    """Return the `cwd` of an entry, or None."""
    try:
        entry = json.loads(line)
    except json.JSONDecodeError:
        return None
    return entry.get("cwd") if isinstance(entry, dict) else None


def copy_before(source: Path, cut: int) -> str:
    """Copy the conversation's lines before `cut` and return the new id.

    The copy gets its own `sessionId`, and its title says it is from
    before compacting, to tell it apart from the original.
    """
    old_id = source.stem
    new_id = str(uuid.uuid4())
    out: list[str] = []
    for line in source.read_text(encoding="utf-8").splitlines()[:cut]:
        entry = json.loads(line)
        if entry.get("sessionId") == old_id:
            entry["sessionId"] = new_id
        if entry.get("type") == "ai-title":
            entry["aiTitle"] = f"{entry['aiTitle']} (antes de compactar)"
        out.append(json.dumps(entry, ensure_ascii=False))
    (source.parent / f"{new_id}.jsonl").write_text("\n".join(out) + "\n", encoding="utf-8")
    return new_id


def recover_session(ctx: TaskContext, conversation: str = "") -> str:
    """Copy a conversation of the repo from before it was compacted.

    `conversation` is a value of the axis; empty is the latest
    compaction. It returns the new session's id, and the log gives the
    command that opens it.
    """
    recent = recent_compactions(project_folders(ctx.root))
    if not recent:
        raise TaskError(
            QCoreApplication.translate(
                "claude", "Ninguna conversación de Claude Code de este repo se compactó."
            )
        )
    chosen = next((c for c in recent if c.value == conversation), None)
    if conversation and chosen is None:
        raise TaskError(
            QCoreApplication.translate(
                "claude", "Ya no está la conversación elegida: vuelve a cargar la lista."
            )
        )
    new_id = _copy(ctx, chosen or recent[0])
    ctx.info(f"claude --resume {new_id}")
    return new_id


def recover_any_session(
    ctx: TaskContext, which: str = "latest", conversation: str = "", file: str = ""
) -> str:
    """Copy a conversation of any repo from before it was compacted.

    `which` says which: the latest compaction of all (`latest`), one of
    the axis (`listed`, `conversation` is its value, `any_value`), or
    the latest of a conversation's file (`file`). It returns the new
    session's id, and the log gives the repo's folder and the command
    that opens it there.
    """
    if which == "file":
        path, compaction = _of_file(file)
    else:
        path, compaction = _of_list(conversation if which == "listed" else "")
    new_id = _copy(ctx, compaction)
    ctx.info(QCoreApplication.translate("claude", "Se abre desde {0}:").format(path))
    ctx.info(f"claude --resume {new_id}")
    return new_id


def _of_list(conversation: str) -> tuple[str, Compaction]:
    """Return the repo's folder and the compaction the value names.

    Empty, the latest compaction of all.
    """
    every = sorted(
        ((path, c, any_value(key, c)) for key, path, recent in every_compaction() for c in recent),
        key=lambda found: found[1].when,
        reverse=True,
    )
    if not every:
        raise TaskError(
            QCoreApplication.translate(
                "claude", "Ninguna conversación de Claude Code de este equipo se compactó."
            )
        )
    chosen = next((found for found in every if found[2] == conversation), None)
    if conversation and chosen is None:
        raise TaskError(
            QCoreApplication.translate(
                "claude", "Ya no está la conversación elegida: vuelve a cargar la lista."
            )
        )
    path, compaction, _value = chosen or every[0]
    return path, compaction


def _of_file(file: str) -> tuple[str, Compaction]:
    """Return the repo's folder and the latest compaction of a file.

    The file explorer copies a path between quotes: they go. It has to
    be a conversation of a folder of `PROJECTS`, because the copy goes
    next to it and `claude --resume` looks for it there.
    """
    path = Path(file.strip().strip('"'))
    if not path.is_file():
        raise TaskError(QCoreApplication.translate("claude", "No existe {0}.").format(path))
    folder = path.parent
    if path.suffix != ".jsonl" or folder.parent.resolve() != PROJECTS.resolve():
        raise TaskError(
            QCoreApplication.translate(
                "claude",
                "{0} no es una conversación de Claude Code: son los .jsonl de las carpetas "
                "de {1}.",
            ).format(path, PROJECTS)
        )
    found = compactions(path)
    if not found:
        raise TaskError(
            QCoreApplication.translate("claude", "{0} no se compactó nunca.").format(path.name)
        )
    key = folder.name.lower()
    same = [f for f in PROJECTS.iterdir() if f.is_dir() and f.name.lower() == key]
    return repo_path(key, same), found[-1]


def _copy(ctx: TaskContext, chosen: Compaction) -> str:
    """Copy the conversation up to the compaction; return the new id."""
    new_id = copy_before(chosen.session, chosen.line)
    ctx.ok(
        QCoreApplication.translate("claude", "«{0}» copiada hasta antes de compactarse.").format(
            chosen.title
        )
    )
    return new_id


def bind_all() -> None:
    """Register the group's functions in the catalog."""
    registry.bind("recover_session", recover_session)
    registry.bind("recover_any_session", recover_any_session)
