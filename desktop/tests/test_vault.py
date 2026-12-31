"""The encrypted files and their key (`services/vault.py`)."""

import threading
from pathlib import Path

import keyring
import pytest
from keyring.backends import fail
from pyrage import decrypt, passphrase, x25519

from app.services import envfile, vault
from app.services.errors import TaskError
from app.services.vault import NoKeyError, OtherKeyError, VaultError
from tests.stubs import MemoryKeyring, use_keyring

PASSWORD = "caballo batería grapa"


@pytest.fixture
def connected(monkeypatch: pytest.MonkeyPatch) -> None:
    """Have Consola use the vault."""
    monkeypatch.setattr(vault, "CONNECTED", True)


# --- the files ---


def test_what_is_written_reads_back_and_is_not_in_the_file(tmp_path: Path) -> None:
    """Accents, line breaks and all, and nothing in plain text."""
    path = tmp_path / ".consola" / "config.age"
    text = "# Contraseña\nKEY=ñandú=1\n"
    vault.write(path, text)
    assert vault.read(path) == text
    assert b"KEY" not in path.read_bytes()
    assert path.read_bytes().startswith(b"age-encryption.org/v1\n")


def test_an_absent_file_is_none(tmp_path: Path) -> None:
    """It is not an empty text: nothing was ever saved."""
    assert vault.read(tmp_path / "config.age") is None


def test_a_file_of_another_key_does_not_open_nor_is_written_over(tmp_path: Path) -> None:
    """It says it is another key, and what there was stays."""
    path = tmp_path / "config.age"
    vault.write(path, "A=1\n")
    before = path.read_bytes()
    use_keyring()
    with pytest.raises(OtherKeyError, match="otra clave"):
        vault.read(path)
    with pytest.raises(OtherKeyError):
        vault.write(path, "A=2\n")
    assert path.read_bytes() == before


@pytest.mark.parametrize("damage", ["cut", "changed", "empty", "plain"])
def test_a_damaged_file_does_not_open_nor_is_written_over(tmp_path: Path, damage: str) -> None:
    """A cut or changed file stops, and does not read as empty."""
    path = tmp_path / "config.age"
    vault.write(path, "A=1\n")
    sealed = path.read_bytes()
    broken = {
        "cut": sealed[:-3],
        "changed": sealed[:-1] + bytes([sealed[-1] ^ 1]),
        "empty": b"",
        "plain": b"A=1\n",
    }[damage]
    path.write_bytes(broken)
    with pytest.raises(VaultError, match="está dañado"):
        vault.read(path)
    with pytest.raises(VaultError, match="está dañado"):
        vault.write(path, "A=2\n")
    assert path.read_bytes() == broken


