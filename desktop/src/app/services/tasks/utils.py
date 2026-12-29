"""Utils group.

What crosses everything: clean artifacts, update DNS, check the repo
against canone and sync common files between repos.
All destructive tasks here share one pattern: first the
exact list of what will happen, and only then the
deletion (ADR-0018).
"""

from __future__ import annotations

import os
from collections import Counter
from concurrent.futures import ThreadPoolExecutor, as_completed
from pathlib import Path
from typing import Any

from pydantic import ValidationError
from PySide6.QtCore import QCoreApplication, QLocale

from app.api import cloudflare, ip
from app.services import (
    canone,
    compliance,
    conventions,
    files,
    readings,
    toolchain,
)
from app.services.context import TaskContext
from app.services.errors import TaskError
from app.services.registry import registry

# Light artifact families: they are walked and listed file by file. Each
# key is what `find_artifacts(families=...)` understands and also the
# catalog axis's value; what reads on the checkbox ('Gradle/Android')
# goes in `labels`.
FAMILIES: dict[str, dict[str, tuple[str, ...]]] = {
    "python": {"dirs": ("__pycache__",), "suffixes": (".pyc", ".pyo")},
    "gradle": {"dirs": (".gradle", ".kotlin", ".cxx")},
    "flutter": {"files": (".flutter-plugins", ".flutter-plugins-dependencies", ".packages")},
    "crash": {"files": ("CMakeOutput.log",), "prefixes": ("hs_err_pid", "replay_pid")},
}

# Heavy folders: not listed inside, they list as a unit and delete
# whole. Off by default (ADR-0018: what is expensive is asked for
# explicitly). Several names per key because node_modules does not
# change, but «venv» and «build» do.
HEAVY_DIRS: dict[str, tuple[str, ...]] = {
    "node_modules": ("node_modules",),
    "venv": (".venv", "venv"),
    "build": ("build", "dist"),
    "dart_tool": (".dart_tool",),
}

# Never entered, whatever was asked: they are not artifacts but version
# control itself and Consola's config.
ALWAYS_SKIP_DIRS = {".git", ".consola"}

COMMON_PATHS = (
    "server/alembic/env.py",
    "server/alembic/script.py.mako",
    "server/app/models/base.py",
    "server/app/schemas/base.py",
    "server/alembic.ini",
    ".gitignore",
)


# --- cleaning ---


def find_artifacts(
    ctx: TaskContext, families: list[str] | None = None, heavy: list[str] | None = None
) -> list[Path]:
    """List the repo's deletable artifacts, touching nothing.

    A read-only atomic capability: it is the dry run that feeds the
    destructive button, and it alone tells how much space can be
    recovered.

    `families` filters which light cache types list (by default all:
    `FAMILIES`). `heavy` are heavy folders (`node_modules`, `.venv`,
    `build`, `dist`, `.dart_tool`) that list whole, not inside; by
    default none, to not offer an expensive deletion unasked.
    """
    active_families = set(FAMILIES) if families is None else set(families)
    active_heavy_dirnames = {name for key in (heavy or ()) for name in HEAVY_DIRS.get(key, ())}
    # Heavy folders not asked for stay unwalked: entering node_modules
    # or .venv only to list nothing inside would be wasted work.
    skip_unrequested = {
        name for names in HEAVY_DIRS.values() for name in names
    } - active_heavy_dirnames

    found: list[Path] = []
    for current, subdirs, file_names in os.walk(ctx.root):
        base = Path(current)
        keep_subdirs = []
        for filename in subdirs:
            if filename in ALWAYS_SKIP_DIRS or filename in skip_unrequested:
                continue
            if filename in active_heavy_dirnames:
                found.append(base / filename)
                # it deletes whole: no need to go down and look
                continue
            if ("gradle" in active_families and filename in FAMILIES["gradle"]["dirs"]) or (
                "python" in active_families and filename in FAMILIES["python"]["dirs"]
            ):
                found.append(base / filename)
                continue
            keep_subdirs.append(filename)
        subdirs[:] = keep_subdirs

        for filename in file_names:
            if "flutter" in active_families and filename in FAMILIES["flutter"]["files"]:
                found.append(base / filename)
            elif "crash" in active_families and (
                filename in FAMILIES["crash"]["files"]
                or filename.startswith(FAMILIES["crash"]["prefixes"])
            ):
                found.append(base / filename)
            elif "python" in active_families and filename.endswith(FAMILIES["python"]["suffixes"]):
                found.append(base / filename)
    return found


