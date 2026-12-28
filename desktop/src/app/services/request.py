"""What a run asks for, written as `name=value` and not in the panel.

It is what `consola run` receives (ADR-0151). The rules are those of the
parameters panel, read from the same declaration: the defaults of the
catalog, what a value needs, and why the action cannot run. What the
panel remembers of the last run is not used: a run says all it wants.
"""

from __future__ import annotations

from collections.abc import Iterable, Mapping, Sequence
from dataclasses import replace
from typing import Any

from PySide6.QtCore import QCoreApplication

from app.services.axes_loader import ERRORS, MARKS, NEEDS
from app.services.envfile import Config
from app.services.errors import TaskError
from app.services.readiness import keys_missing
from app.services.registry import AxisDef, Capability
from app.services.settings import names

_YES = frozenset({"true", "1", "si", "sí", "yes"})
_NO = frozenset({"false", "0", "no"})
# How many valid values an error lists.
_SHOWN = 30

type Given = Mapping[str, Sequence[str]]


def answered(capability: Capability, resolved: dict[str, Any]) -> Capability:
    """Return the capability with what `AxesLoader` read."""
    axes = []
    for axis in capability.axes:
        if axis.name in resolved:
            values, labels = resolved[axis.name]
            marks = resolved.get(MARKS, {}).get(axis.name)
            axis = replace(
                axis,
                values=values,
                labels={**labels, **(marks.labels if marks else {})},
                marks=marks,
                query_error=resolved.get(ERRORS, {}).get(axis.name, ""),
                value_needs=resolved.get(NEEDS, {}).get(axis.name, {}),
            )
        axes.append(axis)
    return replace(capability, axes=axes)


def payload(
    capability: Capability, given: Given, *, config: Config, root: str | None
) -> dict[str, Any]:
    """Return the panel's payload for what was given.

    `TaskError` with every reason it cannot run, one per line.
    """
    return _Request(capability, given).payload(config, root)


