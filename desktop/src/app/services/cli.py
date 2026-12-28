"""`consola find` and `consola run`: the actions with no window.

For an AI that works in a repo (ADR-0151): it finds the action that does
what it was asked, runs it, and reads its result and not its whole log,
which stays in a file. What destroys something, or asks something, is
only run in Consola's window.
"""

from __future__ import annotations

import argparse
import signal
import sys
import unicodedata
from collections.abc import Sequence
from dataclasses import replace
from pathlib import Path
from typing import Any, cast

from PySide6.QtCore import QCoreApplication, QEventLoop, QTimer
from PySide6.QtGui import QGuiApplication

from app.services import command_docs, palettes, params_store, project_store, protection
from app.services.axes_loader import AxesLoader
from app.services.catalog import applicable_ids, box_check, for_project
from app.services.context import Level
from app.services.errors import TaskError
from app.services.host import HOST
from app.services.projects import Project
from app.services.registry import AxisDef, Capability, registry
from app.services.request import Given, answered, payload
from app.services.startup import prepare
from app.services.task_runner import TaskRunner

DONE, FAILED, REFUSED = 0, 1, 2
# Up to this many lines the log is the answer; a longer one stays in its
# file, and only what it warned of and its end are said.
SHORT = 40
TAIL = 15
# How many actions a search says with their parameters.
FOUND = 5
# How many values of a parameter a search says.
VALUES = 12
_TOLD = (Level.OK, Level.WARN, Level.ERROR)


def main(argv: Sequence[str] | None = None) -> int:
    """Run the command line and return its exit code."""
    parser = argparse.ArgumentParser(prog="consola", description=__doc__)
    commands = parser.add_subparsers(dest="command", required=True)
    find = commands.add_parser("find", help="say which actions do that, and their parameters")
    find.add_argument("text", nargs="+", help="what it has to do, or the id of an action")
    run = commands.add_parser("run", help="run an action and say its result")
    run.add_argument("action", help="its id, as find says")
    run.add_argument("parameters", nargs="*", metavar="name=value")
    run.add_argument("--dry-run", action="store_true", help="only say what it would do")
    for command in (find, run):
        command.add_argument("--repo", type=Path, default=Path.cwd(), help="its folder")
    args = parser.parse_args(argv)
    # What Windows gives to a pipe is not UTF-8.
    for stream in (sys.stdout, sys.stderr):
        cast(Any, stream).reconfigure(encoding="utf-8")
    # In the argument and not the environment, which what it runs would
    # inherit: the app of a repo would open with no window.
    app = QGuiApplication(["consola", "-platform", "offscreen"])
    prepare(app)
    root = repo_of(args.repo)
    try:
        if args.command == "find":
            _say(found(" ".join(args.text), root))
            return DONE
        return launch(args.action, args.parameters, root, dry_run=args.dry_run)
    except TaskError as exc:
        _say(str(exc))
        return REFUSED


def _say(text: str) -> None:
    sys.stdout.write(f"{text}\n")
    sys.stdout.flush()


def repo_of(folder: Path) -> str | None:
    """Return the root of the repo the folder is in, or None."""
    folder = folder.resolve()
    for each in (folder, *folder.parents):
        if (each / ".git").exists():
            return project_store.display_path(str(each))
    return None


# --- find ---


def _plain(text: str) -> str:
    """Return the text in lower case and with no accents."""
    split = unicodedata.normalize("NFD", text.casefold())
    return "".join(c for c in split if not unicodedata.combining(c))


def matches(text: str, root: str | None) -> list[Capability]:
    """Return the actions that match, the best first.

    All with every word; with none, those with the most of them.
    """
    words = [w.rstrip("s") for w in _plain(text).split() if len(w) > 2]
    applicable = applicable_ids(root)
    scores: list[tuple[int, int, Capability]] = []
    for capability in registry.get_all():
        if capability.id not in applicable or capability.hidden:
            continue
        name = _plain(f"{capability.id} {capability.name}")
        doc = command_docs.get(capability.id)
        rest = _plain(f"{capability.group} {capability.description} {doc.details if doc else ''}")
        hits = [3 if w in name else 1 if w in rest else 0 for w in words]
        if any(hits):
            scores.append((sum(1 for hit in hits if hit), sum(hits), capability))
    scores.sort(key=lambda score: score[:2], reverse=True)
    best = scores[0][0] if scores else 0
    return [capability for count, _, capability in scores if count == best]


def found(text: str, root: str | None) -> str:
    """Return what `find` says: the actions and what each receives.

    The id of one says it alone, with the values its lists have now.
    """
    exact = registry.get_capability(text.strip())
    if exact is not None:
        return describe(asked(exact, _root_of(exact, root)), whole=True)
    some = matches(text, root)
    if not some:
        return QCoreApplication.translate("cli", "Ninguna acción hace eso.")
    lines = [describe(for_project(c, _root_of(c, root))) for c in some[:FOUND]]
    if len(some) > FOUND:
        others = ", ".join(c.id for c in some[FOUND:])
        lines.append(QCoreApplication.translate("cli", "También: {0}").format(others))
    return "\n".join(lines)


