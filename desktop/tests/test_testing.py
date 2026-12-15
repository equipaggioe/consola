"""The testing machine (`services/tasks/testing.py`)."""

from collections.abc import Sequence
from pathlib import Path

import pytest

from app.services.context import TaskContext
from app.services.envfile import Config
from app.services.errors import TaskError
from app.services.tasks import testing


def _context(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    answer: str = "",
    alive: set[str] | None = None,
) -> tuple[TaskContext, list[list[str]]]:
    """Return a context on Windows that logs what it runs.

    `alive` holds the distros that exist, as WSL would.
    """
    alive = set() if alive is None else alive
    monkeypatch.setattr(testing.own_runners, "exists", lambda distro: distro in alive)
    canone = tmp_path / "canone"
    (canone / "plantilla" / "pruebas").mkdir(parents=True, exist_ok=True)
    (canone / "plantilla" / "pruebas" / "setup.sh").write_text("echo listo\n", encoding="utf-8")
    config = Config(
        {
            "TEST_DISTRO": "Testing",
            "TEST_DIR": str(tmp_path / "pruebas"),
            "CANONE_DIR": str(canone),
        }
    )

    def ask(question: str, shape: str, danger: bool, expect: str) -> str:
        del question, shape, danger, expect
        return answer

    ctx = TaskContext("prepare_test_distro", config=config, ask_sink=ask)
    ran: list[list[str]] = []

    def run(argv: Sequence[str], **kwargs: object) -> int:
        ran.append(list(argv))
        if "--install" in argv or "--import" in argv:
            alive.add("Testing")
        if "--unregister" in argv:
            alive.discard("Testing")
        if "--export" in argv:
            Path(argv[3]).write_bytes(b"copia")
        return 0

    monkeypatch.setattr(ctx, "run", run)
    monkeypatch.setattr(ctx, "capture", lambda argv, **_: "systemd")
    return ctx, ran


@pytest.fixture(autouse=True)
def windows(monkeypatch: pytest.MonkeyPatch) -> None:
    """Run as on Windows."""
    monkeypatch.setattr(testing.HOST, "system", "Windows")


def test_preparing_creates_it_if_missing_and_saves_the_copy(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Created only once; setup.sh and the copy each time."""
    alive: set[str] = set()
    created = []
    for _ in range(2):
        ctx, ran = _context(tmp_path, monkeypatch, alive=alive)
        testing.prepare_test_distro(ctx)
        commands = [" ".join(argv) for argv in ran]
        assert any("sh /var/tmp/consola-setup.sh" in c for c in commands)
        assert any("--export Testing" in c for c in commands)
        created.append(any("--install Debian --name Testing" in c for c in commands))
    assert created == [True, False]
    image = tmp_path / "pruebas" / "clean.tar.gz"
    assert image.read_bytes() == b"copia"
    assert not (tmp_path / "pruebas" / "clean.tar.gz.new").exists()


def test_deleting_asks_its_name_and_can_create_it_from_the_copy(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Without a copy it does not delete; from it, `wsl --import`."""
    ctx, ran = _context(tmp_path, monkeypatch, answer="Testing", alive={"Testing"})
    with pytest.raises(TaskError, match="No hay copia limpia"):
        testing.drop_test_distro(ctx, again=True)
    assert ran == []
    (tmp_path / "pruebas").mkdir()
    (tmp_path / "pruebas" / "clean.tar.gz").write_bytes(b"copia")
    testing.drop_test_distro(ctx, again=True)
    assert ["wsl.exe", "--unregister", "Testing"] in ran
    folder = str(tmp_path / "pruebas" / "wsl")
    image = str(tmp_path / "pruebas" / "clean.tar.gz")
    assert ["wsl.exe", "--import", "Testing", folder, image] in ran
    ctx, ran = _context(tmp_path, monkeypatch, answer="otra", alive={"Testing"})
    testing.drop_test_distro(ctx)
    assert ran == []
