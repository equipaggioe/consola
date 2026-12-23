"""The minimum version of a piece: a published release, or it stops.

transversal.md of canone, «Versión mínima de cliente». GitHub and SSH
are replaced: these cover what is kept in config.env, what the VPS
receives and what stops before either.
"""

import types
from pathlib import Path
from typing import cast

import pytest

from app.services import canone, envfile
from app.services.context import TaskContext
from app.services.envfile import Config
from app.services.errors import TaskError
from app.services.tasks import vps_release, vps_setup

CONFIG_PY = '''
class Settings(BaseSettings):
    """Every field is required and has no default."""

    database_url: str
    min_client_versions: dict[str, str]
'''
VALUES = {"RESTIC_PASSWORD": "restic"}


def _ignore(*args: object, **kwargs: object) -> None:
    pass


@pytest.fixture
def sent(monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> list[str]:
    """Return the input of each command the VPS receives.

    The repo publishes `mobile` and `mobile-customer`, and has
    signed `v1.0.0` and `v1.1.0`.
    """
    folder = tmp_path / "server" / "src" / "app"
    folder.mkdir(parents=True)
    (folder / "config.py").write_text(CONFIG_PY, encoding="utf-8")
    received: list[str] = []

    def run(ctx: TaskContext, command: str, *, text: str = "") -> None:
        received.append(text)

    entry = types.SimpleNamespace(run=run, remote=types.SimpleNamespace(host="vps"))

    def origin(root: Path) -> tuple[str, str]:
        return "equipaggio", "demo"

    def admin(ctx: TaskContext) -> object:
        return entry

    def upload(ctx: TaskContext, entry: object) -> str:
        return "/tmp/consola-canone/infra"

    def pieces(root: Path) -> list[str]:
        return ["mobile", "mobile-customer"]

    def versions(root: Path) -> list[str]:
        return ["1.1.0", "1.0.0"]

    monkeypatch.setattr(canone, "origin", origin)
    monkeypatch.setattr(vps_setup, "admin", admin)
    monkeypatch.setattr(vps_setup, "_upload", upload)
    monkeypatch.setattr(vps_setup, "_cleanup", _ignore)
    monkeypatch.setattr(vps_release, "published_pieces", pieces)
    monkeypatch.setattr(vps_release, "signed_versions", versions)
    return received


def _context(tmp_path: Path, **values: str) -> TaskContext:
    return cast(
        TaskContext,
        types.SimpleNamespace(
            config=Config({"SERVER_DIR": "server", **values}),
            root=tmp_path,
            ok=_ignore,
            guard=_ignore,
            note=_ignore,
            warn=_ignore,
            info=_ignore,
        ),
    )


def test_the_pieces_are_those_of_the_release_variables() -> None:
    """One `true` platform is enough, and the name is the folder's."""
    variables = {
        "RELEASE_MOBILE_ANDROID": "true",
        "RELEASE_MOBILE_IOS": "false",
        "RELEASE_MOBILE_CUSTOMER_IOS": "true",
        "RELEASE_DESKTOP_LINUX": "false",
        "PLAY_MOBILE": "true",
    }
    assert canone.published_pieces(variables) == ["mobile", "mobile-customer"]


@pytest.mark.parametrize(
    ("text", "reason"),
    [("{mobile", "no es JSON"), ('["1.0.0"]', "objeto de textos"), ('{"mobile": 1}', "objeto")],
)
def test_minimums_that_the_server_would_not_read_stop(text: str, reason: str) -> None:
    """The server does not start with them."""
    with pytest.raises(TaskError, match=reason):
        canone.min_versions(text)


def test_the_chosen_minimum_is_kept_and_goes_alone(sent: list[str], tmp_path: Path) -> None:
    """The others stay, and the VPS receives only the field."""
    ctx = _context(tmp_path, MIN_CLIENT_VERSIONS='{"Dart": "0.0.1"}')
    vps_setup.load_min_version(ctx, "mobile", "v1.0.0")
    text = '{"Dart": "0.0.1", "mobile": "1.0.0"}'
    assert envfile.load_config(str(tmp_path))["MIN_CLIENT_VERSIONS"] == text
    assert sent == [f"min_client_versions={text}\n"]


@pytest.mark.parametrize(
    ("written", "piece", "version"),
    [
        # Above every published release: nobody could update.
        ("", "mobile", "v2.0.0"),
        # Another minimum, written by hand, is above them.
        ('{"mobile": "9.0.0"}', "mobile-customer", "v1.0.0"),
    ],
)
def test_a_minimum_that_is_no_release_stops(
    sent: list[str], tmp_path: Path, written: str, piece: str, version: str
) -> None:
    """Neither config.env nor the VPS change."""
    ctx = _context(tmp_path, MIN_CLIENT_VERSIONS=written)
    with pytest.raises(TaskError, match="no son la versión de un release"):
        vps_setup.load_min_version(ctx, piece, version)
    assert sent == []
    assert not envfile.has_config(str(tmp_path))


def test_the_credentials_stop_with_an_unpublished_minimum(sent: list[str], tmp_path: Path) -> None:
    """A minimum written by hand is checked before loading."""
    ctx = _context(tmp_path, MIN_CLIENT_VERSIONS='{"mobile": "1.2.0"}', **VALUES)
    with pytest.raises(TaskError, match="mobile=1.2.0"):
        vps_setup.load_credentials(ctx)
    assert sent == []


def test_a_key_that_is_no_published_piece_is_not_compared(sent: list[str], tmp_path: Path) -> None:
    """`Dart`, the apps before the `User-Agent`, leaves none out."""
    minimums = '{"Dart": "0.0.1", "mobile": "1.1.0"}'
    ctx = _context(tmp_path, MIN_CLIENT_VERSIONS=minimums, **VALUES)
    vps_setup.load_credentials(ctx)
    assert sent == [f"min_client_versions={minimums}\nrestic_password=restic\n"]


def test_without_minimums_github_is_not_asked(
    monkeypatch: pytest.MonkeyPatch, sent: list[str], tmp_path: Path
) -> None:
    """`{}` cuts no app: there is nothing to compare."""

    def asked(root: Path) -> list[str]:
        raise AssertionError("GitHub was asked")

    monkeypatch.setattr(vps_release, "published_pieces", asked)
    ctx = _context(tmp_path, MIN_CLIENT_VERSIONS="{}", **VALUES)
    vps_setup.load_credentials(ctx)
    assert sent == ["min_client_versions={}\nrestic_password=restic\n"]