def clean_artifacts(
    ctx: TaskContext,
    dry_run: bool = False,
    families: list[str] | None = None,
    heavy: list[str] | None = None,
) -> list[Path]:
    """Delete the listed artifacts. On a dry run it only shows them."""
    found = find_artifacts(ctx, families, heavy)
    if not found:
        ctx.ok(QCoreApplication.translate("utils", "No hay artefactos para limpiar."))
        return []

    total = sum(files.size_of(p) for p in found)
    for path in found[:40]:
        ctx.info(f"  {path.relative_to(ctx.root)}")
    if len(found) > 40:
        ctx.info(QCoreApplication.translate("utils", "  ... y {0} mas").format(len(found) - 40))
    ctx.warn(
        QCoreApplication.translate("utils", "{0} elemento(s), {1}.").format(
            len(found), files.human_size(total, QLocale())
        )
    )

    if dry_run:
        ctx.info(QCoreApplication.translate("utils", "Simulacro: no se borro nada."))
        return found

    for path in found:
        files.remove(path)
    ctx.ok(
        QCoreApplication.translate("utils", "Liberados {0}.").format(
            files.human_size(total, QLocale())
        )
    )
    return found


# --- sync between repos ---


def verify_canone(ctx: TaskContext) -> None:
    """Run canone's `verificar.py` on the repo, which only reads it.

    It ends with 1 both when it finds something and when it breaks: the
    log has which. Without `--variables`, which CI passes, it does not
    look at the repo's variables on GitHub.
    """
    program = canone.script(ctx.config, "verificar.py")
    ctx.attach(compliance.read(program.parent.parent, ctx.root))
    code = ctx.run([*toolchain.python_cmd(), str(program), "--repo", str(ctx.root)], check=False)
    if code != 0:
        raise TaskError(
            QCoreApplication.translate(
                "utils", "verificar.py termino con codigo {0}: el motivo esta arriba."
            ).format(code)
        )
    ctx.ok(QCoreApplication.translate("utils", "El repo cumple con canone."))


def verify_repos(ctx: TaskContext) -> None:
    """Ask canone for every open repo, and open the map (ADR-0161)."""
    root = canone.script(ctx.config, "verificar.py").parent.parent
    roots = compliance.open_repos(root)
    if not roots:
        raise TaskError(QCoreApplication.translate("utils", "No hay repos abiertos."))
    reports: dict[Path, compliance.Report] = {}
    errors: dict[Path, str] = {}
    with ThreadPoolExecutor(compliance.AT_ONCE) as pool:
        asked = {pool.submit(compliance.read, root, repo): repo for repo in roots}
        for answer in as_completed(asked):
            if ctx.cancelled:
                pool.shutdown(cancel_futures=True)
                ctx.raise_if_cancelled()
            repo = asked[answer]
            try:
                report = reports[repo] = answer.result()
            except (TaskError, OSError) as error:
                errors[repo] = str(error)
                ctx.warn(f"{repo.name}: {error}")
                continue
            missing = report.count(compliance.MISSING)
            if missing:
                ctx.warn(
                    QCoreApplication.translate("utils", "{0}: secciones con faltas: {1}.").format(
                        repo.name, missing
                    )
                )
            else:
                ctx.ok(
                    QCoreApplication.translate("utils", "{0}: cumple en lo comprobado.").format(
                        repo.name
                    )
                )
    ctx.attach(compliance.Answers(root, tuple(roots), reports, errors))
    if errors:
        raise TaskError(
            QCoreApplication.translate("utils", "Repos sin verificar: {0}.").format(
                ", ".join(repo.name for repo in errors)
            )
        )


