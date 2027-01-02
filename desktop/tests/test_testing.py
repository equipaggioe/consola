"""The testing machine (`services/tasks/testing.py`)."""

from collections.abc import Sequence
from pathlib import Path

import pytest

from app.services import memory, wsl_config
from app.services.context import TaskContext
from app.services.envfile import Config
from app.services.errors import TaskError
from app.services.tasks import testing
from tests.stubs import returns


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
    monkeypatch.setattr(testing.own_runners, "exists", alive.__contains__)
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

    ctx = TaskContext("manage_test_distro", config=config, ask_sink=ask)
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
    monkeypatch.setattr(ctx, "capture", returns("systemd"))
    return ctx, ran


@pytest.fixture(autouse=True)
def windows(monkeypatch: pytest.MonkeyPatch) -> None:
    """Run as on Windows."""
    monkeypatch.setattr(testing.HOST, "system", "Windows")


@pytest.fixture(autouse=True)
def wslconfig(monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> Path:
    """Keep the developer's `.wslconfig` as it is, on 16 GB."""
    config = tmp_path / ".wslconfig"
    monkeypatch.setattr(wsl_config, "path", lambda: config)
    monkeypatch.setattr(memory, "total_ram", lambda: 16 * 2**30)
    return config


def test_preparing_writes_the_memory_of_wsl(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, wslconfig: Path
) -> None:
    """Said once, when it changed; restoring and deleting, never."""
    ctx, _ = _context(tmp_path, monkeypatch, alive={"Testing"})
    ctx.config.values["WSL_MEMORY"] = "6G"
    said: list[str] = []
    monkeypatch.setattr(ctx, "info", said.append)
    testing.manage_test_distro(ctx, copy=False)
    assert wsl_config.read(wslconfig.read_text(encoding="utf-8"), "wsl2", "memory") == "6144MB"
    hint = "WSL toma ese tope cuando se apaguen todas sus distros."
    assert said.count(hint) == 1
    testing.manage_test_distro(ctx, copy=False)
    assert said.count(hint) == 1
    wslconfig.unlink()
    ctx, _ = _context(tmp_path, monkeypatch, answer="Testing", alive={"Testing"})
    testing.manage_test_distro(ctx, "drop")
    assert not wslconfig.exists()


def test_preparing_creates_it_if_missing_and_saves_the_copy(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Created only once; setup.sh and the copy each time."""
    alive: set[str] = set()
    created = []
    for _ in range(2):
        ctx, ran = _context(tmp_path, monkeypatch, alive=alive)
        testing.manage_test_distro(ctx)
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
    with pytest.raises(TaskError, match="No hay copia para restauración"):
        testing.manage_test_distro(ctx, "restore")
    assert ran == []
    (tmp_path / "pruebas").mkdir()
    (tmp_path / "pruebas" / "clean.tar.gz").write_bytes(b"copia")
    testing.manage_test_distro(ctx, "restore")
    assert ["wsl.exe", "--unregister", "Testing"] in ran
    folder = str(tmp_path / "pruebas" / "wsl")
    image = str(tmp_path / "pruebas" / "clean.tar.gz")
    assert ["wsl.exe", "--import", "Testing", folder, image] in ran
    ctx, ran = _context(tmp_path, monkeypatch, answer="otra", alive={"Testing"})
    testing.manage_test_distro(ctx, "drop")
    assert ran == []


def test_the_copy_goes_to_its_own_folder_if_chosen(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Exported there, and restored from there."""
    alive: set[str] = set()
    ctx, ran = _context(tmp_path, monkeypatch, alive=alive)
    ctx.config.values["TEST_COPY_DIR"] = str(tmp_path / "copias")
    testing.manage_test_distro(ctx)
    image = tmp_path / "copias" / "clean.tar.gz"
    assert image.read_bytes() == b"copia"
    assert not (tmp_path / "pruebas" / "clean.tar.gz").exists()
    ctx, ran = _context(tmp_path, monkeypatch, answer="Testing", alive=alive)
    ctx.config.values["TEST_COPY_DIR"] = str(tmp_path / "copias")
    testing.manage_test_distro(ctx, "restore")
    assert ["wsl.exe", "--import", "Testing", str(tmp_path / "pruebas" / "wsl"), str(image)] in ran


def _compacting(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, busy: str = ""
) -> tuple[TaskContext, list[list[str]], list[str], list[str]]:
    """Return a context with the disk, the runners and diskpart."""
    ctx, ran = _context(tmp_path, monkeypatch, alive={"Testing", "runner"})
    vhd = tmp_path / "pruebas" / "wsl" / "ext4.vhdx"
    vhd.parent.mkdir(parents=True)
    vhd.write_bytes(b"x" * 2048)
    monkeypatch.setattr(testing.own_runners, "folder", returns(str(vhd.parent)))
    started: list[str] = []
    monkeypatch.setattr(testing.own_runners, "start_now", started.append)
    scripts: list[str] = []

    def diskpart(ctx: TaskContext, argv: list[str], *, text: str = "") -> int:
        scripts.append(text)
        vhd.write_bytes(b"x" * 1024)
        return 0

    monkeypatch.setattr(testing, "as_admin", diskpart)

    def capture(argv: list[str], **_kwargs: object) -> str:
        return busy if "unner\\.Worker" in " ".join(argv) else "systemd"

    monkeypatch.setattr(ctx, "capture", capture)
    return ctx, ran, scripts, started


def test_compacting_shuts_wsl_down_and_starts_the_runners_again(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Trimmed, WSL off, unsparse, diskpart, and the runners back."""
    ctx, ran, scripts, started = _compacting(tmp_path, monkeypatch)
    testing.manage_test_distro(ctx, copy=False, compact=True)
    commands = [" ".join(argv) for argv in ran]
    order = [
        next(i for i, c in enumerate(commands) if "fstrim" in c),
        commands.index("wsl.exe --shutdown"),
        commands.index("wsl.exe --manage Testing --set-sparse false"),
    ]
    assert order == sorted(order)
    vhd = tmp_path / "pruebas" / "wsl" / "ext4.vhdx"
    assert scripts == [
        f'select vdisk file="{vhd}"\nattach vdisk readonly\ncompact vdisk\ndetach vdisk\nexit\n'
    ]
    assert started == ["runner"]


def test_compacting_waits_for_a_running_job(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """A job of the runners' distro is not cut: nothing shuts down."""
    ctx, ran, scripts, started = _compacting(tmp_path, monkeypatch, busy="4242")
    with pytest.raises(TaskError, match="corriendo un job"):
        testing.manage_test_distro(ctx, copy=False, compact=True)
    assert ["wsl.exe", "--shutdown"] not in ran
    assert scripts == []
    assert started == []


def test_a_failed_compaction_still_starts_the_runners(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """A failing diskpart leaves the runners on all the same."""
    ctx, ran, scripts, started = _compacting(tmp_path, monkeypatch)
    monkeypatch.setattr(testing, "as_admin", returns(1))
    with pytest.raises(TaskError, match="diskpart"):
        testing.manage_test_distro(ctx, copy=False, compact=True)
    assert started == ["runner"]
