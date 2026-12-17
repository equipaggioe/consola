"""Read and bump the version of a manifest."""

from __future__ import annotations

import json
import re
from pathlib import Path

from PySide6.QtCore import QCoreApplication

from app.services.errors import TaskError
from app.services.files import read_text, write_text

# The mode has two independent parts: which SemVer component to bump
# (`major`, `minor`, `patch`, `none`) and whether to also increment the
# build number (`+build`). They combine: `patch+build`, `major+build`. A
# bare `build` equals `none+build`: republish the same X.Y.Z with new
# code.
SEMVER_PARTS = ("major", "minor", "patch", "none")
MODES = ("major", "minor", "patch", "build", "none")

# Each manifest keeps the version in its own format; the rest of the
# flow need not know which (ADR-0004: bump_version is one atomic
# capability, not one per project type).
_PUBSPEC = re.compile(r"^(version:\s*)(\S+)\s*$", re.MULTILINE)
_PYPROJECT = re.compile(r'^(version\s*=\s*")([^"]+)(")', re.MULTILINE)
# The first key "version", the package's own: it comes before the
# dependencies, whose versions are values and not keys.
_PACKAGE = re.compile(r'^(\s*"version"\s*:\s*")([^"]+)(")', re.MULTILINE)
_SEMVER = re.compile(r"^(\d+)\.(\d+)(?:\.(\d+))?(?:\+(\d+))?$")

MANIFEST_NAMES = ("pubspec.yaml", "package.json", "pyproject.toml")

# An app of Android keeps its version in versionName and its build
# number in versionCode; one of Flutter takes both from its pubspec.yaml
# and writes no literal there. A Flet app keeps its build number in
# [tool.flet].build_number (ADR-0170 of canone).
_GRADLE_NAME = re.compile(r'^(\s*versionName\s*=\s*")([^"]+)(")', re.MULTILINE)
_GRADLE_CODE = re.compile(r"^(\s*versionCode\s*=\s*)(\d+)", re.MULTILINE)
_PUBSPEC_BUILD = re.compile(r"^(version:\s*[^\s+]+\+)(\d+)", re.MULTILINE)
_FLET_BUILD = re.compile(r"^(build_number\s*=\s*)(\d+)", re.MULTILINE)

# despliegue.md of canone, «Versiones»: the folders that are not
# pieces. packages/ is out: a canonical package is copied unedited.
_NOT_PIECES = frozenset({"brand", "docs", "packages", "scripts"})


def _parse_mode(mode: str) -> tuple[str, bool]:
    """`'patch+build'` -> `('patch', True)`.

    `'build'` -> `('none', True)`.
    """
    pieces = [p for p in (mode or "patch").strip().lower().split("+") if p]
    if not pieces:
        pieces = ["patch"]
    base = pieces[0]
    con_build = base == "build" or "build" in pieces[1:]
    if base == "build":
        base = "none"
    if base not in SEMVER_PARTS or any(p not in ("build",) for p in pieces[1:]):
        raise TaskError(
            QCoreApplication.translate(
                "versioning",
                'Modo de bump invalido: {0!r}. Usa {1}, combinando "build" con los demas '
                "(p. ej. patch+build).",
            ).format(mode, " | ".join(MODES))
        )
    return base, con_build


def bump(version: str, mode: str) -> str:
    """Bump a SemVer version, keeping the input format.

    The mode has two parts that combine (see `MODES`): the SemVer
    component to bump and, with `+build`, Flutter's build number
    (`1.4.22+318`). They are independent on purpose: `patch` only bumps
    `X.Y.Z`; `patch+build` bumps both; a bare `build` republishes the
    same `X.Y.Z` with new code, for a change the user does not see.

    The build number only exists in `pubspec.yaml`. Asking for `+build`
    on a version without `+N` fails instead of pretending to do
    something.
    """
    base, con_build = _parse_mode(mode)
    if base == "none" and not con_build:
        return version

    match = _SEMVER.match(version.strip())
    if not match:
        raise TaskError(
            QCoreApplication.translate(
                "versioning", "La version no tiene formato SemVer: {0!r}"
            ).format(version)
        )

    major, minor, patch, build = match.groups()
    major, minor = int(major), int(minor)
    patch = int(patch) if patch is not None else None

    if base == "major":
        major, minor, patch = major + 1, 0, (0 if patch is not None else None)
    elif base == "minor":
        minor, patch = minor + 1, (0 if patch is not None else None)
    elif base == "patch":
        if patch is None:
            raise TaskError(
                QCoreApplication.translate(
                    "versioning", "{0!r} no tiene componente de parche para incrementar."
                ).format(version)
            )
        patch += 1

    if con_build and build is None:
        raise TaskError(
            QCoreApplication.translate(
                "versioning",
                '{0!r} no tiene build number (+N): "+build" solo aplica a pubspec.yaml.',
            ).format(version)
        )

    new = f"{major}.{minor}" if patch is None else f"{major}.{minor}.{patch}"
    if build is not None:
        new = f"{new}+{int(build) + (1 if con_build else 0)}"
    return new


