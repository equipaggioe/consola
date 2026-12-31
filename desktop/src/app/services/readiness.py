"""Which actions can run without opening their tab."""

from __future__ import annotations

from typing import Any

from app.services import envfile, params_store, targets
from app.services.catalog import applicable_ids, for_project
from app.services.errors import TaskError
from app.services.projects import Project
from app.services.registry import AxisDef, Capability, registry
from app.services.settings import required_keys_for


def missing_keys(capability: Capability, env: dict[str, str], repo_path: str | None) -> list[str]:
    """Return what an action lacks to run without opening the tab.

    Running at once, the search's ▶ button, uses the parameters saved
    for that button in that repo, so it looks at exactly what those
    parameters will run: steps turned off cannot claim keys. With
    nothing saved all steps count, which is what would run by default.

    The final question goes to a `Config`, like
    `widgets/params_panel.py::_missing_keys`: a key with a fixed default
    (`SERVER_DIR='server'`) or a dynamic one (`DB_USER` from the repo's
    name) resolves by itself when running. Looking at the field's raw
    text, ▶ marked it as missing while the panel accepted it.

    `repo_path` is None for a machine button, which looks at no repo.
    """
    active = params_store.stored_steps(repo_path, capability.id)
    # Steps this repo lacks, such as the migrations of a repo without
    # Alembic, claim no keys either: they neither draw nor run.
    capability = for_project(capability, repo_path)
    state = params_store.load(repo_path, capability.id) or {}
    return keys_missing(capability, env, repo_path, state, active)


def keys_missing(
    capability: Capability,
    env: dict[str, str],
    repo_path: str | None,
    state: dict[str, Any],
    active: list[str] | None,
) -> list[str]:
    """Return the keys that what is chosen in `state` lacks.

    `state` is shaped as the panel's payload, and `active` are its
    steps; None, all of them.
    """
    needed = set(required_keys_for(capability.id))
    scope = ""
    for axis in capability.axes:
        if axis.requires_env:
            needed |= axis.keys_for(_chosen(axis, state))
        if axis.name == "scope":
            scope = _chosen(axis, state)[0]
    for step in registry.resolve_steps(capability):
        if active is not None and step.optional and step.id not in active:
            continue
        if not step.applies(scope):
            continue
        needed |= step.requires_env
        needed |= set(required_keys_for(step.id))
    name = "" if repo_path is None else envfile.repo_name_of(repo_path)
    config = envfile.Config(env, repo_name=name)
    return [k for k in needed if not config.get(k)]


def _chosen(axis: AxisDef, state: dict[str, Any]) -> list[str]:
    """Return the axis values that would run: saved, or defaults."""
    saved = (state.get("variants" if axis.is_multi else "options") or {}).get(axis.name)
    if saved is not None:
        return list(saved) if isinstance(saved, list) else [saved]
    if axis.is_multi:
        return [v for v in axis.values if axis.starts_checked(v)]
    return [axis.initial]


def ready_ids(project: Project | None) -> set[str]:
    """Return the ids of the actions that can run now on `project`.

    A machine button asks nothing of a repo: it counts with the machine
    keys and its saved parameters, on any tab and on the Consola one
    (`None`, ADR-0107). A repo button counts with the repo's saved
    `.consola/config.env` and parameters, and only with a repo. The ▶
    of each row of the menu bar search shows it.
    """
    machine = params_store.machine_env()
    ready = {
        cap.id
        for cap in registry.get_all()
        if cap.is_machine_wide and not missing_keys(cap, machine, None)
    }
    if project is None:
        return ready
    try:
        env = envfile.load_config(project.path)
    except TaskError:
        # Nothing of the repo runs without its configuration, and its
        # tab says why (`widgets/locked_view.py`).
        return ready
    path = project.path
    # All capabilities resolve against the SAME repo, and each one
    # walked it whole again: `one_scan` shares a single walk among them
    # (`services/targets.py`).
    with targets.one_scan():
        applicable = applicable_ids(path)
        return ready | {
            cap.id
            for cap in registry.get_all()
            if not cap.is_machine_wide
            and cap.id in applicable
            and not missing_keys(cap, env, path)
        }