def describe(capability: Capability, *, whole: bool = False) -> str:
    """Return an action and its parameters, one per line."""
    lines = [f"{capability.id} · {capability.name}: {capability.description}"]
    why = only_in_window(capability)
    if why:
        lines.append(f"  {why}")
        if not capability.dry_run:
            return "\n".join(lines)
    lines += [f"  {_parameter(axis, whole=whole)}" for axis in capability.axes]
    lines += [
        f"  {step.id}=true|false · {step.label} [{str(step.default).lower()}]"
        for step in capability.steps
        if step.optional
    ]
    if capability.dry_run:
        lines.append("  --dry-run")
    return "\n".join(lines)


def _parameter(axis: AxisDef, *, whole: bool) -> str:
    """Return `name=values · label [default]`."""
    if axis.is_box:
        default = str(axis.default == axis.truthy).lower()
        return f"{axis.name}=true|false · {axis.text_of(axis.truthy)} [{default}]"
    if axis.expand == "field":
        default = axis.values[0] if axis.values else ""
        return f"{axis.name}=… · {axis.display} [{default}]"
    values = axis.values if whole else axis.values[:VALUES]
    # A label only where the value does not say it: a run's id.
    texts = [f"{v} ({axis.text_of(v)})" if whole and axis.text_of(v) != v else v for v in values]
    if len(axis.values) > len(values):
        texts.append("…")
    if axis.query_error:
        texts = [axis.query_error]
    elif axis.is_queried and not whole:
        texts = [QCoreApplication.translate("cli", "se consultan con find y el id")]
    elif not texts:
        texts = [QCoreApplication.translate("cli", "(ninguno)")]
    several = axis.is_multi or axis.expand == "fields"
    name = f"{axis.name}.<valor>" if axis.expand == "fields" else axis.name
    # A long list has no default here, and one not asked, none yet.
    default = ""
    if axis.expand not in ("pick", "fields") and (whole or not axis.is_queried):
        start = [v for v in axis.values if axis.starts_checked(v)] if several else [axis.initial]
        default = f" [{','.join(start)}]" if any(start) else ""
    return f"{name}={(', ' if several else ' | ').join(texts)} · {axis.display}{default}"


# --- run ---


def only_in_window(capability: Capability, *, dry_run: bool = False) -> str:
    """Return why an action is only run in the window, or empty."""
    if capability.kind == "destructive" and not dry_run:
        return QCoreApplication.translate(
            "cli", "Borra o reemplaza algo: se corre solo en la ventana de Consola."
        )
    if capability.concurrent or capability.view in ("db", "journal", "conventions", "compliance"):
        return QCoreApplication.translate(
            "cli", "Se ve en sus propias pestañas: se corre solo en la ventana de Consola."
        )
    return ""


def _root_of(capability: Capability, root: str | None) -> str | None:
    return None if capability.is_machine_wide else root


def asked(capability: Capability, root: str | None) -> Capability:
    """Return the action of this repo, with its lists asked."""
    capability = for_project(capability, root)
    if not any(axis.is_queried for axis in capability.axes):
        return capability
    resolved: dict[str, Any] = {}
    loop = QEventLoop()
    loader = AxesLoader(
        replace(capability, live_state="", preview=""), params_store.task_config(root), root or ""
    )
    loader.ready.connect(resolved.update)
    loader.finished.connect(loop.quit)
    loader.start()
    loop.exec()
    loader.wait()
    return answered(capability, resolved)


def _given(parameters: Sequence[str]) -> Given:
    """Return the values of each `name=value`; one may repeat."""
    values: dict[str, list[str]] = {}
    for parameter in parameters:
        name, equals, value = parameter.partition("=")
        if not equals:
            raise TaskError(
                QCoreApplication.translate("cli", "«{0}» no es nombre=valor.").format(parameter)
            )
        values.setdefault(name.strip(), []).append(value)
    return values


