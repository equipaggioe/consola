"""«Levantar app móvil»: one copy of an app per emulator."""

from pathlib import Path
from types import SimpleNamespace

import pytest

from app.services.context import TaskContext
from app.services.envfile import Config
from app.services.errors import TaskError
from app.services.projects import Project
from app.services.tasks import launchers
from tests.stubs import returns


def test_an_app_runs_once_on_an_emulator(monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> None:
    """Another emulator takes a second copy; closed, the first too."""
    project = Project(name="demo", path=str(tmp_path), theme="blue")
    app = SimpleNamespace(name="mobile", path=tmp_path)
    monkeypatch.setattr(launchers.targets, "pick", returns(app))
    monkeypatch.setattr(launchers.toolchain, "detect_app_kind", returns("flet"))
    monkeypatch.setattr(launchers.toolchain, "flet_cmd", returns(["flet"]))
    ran: list[str] = []

    def start(device: str) -> TaskContext:
        ctx = TaskContext("run_mobile", project=project, config=Config({"API_URL": "http://x"}))

        def run(*_args: object, **_kwargs: object) -> int:
            ran.append(device)
            return 0

        monkeypatch.setattr(ctx, "run", run)
        launchers.run_mobile(ctx, device=device)
        return ctx

    first = start("emulator-5554")
    with pytest.raises(TaskError, match="mobile ya corre en emulator-5554"):
        start("emulator-5554")
    second = start("emulator-5556")
    first.release_endpoints()
    third = start("emulator-5554")
    assert ran == ["emulator-5554", "emulator-5556", "emulator-5554"]
    second.release_endpoints()
    third.release_endpoints()