def find_manifest(project_dir: Path) -> Path:
    """Return the subproject's version manifest, of whichever type."""
    for name in MANIFEST_NAMES:
        candidate = project_dir / name
        if candidate.is_file():
            return candidate
    raise TaskError(
        QCoreApplication.translate("versioning", "No hay manifiesto de version en {0}.").format(
            project_dir
        )
    )


def read_version(manifest: Path) -> str:
    """Return the version written in the manifest."""
    if manifest.name == "package.json":
        data = json.loads(read_text(manifest))
        version = str(data.get("version", "")).strip()
    elif manifest.name == "pubspec.yaml":
        match = _PUBSPEC.search(read_text(manifest))
        version = match.group(2) if match else ""
    elif manifest.name == "build.gradle.kts":
        match = _GRADLE_NAME.search(read_text(manifest))
        version = match.group(2) if match else ""
    else:
        match = _PYPROJECT.search(read_text(manifest))
        version = match.group(2) if match else ""

    if not version:
        raise TaskError(
            QCoreApplication.translate("versioning", "No se encontro la version en {0}.").format(
                manifest.name
            )
        )
    return version


def write_version(manifest: Path, version: str) -> None:
    """Write the version touching only that line of the manifest.

    package.json is edited as text too: rewriting it as JSON would
    change the indentation Prettier gave it.
    """
    text = read_text(manifest)
    if manifest.name == "package.json":
        json.loads(text)
        new, done = _PACKAGE.subn(lambda m: f"{m.group(1)}{version}{m.group(3)}", text, count=1)
    elif manifest.name == "pubspec.yaml":
        new, done = _PUBSPEC.subn(lambda m: f"{m.group(1)}{version}", text, count=1)
    elif manifest.name == "build.gradle.kts":
        new, done = _GRADLE_NAME.subn(
            lambda m: f"{m.group(1)}{version}{m.group(3)}", text, count=1
        )
    else:
        new, done = _PYPROJECT.subn(lambda m: f"{m.group(1)}{version}{m.group(3)}", text, count=1)

    if not done:
        raise TaskError(
            QCoreApplication.translate(
                "versioning", "No se pudo reescribir la version en {0}."
            ).format(manifest.name)
        )
    write_text(manifest, new)


def piece_manifests(root: Path) -> list[Path]:
    """Return the manifests where each piece declares its version.

    despliegue.md of canone, «Versiones»: all of them declare the same
    one, and the tag is that version.
    """
    found: list[Path] = []
    folders = (p for p in root.iterdir() if p.is_dir() and p.name not in _NOT_PIECES)
    for folder in sorted(f for f in folders if not f.name.startswith(".")):
        found.extend(folder / name for name in MANIFEST_NAMES if (folder / name).is_file())
        gradle = folder / "app" / "build.gradle.kts"
        if gradle.is_file() and _GRADLE_NAME.search(read_text(gradle)):
            found.append(gradle)
    return found


def set_version(manifest: Path, version: str) -> None:
    """Write `version` in a manifest, keeping its build number."""
    _, plus, build = read_version(manifest).partition("+")
    write_version(manifest, f"{version}{plus}{build}")


def raise_build(manifest: Path) -> None:
    """Add one to the build number of an app's manifest, if it has one.

    ADR-0170 of canone: it rises with each version that is published.
    """
    patterns = {
        "pubspec.yaml": _PUBSPEC_BUILD,
        "pyproject.toml": _FLET_BUILD,
        "build.gradle.kts": _GRADLE_CODE,
    }
    pattern = patterns.get(manifest.name)
    if pattern is None:
        return
    new, done = pattern.subn(
        lambda m: f"{m.group(1)}{int(m.group(2)) + 1}", read_text(manifest), count=1
    )
    if done:
        write_text(manifest, new)
