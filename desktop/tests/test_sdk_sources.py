"""What Consola reads from the services it asks over HTTP."""

import json
import stat
from collections.abc import Callable
from pathlib import Path
from typing import Any

import pytest

from app.api import http
from app.services import files
from app.services.catalog import load_catalog
from app.services.context import TaskContext
from app.services.envfile import Config
from app.services.errors import TaskError
from app.services.projects import Project
from app.services.registry import registry
from app.services.tasks import utils

CONFIG = {
    "CF_API_TOKEN": "token",
    "CF_DOMAIN_NAME": "ejemplo.net",
    "DOMAIN": "ejemplo.net",
    "VPS_IP": "203.0.113.9",
}


def serving(text: str) -> Callable[..., bytes]:
    """Return an `http.request` that answers that text."""

    def request(*args: object, **kwargs: object) -> bytes:
        return text.encode("utf-8")

    return request


def ok(result: Any) -> bytes:
    """Return a successful Cloudflare answer."""
    return json.dumps({"success": True, "errors": [], "result": result}).encode("utf-8")


def test_a_folder_with_read_only_files_is_deleted(tmp_path: Path) -> None:
    """Like the objects of git in the Flutter it replaces."""
    folder = tmp_path / "flutter" / ".git" / "objects"
    folder.mkdir(parents=True)
    locked = folder / "commit-graph"
    locked.write_text("x", encoding="utf-8")
    locked.chmod(stat.S_IREAD)
    files.remove_tree(tmp_path / "flutter")
    assert not (tmp_path / "flutter").exists()


class FakeCloudflare:
    """The zone `ejemplo.net` with its A records, by name."""

    def __init__(self, records: dict[str, tuple[str, bool]]) -> None:
        """Keep the records and the writes it receives."""
        self.records = {
            name: {"id": name, "content": ip, "proxied": proxied}
            for name, (ip, proxied) in records.items()
        }
        self.writes: list[tuple[str, dict[str, Any]]] = []

    def request(self, url: str, *, method: str, headers: Any, body: bytes | None) -> bytes:
        """Answer as Cloudflare: zones, records, and each write."""
        if "/zones?name=" in url:
            return ok([{"id": "z1", "name": "ejemplo.net"}])
        if method == "GET":
            name = url.rpartition("name=")[2]
            return ok([self.records[name]] if name in self.records else [])
        sent = json.loads(body or b"")
        self.writes.append((method, sent))
        self.records[sent["name"]] = {
            "id": sent["name"],
            "content": sent["content"],
            "proxied": sent["proxied"],
        }
        return ok({"id": sent["name"]})


def _project(tmp_path: Path, *pieces: str) -> Project:
    for piece in pieces:
        (tmp_path / piece).mkdir()
    return Project(name="ejemplo", path=str(tmp_path), theme="blue")


def _cloudflare_ctx(tmp_path: Path, *pieces: str) -> TaskContext:
    return TaskContext("prueba", project=_project(tmp_path, *pieces), config=Config(CONFIG))


