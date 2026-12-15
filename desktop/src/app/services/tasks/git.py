"""Git group.

The two forced operations below exist for when someone already decided
that this machine wins against origin, or origin against this machine,
even if the other side has commits the winner does not know. They run
only on this machine: the VPS has no clone of the repo (ADR-0059).

`clone_repo` belongs here for the same reason: it is git against GitHub
and nothing else. It is the only one in the module that does not work on
the open repo.
"""

from __future__ import annotations

import os
from pathlib import Path

from PySide6.QtCore import QCoreApplication

from app.services.context import TaskContext
from app.services.errors import TaskError
from app.services.process import which_any
from app.services.registry import registry


def _git_or_fail() -> None:
    if not which_any(["git", "git.exe"]):
        raise TaskError(QCoreApplication.translate("git", "No se encontro Git en el PATH."))


def _ensure_git(ctx: TaskContext) -> None:
    _git_or_fail()
    if not ctx.path(".git").exists():
        raise TaskError(
            QCoreApplication.translate(
                "git", "La carpeta abierta no es un repositorio git: {0}"
            ).format(ctx.root)
        )


def _current_branch(ctx: TaskContext) -> str:
    branch = ctx.capture(["git", "rev-parse", "--abbrev-ref", "HEAD"])
    if branch == "HEAD":
        raise TaskError(
            QCoreApplication.translate(
                "git", "El repo local esta en HEAD desacoplado: no hay rama que forzar."
            )
        )
    return branch


def _commits(ctx: TaskContext, title: str, span: str) -> None:
    """Show the commits of `span` under `title`, or that none are."""
    found = ctx.capture(["git", "log", "--oneline", span], check=False)
    lines = [line for line in found.splitlines() if line.strip()]
    if not lines:
        ctx.info(QCoreApplication.translate("git", "{0}: ninguno.").format(title))
        return
    ctx.warn(f"{title} ({len(lines)}):")
    for line in lines:
        ctx.info(f"  {line}")


def force_push(ctx: TaskContext, dry_run: bool = False) -> str:
    """Force origin to match this machine's branch.

    `--force` and not `--force-with-lease`: the lease rejects the push
    when origin has commits this machine did not see, which is the case
    this button exists for. In a dry run it shows what origin loses and
    what it gets, and `git push --dry-run` says what it would do.
    """
    _ensure_git(ctx)
    branch = _current_branch(ctx)
    ctx.run(["git", "fetch", "--quiet"], check=False, echo=False)
    if dry_run:
        _commits(
            ctx,
            QCoreApplication.translate("git", "Commits de origin que se pierden"),
            f"HEAD..origin/{branch}",
        )
        _commits(
            ctx,
            QCoreApplication.translate("git", "Commits que se suben"),
            f"origin/{branch}..HEAD",
        )
        ctx.run(["git", "push", "--force", "--dry-run", "origin", branch])
        ctx.info(QCoreApplication.translate("git", "Simulacro: no se empujó nada."))
        return ctx.capture(["git", "rev-parse", "--short", "HEAD"])
    ctx.run(["git", "push", "--force", "origin", branch])
    revision = ctx.capture(["git", "rev-parse", "--short", "HEAD"])
    ctx.ok(
        QCoreApplication.translate(
            "git", "origin/{0} ahora es {1}, igual que esta maquina."
        ).format(branch, revision)
    )
    return revision


