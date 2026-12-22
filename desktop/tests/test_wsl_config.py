"""«Memoria de WSL»: `.wslconfig`."""

import pytest

from app.services import memory, wsl_config

GB = 2**30


@pytest.fixture(autouse=True)
def _sixteen_gb(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(memory, "total_ram", lambda: 16 * GB)


def test_the_memory_and_the_reclaim_go_in_their_sections() -> None:
    """In a file without them, each in its section, made at the end."""
    text = wsl_config.settled("", "6 GB")
    assert text == "[wsl2]\nmemory=6144MB\n\n[experimental]\nautoMemoryReclaim=dropCache\n"
    assert wsl_config.limit(text) == 6 * GB


def test_the_rest_of_the_file_stays() -> None:
    """Comments, other keys and sections; a key there changes."""
    before = (
        "# mine\n[wsl2]\nprocessors=4\nMemory=2GB\n\n[experimental]\nsparseVhd=true\n\n"
        "[other]\nx=1\n"
    )
    after = wsl_config.settled(before, "25%")
    assert after == (
        "# mine\n[wsl2]\nprocessors=4\nmemory=4096MB\n\n[experimental]\nsparseVhd=true\n"
        "autoMemoryReclaim=dropCache\n\n[other]\nx=1\n"
    )
    assert wsl_config.settled(after, "25%") == after


def test_an_empty_cap_leaves_half_of_the_ram() -> None:
    """`memory` goes, as WSL takes it without one."""
    text = wsl_config.settled("[wsl2]\nmemory=4GB\n", "")
    assert wsl_config.read(text, "wsl2", "memory") == ""
    assert wsl_config.limit(text) == 8 * GB
    with pytest.raises(ValueError, match="no es un tope"):
        wsl_config.settled("", "mucha")


def test_with_no_cap_wsl_takes_half_of_the_ram_as_a_size(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """The watermark of «Memoria de WSL»: a value, not a phrase."""
    assert wsl_config.default() == "8G"
    monkeypatch.setattr(memory, "total_ram", lambda: 31 * GB)
    assert wsl_config.default() == "15.5G"
    assert memory.normalize(wsl_config.default()) == "15.5G"
