"""A VPS behind the NAT of its provider (`nat.md` of canone).

The provider forwards a port of its shared IPv4 to the VPS's 22
(`VPS_SSH_PORT`), and its TCP proxy reaches the VPS from the addresses
of `VPS_PROXY`, each a `--proxy` of `install.py`.
"""

import types
from pathlib import Path
from typing import Any, cast

import pytest

from app.services import canone, envfile, ssh
from app.services.context import TaskContext
from app.services.envfile import Config
from app.services.errors import TaskError
from app.services.tasks import vps_setup


def config(tmp_path: Path, **values: str) -> Config:
    """Return a config with only the values given."""
    tmp_path.mkdir()
    envfile.save_config(str(tmp_path), values)
    return Config.for_project(str(tmp_path))


def test_every_command_goes_to_the_forwarded_port() -> None:
    """The port goes as `-p` to ssh and `-P` to scp, also as root."""
    remote = ssh.Remote("192.0.2.1", "admin", Path("llave"), 7511)
    argv = remote.argv("true")
    assert argv[argv.index("-p") + 1] == "7511"
    scp = remote.scp_argv(Path("a"), "/b")
    assert scp[scp.index("-P") + 1] == "7511"
    assert remote.as_user("root").port == 7511


def test_port_22_adds_no_option() -> None:
    """On the 22 of a VPS with its own IPv4, nothing changes."""
    remote = ssh.Remote("192.0.2.1", "admin", Path("llave"))
    assert "-p" not in remote.argv("true")
    assert "-P" not in remote.scp_argv(Path("a"), "/b")


def test_a_vps_that_stops_answering_ends_the_command() -> None:
    """Without it, `ssh` waits with no limit for one that went away."""
    remote = ssh.Remote("192.0.2.1", "admin", Path("llave"))
    for argv in (remote.argv("true"), remote.scp_argv(Path("a"), "/b")):
        assert "ServerAliveInterval=15" in argv
        assert "ServerAliveCountMax=4" in argv


def test_the_port_comes_from_vps_ssh_port(tmp_path: Path) -> None:
    """VPS_SSH_PORT gives the port, 22 by default, and a word stops."""
    assert ssh.ssh_port(config(tmp_path / "a", VPS_SSH_PORT="7511")) == 7511
    assert ssh.ssh_port(config(tmp_path / "b")) == 22
    with pytest.raises(TaskError, match="no es un puerto"):
        ssh.ssh_port(config(tmp_path / "c", VPS_SSH_PORT="siete"))


def test_known_hosts_forgets_the_entry_of_the_port() -> None:
    """On another port, known_hosts names the host `[host]:port`."""
    runs: list[list[str]] = []

    class Context:
        def run(self, argv: list[str], **_: Any) -> int:
            runs.append(argv)
            return 0

    ctx = cast(TaskContext, Context())
    ssh.forget_host(ctx, "192.0.2.1", 7511)
    ssh.forget_host(ctx, "192.0.2.1")
    assert runs == [
        ["ssh-keygen", "-R", "[192.0.2.1]:7511"],
        ["ssh-keygen", "-R", "192.0.2.1"],
    ]


CONFIG_PY = '''
class Settings(BaseSettings):
    """Every field is required and has no default."""

    database_url: str
'''


def _measure(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path, printed: str, **values: str
) -> tuple[TaskContext, dict[str, list[str]]]:
    """Run `measure_proxy` with that output; return the log."""
    folder = tmp_path / "server" / "src" / "app"
    folder.mkdir(parents=True)
    (folder / "config.py").write_text(CONFIG_PY, encoding="utf-8")
    log: dict[str, list[str]] = {"ok": [], "warn": [], "info": []}

    def capture(command: str) -> str:
        return printed

    entry = types.SimpleNamespace(capture=capture)

    def access(ctx: TaskContext) -> object:
        return entry

    def upload(ctx: TaskContext, entry: object) -> str:
        return "/tmp/consola-canone/infra"

    def ignore(ctx: TaskContext, entry: object) -> None:
        pass

    monkeypatch.setattr(vps_setup, "access", access)
    monkeypatch.setattr(vps_setup, "_upload", upload)
    monkeypatch.setattr(vps_setup, "_cleanup", ignore)
    monkeypatch.setattr(vps_setup, "_ensure_python", ignore)
    ctx = cast(
        TaskContext,
        types.SimpleNamespace(
            config=Config({"SERVER_DIR": "server", **values}),
            root=tmp_path,
            ok=log["ok"].append,
            warn=log["warn"].append,
            info=log["info"].append,
        ),
    )
    vps_setup.measure_proxy(ctx)
    return ctx, log


def test_proxies_output_is_one_address_per_line() -> None:
    """Blank lines are skipped, and the order is kept."""
    assert canone.proxies("10.0.0.61\n\n10.0.0.57\n") == ["10.0.0.61", "10.0.0.57"]


def test_the_proxies_found_replace_vps_proxy(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    """A new region goes in and a removed one goes out."""
    ctx, log = _measure(monkeypatch, tmp_path, "10.0.0.61\n10.0.0.62\n", VPS_PROXY="10.0.0.57")
    assert envfile.load_config(str(tmp_path))["VPS_PROXY"] == "10.0.0.61,10.0.0.62"
    assert ctx.config.get("VPS_PROXY") == "10.0.0.61,10.0.0.62"
    assert log["warn"] == []


def test_a_second_region_is_added(monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> None:
    """With one proxy written, a second one found joins it."""
    ctx, _ = _measure(monkeypatch, tmp_path, "10.0.0.57\n10.0.0.61\n", VPS_PROXY="10.0.0.61")
    assert ctx.config.get("VPS_PROXY") == "10.0.0.57,10.0.0.61"
    args = envfile.split_list(envfile.load_config(str(tmp_path))["VPS_PROXY"])
    assert args == ["10.0.0.57", "10.0.0.61"]


def test_the_same_proxies_write_nothing(monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> None:
    """Those already in VPS_PROXY, in any order, write nothing."""
    _, log = _measure(
        monkeypatch, tmp_path, "10.0.0.62\n10.0.0.61\n", VPS_PROXY="10.0.0.61,10.0.0.62"
    )
    assert not envfile.has_config(str(tmp_path))
    assert len(log["ok"]) == 1


@pytest.mark.parametrize(("written", "kind"), [("", "info"), ("10.0.0.61", "warn")])
def test_no_proxy_leaves_vps_proxy_as_it_is(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path, written: str, kind: str
) -> None:
    """Nothing found: own IPv4, or a warning if VPS_PROXY has one."""
    ctx, log = _measure(monkeypatch, tmp_path, "", VPS_PROXY=written)
    assert not envfile.has_config(str(tmp_path))
    assert ctx.config.get("VPS_PROXY") == written
    assert len(log[kind]) == 1
