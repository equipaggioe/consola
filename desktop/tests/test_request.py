"""What `consola run` asks for gives what the panel would."""

from dataclasses import replace

import pytest
from pytestqt.qtbot import QtBot

from app.services.catalog import for_project, load_catalog
from app.services.envfile import Config
from app.services.errors import TaskError
from app.services.registry import AxisDef, Capability, Marks, Step, registry
from app.services.request import answered, payload
from app.widgets.params_panel import ParamsPanel


def capability(*axes: AxisDef, steps: list[Step] | None = None) -> Capability:
    """Return an action with those parameters."""
    return Capability("x", "X", "G", "once", axes=list(axes), steps=steps or [])


def kwargs(cap: Capability, **given: str) -> dict[str, object]:
    """Return what the function would get."""
    chosen = payload(cap, {n: [v] for n, v in given.items()}, config=Config({}), root=None)
    return cap.kwargs_from(chosen)


LISTS = (
    AxisDef("generate", ["a", "b"], "checks", select="many", checked_by_default=False),
    AxisDef("action", ["first", "cancel"], "buttons", default="first"),
    AxisDef("replace", ["replace"], "scope", truthy="replace", combine={"replace"}),
)


def test_what_is_not_given_takes_its_default() -> None:
    """And a list goes in its order, not in the one given."""
    lists = (LISTS[0], LISTS[1], LISTS[2])
    cap = capability(*lists)
    assert kwargs(cap, generate="b,a", replace="true") == {
        "generate": ["a", "b"],
        "action": "first",
        "replace": True,
    }


@pytest.mark.parametrize(
    ("given", "reason"),
    [
        ({"generate": "z"}, "«z» no es un valor. Son: a, b"),
        ({"generate": "a", "action": "first,cancel"}, "action lleva un solo valor"),
        ({"generate": "a", "replace": "maybe"}, "replace es true o false"),
        ({"generate": "a", "other": "1"}, "other no es un parámetro"),
        ({}, "Falta generate"),
    ],
)
def test_what_does_not_hold_says_why(given: dict[str, str], reason: str) -> None:
    """With what it does take."""
    with pytest.raises(TaskError, match=reason):
        kwargs(capability(*LISTS), **given)


def test_an_idle_parameter_is_refused_or_emptied() -> None:
    """Given, it would do nothing; not given, it goes empty."""
    cap = capability(
        AxisDef("mode", ["auto", "static"], "buttons"),
        AxisDef("ip", [""], "field", needs_option=("mode", "static")),
        AxisDef("tag", ["tag"], "scope", truthy="tag", combine={"tag"}, needs_step="push"),
        steps=[Step("build", "B"), Step("push", "P", default=False)],
    )
    assert kwargs(cap)["ip"] == ""
    assert kwargs(cap, mode="static", ip="1.2.3.4")["ip"] == "1.2.3.4"
    with pytest.raises(TaskError, match=r"ip solo vale con mode=static"):
        kwargs(cap, ip="1.2.3.4")
    with pytest.raises(TaskError, match=r"tag solo vale con push"):
        kwargs(cap, tag="true")
    assert kwargs(cap, tag="true", push="true")["tag"] is True
    with pytest.raises(TaskError, match="Falta al menos un paso"):
        kwargs(cap, build="false")


def test_what_a_source_says_is_the_default() -> None:
    """Leaving out a list of jobs keeps where each one runs."""
    asked = capability(AxisDef("jobs", [], "checks", select="many", source="s"))
    marks = Marks(checked=frozenset({"a"}), disabled=frozenset({"b"}), reasons={"b": "Es fijo."})
    cap = answered(
        asked, {"jobs": (["a", "b"], {}), "@marks": {"jobs": marks}, "@errors": {}, "@needs": {}}
    )
    assert kwargs(cap) == {"jobs": ["a"]}
    with pytest.raises(TaskError, match=r"«b» no se puede cambiar\. Es fijo\."):
        kwargs(cap, jobs="a,b")


def test_a_value_that_goes_with_a_box_says_it() -> None:
    """A secret with a value, without replacing it."""
    asked = capability(replace(LISTS[0], source="s", allow_empty=True), LISTS[2])
    needs = {"generate": {"a": ("replace", frozenset({"replace"}))}}
    cap = answered(asked, {"generate": (["a", "b"], {}), "@needs": needs})
    with pytest.raises(TaskError, match=r"generate=a solo vale con replace=true"):
        kwargs(cap, generate="a,b")
    assert kwargs(cap, generate="a", replace="true") == {"generate": ["a"], "replace": True}


def test_the_defaults_are_those_of_the_panel(qtbot: QtBot) -> None:
    """Of every machine action whose values are not asked."""
    load_catalog()
    compared = 0
    for declared in registry.get_all():
        if not declared.is_machine_wide or any(a.is_discovered for a in declared.axes):
            continue
        cap = for_project(declared, None)
        try:
            chosen = payload(cap, {}, config=Config({}), root=None)
        except TaskError:
            continue
        panel = ParamsPanel(declared, None, label_width=120, repo_fields=())
        qtbot.addWidget(panel)
        assert cap.kwargs_from(chosen) == declared.kwargs_from(panel.payload()), declared.id
        compared += 1
    assert compared