class _Request:
    """Reads what was given against the capability's declaration."""

    def __init__(self, capability: Capability, given: Given) -> None:
        self.cap = capability
        self.given = given
        self.reasons: list[str] = []
        self.axes = {axis.name: axis for axis in capability.axes}
        # What each axis has checked or written, before `_turn_off`.
        self.chosen: dict[str, list[str]] = {}
        self.groups: dict[str, dict[str, str]] = {}
        self.steps: list[str] = []

    def payload(self, config: Config, root: str | None) -> dict[str, Any]:
        self._check_names()
        for axis in self.cap.axes:
            self._read(axis)
        self._read_steps()
        self._turn_off()
        self._check_required()
        result = self._payload()
        missing = keys_missing(self.cap, config.values, root, result, self.steps)
        if missing:
            self._no(
                QCoreApplication.translate("request", "Faltan claves de configuración: {0}."),
                names(sorted(missing)),
            )
        if self.reasons:
            raise TaskError("\n".join(dict.fromkeys(self.reasons)))
        return result

    def _no(self, text: str, *parts: str) -> None:
        self.reasons.append(text.format(*parts))

    # --- reading ---

    def _check_names(self) -> None:
        """Refuse a parameter the action does not have."""
        for name in self.given:
            group = self.axes.get(name.partition(".")[0])
            if name in self.axes or any(step.id == name for step in self.cap.steps):
                continue
            if group is not None and group.expand == "fields" and "." in name:
                continue
            known = [*self.axes, *(step.id for step in self.cap.steps)]
            self._no(
                QCoreApplication.translate("request", "{0} no es un parámetro. Son: {1}."),
                name,
                ", ".join(known) or "—",
            )

    def _values(self, axis: AxisDef) -> list[str] | None:
        """Return the values given to an axis, or None if not given."""
        raw = self.given.get(axis.name)
        if raw is None:
            return None
        return [v.strip() for text in raw for v in text.split(",") if v.strip()]

    def _valid(self, axis: AxisDef, values: Iterable[str]) -> None:
        """Refuse a value that the axis does not offer."""
        for value in values:
            if value in axis.values:
                continue
            offered = ", ".join(axis.values[:_SHOWN]) + ("…" if len(axis.values) > _SHOWN else "")
            self._no(
                QCoreApplication.translate("request", "{0}: «{1}» no es un valor. Son: {2}."),
                axis.name,
                value,
                offered or axis.query_error or "—",
            )

    def _boolean(self, name: str, default: bool) -> bool:
        raw = self.given.get(name)
        if raw is None:
            return default
        text = raw[-1].strip().lower()
        if text not in _YES | _NO:
            self._no(QCoreApplication.translate("request", "{0} es true o false."), name)
        return text in _YES

    def _read(self, axis: AxisDef) -> None:
        if axis.expand == "fields":
            self._read_group(axis)
        elif axis.expand == "field":
            text = "\n".join(self.given.get(axis.name, ()))
            if axis.cast == "int" and text and not text.lstrip("-").isdigit():
                self._no(QCoreApplication.translate("request", "{0} es un número."), axis.name)
            self.chosen[axis.name] = [text] if text else []
        elif axis.is_box:
            on = self._boolean(axis.name, axis.default == axis.truthy)
            self.chosen[axis.name] = [axis.truthy] if on else []
        elif axis.expand == "pick":
            # One value whole, which may have a comma.
            values = [v.strip() for v in self.given.get(axis.name, ()) if v.strip()][-1:]
            self._valid(axis, values)
            self.chosen[axis.name] = values
        elif axis.is_multi:
            self._read_list(axis)
        else:
            self._read_option(axis)

    def _read_group(self, axis: AxisDef) -> None:
        prefix = f"{axis.name}."
        written = {
            name.removeprefix(prefix): texts[-1]
            for name, texts in self.given.items()
            if name.startswith(prefix)
        }
        self._valid(axis, written)
        self.groups[axis.name] = written

    def _read_list(self, axis: AxisDef) -> None:
        start = [v for v in axis.values if axis.starts_checked(v)]
        values = self._values(axis)
        if values is None:
            self.chosen[axis.name] = start
            return
        self._valid(axis, values)
        # In the order of the list, as the panel gives them.
        self.chosen[axis.name] = [v for v in axis.values if v in values]
        marks = axis.marks
        for value in marks.disabled if marks is not None else ():
            if (value in values) != (value in start):
                self._no(
                    QCoreApplication.translate("request", "{0}: «{1}» no se puede cambiar. {2}"),
                    axis.name,
                    value,
                    marks.reasons.get(value, "") if marks is not None else "",
                )

    def _read_option(self, axis: AxisDef) -> None:
        values = self._values(axis)
        if values is None:
            self.chosen[axis.name] = [axis.initial] if axis.initial else []
            return
        self._valid(axis, values)
        if len([v for v in values if v not in axis.combine]) > 1:
            self._no(QCoreApplication.translate("request", "{0} lleva un solo valor."), axis.name)
        if not any(v not in axis.combine for v in values) and axis.initial:
            values = [axis.initial, *values]
        self.chosen[axis.name] = values

    def _read_steps(self) -> None:
        wanted = {
            step.id: self._boolean(step.id, step.default) or not step.optional
            for step in self.cap.steps
        }
        scope = next(iter(self.chosen.get("scope", [])), "")
        for step in self.cap.steps:
            on = wanted[step.id] and step.applies(scope)
            if on and step.needs and not wanted.get(step.needs, True):
                on = False
            if wanted[step.id] and not on and step.id in self.given:
                self._no(
                    QCoreApplication.translate(
                        "request", "{0} no corre con lo demás que se eligió."
                    ),
                    step.id,
                )
            if on:
                self.steps.append(step.id)

    # --- what one parameter does to another ---

    def _off(self, axis: AxisDef) -> str:
        """Return which parameter leaves this one idle, or empty."""
        if axis.needs_step and any(step.id == axis.needs_step for step in self.cap.steps):
            if axis.needs_step not in self.steps:
                return axis.needs_step
        other, value = axis.needs_option
        if other in self.axes:
            chosen = self.chosen.get(other, [])
            if value not in chosen if value else not chosen:
                return f"{other}={value}" if value else other
        return ""

    def _turn_off(self) -> None:
        """Empty what another parameter leaves idle, as the panel does.

        Given by hand, it is refused: it would do nothing.
        """
        self.idle: set[str] = set()
        for axis in self.cap.axes:
            why = self._off(axis)
            if why:
                self.idle.add(axis.name)
                if any(name.partition(".")[0] == axis.name for name in self.given) and (
                    self.chosen.get(axis.name) or self.groups.get(axis.name)
                ):
                    self._no(
                        QCoreApplication.translate("request", "{0} solo vale con {1}."),
                        axis.name,
                        why,
                    )
                if axis.is_box or axis.is_multi or axis.expand in ("field", "pick", "fields"):
                    self.chosen[axis.name] = []
                    self.groups.pop(axis.name, None)
                continue
            for value in [*self.chosen.get(axis.name, []), *self.groups.get(axis.name, {})]:
                other, allowed = axis.value_needs.get(value, ("", frozenset[str]()))
                if other in self.axes and not allowed & set(self.chosen.get(other, [])):
                    self._no(
                        QCoreApplication.translate("request", "{0} solo vale con {1}."),
                        f"{axis.name}={value}",
                        f"{other}=true"
                        if self.axes[other].is_box
                        else f"{other}={'|'.join(sorted(allowed))}",
                    )

    def _check_required(self) -> None:
        """Refuse what the panel would not let run."""
        absent = [a for a in self.cap.axes if a.absent_reason and not a.values]
        if absent and len(absent) == len(self.cap.axes):
            self.reasons += [a.absent_reason for a in absent]
            return
        for axis in self.cap.axes:
            if axis.name in self.idle or axis in absent or axis.is_box:
                continue
            if axis.query_error and not axis.allow_empty:
                self.reasons.append(axis.query_error)
                continue
            must = (
                axis.required
                if axis.expand in ("field", "fields")
                else not axis.allow_empty and (axis.is_multi or axis.expand == "pick")
            )
            if must and not self.chosen.get(axis.name) and not self.groups.get(axis.name):
                self._no(QCoreApplication.translate("request", "Falta {0}."), axis.name)
        if self.cap.any_of and not any(self.chosen.get(name) for name in self.cap.any_of):
            self._no(
                QCoreApplication.translate("request", "Falta al menos uno de {0}."),
                ", ".join(self.cap.any_of),
            )
        if self.cap.steps and not self.steps:
            self._no(QCoreApplication.translate("request", "Falta al menos un paso."))

    def _payload(self) -> dict[str, Any]:
        options: dict[str, list[str] | str] = {}
        fields: dict[str, str | dict[str, str]] = {}
        variants: dict[str, list[str]] = {}
        picks: dict[str, str] = {}
        for axis in self.cap.axes:
            chosen = self.chosen.get(axis.name, [])
            if axis.expand == "fields":
                fields[axis.name] = self.groups.get(axis.name, {})
            elif axis.expand == "field":
                fields[axis.name] = next(iter(chosen), "")
            elif axis.expand == "pick":
                picks[axis.name] = next(iter(chosen), "")
            elif axis.is_multi:
                variants[axis.name] = chosen
            else:
                options[axis.name] = chosen if axis.combine else next(iter(chosen), "")
        return {
            "capability_id": self.cap.id,
            "variants": variants,
            "steps": self.steps,
            "options": options,
            "fields": fields,
            "picks": picks,
        }
