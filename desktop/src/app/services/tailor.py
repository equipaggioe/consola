"""The executables made to measure of a repo: its catalog of functions.

A piece of a repo that offers them declares its functions in
`<piece>/funciones.toml`, one table each: `name` (what Consola shows),
`kind` ("checkbox" or "text"), `number` (a power of 2, only a checkbox)
and `systems` (where Consola offers it). Its workflow
`<piece>-build.yml` builds the executable with the inputs `ref` (a tag),
`system` and `options` (a JSON object with one key per function offered
on that system: true or false for a checkbox, a text for a text), and
leaves it in the artifact `<piece>-<system>` of the run
(17_builds_y_artefactos.md).

Consola knows no function: it reads them here and draws them.
"""

from __future__ import annotations

import json
import re
import tomllib
from pathlib import Path
from typing import Any

from PySide6.QtCore import QCoreApplication

from app.services import process
from app.services.errors import TaskError

CATALOG = "funciones.toml"
CHECKBOX = "checkbox"
TEXT = "text"
# What the systems of a catalog read as
SYSTEM_LABELS = {"windows": "Windows", "linux": "Linux", "macos": "macOS"}

type Catalog = dict[str, dict[str, Any]]


def pieces(root: Path | str) -> list[str]:
    """Return the folders of the repo that have a catalog."""
    folder = Path(root)
    if not folder.is_dir():
        return []
    return sorted(
        d.name
        for d in folder.iterdir()
        if d.is_dir() and not d.name.startswith(".") and (d / CATALOG).is_file()
    )


def piece(root: Path | str) -> str:
    """Return the piece of the repo with a catalog: there is one."""
    found = pieces(root)
    if not found:
        raise TaskError(
            QCoreApplication.translate("tailor", "Ninguna carpeta del repo tiene {0}.").format(
                CATALOG
            )
        )
    if len(found) > 1:
        raise TaskError(
            QCoreApplication.translate(
                "tailor", "Más de una carpeta tiene {0}: {1}. Consola construye de una sola."
            ).format(CATALOG, ", ".join(found))
        )
    return found[0]


def parse(text: str, where: str) -> Catalog:
    """Return the catalog a text says, or say why it is not one."""
    try:
        data = tomllib.loads(text)
    except tomllib.TOMLDecodeError as exc:
        raise TaskError(
            QCoreApplication.translate("tailor", "{0} no es TOML: {1}").format(where, exc)
        ) from exc
    for key, function in data.items():
        if not isinstance(function, dict) or function.get("kind") not in (CHECKBOX, TEXT):
            raise TaskError(
                QCoreApplication.translate(
                    "tailor", "{0}: {1} no es una función checkbox ni text."
                ).format(where, key)
            )
    return data


def catalog(root: Path | str) -> Catalog:
    """Return the catalog of the repo as it is on disk now."""
    name = piece(root)
    path = Path(root) / name / CATALOG
    return parse(path.read_text(encoding="utf-8"), f"{name}/{CATALOG}")


def catalog_at(root: Path | str, name: str, tag: str) -> Catalog:
    """Return the catalog of the piece in a tag: the build reads it."""
    where = f"{tag}:{name}/{CATALOG}"
    return parse(process.capture(["git", "show", where], cwd=root, timeout=30.0), where)


def offered(functions: Catalog, system: str, kind: str = "") -> list[str]:
    """Return the functions offered on `system`, of that kind or any."""
    return [
        key
        for key, f in functions.items()
        if system in f.get("systems", ()) and (not kind or f["kind"] == kind)
    ]


def systems(functions: Catalog) -> list[str]:
    """Return the systems of the catalog, in the order they appear."""
    found: list[str] = []
    for function in functions.values():
        found += [s for s in function.get("systems", ()) if s not in found]
    return found


def kind_of(functions: Catalog, kind: str) -> tuple[list[str], dict[str, str]]:
    """Return the functions of a kind, with their names."""
    keys = [key for key, f in functions.items() if f["kind"] == kind]
    return keys, {key: str(functions[key].get("name") or key) for key in keys}


def versions(root: Path | str) -> list[str]:
    """Return the tags whose piece has a catalog, newest first.

    Only those can be built: the workflow checks the options against
    the catalog of the tag.
    """
    name = piece(root)
    tags = process.capture(
        ["git", "tag", "--list", "v*", "--sort=-v:refname"], cwd=root, timeout=30.0
    ).split()
    if not tags:
        return []
    answer = process.capture(
        ["git", "cat-file", "--batch-check"],
        cwd=root,
        timeout=30.0,
        stdin_text="".join(f"{tag}:{name}/{CATALOG}\n" for tag in tags),
    ).splitlines()
    return [tag for tag, line in zip(tags, answer, strict=True) if not line.endswith("missing")]


def default_name(root: Path | str, system: str) -> str:
    """Return the file the executable is left as: the repo's name."""
    return Path(root).name + (".exe" if system == "windows" else "")


def options(
    functions: Catalog, system: str, drawn: set[str], chosen: set[str], texts: dict[str, str]
) -> dict[str, bool | str]:
    """Return the options of the workflow: one per function offered.

    A checkbox is whether it was checked, and it goes if the panel did
    not draw it (`drawn`, the catalog on disk, may not have a function
    of an older version); a text, what was written.
    """
    return {
        key: (key in chosen or key not in drawn)
        if functions[key]["kind"] == CHECKBOX
        else texts.get(key, "").strip()
        for key in offered(functions, system)
    }


def code(functions: Catalog, chosen: dict[str, bool | str]) -> str:
    """Return the code of «Acerca de»: what the executable left out.

    The sum, in hexadecimal with two digits, of the numbers of the
    checkboxes that do not go.
    """
    total = sum(
        int(f.get("number", 0))
        for key, f in functions.items()
        if f["kind"] == CHECKBOX and chosen.get(key) is not True
    )
    return f"{total:02X}"


def left_out(functions: Catalog, written: str) -> list[str]:
    """Return the checkboxes a code says do not go: `code` backwards.

    `functions` is the catalog of the version of the executable. A code
    with a number that catalog does not have is of another version.
    """
    digits = written.strip()
    if not re.fullmatch("[0-9A-Fa-f]+", digits):
        raise TaskError(
            QCoreApplication.translate(
                "tailor", "«{0}» no es un código: es lo que sigue al «+» en «Acerca de», como 02."
            ).format(digits)
        )
    total = int(digits, 16)
    absent = [
        key
        for key, f in functions.items()
        if f["kind"] == CHECKBOX and total & int(f.get("number", 0))
    ]
    if sum(int(functions[key]["number"]) for key in absent) != total:
        raise TaskError(
            QCoreApplication.translate(
                "tailor", "El código {0} no sale de las funciones de esa versión: revisa los dos."
            ).format(digits)
        )
    return absent


def dumps(chosen: dict[str, bool | str]) -> str:
    """Return the options as the workflow takes them."""
    return json.dumps(chosen, ensure_ascii=False, separators=(",", ":"))
