"""The conventions of canone, read from its pages.

`load` turns each page into sections and each section into conventions:
a bullet, a numbered item, a table, a tree or a paragraph. All of the
text of a page ends in one, or in the notes of its section («Estándar:»,
«Contrato:», «Plantilla:»), so what the reader does not see is only
«Cumplimiento», which is about tools.

It only reads: whether the user has read one is not in canone but in
`services/readings.py`.
"""

from __future__ import annotations

import html
import re
from collections.abc import Iterable, Iterator
from dataclasses import dataclass, field
from functools import cached_property, lru_cache
from pathlib import Path, PurePosixPath

from PySide6.QtCore import QCoreApplication

from app.services.errors import TaskError

PLATFORMS = "plataformas"
# The pages that are not of a platform. canone's README is about canone
# itself, and `plataformas/README.md`, about how its pages are written.
GENERAL = ("principios.md", "repositorio.md", "documentacion.md", "stack.md")
SOURCES = "fuentes/"

BULLET = "bullet"
NUMBERED = "numbered"
TABLE = "table"
TREE = "tree"
PARAGRAPH = "paragraph"

# Its rows name tools, and no convention.
_COMPLIANCE = "Cumplimiento"
CONTRACT = "Contrato"
_NOTE = re.compile(r"(Estándar|Estándares|Contrato|Plantilla|Página)\b[^:.]{0,3}:")
_NUMBERED = re.compile(r"\d+\. ")
_HEADING = re.compile(r"(#{1,6}) +(.+?)\s*$")
# A link, whose text may hold brackets of its own.
LINK = re.compile(r"\[((?:[^\[\]]|\[[^\[\]]*\])*)\]\(([^()\s]+(?:\([^()\s]*\)[^()\s]*)*)\)")
# As `verificar.py` of canone reads the text of an origin.
_NUMBER = re.compile(r"§\s*([A-Z\d]+(?:[.-]\d+)*)")
_TITLE = re.compile(r"\*([^*]+)\*")
# How much of a source shows: a section of a standard may go on for
# pages, and its file is one click away.
_FRAGMENT_LINES = 60


@dataclass(frozen=True)
class Source:
    """The origin of a convention: a file of `fuentes/` and a part."""

    name: str
    path: str  # from the root of canone
    parts: tuple[str, ...]  # titles, or numbers as `§4.1.3`


@dataclass(frozen=True)
class Convention:
    """One convention, with its text as canone writes it."""

    page: str  # from the root of canone: `plataformas/qt.md`
    section: str
    heading: str  # the last heading above it: the section's, or a `###`
    text: str
    line: int  # of its first line in the page
    kind: str
    # The paragraph that introduces the list it is in, if there is one.
    lead: str = ""

    @property
    def key(self) -> tuple[str, str, str]:
        """Return what tells it from the others: it has no id."""
        return self.page, self.section, self.text

    @property
    def body(self) -> str:
        """Return its text without the dash of its list."""
        return self.text[2:] if self.kind == BULLET else self.text

    @cached_property
    def links(self) -> list[tuple[str, str]]:
        """Return the text and the target of each link."""
        return [(m[1], m[2]) for m in LINK.finditer(self.text)]

    @cached_property
    def sources(self) -> list[Source]:
        """Return its origins. A convention of canone's own has none."""
        found = []
        for name, target in self.links:
            path = resolve(self.page, target)[0]
            if path.startswith(SOURCES):
                parts = [f"§{n}" for n in _NUMBER.findall(name)] + _TITLE.findall(name)
                found.append(Source(plain(name), path, tuple(parts)))
        return found


@dataclass
class Section:
    """A `##` of a page. The first, untitled, is what goes before."""

    page: str
    title: str
    line: int = 1
    notes: list[str] = field(default_factory=list)
    # The line of each note.
    note_lines: list[int] = field(default_factory=list)
    conventions: list[Convention] = field(default_factory=list)

    @property
    def has_contract(self) -> bool:
        """Return whether it fulfills a section of a shared page."""
        return any(note.startswith(CONTRACT) for note in self.notes)


@dataclass
class Page:
    """A page of canone."""

    name: str
    title: str
    sections: list[Section]


@dataclass
class Library:
    """What a reading of canone found."""

    root: Path
    pages: list[Page]
    # The ADRs that name a section, by its page and its anchor.
    decisions: dict[tuple[str, str], list[tuple[str, str]]]
    # When each page last changed, to know whether to read them again.
    stamp: tuple[tuple[str, int], ...]

    @cached_property
    def conventions(self) -> list[Convention]:
        """Return them all, in the order of the pages."""
        return [c for page in self.pages for s in page.sections for c in s.conventions]


