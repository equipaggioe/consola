"""The certificates of Play: what comes from them, and their rows."""

import base64
import hashlib
import io
import json
import zipfile
from pathlib import Path

import pytest
from PySide6.QtCore import QSettings, Qt
from pytestqt.qtbot import QtBot

from app.services import envfile, palettes, play
from app.services.context import TaskContext
from app.services.envfile import Config
from app.services.errors import TaskError
from app.services.projects import Project
from app.services.tasks import play as tasks
from app.widgets.env_panel import EnvPanel
from app.widgets.file_row import FileRow
from app.widgets.files_row import FilesRow
from app.widgets.load_row import LoadRow

UPLOAD = b"\x30upload"
FIELDS = ("app_origins", "sms_hashes")
LINKS = """[
	{
		"relation": ["delegate_permission/common.get_login_creds"],
		"target": {
			"namespace": "android_app",
			"package_name": "demo.one",
			"sha256_cert_fingerprints": [
				"AA:BB"
			]
		}
	}
]
"""


def certs(mark: str) -> tuple[bytes, ...]:
    """Return three made-up certificates."""
    return tuple(f"0{mark}{n}".encode() for n in range(3))


def bundle(found: tuple[bytes, ...], names: tuple[str, ...] = play.MEMBERS) -> bytes:
    """Return the zip Play would give with them."""
    file = io.BytesIO()
    with zipfile.ZipFile(file, "w") as archive:
        for name, each in zip(names, found, strict=False):
            archive.writestr(name, each)
    return file.getvalue()


def b64(data: bytes) -> str:
    """Return it as config.env keeps it."""
    return base64.b64encode(data).decode()


@pytest.fixture
def repo(tmp_path: Path) -> Path:
    """Return a repo with two Android apps and a server."""
    root = tmp_path / "demo"
    for piece, package in (("mobile-one", "demo.one"), ("mobile-two", "demo.two")):
        folder = root / piece / "android" / "app"
        folder.mkdir(parents=True)
        (folder / "build.gradle.kts").write_text(
            f'android {{\n    namespace = "x"\n    applicationId = "{package}"\n}}\n',
            encoding="utf-8",
        )
    (root / "mobile-shared").mkdir()
    folder = root / "server" / "src" / "app"
    folder.mkdir(parents=True)
    (folder / "config.py").write_text(
        "class Settings(BaseSettings):\n    app_origins: list[str]\n"
        "    firebase_credentials: dict[str, str]\n    sms_hashes: dict[str, str]\n",
        encoding="utf-8",
    )
    return root


def context(root: Path, **values: str) -> tuple[TaskContext, list[str]]:
    """Return a context on the repo, and its log."""
    messages: list[str] = []
    ctx = TaskContext(
        "load_credentials",
        project=Project("demo", str(root), ""),
        config=Config(values),
        log_sink=lambda msg, level: messages.append(msg),
    )
    return ctx, messages


@pytest.fixture
def own_key(monkeypatch: pytest.MonkeyPatch) -> dict[str, str]:
    """Replace keytool, and return the upload key's keys."""

    def upload(ctx: TaskContext) -> bytes:
        del ctx
        return UPLOAD

    monkeypatch.setattr(tasks, "upload_certificate", upload)
    return {"UPLOAD_KEYSTORE": b64(b"jks")}


def test_the_apps_are_the_folders_with_an_application_id(repo: Path) -> None:
    """A folder without Gradle, like a shared package, is no app."""
    assert play.apps(repo) == {"mobile-one": "demo.one", "mobile-two": "demo.two"}


def test_the_data_of_a_certificate() -> None:
    """The three forms come from the same certificate."""
    digest = hashlib.sha256(UPLOAD).digest()
    assert play.fingerprint(UPLOAD) == digest.hex(":").upper()
    value = play.origin(UPLOAD).removeprefix("android:apk-key-hash:")
    assert "=" not in value
    assert base64.urlsafe_b64decode(value + "=") == digest
    expected = hashlib.sha256(f"demo.one {UPLOAD.hex()}".encode()).digest()[:9]
    assert play.sms_hash("demo.one", UPLOAD) == base64.b64encode(expected).decode()[:11]


