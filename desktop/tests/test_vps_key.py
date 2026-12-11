"""«Poner la llave»: root enters once with its password.

SSH is replaced: these cover what the error says when it cannot.
"""

from pathlib import Path

import pytest

from app.services import canone, ssh
from app.services.context import TaskContext
from app.services.envfile import Config
from app.services.errors import TaskError
from app.services.projects import Project
from app.services.tasks import vps_setup

PUBLIC = "ssh-ed25519 AAAAC3NzaC1lZDI1NTE5AAAAIExample demo"


def test_root_without_password_entry_gets_the_key_to_add(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    """Root refused with its password: the error carries the key."""

    def origin(root: Path) -> tuple[str, str]:
        return "equipaggio", "demo"

    def keypair(ctx: TaskContext, name: str, *, comment: str = "") -> Path:
        return tmp_path / name

    def resolve(config: Config, *, user: str = "") -> ssh.Remote:
        return ssh.Remote("192.0.2.1", user or "admin", tmp_path / "vps_demo")

    def reachable(remote: ssh.Remote) -> bool:
        return False

    def public_key(private: Path) -> str:
        return PUBLIC

    def refused(ctx: TaskContext, remote: ssh.Remote, *args: object) -> None:
        raise TaskError("Falló como root@192.0.2.1 con la contraseña")

    monkeypatch.setattr(canone, "origin", origin)
    monkeypatch.setattr(ssh, "ensure_local_keypair", keypair)
    monkeypatch.setattr(ssh, "resolve_remote", resolve)
    monkeypatch.setattr(ssh, "reachable", reachable)
    monkeypatch.setattr(ssh, "public_key", public_key)
    monkeypatch.setattr(ssh, "upload_with_password", refused)
    ctx = TaskContext(
        "bootstrap_vps",
        project=Project("demo", str(tmp_path), ""),
        config=Config(
            {
                "VPS_IP": "192.0.2.1",
                "VPS_USER": "admin",
                "VPS_KEY_NAME": "vps_demo",
                "ROOT_USER": "root",
                "ROOT_PASSWORD": "provider",
                "CANONE_DIR": str(tmp_path),
            }
        ),
    )
    with pytest.raises(TaskError) as stopped:
        vps_setup.install_key(ctx)
    message = str(stopped.value)
    assert "root@192.0.2.1" in message
    assert "/root/.ssh/authorized_keys" in message
    assert message.endswith(PUBLIC)