def read(root: Path) -> Library:
    """Read the pages of canone, and which ADRs name each section."""
    pages = load(root)
    return Library(root, pages, _decisions(root, pages), stamp(root))


def stamp(root: Path) -> tuple[tuple[str, int], ...]:
    """Return when each page last changed."""
    return tuple((path.name, path.stat().st_mtime_ns) for path in files(root))


def is_canone(root: Path) -> bool:
    """Return whether it is canone, by what this module reads."""
    return (root / PLATFORMS / "README.md").is_file() and all(
        (root / name).is_file() for name in GENERAL
    )


def files(root: Path) -> list[Path]:
    """Return the pages: first the general ones, then the platforms."""
    platforms = sorted(p for p in (root / PLATFORMS).glob("*.md") if p.name != "README.md")
    return [*(root / name for name in GENERAL), *platforms]


def load(root: Path) -> list[Page]:
    """Read every page. It fails if the folder is not canone."""
    if not is_canone(root):
        raise TaskError(
            QCoreApplication.translate(
                "conventions",
                "{0} no es canone: «Carpeta de canone» tiene que ser la carpeta de canone.",
            ).format(root)
        )
    return [
        parse(path.relative_to(root).as_posix(), path.read_text(encoding="utf-8"))
        for path in files(root)
    ]


# --- reading a page ---


def parse(name: str, text: str) -> Page:
    """Turn the text of a page into its sections and conventions."""
    title = PurePosixPath(name).stem
    section = Section(name, "")
    sections = [section]
    heading = ""
    lead = ""
    pending: tuple[int, str] | None = None  # a paragraph that ends in «:»

    def add(line: int, kind: str, block: str, above: str = "") -> None:
        section.conventions.append(
            Convention(name, section.title, heading, block, line, kind, above)
        )

    for line, kind, block in _blocks(text.splitlines()):
        if pending is not None and kind in (TABLE, TREE):
            # What introduces a table or a tree is part of it.
            add(pending[0], kind, f"{pending[1]}\n\n{block}")
            pending = None
            continue
        if pending is not None:
            add(pending[0], PARAGRAPH, pending[1])
            lead = pending[1] if kind in (BULLET, NUMBERED) else ""
            pending = None
        elif kind not in (BULLET, NUMBERED):
            lead = ""
        if kind == "heading":
            level, heading = len(block.split(" ", 1)[0]), block.split(" ", 1)[1].strip()
            if level == 1:
                title = heading
                heading = ""
            elif level == 2:
                section = Section(name, heading, line)
                sections.append(section)
        elif kind == PARAGRAPH and _NOTE.match(block):
            section.notes.append(block)
            section.note_lines.append(line)
        elif kind == PARAGRAPH and block.endswith(":"):
            pending = (line, block)
        else:
            add(line, kind, block, lead)
    if pending is not None:
        add(pending[0], PARAGRAPH, pending[1])
    for part in sections:
        if not part.conventions:
            # A section that is only its notes shows them as its text.
            part.conventions = [
                Convention(name, part.title, part.title, note, line, PARAGRAPH)
                for line, note in zip(part.note_lines, part.notes, strict=True)
            ]
    return Page(name, title, [s for s in sections if s.conventions and s.title != _COMPLIANCE])


def _kind(line: str) -> str:
    # What kind of block a line starts.
    if line.startswith("```"):
        return TREE
    if _HEADING.match(line):
        return "heading"
    if line.startswith("- "):
        return BULLET
    if line.startswith("|"):
        return TABLE
    return NUMBERED if _NUMBERED.match(line) else PARAGRAPH


def _blocks(lines: list[str]) -> Iterator[tuple[int, str, str]]:
    """Yield the line, the kind and the text of each block."""
    at = 0
    while at < len(lines):
        if not lines[at].strip():
            at += 1
            continue
        start, kind = at, _kind(lines[at])
        at += 1
        if kind == TREE:
            while at < len(lines) and not lines[at].startswith("```"):
                at += 1
            at += 1  # the closing fence
        elif kind in (BULLET, NUMBERED):
            # Its item goes on while the lines are indented, across the
            # blank ones between its paragraphs.
            end = at
            while at < len(lines) and (not lines[at].strip() or lines[at][0] == " "):
                at += 1
                if lines[at - 1].strip():
                    end = at
            at = end
        elif kind != "heading":
            while at < len(lines) and lines[at].strip() and _kind(lines[at]) == kind:
                at += 1
        yield start + 1, kind, "\n".join(lines[start:at])


