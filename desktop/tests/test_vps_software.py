"""«Instalar paquetes y uv»: GoatCounter goes with the landing.

SSH is replaced: these cover which of canone's programs run.
"""

from pathlib import Path

import pytest

from app.services import canone
from app.services.context import TaskContext
from app.services.envfile import Config
from app.services.projects import Project
from app.services.tasks import vps_setup


class Entry:
    """An entry to the VPS that keeps each command."""

    def __init__(self) -> None:
        """Start with no command."""
        self.commands: list[str] = []

    def run(self, ctx: TaskContext, command: str, *, check: bool = True) -> str:
        """Keep the command, and answer nothing."""
        self.commands.append(command)
        return ""


def programs(monkeypatch: pytest.MonkeyPatch, root: Path) -> list[str]:
    """Run `install_software` on root and return the commands sent."""
    entry = Entry()
    app = root / "server" / "src" / "app"
    app.mkdir(parents=True)
    (app / "tasks.py").write_text('TASKS = {"migrate": migrate}\n', encoding="utf-8")

    def access(ctx: TaskContext) -> Entry:
        return entry

    def origin(root: Path) -> tuple[str, str]:
        return "equipaggio", "demo"

    def packages(root: Path, config: Config, app: str) -> list[str]:
        return ["caddy"]

    def package_args(root: Path, config: Config, app: str) -> list[str]:
        return []

    def upload(ctx: TaskContext, entry: Entry) -> str:
        return "/tmp/consola-canone/infra"

    monkeypatch.setattr(vps_setup, "access", access)
    monkeypatch.setattr(vps_setup, "_upload", upload)
    monkeypatch.setattr(canone, "origin", origin)
    monkeypatch.setattr(canone, "packages", packages)
    monkeypatch.setattr(canone, "package_args", package_args)
    ctx = TaskContext(
        "bootstrap_vps",
        project=Project("demo", str(root), ""),
        config=Config({"SERVER_DIR": "server"}),
    )
    vps_setup.install_software(ctx)
    return entry.commands


def test_a_repo_with_landing_installs_goatcounter(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    """install.py stops without GoatCounter when there is a landing."""
    (tmp_path / "landing").mkdir()
    commands = programs(monkeypatch, tmp_path)
    uv = commands.index("python3 /tmp/consola-canone/infra/uv.py")
    assert commands[uv + 1] == "python3 /tmp/consola-canone/infra/goatcounter.py"


def test_a_repo_without_landing_skips_goatcounter(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    """Without a landing there are no statistics to count."""
    commands = programs(monkeypatch, tmp_path)
    assert not any("goatcounter.py" in command for command in commands)
