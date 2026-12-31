"""The executable made to measure: the repo declares, Consola draws."""

import json
import subprocess
from pathlib import Path
from typing import Any

import pytest
from PySide6.QtCore import QSettings
from PySide6.QtWidgets import QLineEdit
from pytestqt.qtbot import QtBot

from app.services import palettes, params_store, tailor
from app.services.catalog import applicable_ids, load_catalog
from app.services.context import TaskContext
from app.services.errors import TaskError
from app.services.projects import Project
from app.services.registry import registry
from app.services.tasks import tailored
from app.widgets.env_panel import EnvPanel
from app.widgets.params_panel import ParamsPanel
from tests.stubs import returns

CATALOG = """
[license]
name = "Licencia"
kind = "checkbox"
number = 1
since = "0.1.0"
systems = ["windows"]
modules = []

[captcha]
name = "Captcha"
kind = "checkbox"
number = 2
since = "0.1.0"
systems = ["windows"]
modules = []

[site]
name = "Sitio fijo"
kind = "text"
systems = ["windows"]
modules = []
"""


@pytest.fixture(autouse=True)
def catalog(tmp_path: Path) -> None:
    """Load the catalog with a QSettings of its own."""
    QSettings.setDefaultFormat(QSettings.Format.IniFormat)
    QSettings.setPath(QSettings.Format.IniFormat, QSettings.Scope.UserScope, str(tmp_path))
    load_catalog()


def _git(root: Path, *args: str) -> None:
    subprocess.run(
        ["git", "-c", "user.name=p", "-c", "user.email=p@p", *args], cwd=root, check=True
    )


def _repo(tmp_path: Path, catalog: str = CATALOG) -> Path:
    """Return a repo: v0.1.0 before the catalog and v0.1.1 with it."""
    root = tmp_path / "percorso"
    (root / "desktop").mkdir(parents=True)
    _git(root, "init", "-q", "-b", "main")
    _git(root, "commit", "-q", "--allow-empty", "-m", "a")
    _git(root, "tag", "v0.1.0")
    (root / "desktop" / tailor.CATALOG).write_text(catalog, encoding="utf-8")
    _git(root, "add", ".")
    _git(root, "commit", "-q", "-m", "b")
    _git(root, "tag", "v0.1.1")
    return root


def test_only_a_tag_with_the_catalog_can_be_built(tmp_path: Path) -> None:
    """v0.1.0 has no funciones.toml: the build would reject it."""
    assert tailor.versions(_repo(tmp_path)) == ["v0.1.1"]


def test_the_button_is_only_in_a_repo_with_a_catalog(tmp_path: Path) -> None:
    """Without funciones.toml there is nothing to build."""
    empty = tmp_path / "otro"
    empty.mkdir()
    both = {"build_tailored", "read_tailored"}
    assert not both & set(applicable_ids(empty))
    assert both <= set(applicable_ids(_repo(tmp_path)))


def test_the_options_have_one_key_per_function_offered() -> None:
    """A box is whether it was checked, a text what was written."""
    functions = tailor.parse(CATALOG, "funciones.toml")
    options = tailor.options(
        functions, "windows", set(functions), {"captcha"}, {"site": " https://a.b/ "}
    )
    assert options == {"license": False, "captcha": True, "site": "https://a.b/"}
    assert tailor.code(functions, options) == "01"
    assert tailor.options(functions, "linux", set(functions), set(), {}) == {}


def test_a_code_is_read_back() -> None:
    """Every choice gives a code that says what was left out."""
    functions = tailor.parse(CATALOG, "funciones.toml")
    choices: list[list[str]] = [[], ["license"], ["captcha"], ["license", "captcha"]]
    for absent in choices:
        options = tailor.options(
            functions, "windows", set(functions), {"license", "captcha"} - set(absent), {}
        )
        assert tailor.left_out(functions, tailor.code(functions, options)) == absent
    assert tailor.left_out(functions, " 2 ") == ["captcha"]