def test_a_cut_while_writing_leaves_the_one_before(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Nor does the half-written one stay beside it."""
    path = tmp_path / "config.age"
    vault.write(path, "A=1\n")

    def cut(self: Path, target: Path) -> Path:
        del self, target
        raise OSError("sin espacio")

    with monkeypatch.context() as patched:
        patched.setattr(Path, "replace", cut)
        with pytest.raises(VaultError, match="sin espacio"):
            vault.write(path, "A=2\n")
    assert vault.read(path) == "A=1\n"
    assert [p.name for p in tmp_path.iterdir()] == ["config.age"]


# --- the key ---


def test_without_a_key_nothing_opens(tmp_path: Path) -> None:
    """It says the key is missing, for reading and for writing."""
    path = tmp_path / "config.age"
    vault.write(path, "A=1\n")
    use_keyring(key=False)
    with pytest.raises(NoKeyError, match="Falta la clave"):
        vault.read(path)
    with pytest.raises(NoKeyError):
        vault.write(tmp_path / "otro.age", "A=2\n")
    assert not (tmp_path / "otro.age").exists()


def test_without_a_keyring_it_says_so() -> None:
    """A server or WSL has none, and the key goes nowhere else."""
    keyring.set_keyring(fail.Keyring())
    vault._key = None
    with pytest.raises(VaultError, match="no tiene un llavero activo") as error:
        vault.key()
    assert not isinstance(error.value, NoKeyError)


def test_the_keyring_is_read_once(memory_keyring: MemoryKeyring) -> None:
    """Later on, the process has it."""
    first = vault.key()
    memory_keyring.kept.clear()
    assert vault.key() is first


def test_several_threads_open_with_the_same_key(tmp_path: Path) -> None:
    """Each task reads the configuration in its own thread."""
    path = tmp_path / "config.age"
    vault.write(path, "A=1\n")
    vault._key = None
    read: list[str | None] = []
    threads = [threading.Thread(target=lambda: read.append(vault.read(path))) for _ in range(8)]
    for thread in threads:
        thread.start()
    for thread in threads:
        thread.join()
    assert read == ["A=1\n"] * 8


def test_the_copy_and_its_password_open_on_another_machine(tmp_path: Path) -> None:
    """The file of one machine opens on another with the copy alone."""
    use_keyring(key=False)
    copy = vault.create(PASSWORD, tmp_path)
    path = tmp_path / "config.age"
    vault.write(path, "A=1\n")
    use_keyring(key=False)
    vault.restore(PASSWORD, copy)
    assert vault.read(path) == "A=1\n"


def test_the_copy_is_the_file_of_age_keygen(tmp_path: Path) -> None:
    """So `age -d -i` takes it: comments, and the key in its line."""
    use_keyring(key=False)
    copy = vault.create(PASSWORD, tmp_path)
    text = passphrase.decrypt(copy.read_bytes(), vault._normal(PASSWORD)).decode()
    lines = text.splitlines()
    assert lines[0].startswith("# created: ")
    assert lines[1].startswith("# public key: age1")
    assert lines[2].startswith("AGE-SECRET-KEY-1")
    path = tmp_path / "config.age"
    vault.write(path, "A=1\n")
    assert decrypt(path.read_bytes(), [x25519.Identity.from_str(lines[2])]) == b"A=1\n"


def test_a_wrong_password_brings_nothing(tmp_path: Path) -> None:
    """The keyring stays without a key."""
    use_keyring(key=False)
    copy = vault.create(PASSWORD, tmp_path)
    memory = use_keyring(key=False)
    with pytest.raises(VaultError, match="la contraseña no es la suya"):
        vault.restore("otra contraseña", copy)
    assert not memory.kept


def test_the_password_is_the_same_typed_in_another_form(tmp_path: Path) -> None:
    """An accent can come as one character or as two."""
    use_keyring(key=False)
    copy = vault.create("conten\u0303ido", tmp_path)
    use_keyring(key=False)
    vault.restore("conte\u00f1ido", copy)


@pytest.mark.parametrize("case", ["key", "short", "copy"])
def test_a_new_key_never_replaces_one(tmp_path: Path, case: str) -> None:
    """Nor the one there is, nor the copy of another."""
    memory = use_keyring(key=case == "key")
    before = dict(memory.kept)
    if case == "copy":
        (tmp_path / vault.COPY_NAME).write_bytes(b"otra")
    with pytest.raises(VaultError):
        vault.create("corta" if case == "short" else PASSWORD, tmp_path)
    assert memory.kept == before
    left = [p.read_bytes() for p in tmp_path.iterdir()]
    assert left == ([b"otra"] if case == "copy" else [])


def test_a_keyring_that_fails_leaves_no_copy(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """The copy of a key that nothing uses would only confuse."""
    memory = use_keyring(key=False)

    def forget(service: str, username: str, password: str) -> None:
        del service, username, password

    monkeypatch.setattr(memory, "set_password", forget)
    with pytest.raises(VaultError, match="no devuelve la clave"):
        vault.create(PASSWORD, tmp_path)
    assert not list(tmp_path.iterdir())


def test_the_key_is_replaced_only_for_one_that_opens_the_file(tmp_path: Path) -> None:
    """Bringing any other would close the repos that open now."""
    copies: list[Path] = []
    for name in ("una", "otra"):
        use_keyring(key=False)
        (tmp_path / name).mkdir()
        copies.append(vault.create(PASSWORD, tmp_path / name))
    path = tmp_path / "config.age"
    vault.write(path, "A=1\n")
    memory = use_keyring()
    before = dict(memory.kept)
    with pytest.raises(VaultError, match="ya tiene la clave"):
        vault.restore(PASSWORD, copies[1])
    with pytest.raises(OtherKeyError):
        vault.restore(PASSWORD, copies[0], path)
    assert memory.kept == before
    vault.restore(PASSWORD, copies[1], path)
    assert vault.read(path) == "A=1\n"


# --- the configuration of a repo ---


@pytest.mark.usefixtures("connected")
def test_the_configuration_is_saved_encrypted(tmp_path: Path) -> None:
    """The same text, in `config.age`, out of the commits."""
    path = Path(envfile.save_config(str(tmp_path), {"VPS_IP": "203.0.113.5"}))
    assert path == tmp_path / ".consola" / "config.age"
    assert envfile.load_config(str(tmp_path))["VPS_IP"] == "203.0.113.5"
    text = envfile.config_text(str(tmp_path))
    assert text is not None
    assert envfile.is_current(text)
    ignored = (tmp_path / ".consola" / ".gitignore").read_text(encoding="utf-8").splitlines()
    assert "config.age" in ignored
    assert not (tmp_path / ".consola" / "config.env").exists()


@pytest.mark.usefixtures("connected")
def test_a_configuration_that_does_not_open_is_never_empty(tmp_path: Path) -> None:
    """Reading stops, and so does saving over it."""
    assert envfile.load_config(str(tmp_path)) == {}
    envfile.save_config(str(tmp_path), {"VPS_IP": "203.0.113.5"})
    use_keyring()
    with pytest.raises(TaskError):
        envfile.load_config(str(tmp_path))
    with pytest.raises(TaskError):
        envfile.Config.for_project(str(tmp_path))
    with pytest.raises(TaskError):
        envfile.save_config(str(tmp_path), {})


@pytest.mark.usefixtures("connected")
def test_the_replaced_values_pile_up_encrypted(tmp_path: Path) -> None:
    """Each time adds its own, under its date."""
    envfile.keep_previous(str(tmp_path), {"A": "uno"})
    path = Path(envfile.keep_previous(str(tmp_path), {"A": "dos"}))
    assert path.name == "config.previous.age"
    lines = (vault.read(path) or "").splitlines()
    assert lines[1::2] == ["A=uno", "A=dos"]
    ignored = (tmp_path / ".consola" / ".gitignore").read_text(encoding="utf-8")
    assert "config.previous.age" in ignored
