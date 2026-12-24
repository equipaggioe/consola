"""The journal of a VPS, for the «Registro» section.

`JournalFeed` is the bridge between the task of «Ver logs del servicio»,
which reads, and the section, which shows and filters: the section asks
from the interface's thread and the task answers with signals. The
section touches neither SSH nor `journalctl` (ADR-0036).

What it runs on the VPS is `_READER`, and not `journalctl` alone: the
level of a line of the app is in its text, not in its priority, which
systemd sets to info for all it writes to stderr (ADR-0138).
"""

from __future__ import annotations

import base64
import json
import queue
import subprocess
import threading
from collections.abc import Sequence
from dataclasses import dataclass, replace
from typing import Any, Protocol

from PySide6.QtCore import QCoreApplication, QDateTime, QObject, QTime, Signal

from app.services import process, vps
from app.services.context import TaskContext
from app.services.errors import TaskError
from app.services.language import QT_TRANSLATE_NOOP
from app.services.ssh import Remote, quote

# How many lines a query brings at most, the newest ones.
LIMIT = 2000

LEVELS = {
    "all": QT_TRANSLATE_NOOP("journal", "Todo"),
    "warn": QT_TRANSLATE_NOOP("journal", "Avisos y errores"),
    "error": QT_TRANSLATE_NOOP("journal", "Errores"),
}
PERIODS = {
    "hour": QT_TRANSLATE_NOOP("journal", "Última hora"),
    "today": QT_TRANSLATE_NOOP("journal", "Hoy"),
    "week": QT_TRANSLATE_NOOP("journal", "7 días"),
    "boot": QT_TRANSLATE_NOOP("journal", "Desde el arranque"),
}
# How many steps from info each level is, as `_READER` counts them.
_STEPS = {"all": 0, "warn": 1, "error": 2}
_NAMES = ("info", "warn", "error")

# Read the journal as root on the VPS: `<limit> <step> <mode>` and the
# arguments of `journalctl` that go before and after the first line.
# It prints one JSON per line, `[cursor, microseconds, unit, step,
# text]`, and `[cursor, count]` once what was there is read. With no
# level to look for, `journalctl` gives only the newest lines and one
# more, which says that there were others: reading a week of a machine
# takes seconds.
#
# The level is the highest of its priority and what its text declares:
# the log of the app (`OneLineFormatter` of canone's template), the JSON
# of Caddy, PostgreSQL, which sends an ERROR to syslog as a warning, and
# a traceback. It ends when its input closes: without it, a
# `journalctl -f` of a quiet service would outlive the connection. Not
# with `once`, whose input is closed from the start.
_READER = r"""
import collections, json, os, re, subprocess, sys, threading
limit, least, follow = int(sys.argv[1]), int(sys.argv[2]), sys.argv[3] == "follow"
split = sys.argv.index("--", 4)
which, since = sys.argv[4:split], sys.argv[split + 1:]
error = re.compile("(?:CRITICAL|ERROR|FATAL|Traceback)\\b"
                   "|\\{\"level\":\"(?:error|dpanic|panic|fatal)\"")
warn = re.compile("WARNING\\b|\\{\"level\":\"warn\"")
base = ["journalctl", "-q", "--no-pager", "-o", "json", "--output-fields="
        "MESSAGE,PRIORITY,UNIT,_SYSTEMD_UNIT,SYSLOG_IDENTIFIER,_COMM"]
child = None
def watch():
    while os.read(0, 4096):
        pass
    if child:
        child.kill()
    os._exit(0)
if sys.argv[3] != "once":
    threading.Thread(target=watch, daemon=True).start()
def read(args):
    global child
    child = subprocess.Popen(base + which + args, stdin=subprocess.DEVNULL, stdout=subprocess.PIPE)
    for raw in child.stdout:
        line = json.loads(raw)
        text = line.get("MESSAGE") or ""
        if isinstance(text, list):
            binary = isinstance(text[0], int)
            text = bytes(text).decode("utf-8", "replace") if binary else str(text[-1])
        rank = int(line.get("PRIORITY") or 6)
        step = 2 if rank < 4 else 1 if rank == 4 else 0
        if error.match(text) or re.search("\\b(?:ERROR|FATAL|PANIC):  ", text):
            step = 2
        elif warn.match(text) or " WARNING:  " in text:
            step = max(step, 1)
        unit = line.get("UNIT") or line.get("_SYSTEMD_UNIT") or ""
        if not unit.endswith(".service"):
            unit = line.get("SYSLOG_IDENTIFIER") or line.get("_COMM") or unit
        unit = str(unit).removesuffix(".service")
        yield line["__CURSOR"], int(line["__REALTIME_TIMESTAMP"]), unit, step, text
    if child.wait():
        sys.exit(child.returncode)
def show(line):
    print(json.dumps(line), flush=True)
last, count, kept = "", 0, collections.deque(maxlen=limit)
newest = [] if least or "--after-cursor" in since else ["-n", str(limit + 1)]
for line in read(since + newest):
    last = line[0]
    if line[3] >= least:
        count += 1
        kept.append(line)
for line in kept:
    sys.stdout.write(json.dumps(line) + "\n")
show([last, count])
if follow:
    for line in read(["-f", "--no-tail"] + (["--after-cursor", last] if last else since)):
        if line[3] >= least:
            show(line)
"""