def test_only_the_zip_of_play_is_taken() -> None:
    """Another file, or a zip without the three, says why."""
    assert play.certificates(bundle(certs("a"))) == certs("a")
    with pytest.raises(TaskError, match="No es un zip"):
        play.certificates(b"text")
    with pytest.raises(TaskError, match=r"le falta hybrid_pqc_cert\.der"):
        play.certificates(bundle(certs("a"), play.MEMBERS[:2]))
    with pytest.raises(TaskError, match="no son certificados"):
        play.certificates(bundle((b"x", b"y", b"z")))


def test_both_apps_give_every_datum(repo: Path, own_key: dict[str, str]) -> None:
    """The upload key goes once, and the SMS takes the first of Play."""
    zips = {"mobile-one": b64(bundle(certs("a"))), "mobile-two": b64(bundle(certs("b")))}
    ctx, _ = context(repo, PLAY_CERTIFICATES=json.dumps(zips), **own_key)
    changed, found = tasks.derive(ctx, FIELDS)
    every = [UPLOAD, *certs("a"), *certs("b")]
    assert json.loads(changed["APP_ORIGINS"]) == [play.origin(each) for each in every]
    assert json.loads(changed["SMS_HASHES"]) == {
        "mobile-one": play.sms_hash("demo.one", certs("a")[0]),
        "mobile-two": play.sms_hash("demo.two", certs("b")[0]),
    }
    assert found.fingerprints["demo.two"] == [
        play.fingerprint(each) for each in (UPLOAD, *certs("b"))
    ]
    # Computed again with what it gave, nothing changes.
    again, _ = context(repo, PLAY_CERTIFICATES=json.dumps(zips), **own_key, **changed)
    assert tasks.derive(again, FIELDS)[0] == {}


def test_an_app_without_its_zip_takes_the_upload_key(repo: Path, own_key: dict[str, str]) -> None:
    """It says which one is missing."""
    zips = json.dumps({"mobile-one": b64(bundle(certs("a")))})
    ctx, messages = context(repo, PLAY_CERTIFICATES=zips, **own_key)
    changed, _ = tasks.derive(ctx, FIELDS)
    assert json.loads(changed["SMS_HASHES"])["mobile-two"] == play.sms_hash("demo.two", UPLOAD)
    assert any("mobile-two" in message for message in messages)
    ctx, _ = context(repo, PLAY_CERTIFICATES=zips)
    with pytest.raises(TaskError, match="mobile-two"):
        tasks.derive(ctx, FIELDS)


def test_without_certificates_what_is_written_stays(repo: Path) -> None:
    """It says so, and a repo without the fields is not told."""
    ctx, messages = context(repo, APP_ORIGINS="[]")
    assert tasks.derive(ctx, FIELDS)[0] == {}
    assert any("mobile-one, mobile-two" in message for message in messages)
    ctx, messages = context(repo)
    assert tasks.derive(ctx, ("contact",))[0] == {}
    assert messages == []


def test_only_the_fingerprints_of_assetlinks_change(repo: Path) -> None:
    """The file keeps its form, and a second time nothing changes."""
    after = play.assetlinks(LINKS, {"demo.one": ["CC", "DD"], "demo.two": ["EE"]})
    assert after == LINKS.replace('"AA:BB"', '"CC",\n\t\t\t\t"DD"')
    path = repo / play.ASSETLINKS
    found = play.Signing([], {}, {"demo.one": ["CC", "DD"]})
    ctx, messages = context(repo)
    tasks.write_assetlinks(ctx, found)
    assert not path.exists()
    path.parent.mkdir(parents=True)
    path.write_bytes(LINKS.encode())
    tasks.write_assetlinks(ctx, found)
    assert path.read_bytes().decode() == after
    assert len(messages) == 1
    tasks.write_assetlinks(ctx, found)
    assert len(messages) == 1


