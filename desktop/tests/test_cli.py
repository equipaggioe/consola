"""`consola find` and `consola run`, with no window."""

from collections.abc import Callable, Iterator, Sequence
from pathlib import Path

import pytest
from PySide6.QtCore import QSettings
from pytestqt.qtbot import QtBot

from app.services import cli, params_store
from app.services.catalog import load_catalog
from app.services.context import TaskContext
from app.services.errors import TaskError
from app.services.registry import AxisDef, Capability, registry


@pytest.fixture
def repo(tmp_path: Path, monkeypatch: pytest.MonkeyPatch, qtbot: QtBot) -> Iterator[str]:
    """Return an empty repo, with the catalog and the data apart."""
    del qtbot
    QSettings.setDefaultFormat(QSettings.Format.IniFormat)
    QSettings.setPath(QSettings.Format.IniFormat, QSettings.Scope.UserScope, str(tmp_path))
    load_catalog()

    def data_dir(host: object) -> Path:
        del host
        return tmp_path / "data"

    monkeypatch.setattr(type(cli.HOST), "data_dir", data_dir)
    (tmp_path / "demo" / ".git").mkdir(parents=True)
    yield (tmp_path / "demo").as_posix()
    registry._capabilities.pop("probe", None)
    params_store.flush()


def register(
    func: Callable[..., None],
    *,
    kind: str = "once",
    axes: Sequence[AxisDef] = (),
    dry_run: bool = False,
) -> None:
    """Register an action of the test."""
    registry.register(
        Capability("probe", "Probar algo", "Runners", kind, axes=list(axes), dry_run=dry_run)
    )
    registry.bind("probe", func)


def test_find_says_only_what_matches(repo: str) -> None:
    """With no accents nor plurals; an id says that one alone."""
    text = cli.found("Túneles postgres", repo)
    assert text.startswith("ssh_tunnel · ")
    assert "backend" not in text
    assert cli.found("runners_status", repo).count("\n") == 0
    assert cli.found("zzzz", repo) == "Ninguna acción hace eso."


def test_find_says_each_parameter(repo: str) -> None:
    """Its values, its label and its default."""

    def func(ctx: TaskContext, **_: object) -> None:
        del ctx

    register(func, axes=[AxisDef("mode", ["a", "b"], "buttons", label="Modo", default="b")])
    assert cli.found("probe", repo).splitlines()[1] == "  mode=a | b · Modo [b]"


def test_a_folder_inside_the_repo_is_of_the_repo(repo: str, tmp_path: Path) -> None:
    """And one out of any repo has none."""
    inside = Path(repo) / "server" / "src"
    inside.mkdir(parents=True)
    assert cli.repo_of(inside) == cli.repo_of(Path(repo))
    assert cli.repo_of(tmp_path) is None


def test_run_says_a_short_log_whole(repo: str, capsys: pytest.CaptureFixture[str]) -> None:
    """And the function gets what was given."""

    def func(ctx: TaskContext, mode: str) -> None:
        ctx.info(f"{ctx.project_name} {mode}")

    register(func, axes=[AxisDef("mode", ["a", "b"], "buttons")])
    assert cli.launch("probe", ["mode=b"], repo, dry_run=False) == cli.DONE
    out = capsys.readouterr().out.splitlines()
    assert out[0] == "demo b"
    assert out[1].startswith("Hecho. Registro: ")


def test_run_says_what_matters_of_a_long_log(
    repo: str, tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    """Its warnings and its end; the file has it whole."""

    def func(ctx: TaskContext) -> None:
        ctx.warn("cuidado")
        for number in range(200):
            ctx.info(f"línea {number}")
        raise TaskError("no se pudo")

    register(func)
    assert cli.launch("probe", [], repo, dry_run=False) == cli.FAILED
    out = capsys.readouterr().out.splitlines()
    assert out[:2] == ["cuidado", "…"]
    assert out[-2:-1] == ["no se pudo"]
    assert len(out) < 25
    whole = (tmp_path / "data" / "runs" / "probe.log").read_text(encoding="utf-8")
    assert len(whole.splitlines()) == 202


def test_a_question_stops_it(repo: str, capsys: pytest.CaptureFixture[str]) -> None:
    """Only a person answers it."""
    done: list[bool] = []

    def func(ctx: TaskContext) -> None:
        done.append(ctx.confirm("¿Borrar todo?"))

    register(func)
    assert cli.launch("probe", [], repo, dry_run=False) == cli.FAILED
    assert done == []
    assert "«¿Borrar todo?»" in capsys.readouterr().out


def test_what_destroys_only_runs_dry(repo: str, capsys: pytest.CaptureFixture[str]) -> None:
    """The window is where one sees in which repo."""
    asked: list[bool] = []

    def func(ctx: TaskContext, dry_run: bool) -> None:
        del ctx
        asked.append(dry_run)

    register(func, kind="destructive", dry_run=True)
    with pytest.raises(TaskError, match="solo en la ventana"):
        cli.launch("probe", [], repo, dry_run=False)
    assert cli.launch("probe", [], repo, dry_run=True) == cli.DONE
    assert asked == [True]
    assert "--dry-run" in cli.found("probe", repo)
    capsys.readouterr()
    for name in ("clean_vps", "restore_db", "git_force_push", "explore_db"):
        with pytest.raises(TaskError, match="solo en la ventana"):
            cli.launch(name, [], repo, dry_run=False)


def test_an_unknown_action_says_the_close_ones(repo: str) -> None:
    """So the next call has the id right."""
    with pytest.raises(TaskError, match="runners_status"):
        cli.launch("runner_status", [], repo, dry_run=False)
