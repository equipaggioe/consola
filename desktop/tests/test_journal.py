"""«Registro»: the reader of the journal, its feed and its section."""

import json
import subprocess
import sys
import threading
from collections.abc import Iterator, Sequence
from dataclasses import dataclass, field

import pytest
from PySide6.QtCore import QDate, QDateTime, QSettings, QTime
from PySide6.QtWidgets import QApplication
from pytestqt.qtbot import QtBot

from app.services import journal, process, vps
from app.services.context import TaskContext
from app.services.errors import Cancelled, TaskError
from app.services.journal import JournalFeed, Line, Query
from app.services.registry import Capability
from app.widgets.journal_view import KEPT, JournalView
from app.widgets.tab_view import TabView

NOW = QDateTime(QDate(2026, 12, 24), QTime(10, 0))


# --- what the VPS runs ---

# In place of `journalctl`: the lines of `ENTRIES`, whatever is asked.
FAKE = """
import json, subprocess, sys
spawn = subprocess.Popen
script = "import sys; print(sys.argv[1])"
def fake(argv, **options):
    return spawn([sys.executable, "-c", script, ENTRIES], **options)
subprocess.Popen = fake
"""


def _fake(entries: list[dict[str, object]]) -> str:
    """Return the reader, over a `journalctl` with these entries."""
    lines = "\n".join(
        json.dumps({"__CURSOR": f"c{i}", "__REALTIME_TIMESTAMP": "1000000", **entry})
        for i, entry in enumerate(entries)
    )
    return f"ENTRIES = {lines!r}\n{FAKE}\n{journal._READER}"


def _read(entries: list[dict[str, object]], limit: int, step: int) -> list[list[object]]:
    """Return what `_READER` prints of these entries."""
    proc = subprocess.Popen(
        [sys.executable, "-c", _fake(entries), str(limit), str(step), "read", "--"],
        stdin=subprocess.PIPE,
        stdout=subprocess.PIPE,
        encoding="utf-8",
    )
    # Its input stays open: closed, the reader ends.
    assert proc.stdout is not None
    output = proc.stdout.read()
    assert proc.stdin is not None
    proc.stdin.close()
    proc.stdout.close()
    assert proc.wait() == 0
    return [json.loads(line) for line in output.splitlines()]


@pytest.mark.parametrize(
    ("message", "priority", "step"),
    [
        ("INFO app.main - ERROR is a word here", "6", 0),
        ("ERROR app.errors 0af7 It broke", "6", 2),
        ("CRITICAL app 0af7 It broke", "6", 2),
        ("WARNING app.push - Slow", "6", 1),
        ("Traceback (most recent call last):", "6", 2),
        ('{"level":"error","msg":"dial tcp"}', "6", 2),
        ('{"level":"warn","msg":"slow"}', "6", 1),
        ('[5-1] 2026-12-24 [9] u@d ERROR:  relation "x" does not exist', "4", 2),
        ("Failed to start", "3", 2),
        ("Deprecated option", "4", 1),
        ([72, 105, 255], "6", 0),
        (None, "6", 0),
    ],
)
def test_the_level_comes_from_the_text_or_the_priority(
    message: object, priority: str, step: int
) -> None:
    """Systemd gives info to all the app writes, its errors too."""
    line, _ = _read([{"MESSAGE": message, "PRIORITY": priority}], 10, 0)
    assert line[3] == step


def test_the_newest_lines_of_the_level_and_how_many_there_were() -> None:
    """The count says what the limit left out; the cursor, all read."""
    entries: list[dict[str, object]] = [
        {"MESSAGE": f"ERROR {i}", "_SYSTEMD_UNIT": "caddy.service"} for i in range(3)
    ]
    entries.append({"MESSAGE": "INFO", "_SYSTEMD_UNIT": "session-1.scope"})
    assert _read(entries, 2, 2) == [
        ["c1", 1000000, "caddy", 2, "ERROR 1"],
        ["c2", 1000000, "caddy", 2, "ERROR 2"],
        ["c3", 3],
    ]


def test_each_query_is_its_journalctl() -> None:
    """«Todos» chooses no unit; a cursor replaces the period."""

    def command(query: Query, cursor: str = "") -> str:
        text = journal.reader_command(query, "vettore", mode="follow", now=NOW, cursor=cursor)
        return text[text.rindex("2000 ") :]

    midnight = QDateTime(NOW.date(), QTime(0, 0)).toSecsSinceEpoch()
    assert command(Query(vps.EVERY_SERVICE)) == f"2000 0 follow -- --since @{midnight}"
    assert command(Query("server", "error", "boot")) == "2000 2 follow -u vettore -- -b"
    assert command(Query("postgresql", "warn"), "s=1;i=2") == (
        "2000 1 follow -u 'postgresql@*' -- --after-cursor 's=1;i=2'"
    )