def test_cloudflare_points_only_the_domain_without_proxy(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    """The domain ends on the IP without proxy, the only host it points.

    The web and the panel go on paths of the domain.
    """
    fake = FakeCloudflare({"ejemplo.net": ("203.0.113.1", True)})
    monkeypatch.setattr(http, "request", fake.request)
    ip = utils.update_cloudflare(_cloudflare_ctx(tmp_path, "web", "panel", "landing"))
    assert ip == "203.0.113.9"
    assert fake.records == {
        "ejemplo.net": {"id": "ejemplo.net", "content": ip, "proxied": False},
    }
    assert [method for method, _ in fake.writes] == ["PUT"]


def test_cloudflare_leaves_a_record_already_right(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    """The domain on the IP without proxy is not written."""
    fake = FakeCloudflare({"ejemplo.net": ("203.0.113.9", False)})
    monkeypatch.setattr(http, "request", fake.request)
    utils.update_cloudflare(_cloudflare_ctx(tmp_path, "panel", "landing"))
    assert fake.writes == []


def test_cloudflare_without_web_pieces_creates_the_domain(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    """A repo without web pieces still serves its API on the domain."""
    fake = FakeCloudflare({})
    monkeypatch.setattr(http, "request", fake.request)
    utils.update_cloudflare(_cloudflare_ctx(tmp_path))
    assert fake.writes == [
        (
            "POST",
            {
                "type": "A",
                "name": "ejemplo.net",
                "content": "203.0.113.9",
                "ttl": 1,
                "proxied": False,
            },
        )
    ]


def test_cloudflare_points_to_a_written_ip(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    """«Otra» sends what was written, not `VPS_IP`."""
    fake = FakeCloudflare({})
    monkeypatch.setattr(http, "request", fake.request)
    ctx = _cloudflare_ctx(tmp_path, "web")
    assert utils.update_cloudflare(ctx, ip_mode="static", custom_ip=" 198.51.100.7 ") == (
        "198.51.100.7"
    )
    assert fake.writes[-1][1]["content"] == "198.51.100.7"


def test_cloudflare_with_other_and_no_ip_stops(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    """«Otra» with the field empty does not fall to `VPS_IP`."""
    fake = FakeCloudflare({})
    monkeypatch.setattr(http, "request", fake.request)
    with pytest.raises(TaskError, match="Otra IP"):
        utils.update_cloudflare(_cloudflare_ctx(tmp_path, "web"), ip_mode="static", custom_ip="")
    assert fake.writes == []


def test_cloudflare_points_to_this_machine(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    """«IP pública de este equipo» sends the detected IP."""
    fake = FakeCloudflare({})
    monkeypatch.setattr(http, "request", fake.request)

    def detect(ctx: TaskContext) -> str:
        return "192.0.2.44"

    monkeypatch.setattr(utils, "detect_public_ip", detect)
    assert utils.update_cloudflare(_cloudflare_ctx(tmp_path, "web"), ip_mode="detect") == (
        "192.0.2.44"
    )
    assert fake.writes[-1][1]["content"] == "192.0.2.44"


def test_the_cloudflare_axes_reach_the_function() -> None:
    """The panel's choice arrives as `ip_mode` and `custom_ip`."""
    load_catalog()
    capability = registry.get_capability("update_cloudflare")
    assert capability is not None
    payload = {"options": {"ip_mode": "static"}, "fields": {"custom_ip": "198.51.100.7"}}
    assert capability.kwargs_from(payload) == {"ip_mode": "static", "custom_ip": "198.51.100.7"}


def test_a_rejected_cloudflare_answer_says_why(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    """A rejection has no `result`, and what shows is its errors."""
    rejected = {"success": False, "errors": [{"code": 9109}], "result": None}

    def request(*args: Any, **kwargs: Any) -> bytes:
        return json.dumps(rejected).encode("utf-8")

    monkeypatch.setattr(http, "request", request)
    with pytest.raises(TaskError, match="9109"):
        utils.update_cloudflare(_cloudflare_ctx(tmp_path, "web"))


def test_an_unexpected_cloudflare_answer_stops(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    """Something that is not its JSON stops the task and is named."""

    def request(*args: Any, **kwargs: Any) -> bytes:
        return b"<html>"

    monkeypatch.setattr(http, "request", request)
    with pytest.raises(TaskError, match="inesperado"):
        utils.update_cloudflare(_cloudflare_ctx(tmp_path, "web"))


def test_cloudflare_says_why_it_refused(monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> None:
    """A bad token answers 400, and the task shows Cloudflare's reason.

    The body is what the real API answered on 2026-11-22 to a token
    that is not valid.
    """

    def refuse(url: str, **kwargs: object) -> bytes:
        body = (
            b'{"success":false,"errors":[{"code":6003,"message":"Invalid request headers",'
            b'"error_chain":[{"code":6111,"message":"Invalid format for Authorization header"}]}],'
            b'"messages":[],"result":null}'
        )
        raise http.HttpError("server replied with status code 400", 400, body)

    monkeypatch.setattr(http, "request", refuse)
    with pytest.raises(TaskError, match="rechazo.*Invalid request headers"):
        utils.update_cloudflare(_cloudflare_ctx(tmp_path, "web"))


def test_cloudflare_without_its_answer_cannot_be_reached(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    """An error page that is not Cloudflare's answer fails to talk."""

    def fail(url: str, **kwargs: object) -> bytes:
        raise http.HttpError("server replied with status code 502", 502, b"<html>")

    monkeypatch.setattr(http, "request", fail)
    with pytest.raises(TaskError, match="No se pudo hablar con Cloudflare"):
        utils.update_cloudflare(_cloudflare_ctx(tmp_path, "web"))
