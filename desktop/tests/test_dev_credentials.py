"""When the development credentials exist (`dev_credentials.py`)."""

import subprocess
import sys
from collections.abc import Iterator
from pathlib import Path

import pytest
from PySide6.QtCore import QSettings

from app.services import dev_credentials, envfile, process, vault
from app.services.context import TaskContext
from app.services.envfile import Config
from app.services.errors import TaskError
from app.services.projects import Project
from app.services.task_runner import TaskRunner
from app.services.tasks import credentials, vps_setup

CONFIG_PY = """
class Settings(BaseSettings):
    database_url: str
    health_token: str
"""
VALUES = {"DATABASE_URL": "postgresql+asyncpg://app:p@h/app", "HEALTH_TOKEN": "uno"}


@pytest.fixture(autouse=True)
def own_folders(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Iterator[None]:
    """Keep the locks and the mode of the test in its folder."""
    for variable in ("LOCALAPPDATA", "XDG_CACHE_HOME"):
        monkeypatch.setenv(variable, str(tmp_path / "data"))
    QSettings.setDefaultFormat(QSettings.Format.IniFormat)
    QSettings.setPath(QSettings.Format.IniFormat, QSettings.Scope.UserScope, str(tmp_path))
    monkeypatch.setattr(vault, "CONNECTED", True)
    yield
    QSettings().clear()


@pytest.fixture
def server(tmp_path: Path) -> Path:
    """Return the server of a canone repo with its configuration."""
    root = tmp_path / "repo"
    process.capture(["git", "init", "-q", str(root)])
    (root / ".gitignore").write_text("credentials/\n", encoding="utf-8")
    config_py = root / "server" / "src" / "app" / "config.py"
    config_py.parent.mkdir(parents=True)
    config_py.write_text(CONFIG_PY, encoding="utf-8")
    _save(root, VALUES)
    return root / "server"


def _save(root: Path, values: dict[str, str]) -> None:
    server = root / "server"
    envfile.save_config(str(root), values, dev_credentials.fields.field_settings(server))


def _config(server: Path) -> Config:
    return Config.for_project(str(server.parent))


def _token(server: Path) -> str:
    return (server / "credentials" / "app_health_token").read_text(encoding="utf-8")


def test_the_last_task_that_uses_it_deletes_it(server: Path) -> None:
    """With two at once, the first that ends leaves it."""
    first = dev_credentials.hold(server, _config(server))
    second = dev_credentials.hold(server, _config(server))
    assert _token(server) == "uno"
    owner = (server / "credentials" / "migrate" / "app_database_url").read_text(encoding="utf-8")
    assert owner == "postgresql+asyncpg://app_owner:p@h/app"
    first()
    assert dev_credentials.exists(server)
    second()
    assert not (server / "credentials").exists()


def test_a_task_leaves_the_one_that_was_there(server: Path) -> None:
    """The one made by hand, or by Consola on opening, stays."""
    dev_credentials.create(server, _config(server))
    dev_credentials.hold(server, _config(server))()
    assert dev_credentials.exists(server)


def test_deleting_it_waits_for_the_task_that_uses_it(server: Path) -> None:
    """It goes with that task, and not under it."""
    dev_credentials.create(server, _config(server))
    release = dev_credentials.hold(server, _config(server))
    assert not dev_credentials.drop(server)
    assert dev_credentials.exists(server)
    release()
    assert not dev_credentials.exists(server)


def test_making_it_by_hand_keeps_the_one_of_a_task(server: Path) -> None:
    """The task ends, and the folder stays."""
    release = dev_credentials.hold(server, _config(server))
    dev_credentials.create(server, _config(server))
    release()
    assert dev_credentials.exists(server)


def test_only_what_consola_wrote_is_deleted(server: Path) -> None:
    """A file of the user stays, with its folder."""
    dev_credentials.create(server, _config(server))
    own = server / "credentials" / "nota.txt"
    own.write_text("mía", encoding="utf-8")
    assert dev_credentials.drop(server)
    assert [p.name for p in (server / "credentials").iterdir()] == ["nota.txt"]


def test_a_missing_value_leaves_nothing_written(server: Path) -> None:
    """The task stops saying which, with no half of a folder."""
    _save(server.parent, VALUES | {"HEALTH_TOKEN": ""})
    with pytest.raises(TaskError, match="Faltan en config"):
        dev_credentials.hold(server, _config(server))
    assert not (server / "credentials").exists()
    assert not dev_credentials._held


def test_it_is_not_written_where_git_would_take_it(server: Path) -> None:
    """Without the line of the .gitignore, it stops."""
    (server.parent / ".gitignore").write_text("", encoding="utf-8")
    with pytest.raises(TaskError, match="git no ignora"):
        dev_credentials.create(server, _config(server))
    assert not (server / "credentials").exists()


HOLD = """
import sys, time
from pathlib import Path
from PySide6.QtCore import QCoreApplication
app = QCoreApplication([])
from app.services import dev_credentials
from app.services.envfile import Config
values = dict(pair.split("=", 1) for pair in sys.argv[2:])
dev_credentials.hold(Path(sys.argv[1]), Config(values))
print("held", flush=True)
time.sleep(60)
"""


def test_a_task_of_another_process_counts_until_it_dies(server: Path) -> None:
    """As `consola run` with the window open, even if it is killed."""
    pairs = [f"{key}={value}" for key, value in VALUES.items()]
    with subprocess.Popen(
        [sys.executable, "-c", HOLD, str(server), *pairs], stdout=subprocess.PIPE, encoding="utf-8"
    ) as other:
        try:
            assert other.stdout is not None
            assert other.stdout.readline().strip() == "held"
            release = dev_credentials.hold(server, _config(server))
            release()
            assert dev_credentials.exists(server)
        finally:
            other.kill()
            other.wait()
    # The next look, of a task or of Consola on opening, finds it dead.
    dev_credentials.save_mode(dev_credentials.MANUAL)
    dev_credentials.start([str(server.parent)]).join()
    assert not dev_credentials.exists(server)


# --- with Consola ---


def test_with_consola_open_each_repo_has_it(server: Path) -> None:
    """Made on opening, and deleted on closing."""
    root = str(server.parent)
    dev_credentials.start([root]).join()
    assert _token(server) == "uno"
    dev_credentials.stop([root])
    assert not (server / "credentials").exists()


def test_closing_deletes_the_one_of_a_task_that_was_cut(server: Path) -> None:
    """In `manual` too: its task has no time left to do it."""
    dev_credentials.save_mode(dev_credentials.MANUAL)
    release = dev_credentials.hold(server, _config(server))
    dev_credentials.stop([str(server.parent)])
    assert not dev_credentials.exists(server)
    # The task ends after all: there is nothing left to let go.
    release()


def test_in_manual_consola_does_not_touch_it(server: Path) -> None:
    """Neither on opening nor on closing."""
    root = str(server.parent)
    dev_credentials.save_mode(dev_credentials.MANUAL)
    dev_credentials.start([root]).join()
    assert not dev_credentials.exists(server)
    dev_credentials.create(server, _config(server))
    dev_credentials.stop([root])
    assert dev_credentials.exists(server)


def test_after_a_crash_opening_writes_it_again(server: Path) -> None:
    """What was left has the values of then."""
    dev_credentials.create(server, _config(server))
    _save(server.parent, VALUES | {"HEALTH_TOKEN": "dos"})
    dev_credentials.start([str(server.parent)]).join()
    assert _token(server) == "dos"


def test_one_that_cannot_be_made_says_why_and_the_rest_go_on(server: Path, tmp_path: Path) -> None:
    """A repo with a missing value does not stop the others."""
    other = tmp_path / "otro"
    (other / "server" / "src" / "app").mkdir(parents=True)
    (other / "server" / "src" / "app" / "config.py").write_text(CONFIG_PY, encoding="utf-8")
    plain = tmp_path / "sin servidor"
    plain.mkdir()
    dev_credentials.start([str(other), str(plain), str(server.parent)]).join()
    assert "Faltan en config" in dev_credentials.problem(str(other))
    assert not dev_credentials.problem(str(plain))
    assert dev_credentials.exists(server)


def test_saving_the_configuration_updates_it_if_it_is_there(server: Path) -> None:
    """Without the folder, saving does not make one."""
    root = server.parent
    dev_credentials.follow(root)
    assert not dev_credentials.exists(server)
    dev_credentials.create(server, _config(server))
    _save(root, VALUES | {"HEALTH_TOKEN": "dos"})
    dev_credentials.follow(root)
    assert _token(server) == "dos"


# --- the tasks ---


def _run(server: Path, func: object) -> tuple[bool, list[str]]:
    """Run it as a task of the repo, in this thread."""
    project = Project("repo", str(server.parent), "blue")
    assert callable(func)
    runner = TaskRunner("backend", project, func, {})
    ended: list[bool] = []
    said: list[str] = []
    runner.finished_ok.connect(ended.append)

    def on_logged(text: str, level: str) -> None:
        del level
        said.append(text)

    runner.logged.connect(on_logged)
    runner.run()
    assert len(ended) == 1
    return ended[0], said


@pytest.mark.parametrize("fails", [False, True])
def test_a_task_lets_it_go_however_it_ends(server: Path, fails: bool) -> None:
    """Also one of its inner steps, and with an error."""
    seen: list[bool] = []

    def task(ctx: TaskContext) -> None:
        from app.services import runner

        folder = runner.use_credentials(ctx.child("paso"), server, owner=True)
        seen.append((folder / "app_database_url").is_file())
        if fails:
            raise TaskError("sonda")

    ok, _ = _run(server, task)
    assert ok is not fails
    assert seen == [True]
    assert not dev_credentials.exists(server)


def test_a_task_does_not_run_with_a_configuration_that_does_not_open(server: Path) -> None:
    """It says why, and the function is never called."""
    (server.parent / ".consola" / "config.age").write_bytes(b"roto")
    ran: list[bool] = []

    def task(ctx: TaskContext) -> None:
        del ctx
        ran.append(True)

    ok, said = _run(server, task)
    assert not ok
    assert not ran
    assert "está dañado" in said[0]


def test_the_button_makes_it_deletes_it_and_keeps_the_mode(server: Path) -> None:
    """What each action says is what it did."""
    said: list[str] = []
    ctx = TaskContext(
        "dev_credentials",
        project=Project("repo", str(server.parent), "blue"),
        config=_config(server),
        log_sink=lambda text, _level: said.append(text),
    )
    credentials.manage_credentials(ctx, "create")
    assert dev_credentials.exists(server)
    release = dev_credentials.hold(server, ctx.config)
    credentials.manage_credentials(ctx, "drop")
    assert "se borra cuando termine la última" in said[-1]
    release()
    credentials.manage_credentials(ctx, "drop")
    assert said[-1].startswith("No está ")
    credentials.manage_credentials(ctx, "configure", dev_credentials.MANUAL)
    assert dev_credentials.mode() == dev_credentials.MANUAL


def test_new_secrets_are_kept_even_if_the_folder_cannot_follow(server: Path) -> None:
    """Loading them on the VPS goes on: the values are saved."""
    root = server.parent
    dev_credentials.create(server, _config(server))
    _save(root, VALUES | {"DATABASE_URL": ""})
    said: list[str] = []
    ctx = TaskContext(
        "load_credentials",
        project=Project("repo", str(root), "blue"),
        config=_config(server),
        log_sink=lambda text, _level: said.append(text),
    )
    vps_setup._keep(ctx, {"HEALTH_TOKEN": "dos"})
    assert envfile.load_config(str(root))["HEALTH_TOKEN"] == "dos"
    assert "quedan como estaban" in said[0]
    _save(root, VALUES)
    vps_setup._keep(ctx, {"HEALTH_TOKEN": "tres"})
    assert _token(server) == "tres"