def test_nothing_of_the_command_needs_a_backslash() -> None:
    """`ssh` of Windows halves them, and no error would be found."""
    command = journal.reader_command(Query("postgresql"), "vettore", mode="follow", now=NOW)
    assert "\\" not in command


# --- the feed ---


@dataclass
class _Remote:
    """A machine that runs a script of Python instead of `ssh`."""

    scripts: Iterator[str]

    def argv(self, command: str, **_: object) -> list[str]:
        del command
        return [sys.executable, "-u", "-c", next(self.scripts)]


@dataclass
class _Entry:
    remote: _Remote
    commands: list[str] = field(default_factory=list)

    def command(self, command: str) -> str:
        self.commands.append(command)
        return command

    def stdin(self, text: str = "") -> str | None:
        return f"clave\n{text}"

    def capture(self, command: str) -> str:
        return process.capture(self.remote.argv(self.command(command)), stdin_text=self.stdin())


def _script(*lines: Sequence[object], then: str = "") -> str:
    printed = "\n".join(json.dumps(line) for line in lines)
    return f"import sys, time\nassert input() == 'clave'\nprint({printed!r})\n{then}"


LIVE = "sys.stdin.read()"


class _Run:
    """A feed answering in its thread, as the task does."""

    def __init__(self, qtbot: QtBot, *scripts: str, follow: bool = True) -> None:
        self.entry = _Entry(_Remote(iter(scripts)))
        self.log: list[str] = []
        self.ctx = TaskContext("view_logs", log_sink=lambda text, level: self.log.append(text))
        self.feed = JournalFeed(Query("server"), ["server"], follow=follow)
        self.lines: list[str] = []
        self.starts: list[bool] = []
        self.follows: list[bool] = []
        self.error: Exception | None = None
        self.qtbot = qtbot
        self.feed.received.connect(self._keep)
        self.feed.started.connect(self.starts.append)
        self.feed.following.connect(self.follows.append)
        self.thread = threading.Thread(target=self._run, daemon=True)
        self.thread.start()

    def _keep(self, found: list[Line]) -> None:
        self.lines += [x.text for x in found]

    def _run(self) -> None:
        try:
            self.feed.run(self.ctx, self.entry, "vettore")  # pyrefly: ignore[bad-argument-type]
        except Exception as exc:
            self.error = exc

    def wait(self, *lines: str) -> None:
        self.qtbot.waitUntil(lambda: self.lines == list(lines), timeout=10000)

    def stop(self) -> None:
        self.ctx.cancel()
        self.thread.join(10)
        assert not self.thread.is_alive()


def test_another_query_cuts_the_one_that_follows(qtbot: QtBot) -> None:
    """It starts anew, with the level just asked."""
    run = _Run(
        qtbot,
        _script(["c1", 1, "vettore", 0, "uno"], ["c1", 1], then=LIVE),
        _script(["c2", 1, "vettore", 2, "dos"], ["c2", 1], then=LIVE),
    )
    run.wait("uno")
    run.feed.ask(Query("server", "error"))
    run.wait("uno", "dos")
    run.stop()
    assert run.starts == [True, True]
    assert not run.entry.commands[1].endswith("--after-cursor c1")
    assert " 2000 2 follow -u vettore " in run.entry.commands[1]
    assert isinstance(run.error, Cancelled)


def test_going_on_after_a_pause_starts_from_the_last_line(qtbot: QtBot) -> None:
    """What was shown stays, and nothing is lost in between."""
    run = _Run(
        qtbot,
        _script(["c1", 1, "vettore", 0, "uno"], ["c7", 1], then=LIVE),
        _script(["c8", 1, "vettore", 0, "dos"], ["c8", 1], then=LIVE),
    )
    run.wait("uno")
    qtbot.waitUntil(lambda: run.feed._cursor == "c7", timeout=5000)
    run.feed.set_follow(False)
    qtbot.waitUntil(lambda: run.follows == [True, False], timeout=5000)
    run.feed.set_follow(True)
    run.wait("uno", "dos")
    run.stop()
    assert run.starts == [True, False]
    assert run.entry.commands[1].endswith("--after-cursor c7")


def test_without_following_it_waits_for_the_next_query(qtbot: QtBot) -> None:
    """The reader ended, and the filters still work."""
    run = _Run(
        qtbot,
        _script(["c1", 1, "vettore", 0, "uno"], ["c1", 1]),
        _script(["c2", 1, "vettore", 0, "dos"], ["c2", 1]),
        follow=False,
    )
    run.wait("uno")
    run.feed.ask(Query("server", "all", "week"))
    run.wait("uno", "dos")
    run.stop()


