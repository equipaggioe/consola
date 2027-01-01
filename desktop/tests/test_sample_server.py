"""The server of the example data, while something uses it."""

import subprocess
import sys
from pathlib import Path

import pytest

from app.services import process, sample_server
from app.services.context import TaskContext
from app.services.envfile import Config
from app.services.errors import MissingConfig, TaskError
from app.services.host import HOST
from app.services.projects import Project
from tests.stubs import returns

# In the place of server.py: it says what it read, serves, and says when
# its input closes.
FAKE = """
import sys
if sys.argv[1:] == ["--credentials"]:
    for line in sys.stdin:
        if not line.strip():
            break
        print("read", line.split("=")[0], flush=True)
if sys.argv[1:] == ["--broken"]:
    sys.exit("no base")
print("Ready on http://localhost:8000", flush=True)
print("serving", flush=True)
sys.stdin.read()
open("closed", "w").close()
"""


def _context(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, *options: str
) -> tuple[TaskContext, list[str], list[list[str]]]:
    """Return a context of a repo with its sample, and what it says."""
    monkeypatch.setattr(HOST, "system", "Windows")
    monkeypatch.setattr(sample_server.own_runners, "exists", returns(True))
    monkeypatch.setattr(sample_server.ports, "is_free", returns(True))
    program = tmp_path / "canone" / "plantilla" / "pruebas" / "server.py"
    program.parent.mkdir(parents=True)
    program.touch()
    repo = tmp_path / "repo"
    (repo / "server").mkdir(parents=True)
    (repo / "server" / "sample.json").write_text("{}", encoding="utf-8")
    said: list[str] = []
    ctx = TaskContext(
        "sample_server",
        project=Project("repo", str(repo), "blue"),
        config=Config(
            {
                "TEST_DISTRO": "Testing",
                "CANONE_DIR": str(tmp_path / "canone"),
                "FIREBASE_CREDENTIALS": "{secret}",
            }
        ),
        log_sink=lambda text, _level: said.append(text),
    )

    def capture(argv: list[str], *, timeout: float) -> str:
        assert timeout
        return f"/mnt/{Path(argv[-1]).name}\n"

    monkeypatch.setattr(ctx, "capture", capture)
    asked: list[list[str]] = []
    spawn = process.spawn

    def fake(argv: list[str], *, stdin: bool) -> subprocess.Popen[str]:
        asked.append(argv)
        given = [*options, *(a for a in argv if a == "--credentials")]
        return spawn([sys.executable, "-c", FAKE, *given], cwd=tmp_path, stdin=stdin)

    monkeypatch.setattr(sample_server.process, "spawn", fake)
    return ctx, said, asked


def test_it_lives_as_long_as_the_block(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    """It already serves inside, and its input closes at the end."""
    ctx, said, asked = _context(tmp_path, monkeypatch)
    with sample_server.running(ctx) as proc:
        assert proc.poll() is None
        assert "Servidor de ejemplo en http://localhost:8000." in said
        assert not (tmp_path / "closed").exists()
    assert proc.returncode == 0
    assert (tmp_path / "closed").exists()
    (command,) = asked
    assert command[:6] == ["wsl.exe", "--distribution", "Testing", "--user", "root", "--"]
    assert command[6:] == [
        "python3",
        "/mnt/server.py",
        "/mnt/repo",
        "--port",
        "8000",
        "--control",
        "8001",
    ]


def test_on_linux_it_runs_in_the_container(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """It sees the two folders; the password of sudo goes first."""
    ctx, said, asked = _context(tmp_path, monkeypatch)
    monkeypatch.setattr(HOST, "system", "Linux")
    booted: list[str] = []
    bound: list[list[str]] = []

    def boot(_ctx: TaskContext, distro: str) -> None:
        booted.append(distro)

    def as_root(_ctx: TaskContext, argv: list[str]) -> int:
        bound.append(argv)
        return 0

    def root_command(_ctx: TaskContext, argv: list[str]) -> tuple[list[str], str]:
        return ["sudo", *argv], "password\n"

    monkeypatch.setattr(sample_server, "boot", boot)
    monkeypatch.setattr(sample_server, "as_root", as_root)
    monkeypatch.setattr(sample_server, "root_command", root_command)
    with sample_server.running(ctx, push=True):
        assert booted == ["Testing"]
    template, repo = "/run/sample-server/plantilla", "/run/sample-server/repo"
    assert bound == [
        ["machinectl", "bind", "--read-only", "--mkdir", "Testing", str(folder), seen]
        for folder, seen in (
            (tmp_path / "canone" / "plantilla", template),
            (tmp_path / "repo", repo),
        )
    ]
    (command,) = asked
    assert command[:3] == ["sudo", "systemd-run", "--machine=Testing"]
    assert f"--property=ExecStopPost=umount {template} {repo}" in command
    assert command[command.index("python3") :] == [
        "python3",
        f"{template}/pruebas/server.py",
        repo,
        "--port",
        "8000",
        "--control",
        "8001",
        "--credentials",
    ]
    assert said.index("read password") < said.index("read firebase_credentials")
    assert (tmp_path / "closed").exists()


def test_it_ends_if_what_uses_it_fails(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    """A failing camera leaves no server running."""
    ctx, _, _ = _context(tmp_path, monkeypatch)
    with pytest.raises(ValueError, match="camera"), sample_server.running(ctx):
        raise ValueError("camera")
    assert (tmp_path / "closed").exists()


def test_stopping_the_task_ends_it(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    """Before killing anything: it cleans up what it made."""
    ctx, _, _ = _context(tmp_path, monkeypatch)
    with sample_server.running(ctx) as proc:
        ctx.cancel()
        assert proc.returncode == 0
    assert (tmp_path / "closed").exists()


def test_the_firebase_account_goes_by_its_input(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Only if asked for: not in its arguments nor in the log."""
    ctx, said, asked = _context(tmp_path, monkeypatch)
    with sample_server.running(ctx, push=True):
        pass
    assert asked[0][-1] == "--credentials"
    assert "read firebase_credentials" in said
    assert not any("{secret}" in line for line in [*said, *asked[0]])
    ctx.config.values.pop("FIREBASE_CREDENTIALS")
    with pytest.raises(MissingConfig), sample_server.running(ctx, push=True):
        pass


def test_it_stops_if_the_server_does_not_start(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """With what it said in the log."""
    ctx, said, _ = _context(tmp_path, monkeypatch, "--broken")
    with pytest.raises(TaskError, match="no arrancó"), sample_server.running(ctx):
        pass
    assert "no base" in said


def test_it_says_what_is_missing(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    """A busy port, the repo's sample, or the distro."""
    ctx, _, asked = _context(tmp_path, monkeypatch)

    def is_free(port: int) -> bool:
        return port != 8001

    monkeypatch.setattr(sample_server.ports, "is_free", is_free)
    with pytest.raises(TaskError, match="8001 está ocupado"), sample_server.running(ctx):
        pass
    (ctx.root / "server" / "sample.json").unlink()
    with pytest.raises(TaskError, match=r"sample\.json"), sample_server.running(ctx):
        pass
    monkeypatch.setattr(sample_server.own_runners, "exists", returns(False))
    with pytest.raises(TaskError, match="No existe la distro Testing"), sample_server.running(ctx):
        pass
    assert not asked
