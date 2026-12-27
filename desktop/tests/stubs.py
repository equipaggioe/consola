"""Stand-ins for the functions a test replaces."""

from collections.abc import Callable
from pathlib import Path

from app.services import compliance
from app.services.compliance import Cell, Detail, Report, Rule
from app.services.conventions import BULLET, Convention


def returns[T](value: T) -> Callable[..., T]:
    """Return a function that ignores what it gets and gives `value`."""

    def stub(*_args: object, **_kwargs: object) -> T:
        return value

    return stub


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