def test_a_reader_that_fails_ends_the_task(qtbot: QtBot) -> None:
    """What it said goes to the console, not to the journal."""
    run = _Run(qtbot, _script(then="print('Connection reset'); sys.exit(255)"))
    run.thread.join(10)
    assert isinstance(run.error, TaskError)
    assert "Connection reset" in run.log
    assert run.lines == []


def test_the_last_errors_include_those_the_app_writes() -> None:
    """Its input is closed, and the reader still reads all."""
    entries: list[dict[str, object]] = [
        {"MESSAGE": "INFO app - bien", "PRIORITY": "6"},
        {"MESSAGE": "ERROR app - mal", "PRIORITY": "6"},
        {"MESSAGE": "Failed with result", "PRIORITY": "3"},
    ]
    argv = ["reader", "10", "2", "once", "--"]
    script = f"import sys\nsys.argv = {argv!r}\n{_fake(entries)}"
    entry = _Entry(_Remote(iter([script])))
    ctx = TaskContext("health_check")
    errors = journal.last_errors(ctx, entry, "vettore", limit=10)  # pyrefly: ignore[bad-argument-type]
    assert [line.text for line in errors] == ["ERROR app - mal", "Failed with result"]
    assert " 10 2 once -u vettore -- --since @" in entry.commands[0]


# --- the section ---


def _line(text: str, level: str = "info", service: str = "caddy") -> Line:
    return Line(NOW, service, level, text)


@pytest.fixture
def view(qtbot: QtBot) -> JournalView:
    """Return the section's view, reading from a feed with no task."""
    view = JournalView()
    qtbot.addWidget(view)
    view.read_from(JournalFeed(Query("server"), ["all", "server", "postgresql"], follow=True))
    return view


def test_the_text_filters_what_is_here_without_asking(view: JournalView) -> None:
    """In any case, in the text and in the service."""
    feed = view._feed
    assert feed is not None
    feed.received.emit([_line("GET /uno"), _line("GET /dos", service="vettore")])
    view.needle.setText("get /DOS")
    assert "/uno" not in view.toPlainText()
    view.needle.setText("caddy")
    assert "/dos" not in view.toPlainText()
    feed.received.emit([_line("tres", service="vettore")])
    assert "tres" not in view.toPlainText()
    view.needle.clear()
    assert all(text in view.toPlainText() for text in ("/uno", "/dos", "tres"))
    assert not feed._changed.is_set()


def test_the_lists_ask_the_task(view: JournalView) -> None:
    """Choosing what is already chosen asks nothing."""
    feed = view._feed
    assert feed is not None
    view.level.activated.emit(view.level.currentIndex())
    assert not feed._changed.is_set()
    view.level.setCurrentIndex(view.level.findData("error"))
    view.level.activated.emit(view.level.currentIndex())
    assert feed.query == Query("server", "error", "today")
    assert feed._changed.is_set()


def test_the_view_keeps_the_newest_lines(view: JournalView) -> None:
    """Following for days does not fill the memory."""
    feed = view._feed
    assert feed is not None
    feed.received.emit([_line(str(i)) for i in range(KEPT + 10)])
    assert len(view._entries) == KEPT
    assert view.document().blockCount() <= KEPT


def test_a_task_that_ends_leaves_the_lines_and_the_text(view: JournalView) -> None:
    """The lists need the VPS; the text does not."""
    feed = view._feed
    assert feed is not None
    feed.received.emit([_line("uno")])
    feed.ended.emit()
    assert not any(field.isEnabled() for field in (*view.queries, view.follow_btn))
    assert view.needle.isEnabled()
    assert "uno" in view.toPlainText()


def test_the_journal_goes_below_the_console(qtbot: QtBot) -> None:
    """The console keeps the commands, with the smaller part."""
    QSettings().remove("ui/console_share_journal")
    tab = TabView(Capability(id="sonda", name="Sonda", group="", kind="live", view="journal"))
    qtbot.addWidget(tab)
    tab.resize(900, 700)
    tab.show()
    feed = JournalFeed(Query("server"), ["all", "server"], follow=True)
    tab.show_journal(feed)
    feed.received.emit([_line("del registro")])
    QApplication.processEvents()
    assert tab.journal_section is not None
    assert "del registro" not in tab.console.toPlainText()
    assert tab.journal_section.height() > 2 * tab.console_section.height()
    # Another run fills the same section.
    section = tab.journal_section
    tab.show_journal(JournalFeed(Query("all"), ["all", "server"], follow=True))
    assert tab.journal_section is section
    tab.clear_console()
    assert tab.journal is not None
    assert "del registro" not in tab.journal.toPlainText()
