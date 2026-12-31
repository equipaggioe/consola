"""Move the configuration of the repos to its encrypted files, once.

It goes away when it has been run (docs/planes/boveda.md). From
`desktop/`:

    uv run python scripts/encrypt_configs.py --new-key <folder>
    uv run python scripts/encrypt_configs.py --copy <copy> <repo>...
    uv run python scripts/encrypt_configs.py --copy <copy> --delete ...

The first makes the key, and its copy in the folder. The second
encrypts `config.env` and `config.previous.env` of each repo beside
them, reads each one again, with the key of the keyring and with its
copy, and compares. With `--delete`, and only if every one of every repo
is the same, it deletes the ones in plain text.
"""

from __future__ import annotations

import argparse
import sys
from getpass import getpass
from pathlib import Path

from app.services import vault
from app.services.envfile import CONSOLA_DIR, ensure_ignored
from app.services.errors import TaskError

FILES = {"config.env": "config.age", "config.previous.env": "config.previous.age"}


def say(text: str) -> None:
    """Write a line."""
    sys.stdout.write(f"{text}\n")


def renamed(text: str) -> str:
    """Return the text with the new name in its first line."""
    return text.replace("# .consola/config.env - ", "# .consola/config.age - ", 1)


def pairs(repo: Path) -> dict[Path, Path]:
    """Return each file in plain text of the repo, and its new one."""
    folder = repo / CONSOLA_DIR
    return {folder / old: folder / new for old, new in FILES.items() if (folder / old).is_file()}


def encrypt(repo: Path) -> dict[Path, Path]:
    """Encrypt the files of a repo beside the ones there are.

    One already encrypted has to say the same: it could be newer.
    """
    ensure_ignored(str(repo), *FILES.values())
    found = pairs(repo)
    for old, new in found.items():
        text = renamed(old.read_bytes().decode("utf-8"))
        there = vault.read(new)
        if there is None:
            vault.write(new, text)
        elif there != text:
            raise TaskError(f"{new} ya existe y no dice lo mismo que {old}: borra el que sobra")
    return found


def check(found: dict[Path, Path], copy: vault.x25519.Identity) -> None:
    """Stop if a file does not read the same with the two keys."""
    for old, new in found.items():
        text = renamed(old.read_bytes().decode("utf-8"))
        if vault.read(new) != text or vault.unseal(new, copy) != text:
            raise TaskError(f"{new} no se lee igual que {old}")


def move(repos: list[Path], copy: vault.x25519.Identity, *, delete: bool) -> None:
    """Encrypt and check every repo, and only then delete."""
    if str(copy) != str(vault.key()):
        raise TaskError("La copia es de otra clave que la del llavero de este equipo")
    missing = [str(repo) for repo in repos if not pairs(repo)]
    if missing:
        raise TaskError(f"Sin configuración en texto plano: {', '.join(missing)}")
    done = {repo: encrypt(repo) for repo in repos}
    for repo, found in done.items():
        check(found, copy)
        say(f"{repo.name}: {', '.join(new.name for new in found.values())}, igual al anterior")
    if not delete:
        say("No se borró nada. Con --delete se borran los de texto plano.")
        return
    for found in done.values():
        for old in found:
            old.unlink()
            say(f"Borrado: {old}")


def main(arguments: list[str] | None = None) -> int:
    """Run what the arguments ask for and return the exit code."""
    parser = argparse.ArgumentParser(description="Cifra la configuración de los repos.")
    way = parser.add_mutually_exclusive_group(required=True)
    way.add_argument("--new-key", type=Path, metavar="CARPETA")
    way.add_argument("--copy", type=Path, metavar="COPIA")
    parser.add_argument("--delete", action="store_true")
    parser.add_argument("repos", nargs="*", type=Path, metavar="REPO")
    args = parser.parse_args(arguments)
    if args.copy and not args.repos:
        parser.error("falta al menos un repo")
    try:
        password = getpass("Contraseña maestra: ")
        if args.new_key:
            if getpass("Otra vez: ") != password:
                raise TaskError("Las dos contraseñas no son iguales")
            say(f"Clave creada. Su copia: {vault.create(password, args.new_key.resolve())}")
        else:
            copy = vault.open_copy(password, args.copy)
            move([repo.resolve() for repo in args.repos], copy, delete=args.delete)
    except (TaskError, OSError, UnicodeDecodeError) as error:
        sys.stderr.write(f"{error}\n")
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
