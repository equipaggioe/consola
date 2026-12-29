"""HTTP through the app's one QNetworkAccessManager, blocking.

Tasks run in their own thread and read top to bottom. The manager lives
in the interface thread: a call sends its request there through a
queued signal and waits on a queue for the parts of the answer
(ADR-0089). No widgets and no signals leave this module.
"""

from __future__ import annotations

import queue
import random
import time
from collections.abc import Callable, Mapping
from dataclasses import dataclass, field

from PySide6.QtCore import QByteArray, QLocale, QObject, QThread, QUrl, Signal, Slot
from PySide6.QtNetwork import QNetworkAccessManager, QNetworkReply, QNetworkRequest

# transversal.md of canone, «Reintentos»: a network failure, a 502, a
# 503 or a 504 is retried up to three times, with exponential backoff
# and full jitter, and only an idempotent request.
RETRIES = 3
BACKOFF_S = 0.5
_IDEMPOTENT = frozenset({"GET", "HEAD", "PUT", "DELETE", "OPTIONS", "TRACE"})
_RETRY_STATUSES = frozenset({502, 503, 504})
_Error = QNetworkReply.NetworkError
# A transfer timeout ends the reply with `OperationCanceledError`.
_NETWORK_FAILURES = frozenset(
    {
        _Error.ConnectionRefusedError,
        _Error.RemoteHostClosedError,
        _Error.HostNotFoundError,
        _Error.TimeoutError,
        _Error.OperationCanceledError,
        _Error.TemporaryNetworkFailureError,
        _Error.NetworkSessionFailedError,
        _Error.UnknownNetworkError,
    }
)


class HttpError(OSError):
    """The server answered with an error status.

    `body` is what it answered: an API may say there why it refused.
    """

    def __init__(self, message: str, status: int, body: bytes = b"") -> None:
        """Keep the status and the body of the answer."""
        super().__init__(message)
        self.status = status
        self.body = body


@dataclass(frozen=True)
class _Chunk:
    data: bytes


@dataclass(frozen=True)
class _End:
    error: QNetworkReply.NetworkError
    status: int | None
    message: str
    # the answer's headers, by their name in lower case
    headers: Mapping[str, str] = field(default_factory=dict[str, str])

    @property
    def retryable(self) -> bool:
        """Whether «Reintentos» retries this failure."""
        return self.error in _NETWORK_FAILURES or self.status in _RETRY_STATUSES


type _Event = _Chunk | _End


@dataclass(eq=False)
class _Job:
    """One attempt: its request, and the queue its answer arrives on."""

    request: QNetworkRequest
    verb: bytes
    body: QByteArray
    events: queue.Queue[_Event] = field(default_factory=queue.Queue[_Event])
    reply: QNetworkReply | None = None


class _Network(QObject):
    """The app's one manager, living in the interface thread."""

    send = Signal(object)

    def __init__(self) -> None:
        """Create the manager, which frees each reply when it ends."""
        super().__init__()
        self._manager = QNetworkAccessManager(self)
        self._manager.setAutoDeleteReplies(True)
        self.send.connect(self.start_job)

    @Slot(object)
    def start_job(self, job: _Job) -> None:
        """Send the job's request and route its reply to its queue."""
        reply = self._manager.sendCustomRequest(job.request, job.verb, job.body)
        job.reply = reply

        def read() -> None:
            job.events.put(_Chunk(bytes(reply.readAll().data())))

        def finish() -> None:
            # The manager deletes the reply after this: nothing may
            # touch it later.
            read()
            status = reply.attribute(QNetworkRequest.Attribute.HttpStatusCodeAttribute)
            headers = {
                bytes(name.data()).decode("latin-1").lower(): bytes(value.data()).decode("latin-1")
                for name, value in reply.rawHeaderPairs()
            }
            job.reply = None
            job.events.put(_End(reply.error(), status, reply.errorString(), headers))

        reply.readyRead.connect(read)
        reply.finished.connect(finish)


_network: _Network | None = None


def start() -> None:
    """Create the app's one manager in this thread, the interface's."""
    global _network
    if _network is not None:
        raise RuntimeError("HTTP is already started.")
    _network = _Network()


def request(
    url: str,
    *,
    method: str = "GET",
    headers: Mapping[str, str] | None = None,
    body: bytes | None = None,
    timeout: float = 30.0,
) -> bytes:
    """Return the body of the answer, or raise `OSError`.

    An error status raises `HttpError`, with the body the server sent.
    """
    chunks: list[bytes] = []
    try:
        _transfer(url, method, headers, body, timeout, chunks.append, chunks.clear)
    except HttpError as exc:
        raise HttpError(str(exc), exc.status, b"".join(chunks)) from None
    return b"".join(chunks)


@dataclass(frozen=True)
class Response:
    """An answer: its status, its headers in lower case and its body."""

    status: int
    headers: Mapping[str, str]
    body: bytes


def fetch(
    url: str, *, headers: Mapping[str, str] | None = None, timeout: float = 30.0
) -> Response:
    """Return the whole answer to a GET, or raise `OSError`.

    For what needs its status or its headers, as a 304 or an `ETag`.
    An error status raises `HttpError`, with the body the server sent.
    """
    chunks: list[bytes] = []
    try:
        end = _transfer(url, "GET", headers, None, timeout, chunks.append, chunks.clear)
    except HttpError as exc:
        raise HttpError(str(exc), exc.status, b"".join(chunks)) from None
    return Response(end.status or 0, end.headers, b"".join(chunks))


def _transfer(
    url: str,
    method: str,
    headers: Mapping[str, str] | None,
    body: bytes | None,
    timeout: float,
    on_chunk: Callable[[bytes], object],
    on_restart: Callable[[], object],
) -> _End:
    # Retry the attempt as «Reintentos» says, starting over each time.
    # `on_restart` tells the caller to drop what it got. Returns how the
    # last attempt ended.
    network = _caller_network()
    target = QNetworkRequest(QUrl(url))
    # It counts time without data, not the whole transfer.
    target.setTransferTimeout(int(timeout * 1000))
    # transversal.md of canone, «Idiomas»: the interface language.
    target.setRawHeader(b"Accept-Language", QLocale().bcp47Name().encode("ascii"))
    for name, value in (headers or {}).items():
        target.setRawHeader(name.encode("utf-8"), value.encode("utf-8"))

    attempt = 0
    while True:
        job = _Job(target, method.encode("ascii"), QByteArray(body or b""))
        network.send.emit(job)
        end, delivered = _wait(job, on_chunk)
        if end.error == _Error.NoError:
            return end
        if method not in _IDEMPOTENT or attempt == RETRIES or not end.retryable:
            if end.status is not None:
                raise HttpError(end.message, end.status)
            raise OSError(end.message)
        if delivered:
            on_restart()
        time.sleep(random.uniform(0, BACKOFF_S * 2**attempt))
        attempt += 1


def _caller_network() -> _Network:
    # The manager, checking that the caller can wait for it.
    if _network is None:
        raise RuntimeError("HTTP is not started: main.py starts it.")
    if QThread.currentThread() == _network.thread():
        raise RuntimeError("HTTP blocks its caller: call it from a task's thread.")
    return _network


def _wait(job: _Job, on_chunk: Callable[[bytes], object]) -> tuple[_End, bool]:
    # Deliver the job's events until it ends. Returns its end, and
    # whether it delivered any part.
    delivered = False
    while True:
        event = job.events.get()
        if isinstance(event, _End):
            return event, delivered
        if event.data:
            delivered = True
            on_chunk(event.data)
