"""The apps of a repo, while its files change."""

from pathlib import Path

import pytest

from app.services import targets


def test_a_file_that_goes_while_it_is_read_is_looked_at_again(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """The app is found; a file that never opens fails."""
    app = tmp_path / "mobile"
    (app / "src").mkdir(parents=True)
    (app / "pyproject.toml").write_text("flet", encoding="utf-8")
    (app / "src" / "main.py").write_text("", encoding="utf-8")
    left = [2]
    real = targets.read_text

    def read_text(path: Path) -> str:
        if left[0]:
            left[0] -= 1
            raise FileNotFoundError(path)
        return real(path)

    monkeypatch.setattr(targets, "_PAUSE", 0)
    monkeypatch.setattr(targets, "read_text", read_text)
    assert targets.names_of(tmp_path, (targets.FLET_APP,)) == ["mobile"]
    left[0] = 100
    with pytest.raises(FileNotFoundError):
        targets.discover(tmp_path)