@pytest.mark.parametrize("written", ["", "+02", "0x02", "0_2", "captcha"])
def test_what_is_not_a_code_is_said(written: str) -> None:
    """Only the digits after the «+», not what `int` also takes."""
    with pytest.raises(TaskError, match="no es un código"):
        tailor.left_out(tailor.parse(CATALOG, "funciones.toml"), written)


def test_a_code_of_another_version_is_said() -> None:
    """06 has a 4, which no function of this catalog has."""
    with pytest.raises(TaskError, match="06"):
        tailor.left_out(tailor.parse(CATALOG, "funciones.toml"), "06")


def test_reading_says_what_the_executable_has(tmp_path: Path) -> None:
    """By the catalog of its version, not by the one on disk."""
    root = _repo(tmp_path)
    (root / "desktop" / tailor.CATALOG).write_text("", encoding="utf-8")
    messages: list[str] = []
    ctx = TaskContext(
        "read_tailored",
        project=Project("percorso", str(root), ""),
        log_sink=lambda text, level: messages.append(text),
    )
    tailored.read_tailored(ctx, version="v0.1.1", code="02")
    said = "\n".join(messages)
    assert "v0.1.1 con el código 02 lleva: Licencia" in said
    assert "No lleva: Captcha" in said
    assert "El código no dice el valor de: Sitio fijo" in said


def test_reading_asks_for_the_code(tmp_path: Path, qtbot: QtBot) -> None:
    """The version starts chosen; the code is not remembered."""
    root = _repo(tmp_path)
    panel = _panel(root, qtbot, "read_tailored")
    assert panel.pick_value("version") == "v0.1.1"
    assert panel.blockers() == ["escribe código"]
    code = panel._fields["code"]
    assert isinstance(code, QLineEdit)
    code.setText("02")
    assert panel.blockers() == []
    params_store.flush()
    assert _panel(root, qtbot, "read_tailored").field_value("code") == ""
    params_store.flush()


def test_a_function_the_panel_did_not_draw_goes() -> None:
    """An older version may have one the catalog on disk lost."""
    functions = tailor.parse(CATALOG, "funciones.toml")
    options = tailor.options(functions, "windows", {"captcha", "site"}, set(), {})
    assert options == {"license": True, "captcha": False, "site": ""}


def test_what_the_version_does_not_offer_is_said() -> None:
    """Unchecking or writing what the version lacks changes nothing."""
    drawn = tailor.parse(CATALOG, "funciones.toml")
    built = {k: v for k, v in drawn.items() if k == "license"}
    assert tailored.not_offered(drawn, built, "windows", {"license"}, {"site": "x"}) == [
        "captcha",
        "site",
    ]
    assert tailored.not_offered(drawn, built, "windows", {"license", "captcha"}, {}) == []
    # Not offered there by the catalog on disk: the panel turns it off.
    assert tailored.not_offered(drawn, built, "linux", set(), {"site": "x"}) == []


def test_a_kind_that_is_not_one_is_said() -> None:
    """The catalog says what is wrong, not a KeyError later."""
    with pytest.raises(TaskError, match="color"):
        tailor.parse('[color]\nkind = "list"\n', "funciones.toml")


def _panel(root: Path, qtbot: QtBot, capability_id: str = "build_tailored") -> ParamsPanel:
    project = Project(root.name, str(root), next(iter(palettes.THEMES)))
    env_panel = EnvPanel(project)
    qtbot.addWidget(env_panel)
    capability = registry.get_capability(capability_id)
    assert capability is not None
    panel = ParamsPanel(capability, project, env_panel.label_width, env_panel.fields)
    qtbot.addWidget(panel)
    qtbot.waitUntil(lambda: not panel._loading, timeout=10000)
    return panel


