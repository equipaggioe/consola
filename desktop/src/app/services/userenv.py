"""The environment variables Windows keeps, reread without restarting.

A process keeps the environment it started with. What canone's
`setup.ps1` installs writes the PATH and the variables of the SDKs in
the registry, and Consola has to find it at once: the indicators of the
status bar, and the next task.
"""

from __future__ import annotations

import os

from app.services.host import HOST, winreg_module

# Those `setup.ps1` writes, or removes.
VARIABLES = (
    "JAVA_HOME",
    "ANDROID_HOME",
    "ANDROID_SDK_ROOT",
    "ANDROID_AVD_HOME",
    "FLUTTER_HOME",
)
_MACHINE = r"SYSTEM\CurrentControlSet\Control\Session Manager\Environment"


def stored() -> dict[str, str]:
    """Return the PATH and the variables a new process would get.

    Windows puts the machine's PATH before the user's, and a variable of
    the user wins. Empty where the environment is not in a registry.
    """
    if HOST.system != "Windows":
        return {}
    winreg = winreg_module()
    levels: list[dict[str, str]] = []
    for hive, path in (
        (winreg.HKEY_LOCAL_MACHINE, _MACHINE),
        (winreg.HKEY_CURRENT_USER, "Environment"),
    ):
        level = {}
        with winreg.OpenKey(hive, path) as key:
            for name in ("PATH", *VARIABLES):
                try:
                    value, _ = winreg.QueryValueEx(key, name)
                except FileNotFoundError:
                    continue
                level[name] = os.path.expandvars(str(value))
        levels.append(level)
    machine, user = levels
    paths = [level["PATH"] for level in levels if level.get("PATH")]
    return {**machine, **user, "PATH": os.pathsep.join(paths)}


def reload(before: dict[str, str]) -> None:
    """Take what is stored now, given what was stored `before`.

    What this process had of its own in the PATH, like its venv, stays
    first; an entry that was stored and no longer is goes.
    """
    now = stored()
    if not now:
        return
    old = _entries(before.get("PATH", ""))
    own = [entry for entry in _entries(os.environ.get("PATH", "")) if entry not in old]
    kept = [entry for entry in own if entry not in _entries(now["PATH"])]
    os.environ["PATH"] = os.pathsep.join([*kept, *_entries(now["PATH"])])
    for name in VARIABLES:
        if name in now:
            os.environ[name] = now[name]
        else:
            os.environ.pop(name, None)


def _entries(path: str) -> list[str]:
    return [entry for entry in path.split(os.pathsep) if entry.strip()]
