"""A VPS behind the NAT of its provider (`nat.md` of canone).

The provider forwards a port of its shared IPv4 to the VPS's 22
(`VPS_SSH_PORT`), and its TCP proxy reaches the VPS from the addresses
of `VPS_PROXY`, each a `--proxy` of `install.py`.
"""

from pathlib import Path
from typing import Any, cast

import pytest

from app.services import envfile, ssh
from app.services.context import TaskContext
from app.services.envfile import Config
from app.services.errors import TaskError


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