def test_the_panel_draws_the_functions_of_the_repo(tmp_path: Path, qtbot: QtBot) -> None:
    """A box per checkbox, a field per text, by their names."""
    root = _repo(tmp_path)
    panel = _panel(root, qtbot)
    boxes = panel._checks["functions"]
    assert [box.text() for box in boxes.values()] == ["Licencia", "Captcha"]
    assert all(box.isChecked() for box in boxes.values())
    site = panel._field_groups["texts"]["site"]
    name = panel._fields["name"]
    assert isinstance(name, QLineEdit)
    assert name.placeholderText() == "percorso.exe"
    boxes["license"].setChecked(False)
    site.setText("https://citas.example/")
    capability = registry.get_capability("build_tailored")
    assert capability is not None
    kwargs = capability.kwargs_from(panel.payload())
    assert kwargs["version"] == "v0.1.1"
    assert kwargs["system"] == "windows"
    assert kwargs["functions"] == ["captcha"]
    assert kwargs["texts"] == {"site": "https://citas.example/"}
    assert kwargs["name"] == ""
    folder = panel._fields["folder"]
    assert isinstance(folder, QLineEdit)
    assert folder.text() == ""
    assert panel.blockers() == ["escribe carpeta de salida"]
    folder.setText(str(tmp_path / "out"))
    assert panel.blockers() == []
    params_store.flush()

    again = _panel(root, qtbot)
    assert again._field_groups["texts"]["site"].text() == "https://citas.example/"
    assert not again._checks["functions"]["license"].isChecked()
    params_store.flush()


def test_a_function_of_another_system_goes_off(tmp_path: Path, qtbot: QtBot) -> None:
    """Only on its systems; the file's name follows the one chosen."""
    tray = '[tray]\nname = "Bandeja"\nkind = "checkbox"\nnumber = 4\nsystems = ["linux"]\n'
    root = _repo(tmp_path, CATALOG + tray)
    panel = _panel(root, qtbot)
    boxes = panel._checks["functions"]
    site = panel._field_groups["texts"]["site"]
    name = panel._fields["name"]
    assert isinstance(name, QLineEdit)
    panel._options["system"]["windows"].setChecked(True)
    assert boxes["license"].isEnabled()
    assert not boxes["tray"].isEnabled()
    assert boxes["tray"].toolTip() == "Solo con «Linux».\ntray"
    assert site.isEnabled()
    assert name.placeholderText() == "percorso.exe"
    panel._options["system"]["linux"].setChecked(True)
    assert not boxes["license"].isEnabled()
    assert not boxes["license"].isChecked()
    assert boxes["tray"].isChecked()
    assert not site.isEnabled()
    assert name.placeholderText() == "percorso"
    site.setText("https://citas.example/")
    capability = registry.get_capability("build_tailored")
    assert capability is not None
    kwargs = capability.kwargs_from(panel.payload())
    assert (kwargs["functions"], kwargs["texts"]) == (["tray"], {})
    params_store.flush()


