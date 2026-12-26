"""The secrets another provider gives (ADR-0143).

Stripe, gcloud, Cloudflare and the DNS are replaced: these cover what
each one is asked, in which order, and what is left of the old one.
"""

import json
from collections.abc import Callable
from pathlib import Path
from urllib.parse import parse_qsl

import pytest

from app.api import dns, http
from app.services import canone, envfile, issued, process
from app.services.catalog import SECRETS, queried_marks, queried_values
from app.services.context import TaskContext
from app.services.envfile import Config
from app.services.errors import TaskError
from app.services.projects import Project
from app.services.tasks import issue, vps_setup

URL = "https://demo.example.com/api/webhooks/stripe"
STRIPE = {"STRIPE_KEY": "sk_test_1", "STRIPE_WEBHOOK_KEY": "whsec_old"}
ACCOUNT = "firebase-adminsdk-x@demo-1.iam.gserviceaccount.com"


def service_account(key_id: str) -> str:
    """Return the key of a service account, on one line."""
    key = {
        "client_email": ACCOUNT,
        "private_key": f"-----BEGIN-----\n{key_id}\n-----END-----\n",
        "private_key_id": key_id,
        "project_id": "demo-1",
    }
    return json.dumps(key, separators=(",", ":"))


class Providers:
    """What each provider holds, and every call in order."""

    def __init__(self) -> None:
        """Start with one endpoint of the product and another's."""
        self.calls: list[str] = []
        self.endpoints = {
            "we_old": {
                "id": "we_old",
                "url": URL,
                "status": "enabled",
                "enabled_events": ["invoice.paid"],
                "api_version": "2026-01-01.x",
            },
            "we_other": {
                "id": "we_other",
                "url": "https://other.example.com/hook",
                "status": "enabled",
                "enabled_events": ["*"],
                "api_version": None,
            },
        }
        self.form: list[tuple[str, str]] = []
        self.txt: dict[str, str] = {}
        self.record: dict[str, object] = {}
        self.published = True
        self.fails = ""

    def request(
        self,
        url: str,
        *,
        method: str = "GET",
        headers: dict[str, str] | None = None,
        body: bytes | None = None,
    ) -> bytes:
        """Answer as Stripe, Cloudflare or the public DNS."""
        path = url.partition("//")[2]
        self.calls.append(f"{method} {path.partition('?')[0]}")
        if path.startswith("api.stripe.com"):
            return self.stripe(method, path, body)
        if path.startswith("cloudflare-dns.com"):
            name = path.partition("name=")[2].partition("&")[0]
            found = [{"data": self.txt[name]}] if name in self.txt and self.published else []
            return json.dumps({"Status": 0, "Answer": found}).encode()
        zones = [{"id": "z1"}] if path.endswith("name=example.com") else []
        result: object = zones
        if method == "POST":
            self.record = json.loads(body or b"")
            self.txt[str(self.record["name"])] = str(self.record["content"])
            result = {"id": "r1"}
        elif method == "DELETE":
            self.txt.clear()
        return json.dumps({"success": True, "errors": [], "result": result}).encode()

    def stripe(self, method: str, path: str, body: bytes | None) -> bytes:
        """Answer as Stripe."""
        if method == "POST":
            self.form = parse_qsl((body or b"").decode())
            new = self.endpoints["we_old"] | {"id": "we_new"}
            self.endpoints["we_new"] = new
            return json.dumps(new | {"secret": "whsec_new"}).encode()
        if method == "DELETE":
            del self.endpoints[path.rpartition("/")[2]]
            return b"{}"
        return json.dumps({"data": list(self.endpoints.values())}).encode()

    def gcloud(self, argv: list[str], **_: object) -> str:
        """Answer as gcloud."""
        args = [a for a in argv[1:] if a not in ("--quiet", "--format=json")]
        self.calls.append(" ".join(a for a in args if not a.endswith(".json")))
        if self.fails and self.fails in " ".join(args):
            raise TaskError("gcloud failed")
        match args:
            case ["iam", "service-accounts", "keys", "create", path, *_]:
                Path(path).write_text(service_account("key-new"), encoding="utf-8")
                return ""
            case ["iam", "service-accounts", "list", *_]:
                return json.dumps([{"email": "other@x"}, {"email": ACCOUNT}])
            case ["services", "api-keys", "lookup", _]:
                return json.dumps({"name": "projects/7/locations/global/keys/old"})
            case ["services", "api-keys", "describe", _]:
                target = {"service": "routes.googleapis.com"}
                limits = {
                    "apiTargets": [target],
                    "serverKeyRestrictions": {"allowedIps": ["1.2.3.4"]},
                }
                return json.dumps({"displayName": "server", "restrictions": limits})
            case ["services", "api-keys", "get-key-string", _]:
                return json.dumps({"keyString": "maps-new"})
            case _:
                return ""


