"""«Memoria de WSL»: `.wslconfig`, and restarting WSL."""

from pathlib import Path

import pytest

from app.services import memory, wsl_config
from app.services.context import TaskContext
from app.services.envfile import Config
from app.services.errors import TaskError
from app.services.tasks import runners

GB = 2**30


@pytest.fixture(autouse=True)
def _sixteen_gb(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(memory, "total_ram", lambda: 16 * GB)


def test_the_memory_and_the_reclaim_go_in_their_sections() -> None:
    """In a file without them, each in its section, made at the end."""
    text = wsl_config.settled("", "6 GB")
    assert text == "[wsl2]\nmemory=6144MB\n\n[experimental]\nautoMemoryReclaim=dropCache\n"
    assert wsl_config.limit(text) == 6 * GB


def test_the_rest_of_the_file_stays() -> None:
    """Comments, other keys and sections; a key there changes."""
    before = (
        "# mine\n[wsl2]\nprocessors=4\nMemory=2GB\n\n[experimental]\nsparseVhd=true\n\n"
        "[other]\nx=1\n"
    )
    after = wsl_config.settled(before, "25%")
    assert after == (
        "# mine\n[wsl2]\nprocessors=4\nmemory=4096MB\n\n[experimental]\nsparseVhd=true\n"
        "autoMemoryReclaim=dropCache\n\n[other]\nx=1\n"
    )
    assert wsl_config.settled(after, "25%") == after


def test_an_empty_cap_leaves_half_of_the_ram() -> None:
    """`memory` goes, as WSL takes it without one."""
    text = wsl_config.settled("[wsl2]\nmemory=4GB\n", "")
    assert wsl_config.read(text, "wsl2", "memory") == ""
    assert wsl_config.limit(text) == 8 * GB
    with pytest.raises(ValueError, match="no es un tope"):
        wsl_config.settled("", "mucha")


@pytest.fixture
def wsl(monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> tuple[Path, list[list[str]]]:
    """Give a Windows with `.wslconfig` in tmp_path; and what it ran."""
    config = tmp_path / ".wslconfig"
    ran: list[list[str]] = []

    def exists(distro: str) -> bool:
        del distro
        return True

    def start_now(distro: str) -> list[str]:
        del distro
        ran.append(["start"])
        return []

    monkeypatch.setattr(runners.HOST, "system", "Windows")
    monkeypatch.setattr(wsl_config, "path", lambda: config)
    monkeypatch.setattr(runners.own_runners, "exists", exists)
    monkeypatch.setattr(runners.own_runners, "start_now", start_now)
    return config, ran


def _context(
    monkeypatch: pytest.MonkeyPatch, ran: list[list[str]], busy: bool = False
) -> TaskContext:
    ctx = TaskContext("x", config=Config({"WSL_MEMORY": "6G", "WSL_RUNNER_DISTRO": "runner"}))

    def run(argv: list[str], **kwargs: object) -> None:
        del kwargs
        ran.append(list(argv))

    def capture(argv: list[str], **kwargs: object) -> str:
        del argv, kwargs
        return "123" if busy else ""

    monkeypatch.setattr(ctx, "run", run)
    monkeypatch.setattr(ctx, "capture", capture)
    return ctx


def test_without_restart_it_only_writes(
    monkeypatch: pytest.MonkeyPatch, wsl: tuple[Path, list[list[str]]]
) -> None:
    """WSL reads it on its next start."""
    config, ran = wsl
    runners.wsl_memory(_context(monkeypatch, ran))
    assert "memory=6144MB" in config.read_text(encoding="utf-8")
    assert ran == []


def test_restarting_shuts_wsl_down_and_starts_the_runners(
    monkeypatch: pytest.MonkeyPatch, wsl: tuple[Path, list[list[str]]]
) -> None:
    """Not while a runner runs a job: then WSL keeps running."""
    _, ran = wsl
    with pytest.raises(TaskError, match="corriendo un job"):
        runners.wsl_memory(_context(monkeypatch, ran, busy=True), restart=True)
    assert ran == []
    runners.wsl_memory(_context(monkeypatch, ran), restart=True)
    assert ran == [["wsl.exe", "--shutdown"], ["start"]]