@dataclass(frozen=True)
class Query:
    """What the section asks to see: keys of its closed lists."""

    service: str
    level: str = "all"
    period: str = "today"


@dataclass(frozen=True)
class Line:
    """A line of the journal."""

    when: QDateTime
    service: str
    level: str
    text: str


class Entry(Protocol):
    """How to enter the VPS: `vps_setup.Access`."""

    @property
    def remote(self) -> Remote:
        """Return the machine and its account."""
        ...

    def command(self, command: str) -> str:
        """Return the command as root."""
        ...

    def stdin(self, text: str = "") -> str | None:
        """Return its input: the password of `sudo` first."""
        ...

    def capture(self, command: str) -> str:
        """Return what a short query prints, run as root."""
        ...


def since_args(period: str, now: QDateTime) -> list[str]:
    """Return the arguments of `journalctl` of a period.

    A moment goes in seconds since the epoch: «Hoy» is the day of this
    machine, whatever the time zone of the VPS.
    """
    if period == "boot":
        return ["-b"]
    start = {
        "hour": now.addSecs(-3600),
        "today": QDateTime(now.date(), QTime(0, 0)),
        "week": now.addDays(-7),
    }[period]
    return ["--since", f"@{start.toSecsSinceEpoch()}"]


def reader_command(
    query: Query, app: str, *, mode: str, now: QDateTime, cursor: str = "", limit: int = LIMIT
) -> str:
    """Return the command that reads the query, without `sudo`.

    The mode is `follow`; `read`, which ends with what there is, or
    `once`, the same for a short query, whose input is already closed.
    With a cursor, only what comes after it.

    The reader goes in base64: `ssh` of Windows halves the backslashes
    of a command, and its expressions would match nothing.
    """
    since = ["--after-cursor", cursor] if cursor else since_args(query.period, now)
    args = [
        *(str(limit), str(_STEPS[query.level]), mode),
        *(*vps.journal_args(app, query.service), "--", *since),
    ]
    coded = base64.b64encode(_READER.encode()).decode()
    program = quote(f"import base64; exec(base64.b64decode('{coded}'))")
    return f"python3 -c {program} " + " ".join(quote(arg) for arg in args)