def force_reset(ctx: TaskContext, discard_changes: bool = False, dry_run: bool = False) -> str:
    """Force this machine to match origin, discarding its own work.

    It drops the commits origin lacks and whatever is untracked (`git
    clean -fd`). Uncommitted changes stop it, with the file list,
    unless `discard_changes`: then they are discarded. It asks nothing.
    In a dry run it fetches and shows the commits, the changes and the
    untracked files that would go, and touches nothing of the branch.
    """
    _ensure_git(ctx)
    branch = _current_branch(ctx)
    dirty = ctx.capture(["git", "status", "--porcelain"])
    if dry_run:
        ctx.run(["git", "fetch", "origin", branch])
        _commits(
            ctx,
            QCoreApplication.translate("git", "Commits de esta máquina que se pierden"),
            f"origin/{branch}..HEAD",
        )
        changed = [line for line in dirty.splitlines() if line and not line.startswith("??")]
        if changed:
            ctx.warn(
                QCoreApplication.translate("git", "Cambios sin commitear ({0}):").format(
                    len(changed)
                )
            )
            for line in changed:
                ctx.info(f"  {line}")
            if not discard_changes:
                ctx.warn(
                    QCoreApplication.translate(
                        "git",
                        "Sin «Descartar cambios sin commitear», Ejecutar se detiene por ellos.",
                    )
                )
        ctx.run(["git", "clean", "-nd"])
        ctx.info(QCoreApplication.translate("git", "Simulacro: no se descartó nada."))
        return ctx.capture(["git", "rev-parse", "--short", "HEAD"])
    if dirty and not discard_changes:
        raise TaskError(
            QCoreApplication.translate(
                "git",
                "Esta máquina tiene cambios sin commitear:\n{0}\n"
                "Commitéalos, o marca «Descartar cambios sin commitear».",
            ).format(dirty)
        )
    ctx.run(["git", "fetch", "origin", branch])
    ctx.run(["git", "reset", "--hard", f"origin/{branch}"])
    ctx.run(["git", "clean", "-fd"])
    revision = ctx.capture(["git", "rev-parse", "--short", "HEAD"])
    ctx.ok(
        QCoreApplication.translate("git", "{0} ahora es {1}, igual que origin.").format(
            branch, revision
        )
    )
    return revision


def repo_folder_name(url: str) -> str:
    """Return the folder name git would give the clone.

    It follows `git clone` without a target: the URL's last segment
    without `.git`. It works alike for SSH
    (`git@github.com:user/repo.git`) and HTTPS, since both end in
    `/repo.git` or `:user/repo.git`. This machine's separator cuts too:
    git also clones from a local folder, where the last segment comes
    after a backslash.
    """
    clean = url.strip().rstrip("/")
    if clean.endswith(".git"):
        clean = clean[:-4]
    name = clean.rsplit("/", 1)[-1].rsplit(os.sep, 1)[-1].rsplit(":", 1)[-1]
    if not name:
        raise TaskError(
            QCoreApplication.translate(
                "git", "No se entiende que repositorio clonar de: {0}"
            ).format(url)
        )
    return name


def clone_repo(ctx: TaskContext, url: str = "", dest: str = "", branch: str = "") -> Path:
    """Clone a GitHub repository and return the folder it landed in.

    Returning the path is not cosmetic: the window opens it as a tab
    when the capability declares `opens_repo` (`services/registry.py`).
    The task knows nothing of tabs: it says where it left the repo, and
    that is enough.

    It runs from the brand's tab, with no repo open (ADR-0107), so the
    target folder has no repo to come from: it is written. It never
    writes over an existing folder: that would not be cloning but mixing
    two repos.
    """
    if not url.strip():
        raise TaskError(
            QCoreApplication.translate("git", "Falta la URL del repositorio a clonar.")
        )
    _git_or_fail()

    if not dest.strip():
        raise TaskError(QCoreApplication.translate("git", "Falta la carpeta destino."))
    folder = Path(dest.strip()).expanduser()

    destination = folder / repo_folder_name(url)
    if destination.exists():
        raise TaskError(
            QCoreApplication.translate(
                "git", "Ya existe {0}. Elige otra carpeta destino o borra esa."
            ).format(destination)
        )
    folder.mkdir(parents=True, exist_ok=True)

    argv = ["git", "clone"]
    if branch.strip():
        argv += ["--branch", branch.strip()]
    argv += [url.strip(), str(destination)]
    ctx.run(argv, cwd=str(folder))
    revision = ctx.capture(["git", "rev-parse", "--short", "HEAD"], cwd=str(destination))
    ctx.ok(
        QCoreApplication.translate("git", "{0} clonado en {1} ({2}).").format(
            destination.name, destination, revision
        )
    )
    return destination


def bind_all() -> None:
    """Register the group's functions in the catalog."""
    registry.bind("git_force_push", force_push)
    registry.bind("git_force_reset", force_reset)
    registry.bind("clone_repo", clone_repo)