# --- the decisions ---

_ANCHOR = re.compile(r"\]\((?:\.\./)*([\w/]+\.md)#([^)]+)\)")
# «Pruebas» de `sveltekit.md`, or fastapi.md, «Proyecto».
_NAMED = re.compile(
    r"«([^»]+)»,? de (?:\[?`?)?(?:plataformas/)?(\w+\.md)"
    r"|(?:plataformas/)?(\w+\.md)[`)\]]*,? «([^»]+)»"
)


def _decisions(root: Path, pages: list[Page]) -> dict[tuple[str, str], list[tuple[str, str]]]:
    """Return the path and the title of the ADRs that name a section.

    By a link to its anchor or by its name beside the page's, which are
    the two forms canone uses.
    """
    by_name = {PurePosixPath(page.name).name: page.name for page in pages}
    found: dict[tuple[str, str], list[tuple[str, str]]] = {}
    for path in sorted((root / "adr").glob("[0-9]*.md")):
        text = path.read_text(encoding="utf-8")
        title = plain(text.split("\n", 1)[0].removeprefix("# "))
        named = [(PurePosixPath(m[1]).name, m[2]) for m in _ANCHOR.finditer(text)]
        named += [(m[2] or m[3], slug(m[1] or m[4])) for m in _NAMED.finditer(text)]
        for name, anchor in dict.fromkeys(named):
            if name in by_name:
                entry = (path.relative_to(root).as_posix(), title)
                found.setdefault((by_name[name], anchor), []).append(entry)
    return found


# --- links and names ---


def plain(text: str) -> str:
    """Return the text without the marks of Markdown, in one line."""
    text = LINK.sub(lambda m: m[1], text)
    return " ".join(re.sub(r"\*\*|`|(?<!\w)\*|\*(?!\w)", "", text).split())


def slug(title: str) -> str:
    """Return the anchor GitHub gives a heading."""
    kept = re.sub(r"[^\w\- ]", "", plain(title).lower())
    return kept.replace(" ", "-")


def resolve(page: str, target: str) -> tuple[str, str]:
    """Return the file, from the root, and the anchor of a link.

    A link out of canone keeps its address as the file.
    """
    if "://" in target:
        return target, ""
    path, _, anchor = target.partition("#")
    if not path:
        return page, anchor
    parts: list[str] = []
    for part in (PurePosixPath(page).parent / path).parts:
        if part == "..":
            if parts:
                parts.pop()
        else:
            parts.append(part)
    return "/".join(parts), anchor


def to_markdown(conventions: Iterable[Convention]) -> str:
    """Return them as canone writes them, under page and section."""
    out: list[str] = []
    place = ("", "")
    listed = False
    for item in conventions:
        in_list = item.kind in (BULLET, NUMBERED)
        if (item.page, item.section) != place:
            place = (item.page, item.section)
            title = f"{item.page}, «{item.section}»" if item.section else item.page
            out += ["", f"## {title}", ""]
        elif not (in_list and listed):
            out.append("")
        out.append(item.text)
        listed = in_list
    return "\n".join(out).strip() + "\n" if out else ""


# --- the sources ---


def fragment(root: Path, source: Source) -> list[tuple[str, str]]:
    """Return each part a convention cites, with its text.

    A part is a heading or, in a source without them, the row or the
    paragraph that names it. The text is empty if it was not found.
    """
    path = root / source.path
    lines, heads = _outline(path, path.stat().st_mtime_ns)
    return [(part, _cut(lines, heads, part) or _passage(lines, part)) for part in source.parts]


@lru_cache(maxsize=16)
def _outline(path: Path, changed: int) -> tuple[list[str], list[tuple[int, str]]]:
    # The lines of a source and its headings, read again if it changed.
    del changed
    text = path.read_text(encoding="utf-8", errors="replace")
    lines = _html_lines(text) if path.suffix == ".html" else text.splitlines()
    return lines, _headings(lines, path.suffix)


