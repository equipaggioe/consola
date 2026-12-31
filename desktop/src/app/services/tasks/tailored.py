"""Build group: the executable made to measure.

The repo's CI builds it with the functions chosen (`services/tailor.py`,
17_builds_y_artefactos.md): this machine fires the workflow, follows it
and downloads what it leaves. It also reads which functions one has,
from its code.
"""

from __future__ import annotations

import json
import shutil
import tempfile
from collections.abc import Sequence
from pathlib import Path

from PySide6.QtCore import QCoreApplication

from app.services import process, tailor
from app.services.context import Level, TaskContext
from app.services.errors import TaskError
from app.services.registry import registry
from app.services.tasks.vps_release import _APPEARS, _gh, _repo, follow_run


def build_tailored(
    ctx: TaskContext,
    version: str = "",
    system: str = "",
    functions: Sequence[str] = (),
    texts: dict[str, str] | None = None,
    name: str = "",
    folder: str = "",
) -> None:
    """Build an executable with `functions` and `texts`; download it.

    The options are those of the catalog of `version`, which is what the
    build checks them against.
    """
    if not version:
        raise TaskError(QCoreApplication.translate("tailored", "Falta elegir la versión."))
    root = ctx.root
    piece = tailor.piece(root)
    texts = texts or {}
    chosen = set(functions)
    drawn = tailor.catalog(root)
    built = tailor.catalog_at(root, piece, version)
    options = tailor.options(built, system, set(drawn), chosen, texts)
    for key in not_offered(drawn, built, system, chosen, texts):
        ctx.warn(
            QCoreApplication.translate(
                "tailored", "«{0}» no se elige en {1} de {2}: no cambia este ejecutable."
            ).format(
                drawn[key].get("name") or key, tailor.SYSTEM_LABELS.get(system, system), version
            )
        )

    repo, _ = _repo(root)
    workflow = f"{piece}-build.yml"
    gh = _gh()
    before = _runs(ctx, gh, repo, workflow)
    argv = [
        *gh,
        "workflow",
        "run",
        workflow,
        "--repo",
        repo,
        "-f",
        f"ref={version}",
        "-f",
        f"system={system}",
        "-f",
        f"options={tailor.dumps(options)}",
    ]
    ctx.log(process.format_argv(argv), Level.CMD)
    ctx.capture(argv, timeout=60.0)
    run = _new_run(ctx, gh, repo, workflow, before)
    conclusion = follow_run(ctx, gh, repo, run, workflow)
    if conclusion != "success":
        raise TaskError(
            QCoreApplication.translate(
                "tailored", "{0} terminó en {1}: no hay ejecutable."
            ).format(workflow, conclusion)
        )
    target = Path(folder) / (name or tailor.default_name(root, system))
    _download(ctx, gh, repo, run, f"{piece}-{system}", target)
    ctx.ok(QCoreApplication.translate("tailored", "Ejecutable en {0}").format(target))
    ctx.info(
        QCoreApplication.translate("tailored", "«Acerca de» muestra el código {0}.").format(
            tailor.code(built, options)
        )
    )


def read_tailored(ctx: TaskContext, version: str = "", code: str = "") -> None:
    """Say which functions an executable has, from its «Acerca de».

    The numbers are those of the catalog of `version`, which built it.
    """
    if not version:
        raise TaskError(QCoreApplication.translate("tailored", "Falta elegir la versión."))
    root = ctx.root
    functions = tailor.catalog_at(root, tailor.piece(root), version)
    absent = tailor.left_out(functions, code)
    boxes, names = tailor.kind_of(functions, tailor.CHECKBOX)
    none = QCoreApplication.translate("tailored", "ninguna")
    ctx.ok(
        QCoreApplication.translate("tailored", "{0} con el código {1} lleva: {2}").format(
            version, code.strip(), ", ".join(names[k] for k in boxes if k not in absent) or none
        )
    )
    ctx.info(
        QCoreApplication.translate("tailored", "No lleva: {0}").format(
            ", ".join(names[k] for k in absent) or none
        )
    )
    _, texts = tailor.kind_of(functions, tailor.TEXT)
    if texts:
        ctx.info(
            QCoreApplication.translate("tailored", "El código no dice el valor de: {0}").format(
                ", ".join(texts.values())
            )
        )


def not_offered(
    drawn: tailor.Catalog,
    built: tailor.Catalog,
    system: str,
    chosen: set[str],
    texts: dict[str, str],
) -> list[str]:
    """Return what the panel chose and the version does not take.

    A function unchecked, or a text written, that the catalog on disk
    offers on that system and the catalog of the version does not. One
    the catalog on disk does not offer there, the panel turns off
    (`catalog.queried_needs`), and it says nothing.
    """
    offered = set(tailor.offered(built, system))
    drawn_here = set(tailor.offered(drawn, system))
    boxes, _ = tailor.kind_of(drawn, tailor.CHECKBOX)
    asked = [key for key in boxes if key not in chosen]
    asked += [key for key, text in texts.items() if key in drawn and text.strip()]
    return [key for key in asked if key in drawn_here and key not in offered]


def _runs(ctx: TaskContext, gh: list[str], repo: str, workflow: str) -> set[str]:
    """Return the ids of the last runs of the workflow fired by hand."""
    listed = json.loads(
        ctx.capture(
            [
                *gh,
                "run",
                "list",
                "--repo",
                repo,
                "--workflow",
                workflow,
                "--event",
                "workflow_dispatch",
                "--limit",
                "20",
                "--json",
                "databaseId",
            ],
            timeout=30.0,
        )
    )
    return {str(run["databaseId"]) for run in listed}


def _new_run(ctx: TaskContext, gh: list[str], repo: str, workflow: str, before: set[str]) -> str:
    """Return the run that was not there before firing the workflow.

    GitHub creates it a few seconds later.
    """
    for _ in range(_APPEARS):
        new = _runs(ctx, gh, repo, workflow) - before
        if new:
            return max(new, key=int)
        ctx.wait_cancelled(5)
        ctx.raise_if_cancelled()
    raise TaskError(
        QCoreApplication.translate("tailored", "GitHub no creó la corrida de {0}.").format(
            workflow
        )
    )


def _download(
    ctx: TaskContext, gh: list[str], repo: str, run: str, artifact: str, target: Path
) -> None:
    """Download the artifact's only file and leave it as `target`."""
    with tempfile.TemporaryDirectory() as folder:
        ctx.run([*gh, "run", "download", run, "--repo", repo, "-n", artifact, "-D", folder])
        found = [p for p in Path(folder).rglob("*") if p.is_file()]
        if len(found) != 1:
            raise TaskError(
                QCoreApplication.translate(
                    "tailored", "El artefacto {0} trae {1} archivos, no uno."
                ).format(artifact, len(found))
            )
        target.parent.mkdir(parents=True, exist_ok=True)
        if target.exists():
            ctx.warn(QCoreApplication.translate("tailored", "Reemplaza {0}.").format(target))
        shutil.copyfile(found[0], target)


def bind_all() -> None:
    """Register the group's functions in the catalog."""
    registry.bind("build_tailored", build_tailored)
    registry.bind("read_tailored", read_tailored)
