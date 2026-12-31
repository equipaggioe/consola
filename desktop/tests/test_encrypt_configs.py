"""Moving the configuration to its encrypted files, once.

It goes away with `scripts/encrypt_configs.py`.
"""

import importlib.util
from pathlib import Path
from typing import Any

import pytest

from app.services import envfile, vault
from tests.stubs import use_keyring

PASSWORD = "caballo batería grapa"


def _script() -> Any:
    """Load the script: `scripts/` is not a package of the app."""
    path = Path(__file__).parents[1] / "scripts" / "encrypt_configs.py"
    spec = importlib.util.spec_from_file_location("encrypt_configs", path)
    assert spec is not None
    assert spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


encrypt_configs = _script()


@pytest.fixture
def copy(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Path:
    """Return the copy of the key made with `--new-key`."""

    def ask(prompt: str) -> str:
        del prompt
        return PASSWORD

    monkeypatch.setattr(encrypt_configs, "getpass", ask)
    use_keyring(key=False)
    folder = tmp_path / "copia"
    folder.mkdir()
    assert encrypt_configs.main(["--new-key", str(folder)]) == 0
    return folder / vault.COPY_NAME


def _repo(tmp_path: Path, name: str, previous: str = "") -> Path:
    repo = tmp_path / name
    envfile.save_config(str(repo), {"VPS_IP": "203.0.113.5", "SUDO_PASSWORD": f"ñ {name}"})
    if previous:
        path = repo / ".consola" / "config.previous.env"
        path.write_bytes(previous.encode())
    return repo


def _names(repo: Path) -> set[str]:
    return {p.name for p in (repo / ".consola").iterdir()} - {".gitignore"}


@pytest.fixture(autouse=True)
def in_plain_text(monkeypatch: pytest.MonkeyPatch) -> None:
    """Start as Consola is before the move."""
    monkeypatch.setattr(vault, "CONNECTED", False)


def test_the_values_are_the_same_before_and_after(
    tmp_path: Path, copy: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Without `--delete` both stay; with it, only the encrypted."""
    repos = [_repo(tmp_path, "uno", "# ayer\r\nA=viejo\r\n"), _repo(tmp_path, "dos")]
    before = [envfile.load_config(str(repo)) for repo in repos]
    arguments = ["--copy", str(copy), *map(str, repos)]
    assert encrypt_configs.main(arguments) == 0
    assert _names(repos[0]) == {*encrypt_configs.FILES, *encrypt_configs.FILES.values()}
    assert encrypt_configs.main([*arguments, "--delete"]) == 0
    assert _names(repos[0]) == set(encrypt_configs.FILES.values())
    assert _names(repos[1]) == {"config.age"}
    monkeypatch.setattr(vault, "CONNECTED", True)
    assert [envfile.load_config(str(repo)) for repo in repos] == before
    # Consola does not ask to write them again.
    text = envfile.config_text(str(repos[0]))
    assert text is not None
    assert envfile.is_current(text)
    assert vault.read(repos[0] / ".consola" / "config.previous.age") == "# ayer\r\nA=viejo\r\n"
    ignored = (repos[0] / ".consola" / ".gitignore").read_text(encoding="utf-8").splitlines()
    assert {"config.age", "config.previous.age"} <= set(ignored)


def test_one_that_changed_since_deletes_none(
    tmp_path: Path, copy: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    """Every repo is compared before any is deleted."""
    repos = [_repo(tmp_path, "uno"), _repo(tmp_path, "dos")]
    arguments = ["--copy", str(copy), *map(str, repos)]
    assert encrypt_configs.main(arguments) == 0
    envfile.save_config(str(repos[1]), {"VPS_IP": "203.0.113.9"})
    assert encrypt_configs.main([*arguments, "--delete"]) == 1
    assert "no dice lo mismo" in capsys.readouterr().err
    assert all("config.env" in _names(repo) for repo in repos)


def test_the_copy_of_another_key_moves_nothing(
    tmp_path: Path, copy: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    """The copy has to open what is left."""
    repo = _repo(tmp_path, "uno")
    use_keyring()
    assert encrypt_configs.main(["--copy", str(copy), "--delete", str(repo)]) == 1
    assert "otra clave" in capsys.readouterr().err
    assert _names(repo) == {"config.env"}


def test_a_folder_that_is_not_a_repo_moves_nothing(
    tmp_path: Path, copy: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    """A path with a typo is not left out in silence."""
    repo = _repo(tmp_path, "uno")
    assert encrypt_configs.main(["--copy", str(copy), str(repo), str(tmp_path / "unn")]) == 1
    assert "Sin configuración" in capsys.readouterr().err
    assert _names(repo) == {"config.env"}
