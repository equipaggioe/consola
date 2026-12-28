"""The emulator's acceleration, and what outlives Consola."""

import sys
import threading
import time
from pathlib import Path

import pytest

from app.services import android
from app.services.context import TaskContext
from app.services.errors import Cancelled, TaskError
from app.services.tasks import emulators
from tests.stubs import returns

_CHECK = "accel:\n{0}\n{1}\naccel\n"


def test_the_acceleration_is_read_from_accel_check(monkeypatch: pytest.MonkeyPatch) -> None:
    """Code 0 is usable; another, its message; something else fails."""
    answers = iter(
        [
            _CHECK.format(0, "WHPX(10.0.19045) is installed and usable."),
            _CHECK.format(10, "/dev/kvm is not found: VT disabled in BIOS or KVM missing."),
            "emulator: unknown option",
        ]
    )

    def capture(*_args: object, **_kwargs: object) -> str:
        return next(answers)

    monkeypatch.setattr(android, "capture", capture)
    monkeypatch.setattr(android.Sdk, "emulator", property(lambda self: "emulator"))
    sdk = android.Sdk(Path("sdk"))
    assert android.acceleration(sdk) == ""
    assert android.acceleration(sdk).startswith("/dev/kvm is not found")
    with pytest.raises(TaskError, match="no contestó lo esperado"):
        android.acceleration(sdk)


def test_the_emulator_does_not_start_without_acceleration(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """It says what to turn on; `-no-accel` skips the check."""
    checked: list[bool] = []

    def acceleration(sdk: android.Sdk) -> str:
        del sdk
        checked.append(True)
        return "WHPX is not installed."

    def running(sdk: android.Sdk) -> dict[str, str]:
        del sdk
        raise TaskError("arranca")

    monkeypatch.setattr(android, "resolve_sdk", lambda: android.Sdk(Path("sdk")))
    monkeypatch.setattr(android, "list_avds", returns(["pixel"]))
    monkeypatch.setattr(android, "acceleration", acceleration)
    monkeypatch.setattr(android, "running", running)
    with pytest.raises(TaskError, match="no tiene aceleración por hardware"):
        emulators.launch_emulator(TaskContext("launch_emulator"), avd="pixel")
    with pytest.raises(TaskError, match="arranca"):
        emulators.launch_emulator(TaskContext("launch_emulator"), avd="pixel", flags="-no-accel")
    assert checked == [True]


def test_the_box_turns_the_acceleration_on_and_does_not_start(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """On Windows, the feature as administrator; then, restarting."""
    elevated: list[list[str]] = []

    def as_admin(ctx: TaskContext, argv: list[str], **_: object) -> int:
        del ctx
        elevated.append(argv)
        return 0

    def running(sdk: android.Sdk) -> dict[str, str]:
        del sdk
        raise AssertionError("no arranca")

    monkeypatch.setattr(android, "resolve_sdk", lambda: android.Sdk(Path("sdk")))
    monkeypatch.setattr(android, "list_avds", returns(["pixel"]))
    monkeypatch.setattr(android, "acceleration", returns("WHPX is not installed."))
    monkeypatch.setattr(android, "running", running)
    monkeypatch.setattr(emulators.HOST, "system", "Windows")
    monkeypatch.setattr(emulators, "as_admin", as_admin)
    lines: list[str] = []
    ctx = TaskContext("launch_emulator", log_sink=lambda text, level: lines.append(text))
    assert emulators.launch_emulator(ctx, avd="pixel", accelerate=True) == ""
    assert "-FeatureName HypervisorPlatform" in elevated[0][-1]
    assert any(line.startswith("Reinicia Windows") for line in lines)


def test_what_outlives_consola_is_let_go_only_when_it_closes(tmp_path: Path) -> None:
    """Closing Consola skips its shutdown; stopping the task runs it."""
    for quitting in (True, False):
        ctx = TaskContext("launch_emulator")
        stopped: list[str] = []
        ctx.on_cancel(lambda: stopped.append("siempre"))
        ctx.on_cancel(lambda: stopped.append("sin Consola"), on_quit=False)
        lines: list[str] = []
        ctx.log_sink = lambda text, level: lines.append(text)
        program = "import time; print('arranca', flush=True); time.sleep(30)"
        failed: list[BaseException] = []

        def follow(ctx: TaskContext = ctx) -> None:
            try:
                ctx.follow(
                    [sys.executable, "-c", program], tmp_path / "emulator.log", outlives=True
                )
            except Cancelled as exc:
                failed.append(exc)

        worker = threading.Thread(target=follow)
        worker.start()
        deadline = time.monotonic() + 20
        while "arranca" not in lines and time.monotonic() < deadline:
            time.sleep(0.1)
        assert "arranca" in lines
        ctx.cancel(quitting=quitting)
        worker.join(10)
        assert failed
        alive = ctx._lasting[0].poll() is None
        if quitting:
            assert stopped == ["siempre"]
            assert alive
            ctx._lasting[0].kill()
            ctx._lasting[0].wait()
        else:
            assert stopped == ["siempre", "sin Consola"]
            assert not alive


def test_following_ends_with_the_program(tmp_path: Path) -> None:
    """Every line it wrote, also the last one without a line break."""
    ctx = TaskContext("launch_emulator")
    lines: list[str] = []
    ctx.log_sink = lambda text, level: lines.append(text)
    program = "import sys; print('uno'); sys.stdout.write('dos'); sys.exit(3)"
    log = tmp_path / "emulator.log"
    code = ctx.follow([sys.executable, "-c", program], log)
    assert code == 3
    assert lines[1:] == ["uno", "dos"]
    # The file stays, to read it afterwards.
    assert log.read_text(encoding="utf-8").split() == ["uno", "dos"]


def test_the_log_of_a_closed_emulator_shows_whole(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Every line, and it says the emulator does not run."""
    log = tmp_path / "pixel" / "emulator-5556.log"
    log.parent.mkdir()
    log.write_text("INFO | arranca\nWARNING | sin red\n", encoding="utf-8")

    monkeypatch.setattr(android, "logs_folder", lambda: tmp_path)
    monkeypatch.setattr(android, "resolve_sdk", lambda: android.Sdk(Path("sdk")))
    # Its port is of another AVD now.
    monkeypatch.setattr(android, "running", returns({"emulator-5556": "tablet"}))
    lines: list[str] = []
    ctx = TaskContext("view_emulator_log", log_sink=lambda text, level: lines.append(text))
    emulators.view_emulator_log(ctx, avd="pixel", log="pixel/emulator-5556")
    assert lines[1:3] == ["INFO | arranca", "WARNING | sin red"]
    assert "no está corriendo" in lines[-1]
    with pytest.raises(TaskError, match="No hay logs"):
        emulators.view_emulator_log(ctx)


def test_what_does_not_outlive_consola_ends_with_it(tmp_path: Path) -> None:
    """Without `outlives`, Consola closing kills it."""
    ctx = TaskContext("launch_emulator")
    lines: list[str] = []
    ctx.log_sink = lambda text, level: lines.append(text)
    program = "import time; print('arranca', flush=True); time.sleep(30)"
    worker = threading.Thread(
        target=lambda: pytest.raises(
            Cancelled, ctx.follow, [sys.executable, "-c", program], tmp_path / "emulator.log"
        )
    )
    worker.start()
    deadline = time.monotonic() + 20
    while "arranca" not in lines and time.monotonic() < deadline:
        time.sleep(0.1)
    ctx.cancel(quitting=True)
    worker.join(10)
    assert ctx._children[0].poll() is not None
