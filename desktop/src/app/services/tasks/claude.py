"""Claude Code conversations of the open repo.

Claude Code keeps each conversation as a `.jsonl` under
`~/.claude/projects/<folder>/`, where the folder is the repo's path
with every character that is not a letter or a digit turned into `-`.
A compaction leaves a `compact_boundary` entry in it, and the lines
before that entry are the conversation as it was before being
summarized.

`recover_session` copies a conversation up to one of those entries as
a new one, so `claude --resume` opens it without the summary. The
original is not touched.
"""

from __future__ import annotations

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

    The word also appears inside messages that talk about it: only the
    entry's own fields say it is a boundary.
    """
    lines = path.read_text(encoding="utf-8").splitlines()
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
    chosen = chosen or recent[0]
    new_id = copy_before(chosen.session, chosen.line)
    ctx.ok(
        QCoreApplication.translate("claude", "«{0}» copiada hasta antes de compactarse.").format(
            chosen.title
        )
    )
    ctx.info(f"claude --resume {new_id}")
    return new_id


def bind_all() -> None:
    """Register the group's functions in the catalog."""
    registry.bind("recover_session", recover_session)