@pytest.fixture
def form(repo: Path, tmp_path: Path, qtbot: QtBot) -> EnvPanel:
    """Return the form of the repo."""
    QSettings.setDefaultFormat(QSettings.Format.IniFormat)
    QSettings.setPath(QSettings.Format.IniFormat, QSettings.Scope.UserScope, str(tmp_path))
    panel = EnvPanel(Project("demo", str(repo), next(iter(palettes.THEMES))))
    qtbot.addWidget(panel)
    return panel


def test_each_app_loads_its_own_zip(form: EnvPanel, repo: Path, tmp_path: Path) -> None:
    """A row changes only its app, and Save keeps both."""
    row = form.rows[play.CERTIFICATES]
    assert isinstance(row, FilesRow)
    assert [piece.field.text() for piece in row.files.values()] == ["falta", "falta"]  # pyrefly: ignore
    for piece, mark in (("mobile-one", "a"), ("mobile-two", "b")):
        path = tmp_path / f"{mark}.zip"
        path.write_bytes(bundle(certs(mark)))
        row.files[piece].load(str(path))
    form.save()
    kept = json.loads(envfile.load_config(str(repo))[play.CERTIFICATES])
    assert kept == {"mobile-one": b64(bundle(certs("a"))), "mobile-two": b64(bundle(certs("b")))}
    row.files["mobile-one"].clear()
    assert json.loads(row.value()) == {"mobile-two": b64(bundle(certs("b")))}
    form.reload()
    assert json.loads(row.value()) == kept


def test_a_wrong_file_is_refused(form: EnvPanel, tmp_path: Path, qtbot: QtBot) -> None:
    """Neither another file nor the zip of another app is taken."""
    row = form.rows[play.CERTIFICATES]
    assert isinstance(row, FilesRow)
    good, bad = tmp_path / "good.zip", tmp_path / "bad.zip"
    good.write_bytes(bundle(certs("a")))
    bad.write_text("text", encoding="utf-8")
    row.files["mobile-one"].load(str(good))
    before = row.value()
    for path, reason in ((good, "mobile-one"), (bad, "zip")):
        with qtbot.waitSignal(form.notice) as notice:
            row.files["mobile-two"].load(str(path))
        assert notice.args is not None
        assert reason in notice.args[0]
        assert notice.args[1] == "error"
    assert row.value() == before


def test_a_value_that_cannot_be_read_is_not_erased(form: EnvPanel) -> None:
    """Saving the form writes it back as it was."""
    row = form.rows[play.CERTIFICATES]
    row.set_value("{broken")
    assert row.value() == "{broken"


def test_the_upload_key_and_firebase_load_their_file(
    form: EnvPanel, tmp_path: Path, qtbot: QtBot
) -> None:
    """The key goes in base64, and the account on one line."""
    store, account = tmp_path / "upload.jks", tmp_path / "account.json"
    store.write_bytes(b"\xfe\xed")
    account.write_text('{\n  "key": "a\\nb"\n}\n', encoding="utf-8")
    key, firebase = form.rows["UPLOAD_KEYSTORE"], form.rows["FIREBASE_CREDENTIALS"]
    assert isinstance(key, FileRow)
    assert isinstance(firebase, LoadRow)
    key.load(str(store))
    firebase.load(str(account))
    assert key.value() == b64(b"\xfe\xed")
    assert firebase.value() == '{"key":"a\\nb"}'
    qtbot.keyClick(key.field, Qt.Key.Key_Delete)
    assert key.value() == ""


def test_a_repo_without_android_apps_shows_no_signing(tmp_path: Path, qtbot: QtBot) -> None:
    """Its form has neither the upload key nor the certificates."""
    root = tmp_path / "plain"
    root.mkdir()
    panel = EnvPanel(Project("plain", str(root), next(iter(palettes.THEMES))))
    qtbot.addWidget(panel)
    assert panel.rows["UPLOAD_KEYSTORE"].isHidden()
    assert panel.rows[play.CERTIFICATES].isHidden()
    assert not panel.rows["VPS_IP"].isHidden()