type Run = Callable[..., dict[str, str]]


@pytest.fixture
def providers(monkeypatch: pytest.MonkeyPatch) -> Providers:
    """Replace every provider, and the waits."""
    fake = Providers()

    def tool(names: object, **_: object) -> list[str]:
        return ["gcloud"]

    def found(names: object) -> str:
        return "gcloud"

    def no_wait(_: TaskContext, timeout: float | None = None) -> bool:
        fake.calls.append(f"wait {timeout}")
        return False

    monkeypatch.setattr(http, "request", fake.request)
    monkeypatch.setattr(process, "capture", fake.gcloud)
    monkeypatch.setattr(process, "resolve_executable", tool)
    monkeypatch.setattr(process, "which_any", found)
    monkeypatch.setattr(TaskContext, "wait_cancelled", no_wait)
    return fake


@pytest.fixture
def load(monkeypatch: pytest.MonkeyPatch, tmp_path: Path, providers: Providers) -> Run:
    """Return what loads the secrets, with the VPS replaced."""

    def run(
        declared: list[str], chosen: list[str], *, replace: bool = True, **values: str
    ) -> dict[str, str]:
        folder = tmp_path / "server" / "src" / "app"
        folder.mkdir(parents=True, exist_ok=True)
        lines = "".join(f"    {f}: str\n" for f in declared)
        text = f"class Settings(BaseSettings):\n{lines}"
        (folder / "config.py").write_text(text, encoding="utf-8")
        sent: dict[str, str] = {}

        class Vps:
            """The VPS: it keeps what it is given."""

            def run(self, _: TaskContext, command: str, *, text: str = "") -> None:
                providers.calls.append("load")
                if providers.fails == "load":
                    raise TaskError("the VPS failed")
                sent.update(dict(line.split("=", 1) for line in text.splitlines()))

            def capture(self, command: str) -> str:
                return ""

        def vps(_: TaskContext) -> Vps:
            return Vps()

        def upload(*_: object) -> str:
            return "/tmp/x"

        def cleanup(*_: object) -> None:
            return None

        def origin(_: Path) -> tuple[str, str]:
            return "equipaggioe", "demo"

        monkeypatch.setattr(canone, "origin", origin)
        monkeypatch.setattr(vps_setup, "admin", vps)
        monkeypatch.setattr(vps_setup, "_upload", upload)
        monkeypatch.setattr(vps_setup, "_cleanup", cleanup)
        base = {"SERVER_DIR": "server", "DOMAIN": "demo.example.com", "RESTIC_PASSWORD": "restic"}
        project = Project("demo", str(tmp_path), "")
        ctx = TaskContext("load_credentials", project=project, config=Config(base | values))
        vps_setup.load_credentials(ctx, chosen, replace=replace)
        return sent

    return run


def test_stripe_gets_another_endpoint_before_losing_the_old(
    providers: Providers, load: Run
) -> None:
    """With the events and the version of the one it replaces."""
    sent = load(["stripe_key", "stripe_webhook_key"], ["stripe_webhook_key"], **STRIPE)
    assert sent["stripe_webhook_key"] == "whsec_new"
    assert providers.form == [
        ("url", URL),
        ("enabled_events[]", "invoice.paid"),
        ("api_version", "2026-01-01.x"),
    ]
    assert set(providers.endpoints) == {"we_new", "we_other"}
    assert providers.calls.index("load") < providers.calls.index(
        "DELETE api.stripe.com/v1/webhook_endpoints/we_old"
    )