def read_conventions(ctx: TaskContext) -> None:
    """Open the conventions of canone in their section (ADR-0144)."""
    library = conventions.read(Path(ctx.config.require("CANONE_DIR")))
    marks = readings.compare(library.conventions, readings.load())
    states = Counter(mark.state for mark in marks.values())
    ctx.attach(library)
    ctx.ok(
        QCoreApplication.translate(
            "utils", "{0} convenciones en {1} páginas: {2} sin leer y {3} por releer."
        ).format(
            len(library.conventions),
            len(library.pages),
            states[readings.UNREAD],
            states[readings.CHANGED],
        )
    )


def update_copies(ctx: TaskContext, accounts: bool = False, dry_run: bool = False) -> None:
    """Run canone's `copiar.py`; a dry run only names the files.

    The list of what is copied lives only in canone (its ADR-0242).
    """
    program = canone.script(ctx.config, "copiar.py")
    argv = [*toolchain.python_cmd(), str(program), str(ctx.root)]
    if accounts:
        argv.append("--cuentas")
    if not dry_run:
        argv.append("--aplicar")
    ctx.run(argv)
    if dry_run:
        ctx.info(QCoreApplication.translate("utils", "Simulacro: no se copio nada."))


def compare_common_files(
    ctx: TaskContext, targets: list[str], paths: list[str] | None = None
) -> list[tuple[Path, str, str]]:
    """Compare the repo's shared files against the other repos.

    It returns `(target, path, state)` with state NEW, DIFF or SAME:
    what shows before enabling Apply (ADR-0004).
    """
    rel_paths = list(paths or COMMON_PATHS)
    result: list[tuple[Path, str, str]] = []
    for destination in targets:
        root = Path(destination)
        if not root.is_dir():
            ctx.warn(
                QCoreApplication.translate("utils", "No existe el repo destino: {0}").format(
                    destination
                )
            )
            continue
        for rel in rel_paths:
            source = ctx.path(rel)
            if not source.exists():
                continue
            result.append((root, rel, files.compare(source, root / rel)))
    return result


def sync_common_files(
    ctx: TaskContext,
    targets: list[str] | None = None,
    paths: list[str] | None = None,
    dry_run: bool = False,
) -> list[tuple[Path, str, str]]:
    """Copy the shared files to the other managed repos.

    It no longer includes `scripts/` (ADR-0059).
    """
    if not targets:
        raise TaskError(QCoreApplication.translate("utils", "No hay repos destino seleccionados."))

    differences = [row for row in compare_common_files(ctx, targets, paths) if row[2] != "SAME"]
    if not differences:
        ctx.ok(QCoreApplication.translate("utils", "Todos los repos destino ya estan al dia."))
        return []

    for root, rel, state in differences:
        ctx.info(f"  [{state}] {root.name}/{rel}")

    if dry_run:
        ctx.info(QCoreApplication.translate("utils", "Simulacro: no se copio nada."))
        return differences

    for root, rel, _ in differences:
        files.copy(ctx.path(rel), root / rel)
        ctx.ok(f"{root.name}/{rel}")
    return differences


# --- DNS ---


def detect_public_ip(ctx: TaskContext) -> str:
    """Return this machine's public IP, asking an external service."""
    try:
        address = ip.public()
    except OSError as exc:
        raise TaskError(
            QCoreApplication.translate("utils", "No se pudo detectar la IP publica: {0}").format(
                exc
            )
        ) from exc
    ctx.info(QCoreApplication.translate("utils", "IP publica detectada: {0}").format(address))
    return address