def _line(values: Sequence[Any], ctx: TaskContext) -> Line:
    """Return a line `_READER` printed, with its secrets masked."""
    _, micros, service, step, text = values
    when = QDateTime.fromMSecsSinceEpoch(micros // 1000)
    return Line(when, service, _NAMES[step], ctx.mask(text))


def last_errors(ctx: TaskContext, entry: Entry, app: str, *, limit: int) -> list[Line]:
    """Return the last errors of the server in 7 days, oldest first."""
    query = Query(vps.MAIN_SERVICE, "error", "week")
    now = QDateTime.currentDateTime()
    output = entry.capture(reader_command(query, app, mode="once", now=now, limit=limit))
    # The last line says how many there were.
    return [_line(json.loads(raw), ctx) for raw in output.splitlines()[:-1]]


class JournalFeed(QObject):
    """What the section asks of the task, and what the task answers."""

    # A query starts: whether it empties what was shown.
    started = Signal(bool)
    # Lines read, a `list[Line]`.
    received = Signal(object)
    # What was there is read: how many lines there were, `LIMIT` shown.
    # With every level, past `LIMIT` it only says that there were more.
    loaded = Signal(int)
    # Whether it follows the journal now.
    following = Signal(bool)
    # The task ended: it answers no more.
    ended = Signal()

    def __init__(self, query: Query, services: Sequence[str], *, follow: bool) -> None:
        """Keep the first query and the services there are."""
        super().__init__()
        self.query = query
        self.services = list(services)
        self.follow = follow
        self._lock = threading.Lock()
        self._changed = threading.Event()
        # The last line read, where following goes on from.
        self._cursor = ""

    # --- the section's side ---
    def ask(self, query: Query) -> None:
        """Read another query, from its start."""
        with self._lock:
            self.query, self._cursor = query, ""
            self._changed.set()

    def set_follow(self, value: bool) -> None:
        """Pause, or go on from the last line read."""
        with self._lock:
            self.follow = value
            self._changed.set()

    # --- the task's side ---
    def run(self, ctx: TaskContext, entry: Entry, app: str) -> None:
        """Answer the section until the task is stopped."""
        try:
            while True:
                with self._lock:
                    query, follow, cursor = self.query, self.follow, self._cursor
                    self._changed.clear()
                if follow or not cursor:
                    self._read(ctx, entry, app, query, follow, cursor)
                else:
                    self.following.emit(False)
                while not self._changed.wait(0.1):
                    ctx.raise_if_cancelled()
        finally:
            self.ended.emit()

    def _read(
        self, ctx: TaskContext, entry: Entry, app: str, query: Query, follow: bool, cursor: str
    ) -> None:
        """Read one query until it ends, another comes or it stops."""
        ctx.raise_if_cancelled()
        now = QDateTime.currentDateTime()
        shown = ["journalctl", *vps.journal_args(app, query.service)]
        shown += ["--after-cursor", "…"] if cursor else since_args(query.period, now)
        level = QCoreApplication.translate("journal", LEVELS[query.level])
        ctx.log(f"{process.format_argv([*shown, *(['-f'] if follow else [])])}  ({level})", "cmd")
        mode = "follow" if follow else "read"
        command = reader_command(query, app, mode=mode, now=now, cursor=cursor)
        self.started.emit(not cursor)
        self.following.emit(follow)
        proc = process.spawn(entry.remote.argv(entry.command(command), stdin=True), stdin=True)
        try:
            assert proc.stdin is not None
            # Left open: the reader ends when it closes.
            proc.stdin.write(entry.stdin() or "")
            proc.stdin.flush()
            if self._deliver(ctx, proc):
                return
            code = proc.wait()
            if code:
                raise TaskError(
                    QCoreApplication.translate(
                        "journal", "Se cortó la lectura del registro, con código {0}."
                    ).format(code)
                )
            self.following.emit(False)
        finally:
            process.kill_tree(proc)
            for channel in (proc.stdin, proc.stdout):
                if channel is not None:
                    try:
                        channel.close()
                    except OSError:
                        # The program ended first: nothing to flush.
                        pass

    def _deliver(self, ctx: TaskContext, proc: subprocess.Popen[str]) -> bool:
        """Emit what the reader prints; return whether it was cut.

        Another thread reads: this one also watches for another query
        and for Stop, which a quiet service would never let it see.
        """
        lines: queue.SimpleQueue[str | None] = queue.SimpleQueue()

        def pump() -> None:
            assert proc.stdout is not None
            for raw in proc.stdout:
                lines.put(raw)
            lines.put(None)

        pumping = threading.Thread(target=pump, daemon=True)
        pumping.start()
        try:
            while not self._changed.is_set():
                ctx.raise_if_cancelled()
                try:
                    batch = [lines.get(timeout=0.1)]
                except queue.Empty:
                    continue
                while not lines.empty():
                    batch.append(lines.get())
                self._parse(ctx, [raw for raw in batch if raw is not None])
                if batch[-1] is None:
                    return False
            return True
        finally:
            process.kill_tree(proc)
            pumping.join(5.0)

    def _parse(self, ctx: TaskContext, batch: Sequence[str]) -> None:
        """Emit a batch; the console gets what is not of the reader."""
        found: list[Line] = []
        count = None
        for raw in batch:
            if not raw.startswith("["):
                if raw.strip():
                    ctx.warn(raw.rstrip("\r\n"))
                continue
            values = json.loads(raw)
            if values[0]:
                with self._lock:
                    # Another query already asked starts with none.
                    if not self._changed.is_set():
                        self._cursor = values[0]
            if len(values) == 2:
                count = values[1]
                continue
            found.append(_line(values, ctx))
        if found:
            self.received.emit(found)
        if count is not None:
            self.loaded.emit(count)


def with_query(query: Query, **changes: str) -> Query:
    """Return the query with one of its keys changed."""
    return replace(query, **changes)