def test_the_build_fires_follows_and_downloads(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """The options go as JSON; the file is left with its name."""
    root = _repo(tmp_path)
    messages: list[str] = []
    ctx = TaskContext(
        "build_tailored",
        project=Project("percorso", str(root), ""),
        log_sink=lambda text, level: messages.append(text),
    )
    monkeypatch.setattr(tailored, "_repo", returns(("o/percorso", "percorso")))
    monkeypatch.setattr(tailored, "_gh", lambda: ["gh"])
    fired: list[list[str]] = []
    old, new = {"databaseId": 7}, {"databaseId": 9}
    listed = iter([[old], [old], [old, new]])
    real_capture = ctx.capture

    def capture(argv: list[str], **kwargs: Any) -> str:
        if argv[0] != "gh":
            return real_capture(argv, **kwargs)
        if argv[1:3] == ["run", "list"]:
            return json.dumps(next(listed))
        fired.append(list(argv))
        return ""

    def run(argv: list[str], **kwargs: Any) -> int:
        assert argv[:4] == ["gh", "run", "download", "9"]
        assert argv[argv.index("-n") + 1] == "desktop-windows"
        (Path(argv[argv.index("-D") + 1]) / "desktop-windows.exe").write_bytes(b"exe")
        return 0

    monkeypatch.setattr(ctx, "capture", capture)
    monkeypatch.setattr(ctx, "run", run)
    monkeypatch.setattr(ctx, "wait_cancelled", returns(False))
    monkeypatch.setattr(tailored, "follow_run", returns("success"))

    out = tmp_path / "out"
    tailored.build_tailored(
        ctx,
        version="v0.1.1",
        system="windows",
        functions=["captcha"],
        texts={"site": ""},
        folder=str(out),
    )
    (argv,) = fired
    assert argv[1:4] == ["workflow", "run", "desktop-build.yml"]
    assert "ref=v0.1.1" in argv
    assert "system=windows" in argv
    options = json.loads(next(a for a in argv if a.startswith("options="))[len("options=") :])
    assert options == {"license": False, "captcha": True, "site": ""}
    assert (out / "percorso.exe").read_bytes() == b"exe"
    assert any("01" in text for text in messages)


def test_a_failed_run_leaves_no_executable(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """The build says how it ended and downloads nothing."""
    root = _repo(tmp_path)
    ctx = TaskContext("build_tailored", project=Project("percorso", str(root), ""))
    monkeypatch.setattr(tailored, "_repo", returns(("o/percorso", "percorso")))
    monkeypatch.setattr(tailored, "_gh", lambda: ["gh"])
    monkeypatch.setattr(tailored, "_runs", returns(set[str]()))
    monkeypatch.setattr(tailored, "_new_run", returns("9"))
    real_capture = ctx.capture

    def capture(argv: list[str], **kwargs: Any) -> str:
        return "" if argv[0] == "gh" else real_capture(argv, **kwargs)

    monkeypatch.setattr(ctx, "capture", capture)
    monkeypatch.setattr(tailored, "follow_run", returns("failure"))
    with pytest.raises(TaskError, match="failure"):
        tailored.build_tailored(
            ctx, version="v0.1.1", system="windows", folder=str(tmp_path / "out")
        )
    assert not (tmp_path / "out").exists()


def test_the_version_is_remembered_until_a_newer_one(tmp_path: Path, qtbot: QtBot) -> None:
    """An older choice stays, and a new version takes its place."""
    root = _repo(tmp_path)
    _git(root, "tag", "v0.1.2")
    # Saved without the newest of then: it is not known to be a choice.
    params_store.save(str(root), "build_tailored", {"picks": {"version": "v0.1.1"}})
    panel = _panel(root, qtbot)
    assert panel.pick_value("version") == "v0.1.2"
    combo = panel._picks["version"]
    combo.setCurrentIndex(combo.findData("v0.1.1"))

    # With no newer version, another panel starts on the chosen one.
    again = _panel(root, qtbot)
    assert again.pick_value("version") == "v0.1.1"

    # One came out: with the panel open, and on opening another.
    _git(root, "tag", "v0.1.10")
    again.reload_catalogs()
    qtbot.waitUntil(lambda: again.pick_value("version") == "v0.1.10", timeout=10000)
    assert _panel(root, qtbot).pick_value("version") == "v0.1.10"
    params_store.flush()


def test_a_failed_query_keeps_the_chosen_version(tmp_path: Path, qtbot: QtBot) -> None:
    """With no list to compare, what is saved is not touched."""
    root = _repo(tmp_path)
    _git(root, "tag", "v0.1.2")
    saved = {"picks": {"version": "v0.1.1"}, "newest": {"version": "v0.1.2"}}
    params_store.save(str(root), "build_tailored", saved)
    panel = _panel(root, qtbot)
    version = next(a for a in panel.capability.axes if a.name == "version")
    version.values = []
    panel._persist()
    kept = params_store.load(str(root), "build_tailored") or {}
    assert kept["picks"]["version"] == "v0.1.1"
    assert kept["newest"]["version"] == "v0.1.2"
    params_store.flush()