def test_the_first_endpoint_takes_the_events_of_the_servers(
    providers: Providers, load: Run
) -> None:
    """None is there to copy them from."""
    providers.endpoints["we_old"]["url"] = "https://gone.example.com"
    values = STRIPE | {"STRIPE_WEBHOOK_KEY": ""}
    load(["stripe_key", "stripe_webhook_key"], ["stripe_webhook_key"], replace=False, **values)
    events = [v for k, v in providers.form if k == "enabled_events[]"]
    assert events == list(issued.STRIPE_EVENTS)
    assert "api_version" not in dict(providers.form)
    assert set(providers.endpoints) == {"we_old", "we_new", "we_other"}


def test_one_with_a_value_is_not_asked_without_replacing(providers: Providers, load: Run) -> None:
    """The one in use stays."""
    sent = load(
        ["stripe_key", "stripe_webhook_key"], ["stripe_webhook_key"], replace=False, **STRIPE
    )
    assert sent["stripe_webhook_key"] == "whsec_old"
    assert providers.calls == ["load"]


def test_what_fails_before_saving_deletes_the_new_one(
    providers: Providers, load: Run, tmp_path: Path
) -> None:
    """The old one stays, here and in Stripe."""
    providers.fails = "keys create"
    chosen = ["stripe_webhook_key", "firebase_credentials"]
    values = STRIPE | {"FIREBASE_CREDENTIALS": service_account("key-old")}
    with pytest.raises(TaskError, match="gcloud failed"):
        load(["stripe_key", *chosen], chosen, **values)
    assert set(providers.endpoints) == {"we_old", "we_other"}
    assert "load" not in providers.calls
    assert not envfile.has_config(str(tmp_path))


def test_what_the_vps_does_not_get_keeps_both(
    providers: Providers, load: Run, tmp_path: Path
) -> None:
    """The new one is saved: running it again loads it."""
    providers.fails = "load"
    with pytest.raises(TaskError, match="the VPS failed"):
        load(["stripe_key", "stripe_webhook_key"], ["stripe_webhook_key"], **STRIPE)
    assert set(providers.endpoints) == {"we_old", "we_new", "we_other"}
    assert envfile.load_config(str(tmp_path))["STRIPE_WEBHOOK_KEY"] == "whsec_new"


def test_firebase_changes_the_key_of_the_same_account(providers: Providers, load: Run) -> None:
    """It waits for Google, loads it, and then deletes the old one."""
    old = service_account("key-old")
    sent = load(["firebase_credentials"], ["firebase_credentials"], FIREBASE_CREDENTIALS=old)
    assert sent["firebase_credentials"] == service_account("key-new")
    owner = f"--iam-account={ACCOUNT} --project=demo-1"
    assert providers.calls == [
        f"iam service-accounts keys create {owner}",
        f"wait {issue.GOOGLE_WAIT_S}",
        "load",
        f"iam service-accounts keys delete key-old {owner}",
    ]


def test_the_first_key_of_firebase_comes_from_the_project_of_the_app(
    providers: Providers, load: Run, tmp_path: Path
) -> None:
    """`{}` is a provider not used yet: it is generated."""
    app = tmp_path / "mobile" / "android" / "app"
    app.mkdir(parents=True)
    services = {"project_info": {"project_id": "demo-1"}}
    (app / "google-services.json").write_text(json.dumps(services), encoding="utf-8")
    sent = load(
        ["firebase_credentials"],
        ["firebase_credentials"],
        replace=False,
        FIREBASE_CREDENTIALS="{}",
    )
    assert json.loads(sent["firebase_credentials"])["private_key_id"] == "key-new"
    assert not any("delete" in call for call in providers.calls)


def test_maps_copies_the_restrictions(providers: Providers, load: Run) -> None:
    """Another key of the same project, and the old one goes last."""
    sent = load(["google_maps_api_key"], ["google_maps_api_key"], GOOGLE_MAPS_API_KEY="maps-old")
    assert sent["google_maps_api_key"] == "maps-new"
    (create,) = [c for c in providers.calls if "api-keys create" in c]
    assert "--project=7" in create
    assert "--api-target=service=routes.googleapis.com" in create
    assert "--allowed-ips=1.2.3.4" in create
    assert providers.calls[-2:] == [
        "load",
        "services api-keys delete projects/7/locations/global/keys/old",
    ]