def ask_cloudflare[A: cloudflare.Answer](
    ctx: TaskContext, method: str, path: str, shape: type[A], body: dict[str, Any] | None = None
) -> A:
    """Call Cloudflare with the repo's token, or stop saying why."""
    token = ctx.config.require("CF_API_TOKEN")
    ctx.guard(token)
    try:
        return cloudflare.call(token, method, path, shape, body)
    except cloudflare.RejectedError as exc:
        raise TaskError(
            QCoreApplication.translate("utils", "Cloudflare rechazo la peticion: {0}").format(
                exc.errors
            )
        ) from exc
    except OSError as exc:
        raise TaskError(
            QCoreApplication.translate("utils", "No se pudo hablar con Cloudflare: {0}").format(
                exc
            )
        ) from exc
    except ValidationError as exc:
        raise TaskError(
            QCoreApplication.translate(
                "utils", "Cloudflare respondio algo inesperado: {0}"
            ).format(exc)
        ) from exc


def update_cloudflare(
    ctx: TaskContext, ip_mode: str = "vps", custom_ip: str = "", ttl: int = 1
) -> str:
    """Point the A record of the app's domain to an IP, no proxy.

    The domain is `DOMAIN`, the only host of the app: each web piece
    goes on a path of it (ADR-0262 of canone). It lives in the zone
    `CF_DOMAIN_NAME`, and a missing record is created. Without the
    proxy, Caddy gets the certificate by ACME and the server sees the
    client's IP, which the per-IP limits count (despliegue.md of
    canone). «Otra» with the field empty stops: falling to `VPS_IP`
    would point the record somewhere nobody chose.
    """
    if ip_mode == "detect":
        ip = detect_public_ip(ctx)
    elif ip_mode == "static":
        ip = custom_ip.strip()
        if not ip:
            raise TaskError(
                QCoreApplication.translate(
                    "utils", "Elegiste «Otra» y el campo «Otra IP» está vacío."
                )
            )
    else:
        ip = ctx.config.require("VPS_IP")

    name = ctx.config.require("DOMAIN")
    domain = ctx.config.require("CF_DOMAIN_NAME")
    zones = ask_cloudflare(ctx, "GET", f"/zones?name={domain}", cloudflare.Zones).result
    if not zones:
        raise TaskError(
            QCoreApplication.translate("utils", "Cloudflare no conoce el dominio {0}.").format(
                domain
            )
        )
    _point(ctx, zones[0].id, name, ip, ttl)
    return ip


def _point(ctx: TaskContext, zone: str, name: str, ip: str, ttl: int) -> None:
    """Leave the A record of `name` on `ip`, without proxy."""
    body = {"type": "A", "name": name, "content": ip, "ttl": ttl, "proxied": False}
    records = ask_cloudflare(
        ctx, "GET", f"/zones/{zone}/dns_records?type=A&name={name}", cloudflare.DnsRecords
    ).result
    if not records:
        ask_cloudflare(ctx, "POST", f"/zones/{zone}/dns_records", cloudflare.Answer, body)
        ctx.ok(QCoreApplication.translate("utils", "{0}: creado -> {1}").format(name, ip))
        ctx.note(QCoreApplication.translate("utils", "DNS {0} apuntado a {1}.").format(name, ip))
        return
    current = records[0]
    if current.content == ip and not current.proxied:
        ctx.ok(
            QCoreApplication.translate("utils", "{0} ya apunta a {1}, sin proxy.").format(name, ip)
        )
        return
    ask_cloudflare(ctx, "PUT", f"/zones/{zone}/dns_records/{current.id}", cloudflare.Answer, body)
    ctx.ok(
        QCoreApplication.translate("utils", "{0}: {1} -> {2}, sin proxy").format(
            name, current.content, ip
        )
    )
    ctx.note(QCoreApplication.translate("utils", "DNS {0} apuntado a {1}.").format(name, ip))


def bind_all() -> None:
    """Register the group's functions in the catalog."""
    registry.bind("clean_artifacts", clean_artifacts)
    registry.bind("update_cloudflare", update_cloudflare)
    registry.bind("verify_canone", verify_canone)
    registry.bind("read_conventions", read_conventions)
    registry.bind("verify_repos", verify_repos)
    registry.bind("update_copies", update_copies)
    registry.bind("sync_common_files", sync_common_files)