def _html_lines(text: str) -> list[str]:
    # The text of a page, with its headings as those of Markdown.
    text = re.sub(r"(?is)<(script|style|head)\b.*?</\1>", "", text)
    pre = re.split(r"(?is)(<pre\b.*?</pre>)", text)
    text = "".join(p if i % 2 else re.sub(r"\s+", " ", p) for i, p in enumerate(pre))
    text = re.sub(r"(?i)<h([1-6])\b[^>]*>", lambda m: "\n\n" + "#" * int(m[1]) + " ", text)
    text = re.sub(r"(?i)<li\b[^>]*>", "\n- ", text)
    text = re.sub(r"(?i)</?(p|div|section|ul|ol|dl|dt|dd|tr|pre|table|h[1-6])\b[^>]*>", "\n", text)
    text = html.unescape(re.sub(r"<[^>]+>", "", text))
    return re.sub(r"\n\s*\n+", "\n\n", text).splitlines()


def _headings(lines: list[str], suffix: str) -> list[tuple[int, str]]:
    """Return the line and the text of each heading of a source."""
    found = []
    fenced = False
    for at, line in enumerate(lines):
        if suffix in (".md", ".mdx", ".html"):
            if line.lstrip().startswith("```"):
                fenced = not fenced
            match = None if fenced else _HEADING.match(line.strip())
            text = match[2] if match else ""
        elif suffix == ".rst":
            under = lines[at + 1].rstrip() if at + 1 < len(lines) else ""
            mark = re.fullmatch(r"([=\-~^\"'*+#.`:_])\1{2,}", under)
            text = line if mark and line.strip() and line[0] != " " else ""
            text = "" if len(under) < len(text.strip()) else text
        elif suffix == ".qdoc":
            match = re.match(r"\s*\\(?:section\d|title|fn|property|enum|class)\b\s*(.+)", line)
            text = match[1] if match else ""
        elif suffix == ".sgml":
            match = re.match(r"\s*<title>(.+?)</title>", line)
            text = match[1] if match else ""
        else:
            # A numbered section of plain text, not its line in the
            # table of contents.
            match = re.match(r"\s{0,3}((?:[A-Z]|\d+)(?:\.\d+)*\.?\s+\S.*)$", line)
            text = match[1] if match and not re.search(r"(\.\s?){4,}|\s\d+$", line) else ""
        if text.strip():
            found.append((at, _flat(text)))
    return found


def _flat(text: str) -> str:
    # A heading and the title that cites it, written alike.
    text = re.sub(r"<[^>]+>|:\w+:|\\\w+|\{#[^}]*\}", " ", text)
    return " ".join(re.sub(r"[`*_\\{}|#]", " ", text).split()).casefold()


def _cut(lines: list[str], heads: list[tuple[int, str]], part: str) -> str:
    """Return the text from the heading of a part to the next one."""
    if part.startswith("§"):
        number = re.escape(part[1:].casefold())
        pattern = re.compile(rf"(?:appendix |section )?{number}\.?(?:\s|$)")
        hits = [i for i, (_, text) in enumerate(heads) if pattern.match(text)]
    else:
        wanted = _flat(part)
        hits = [i for i, (_, text) in enumerate(heads) if text == wanted]
        hits = hits or [i for i, (_, text) in enumerate(heads) if wanted in text]
    if not hits:
        return ""
    # The table of contents comes first and holds nothing: the longest
    # one is the section.
    spans = []
    for i in hits:
        start = heads[i][0]
        end = heads[i + 1][0] if i + 1 < len(heads) else len(lines)
        spans.append((end - start, -start, start, end))
    _, _, start, end = max(spans)
    cut = lines[start : min(end, start + _FRAGMENT_LINES)]
    text = "\n".join(cut).strip("\n")
    return f"{text}\n…" if end - start > _FRAGMENT_LINES else text


def _passage(lines: list[str], part: str) -> str:
    """Return the row or the paragraph that names a part."""
    if part.startswith("§"):
        row = re.compile(rf"[\s|#*>-]*{re.escape(part[1:])}\.?(?=[\s*|])")
        return next((line for line in lines if row.match(line)), "")
    wanted = _flat(part)
    paragraph: list[str] = []
    for line in [*lines, ""]:
        if line.strip():
            paragraph.append(line)
            continue
        if wanted in _flat(" ".join(paragraph)):
            # A long one, as a list in YAML, from the line that says it.
            at = next((i for i, x in enumerate(paragraph) if wanted in _flat(x)), 0)
            return "\n".join(paragraph[at : at + _FRAGMENT_LINES])
        paragraph = []
    return ""