def test_the_key_of_an_app_is_not_copied() -> None:
    """A server does not call Google with it."""
    assert issued.maps_flags({"androidKeyRestrictions": {}}) is None
    target = {"service": "a.googleapis.com", "methods": ["x", "y"]}
    assert issued.maps_flags({"apiTargets": [target]}) == [
        "--api-target=service=a.googleapis.com,methods=x:y"
    ]


DKIM = {"DKIM_PRIVATE_KEY": "old", "DKIM_SELECTOR": "eq1", "EMAIL_FROM": "hi@mail.example.com"}
DKIM_FIELDS = ["dkim_private_key", "dkim_selector", "email_from"]
PUBLIC = "v=DKIM1; k=rsa; p=" + "A" * 392


@pytest.fixture
def pair(monkeypatch: pytest.MonkeyPatch) -> None:
    """Replace what the server of Equipaggio generates."""

    def capture(*_: object, **__: object) -> str:
        return f"DKIM_PRIVATE_KEY=new\n# DKIM TXT: {PUBLIC}\n"

    monkeypatch.setattr(TaskContext, "capture", capture)


@pytest.mark.usefixtures("pair")
def test_dkim_is_published_before_signing_with_it(providers: Providers, load: Run) -> None:
    """Under another selector, in the zone above; the old one stays."""
    sent = load(DKIM_FIELDS, ["dkim_private_key"], CF_API_TOKEN="token", **DKIM)
    assert sent["dkim_private_key"] == "new"
    selector = sent["dkim_selector"]
    assert selector.startswith("k")
    assert providers.record["name"] == f"{selector}._domainkey.mail.example.com"
    chunks = str(providers.record["content"]).split('" "')
    assert max(map(len, chunks)) <= 256
    assert "".join(chunks).strip('"') == PUBLIC
    assert not any(c.startswith("DELETE") for c in providers.calls)
    assert providers.calls[-1] == "load"


@pytest.mark.usefixtures("pair")
def test_a_record_the_dns_does_not_publish_is_deleted(providers: Providers, load: Run) -> None:
    """Signing with it would fail the emails: the old one stays."""
    providers.published = False
    with pytest.raises(TaskError, match="no publicó"):
        load(DKIM_FIELDS, ["dkim_private_key"], CF_API_TOKEN="token", **DKIM)
    assert providers.txt == {}
    assert "load" not in providers.calls


def test_dkim_is_delicate_only_without_cloudflare(tmp_path: Path) -> None:
    """Without it, publishing the other half is left by hand."""
    offered = ["dkim_private_key"]
    assert "dkim_private_key" in canone.replacing(tmp_path, Config({}), offered)
    assert canone.replacing(tmp_path, Config({"CF_API_TOKEN": "x"}), offered) == {}


def test_one_that_cannot_be_asked_is_off_and_says_why(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    """Its box is disabled, and the run stops too."""

    def missing(names: object) -> None:
        return None

    monkeypatch.setattr(process, "which_any", missing)
    folder = tmp_path / "server" / "src" / "app"
    folder.mkdir(parents=True)
    lines = "    stripe_key: str\n    stripe_webhook_key: str\n    firebase_credentials: str\n"
    text = f"class Settings(BaseSettings):\n{lines}"
    (folder / "config.py").write_text(text, encoding="utf-8")
    config = Config({"SERVER_DIR": "server", "DOMAIN": "demo.example.com"})
    values, labels = queried_values(SECRETS, config=config, root=tmp_path)
    assert values == ["stripe_webhook_key", "firebase_credentials"]
    assert labels["stripe_webhook_key"] == "Webhook de Stripe"
    marks = queried_marks(SECRETS, config=config, root=tmp_path)
    assert marks is not None
    assert marks.disabled == {"stripe_webhook_key", "firebase_credentials"}
    assert "Falta en config.env: STRIPE_KEY." in marks.reasons["stripe_webhook_key"]
    assert "gcloud" in marks.reasons["firebase_credentials"]
    ctx = TaskContext("x", project=Project("demo", str(tmp_path), ""), config=config)
    with pytest.raises(TaskError, match="gcloud"):
        issue.check(ctx, ["firebase_credentials"])


def test_a_long_txt_comes_joined(providers: Providers) -> None:
    """The DNS gives it in chunks, and nothing if it is not there."""
    providers.txt["a.example.com"] = '"one" "two"'
    assert dns.txt("a.example.com") == ["onetwo"]
    assert dns.txt("b.example.com") == []
