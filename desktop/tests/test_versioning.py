"""The version every piece declares, raised before the tag."""

import subprocess
from pathlib import Path

import pytest

from app.services import versioning
from app.services.context import TaskContext
from app.services.errors import TaskError
from app.services.projects import Project
from app.services.tasks import vps_release


def _repo(root: Path) -> Path:
    """Return a committed repo with a web, Flutter and Android."""
    (root / "web").mkdir()
    (root / "web/package.json").write_text(
        '{\n\t"name": "web",\n\t"version": "0.1.0",\n\t"devDependencies": {\n'
        '\t\t"vite": "8.3.8"\n\t}\n}\n',
        encoding="utf-8",
    )
    (root / "mobile-customer").mkdir()
    (root / "mobile-customer/pubspec.yaml").write_text(
        "name: customer\nversion: 0.1.0+7\n", encoding="utf-8"
    )
    (root / "mobile/app").mkdir(parents=True)
    (root / "mobile/app/build.gradle.kts").write_text(
        'android {\n    defaultConfig {\n        versionCode = 3\n        versionName = "0.1.0"\n'
        "    }\n}\n",
        encoding="utf-8",
    )
    (root / "packages/shared").mkdir(parents=True)
    (root / "packages/shared/pubspec.yaml").write_text(
        "name: shared\nversion: 9.9.9\n", encoding="utf-8"
    )
    for command in (
        ["git", "init", "-q", "-b", "main"],
        ["git", "add", "."],
        ["git", "-c", "user.name=p", "-c", "user.email=p@p", "commit", "-q", "-m", "a"],
    ):
        subprocess.run(command, cwd=root, check=True)
    return root


def _context(root: Path) -> TaskContext:
    return TaskContext(
        "publish_release",
        project=Project("repo", str(root), ""),
        log_sink=lambda text, level: None,
        ask_sink=lambda question, kind, danger, expect: "",
    )


def test_the_pieces_are_the_folders_that_are_not_packages(tmp_path: Path) -> None:
    """packages/ is out: a canonical package is copied unedited."""
    root = _repo(tmp_path)
    assert [m.relative_to(root).as_posix() for m in versioning.piece_manifests(root)] == [
        "mobile/app/build.gradle.kts",
        "mobile-customer/pubspec.yaml",
        "web/package.json",
    ]


def test_the_version_changes_and_the_build_number_rises(tmp_path: Path) -> None:
    """Each manifest keeps its format, and package.json its tabs."""
    root = _repo(tmp_path)
    for manifest in versioning.piece_manifests(root):
        versioning.set_version(manifest, "0.2.0")
        versioning.raise_build(manifest)
    assert '\t"version": "0.2.0",' in (root / "web/package.json").read_text(encoding="utf-8")
    assert "version: 0.2.0+8" in (root / "mobile-customer/pubspec.yaml").read_text(
        encoding="utf-8"
    )
    gradle = (root / "mobile/app/build.gradle.kts").read_text(encoding="utf-8")
    assert "versionCode = 4" in gradle
    assert 'versionName = "0.2.0"' in gradle


def test_raising_the_version_commits_it(tmp_path: Path) -> None:
    """The commit carries the manifests; once more, nothing."""
    root = _repo(tmp_path)
    ctx = _context(root)
    subprocess.run(["git", "config", "user.name", "p"], cwd=root, check=True)
    subprocess.run(["git", "config", "user.email", "p@p"], cwd=root, check=True)
    vps_release.raise_version(ctx, "0.1.1")
    log = subprocess.run(
        ["git", "log", "--format=%s", "--name-only", "-1"],
        cwd=root,
        check=True,
        capture_output=True,
        encoding="utf-8",
    ).stdout
    assert "Sube la versión a 0.1.1" in log
    assert "web/package.json" in log
    vps_release.raise_version(ctx, "0.1.1")
    assert "version: 0.1.1+8" in (root / "mobile-customer/pubspec.yaml").read_text(
        encoding="utf-8"
    )


def test_a_manifest_with_changes_of_its_own_stops_it(tmp_path: Path) -> None:
    """The commit would take changes that are not the version."""
    root = _repo(tmp_path)
    (root / "mobile-customer/pubspec.yaml").write_text(
        "name: customer\nversion: 0.1.0+7\ndescription: x\n", encoding="utf-8"
    )
    with pytest.raises(TaskError, match="pubspec.yaml"):
        vps_release.raise_version(_context(root), "0.1.1")
