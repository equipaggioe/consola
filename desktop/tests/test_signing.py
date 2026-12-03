"""The upload key of config.env: it signs a build and goes to GitHub."""

import base64
from pathlib import Path
from typing import Any

import pytest

from app.services import toolchain
from app.services.context import TaskContext
from app.services.envfile import Config
from app.services.errors import MissingConfig
from app.services.projects import Project
from app.services.tasks import builders, vps_release

STORE = b"\xfe\xed\xfe\xed keystore"
SIGNING = {
    "UPLOAD_KEYSTORE": base64.b64encode(STORE).decode(),
    "UPLOAD_STORE_PASSWORD": "store-secret",
    "UPLOAD_KEY_ALIAS": "upload",
    "UPLOAD_KEY_PASSWORD": "key-secret",
}


def context(root: Path, values: dict[str, str]) -> tuple[TaskContext, list[str]]:
    """Return a context on the repo with those keys, and its log."""
    messages: list[str] = []
    ctx = TaskContext(
        "build_flutter",
        project=Project("repo", str(root), ""),
        config=Config(values),
        log_sink=lambda msg, level: messages.append(msg),
    )
    return ctx, messages


def test_without_the_key_the_build_is_not_signed(tmp_path: Path) -> None:
    """Without UPLOAD_KEYSTORE, or off Android, nothing is written."""
    ctx, _ = context(tmp_path, {})
    with builders._signing(ctx, tmp_path, toolchain.FLUTTER, "apk") as env:
        assert env == {}
        assert not (tmp_path / "android/key.properties").exists()
    ctx, _ = context(tmp_path, SIGNING)
    with builders._signing(ctx, tmp_path, toolchain.FLUTTER, "web") as env:
        assert env == {}
        assert not (tmp_path / "android/key.properties").exists()


def test_flutter_signs_with_a_key_properties_only_for_the_build(tmp_path: Path) -> None:
    """key.properties names the key during the build, and then goes."""
    (tmp_path / "android").mkdir()
    ctx, _ = context(tmp_path, SIGNING)
    properties = tmp_path / "android/key.properties"
    with builders._signing(ctx, tmp_path, toolchain.FLUTTER, "aab") as env:
        assert env == {}
        lines = dict(
            line.split("=", 1) for line in properties.read_text(encoding="utf-8").splitlines()
        )
        assert Path(lines["storeFile"]).read_bytes() == STORE
        assert lines["storePassword"] == "store-secret"
        assert lines["keyAlias"] == "upload"
        assert lines["keyPassword"] == "key-secret"
        store = Path(lines["storeFile"])
    assert not properties.exists()
    assert not store.exists()


def test_a_key_properties_of_the_app_stays(tmp_path: Path) -> None:
    """An app with its own key.properties signs with it, untouched."""
    properties = tmp_path / "android/key.properties"
    properties.parent.mkdir()
    properties.write_text("storeFile=mine.jks\n", encoding="utf-8")
    ctx, messages = context(tmp_path, SIGNING)
    with builders._signing(ctx, tmp_path, toolchain.FLUTTER, "apk"):
        pass
    assert properties.read_text(encoding="utf-8") == "storeFile=mine.jks\n"
    assert any("key.properties" in message for message in messages)


def test_flet_signs_with_its_variables(tmp_path: Path) -> None:
    """Flet receives the key and its passwords in its variables."""
    ctx, _ = context(tmp_path, SIGNING)
    with builders._signing(ctx, tmp_path, toolchain.FLET, "apk") as env:
        assert Path(env["FLET_ANDROID_SIGNING_KEY_STORE"]).read_bytes() == STORE
        assert env["FLET_ANDROID_SIGNING_KEY_STORE_PASSWORD"] == "store-secret"
        assert env["FLET_ANDROID_SIGNING_KEY_ALIAS"] == "upload"
        assert env["FLET_ANDROID_SIGNING_KEY_PASSWORD"] == "key-secret"
    assert not Path(env["FLET_ANDROID_SIGNING_KEY_STORE"]).exists()


def test_a_key_without_its_passwords_stops(tmp_path: Path) -> None:
    """UPLOAD_KEYSTORE without the rest asks for the rest."""
    ctx, _ = context(tmp_path, {"UPLOAD_KEYSTORE": SIGNING["UPLOAD_KEYSTORE"]})
    with pytest.raises(MissingConfig), builders._signing(ctx, tmp_path, toolchain.FLUTTER, "apk"):
        pass


def test_the_key_goes_to_the_secrets_of_the_repo(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Each key goes by stdin to gh secret set, out of the log."""
    ctx, messages = context(tmp_path, SIGNING)
    calls: list[tuple[list[str], Any]] = []
    monkeypatch.setattr(vps_release, "_gh", lambda: ["gh"])

    def repo(root: Path) -> tuple[str, str]:
        return "owner/repo", "repo"

    def run(argv: list[str], **kwargs: Any) -> int:
        calls.append((list(argv), kwargs["stdin_text"]))
        return 0

    monkeypatch.setattr(vps_release, "_repo", repo)
    monkeypatch.setattr(ctx, "run", run)
    vps_release.upload_signing(ctx)
    assert calls == [
        (["gh", "secret", "set", key, "--repo", "owner/repo"], value)
        for key, value in SIGNING.items()
    ]
    assert not any("secret" in message and "-secret" in message for message in messages)
