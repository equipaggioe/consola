"""Stand-ins for the functions a test replaces."""

from collections.abc import Callable
from pathlib import Path
from typing import override

import keyring
from keyring.backend import KeyringBackend
from pyrage import x25519

from app.services import compliance, envfile, vault
from app.services.compliance import Cell, Detail, Report, Rule
from app.services.conventions import BULLET, Convention


def returns[T](value: T) -> Callable[..., T]:
    """Return a function that ignores what it gets and gives `value`."""

    def stub(*_args: object, **_kwargs: object) -> T:
        return value

    return stub


class MemoryKeyring(KeyringBackend):
    """A keyring of the test: the one of the system is never touched."""

    priority = 1.0  # pyrefly: ignore[bad-override]

    def __init__(self) -> None:
        """Start empty."""
        super().__init__()
        self.kept: dict[tuple[str, str], str] = {}

    @override
    def get_password(self, service: str, username: str) -> str | None:
        return self.kept.get((service, username))

    @override
    def set_password(self, service: str, username: str, password: str) -> None:
        self.kept[service, username] = password

    @override
    def delete_password(self, service: str, username: str) -> None:
        del self.kept[service, username]


def use_keyring(*, key: bool = True) -> MemoryKeyring:
    """Give the process a keyring in memory, with a key of its own."""
    memory = MemoryKeyring()
    keyring.set_keyring(memory)
    if key:
        secret = str(x25519.Identity.generate())
        memory.set_password(vault.SERVICE, vault.ACCOUNT, secret)
    vault._key = None
    return memory


def write_config(repo: Path, text: str) -> None:
    """Write the repo's configuration as is, encrypted if it goes so."""
    path = Path(envfile.config_path(str(repo)))
    path.parent.mkdir(exist_ok=True)
    if vault.CONNECTED:
        vault.write(path, text)
    else:
        path.write_text(text, encoding="utf-8")


def read_config(path: Path) -> str:
    """Return the text of a file `envfile` writes, encrypted or not."""
    text = vault.read(path) if vault.CONNECTED else path.read_text(encoding="utf-8")
    assert text is not None
    return text


QT_PAGE = """# Qt

Una app. Se suma a [python.md](python.md).

## Widgets

Estándar: [QWidget](../fuentes/qt/qwidget.md) de Qt.

Contrato: [python.md](python.md#tipos).

- La interfaz se construye en `código`.
- Un atajo es un `QAction` ([QWidget, *Atajos*](../fuentes/qt/qwidget.md)).
  - Nunca `grabShortcut()`.

Los que quedan fuera:

- El que flota.

## Proyecto

El árbol:

```text
desktop/

  src/
```

| Archivo | Para |
| :--- | :--- |
| `main.py` | Abrir |

## Cumplimiento

- Esto no es una convención.
"""


def make_canone(root: Path) -> Path:
    """Write a small canone in `root`."""
    texts = {
        "principios.md": "# Principios\n\n## Idioma\n\nEl código va en inglés.\n",
        "repositorio.md": "# Repositorio\n\n1. Uno.\n2. Dos.\n",
        "documentacion.md": "# Documentación\n\n- Una sola copia.\n",
        "stack.md": "# Stack\n\n- Exacta.\n",
        "plataformas/README.md": "# Plataformas\n\n- No es una convención.\n",
        "plataformas/python.md": "# Python\n\n## Tipos\n\n- Todo lleva `tipo`.\n",
        "plataformas/qt.md": QT_PAGE,
        "fuentes/qt/qwidget.md": "# QWidget\n\n## Atajos\n\nUse `QAction`.\n\n## Otra\n\nNo.\n",
        "adr/0001-atajos.md": "# ADR-0001 · Los atajos\n\nVer «Widgets» de `qt.md`.\n",
    }
    for name, text in texts.items():
        path = root / name
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(text, encoding="utf-8", newline="\n")
    return root


def make_report(root: Path, *, missing: bool = True) -> Report:
    """Return what canone would say of a repo, one section of each."""
    page = "plataformas/qt.md"
    lacks = Detail(compliance.MISSING, f"qt.md: {root.name}/x.ui es un <ui>")
    adr = Detail(compliance.DEPARTS, "", adr="0001-x.md")
    passes = Detail(compliance.FOLLOWS, "`@override`")
    texts = ("- La interfaz se construye en `código`.", "- El que flota.")
    items = [Convention(page, "Widgets", "Widgets", text, 1, BULLET) for text in texts]
    states = (compliance.MISSING if missing else compliance.FOLLOWS, compliance.UNCHECKED)
    details = ((lacks if missing else passes,), ())
    rules = tuple(map(Rule, items, states, details))
    unseen = Detail(compliance.UNCHECKED, "Los hilos", "no tiene test_x")
    return Report(
        root.parent / "canone",
        root,
        {
            (page, "Widgets"): Cell(compliance.MISSING, (lacks, passes), rules)
            if missing
            else Cell(compliance.FOLLOWS, (passes,), rules),
            (page, "Red"): Cell(compliance.DEPARTS, (adr,)),
            (page, "Proyecto"): Cell(compliance.FOLLOWS, (passes, unseen)),
            (page, "Hilos"): Cell(compliance.UNCHECKED, (unseen,)),
            ("plataformas/java.md", "Red"): Cell(compliance.NOT_APPLICABLE, ()),
        },
    )