def launch(action: str, parameters: Sequence[str], root: str | None, *, dry_run: bool) -> int:
    """Run an action, say its result and return the exit code."""
    declared = registry.get_capability(action)
    if declared is None:
        raise TaskError(
            QCoreApplication.translate("cli", "No hay ninguna acción {0}. {1}").format(
                action, found(action.replace("_", " "), root)
            )
        )
    root = _root_of(declared, root)
    why = only_in_window(declared, dry_run=dry_run and declared.dry_run)
    if why:
        raise TaskError(why)
    if dry_run and not declared.dry_run:
        raise TaskError(QCoreApplication.translate("cli", "Esta acción no tiene simulacro."))
    if root is None and not declared.is_machine_wide:
        raise TaskError(QCoreApplication.translate("cli", "Falta el repo: --repo <carpeta>."))
    if declared.id not in applicable_ids(root):
        raise TaskError(QCoreApplication.translate("cli", "Esta acción no aplica a este repo."))
    capability = asked(declared, root)
    config = params_store.task_config(root)
    chosen = payload(capability, _given(parameters), config=config, root=root)
    chosen["dry_run"] = dry_run
    if root is not None:
        state = params_store.load_protection(root)
        decision, _ = protection.decide(state, declared.id, chosen)
        if decision != protection.Decision.ALLOW:
            raise TaskError(only_in_window(replace(declared, kind="destructive")))
    if declared.fanout and len(chosen["variants"].get(declared.fanout, [])) != 1:
        raise TaskError(
            QCoreApplication.translate("cli", "{0} lleva un solo valor.").format(declared.fanout)
        )
    kwargs = capability.kwargs_from(chosen)
    for axis in capability.axes:
        if axis.enabled_if and kwargs.get(axis.name):
            reason = box_check(axis.enabled_if, kwargs, config=config, root=root)
            if reason:
                raise TaskError(f"{axis.name}: {reason}")
    return _Run(declared, project_of(root), kwargs).result()


def project_of(root: str | None) -> Project | None:
    """Return the repo as Consola has it, or as it would add it."""
    if root is None:
        return None
    key = project_store.identity(root)
    for project in project_store.load():
        if project_store.identity(project.path) == key:
            return project
    return Project(Path(root).name, root, next(iter(palettes.THEMES)))


class _Run:
    """One run: its thread, its log and what is said of it."""

    def __init__(
        self, capability: Capability, project: Project | None, kwargs: dict[str, Any]
    ) -> None:
        assert capability.func is not None
        self.capability = capability
        self.lines: list[tuple[str, str]] = []
        self.ok = False
        self.path = HOST.data_dir() / "runs" / f"{capability.id}.log"
        # One that serves does not end: what it says, it says at once.
        self.live = capability.kind == "live"
        self.runner = TaskRunner(capability.id, project, capability.func, kwargs)
        self.runner.logged.connect(self._on_log)
        self.runner.noted.connect(self._on_note)
        self.runner.ask_requested.connect(self._on_ask)
        self.runner.finished_ok.connect(self._on_done)

    def result(self) -> int:
        """Run it, and return the exit code."""
        self.path.parent.mkdir(parents=True, exist_ok=True)
        loop = QEventLoop()
        self.runner.finished.connect(loop.quit)
        # Python sees a Ctrl+C only between two of its lines, and the
        # loop runs none: the timer gives it one.
        previous = signal.signal(signal.SIGINT, lambda *_: self.runner.cancel())
        timer = QTimer()
        timer.timeout.connect(lambda: None)
        timer.start(200)
        with self.path.open("w", encoding="utf-8") as self.file:
            self.runner.start()
            loop.exec()
            self.runner.wait()
        timer.stop()
        signal.signal(signal.SIGINT, previous)
        _say("\n".join(self.summary()))
        return DONE if self.ok else FAILED

    def summary(self) -> list[str]:
        """Return the whole log if short, or what matters of it."""
        texts = [text for _, text in self.lines]
        said: list[str] = []
        if self.live:
            pass
        elif len(texts) <= SHORT:
            said = texts
        else:
            told = [text for level, text in self.lines[:-TAIL] if level in _TOLD]
            said = [*dict.fromkeys(told[-SHORT:]), "…", *texts[-TAIL:]]
        if self.capability.writes_config:
            said.append(
                QCoreApplication.translate(
                    "cli",
                    "Pudo cambiar config.env: con Consola abierta, su formulario tiene lo "
                    "anterior hasta reiniciarla.",
                )
            )
        end = (
            QCoreApplication.translate("cli", "Hecho. Registro: {0}")
            if self.ok
            else QCoreApplication.translate("cli", "Terminó con errores. Registro: {0}")
        )
        return [*said, end.format(self.path)]

    def _on_log(self, text: str, level: str) -> None:
        self.lines.append((level, text))
        self.file.write(f"{text}\n")
        if self.live:
            self.file.flush()
            if level in _TOLD:
                _say(text)

    def _on_note(self, text: str) -> None:
        self._on_log(text, Level.OK)

    def _on_ask(self, question: str, shape: str, danger: bool, expect: str) -> None:
        """Stop: only a person answers, in the window."""
        del shape, danger, expect
        self._on_log(
            QCoreApplication.translate(
                "cli", "La acción pregunta «{0}»: se corre en la ventana de Consola."
            ).format(question),
            Level.ERROR,
        )
        self.runner.cancel()

    def _on_done(self, ok: bool) -> None:
        self.ok = ok


if __name__ == "__main__":
    sys.exit(main())
