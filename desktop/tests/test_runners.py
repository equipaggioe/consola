"""Where each job runs, and the runners of its own it needs."""

import json
from collections.abc import Sequence
from datetime import UTC, datetime, timedelta
from pathlib import Path
from typing import Any, NoReturn

import pytest

from app.services import canone, catalog, memory, own_runners, settings, wsl_config
from app.services.context import TaskContext
from app.services.envfile import Config
from app.services.errors import MissingConfig, TaskError
from app.services.projects import Project
from app.services.tasks import runners
from tests.stubs import returns

CI = """jobs:
  canone:
    runs-on: ${{ fromJSON(vars.RUNNER_CANONE) }}
  android:
    runs-on: ${{ fromJSON(vars.RUNNER_ANDROID) }}
"""
RELEASE = """jobs:
  ci:
    uses: ./.github/workflows/ci.yml

  # The installers of desktop/.
  desktop:
    needs: [artifact, systems]
    runs-on: ${{ matrix.os }}
  android:
    runs-on: ${{ fromJSON(vars.RUNNER_ANDROID) }}
"""


@pytest.fixture(autouse=True)
def wslconfig(monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> Path:
    """Keep `.wslconfig` in tmp_path, on a PC of 16 GB.

    «Máquinas de runners» writes it with «Linux local» as on Windows,
    and the developer's must stay as it is.
    """
    config = tmp_path / ".wslconfig"
    monkeypatch.setattr(wsl_config, "path", lambda: config)
    monkeypatch.setattr(memory, "total_ram", lambda: 16 * 2**30)
    return config


def _repo(tmp_path: Path) -> Path:
    workflows = tmp_path / ".github" / "workflows"
    workflows.mkdir(parents=True)
    (workflows / "ci.yml").write_text(CI, encoding="utf-8")
    (workflows / "release.yml").write_text(RELEASE, encoding="utf-8")
    return tmp_path


def test_each_job_names_its_variable_and_the_matrix_one_per_system(tmp_path: Path) -> None:
    """Two jobs with one name share it; the reusable ci job has none."""
    assert canone.runner_variables(_repo(tmp_path)) == {
        "RUNNER_CANONE": ["canone (ci.yml)"],
        "RUNNER_ANDROID": ["android (ci.yml)", "android (release.yml)"],
        "RUNNER_DESKTOP_LINUX": ["desktop linux (release.yml)"],
        "RUNNER_DESKTOP_WINDOWS": ["desktop windows (release.yml)"],
        "RUNNER_DESKTOP_MACOS": ["desktop macos (release.yml)"],
    }


def test_a_machine_of_github_needs_no_labels() -> None:
    """A text is GitHub's; a list, the labels of a runner of its own."""
    assert canone.runner_labels('"ubuntu-latest"') == []
    assert canone.runner_labels('["self-hosted", "linux"]') == ["self-hosted", "linux"]


def _runner(status: str, *labels: str) -> dict[str, object]:
    return {"status": status, "labels": [{"name": label} for label in labels]}


def test_a_job_waits_without_an_online_runner_with_its_labels() -> None:
    """Labels compare in any case; GitHub's jobs never wait."""
    values = {
        "RUNNER_SERVER": '["self-hosted", "linux"]',
        "RUNNER_DESKTOP_WINDOWS": '["self-hosted", "windows"]',
        "RUNNER_WEB": '"ubuntu-latest"',
    }
    connected = [
        _runner("online", "self-hosted", "Linux", "X64"),
        _runner("offline", "self-hosted", "Windows"),
    ]
    assert canone.waiting(values, connected) == ["RUNNER_DESKTOP_WINDOWS"]


def test_a_box_reads_by_its_job_its_system_and_its_workflows() -> None:
    """The box shows no variable (12_interfaz.md, §5)."""
    jobs = ["android (ci.yml)", "android (release.yml)"]
    assert canone.job_label("RUNNER_ANDROID", jobs, "linux") == (
        "android · Linux · también el del release"
    )
    assert (
        canone.job_label("RUNNER_DESKTOP_WINDOWS", ["desktop windows (release.yml)"])
        == "desktop · Windows"
    )
    assert canone.job_label("RUNNER_LINT", ["lint (ci.yml)"], "linux") == "lint · Linux"


def test_a_job_reads_by_its_key_with_or_without_its_workflow() -> None:
    """The variable is the key in capitals; the matrix's, one each."""
    assert canone.job_name("RUNNER_LINT", ["lint (ci.yml)"]) == "lint"
    assert canone.job_name("RUNNER_PACKAGES_MOBILE") == "packages-mobile"
    assert canone.job_name("RUNNER_DESKTOP") == "desktop"
    matrix = ["desktop windows (release.yml)", "flet-desktop windows (release.yml)"]
    assert canone.job_name("RUNNER_DESKTOP_WINDOWS", matrix) == "desktop, flet-desktop"
    assert canone.job_name("RUNNER_DESKTOP_WINDOWS") == "desktop"


def test_a_value_reads_its_system_with_or_without_spaces() -> None:
    """GitHub keeps the text as written."""
    assert canone.runner_system('["self-hosted","windows"]') == "windows"
    assert canone.runner_system('"ubuntu-latest"') == "linux"
    assert canone.runner_system('"ubuntu-22.04"') == ""


FOUND = {
    "RUNNER_CANONE": ["canone (ci.yml)"],
    "RUNNER_ANDROID": ["android (ci.yml)", "android (release.yml)"],
    "RUNNER_DESKTOP_WINDOWS": ["desktop windows (release.yml)"],
    "RUNNER_DESKTOP_MACOS": ["desktop macos (release.yml)"],
    "RUNNER_IOS": ["ios (ci.yml)"],
}
VALUES = {
    "RUNNER_CANONE": '"ubuntu-latest"',
    "RUNNER_ANDROID": '["self-hosted", "linux"]',
    "RUNNER_DESKTOP_WINDOWS": '"windows-latest"',
    "RUNNER_DESKTOP_MACOS": '"macos-latest"',
}
SYSTEMS = {
    "RUNNER_CANONE": "linux",
    "RUNNER_ANDROID": "linux",
    "RUNNER_DESKTOP_WINDOWS": "windows",
    "RUNNER_DESKTOP_MACOS": "macos",
    "RUNNER_IOS": "macos",
}
LINUX = [_runner("offline", "self-hosted", "Linux", "X64")]
ON_GITHUB = {"RUNNER_CANONE": '"ubuntu-latest"', "RUNNER_ANDROID": '"ubuntu-latest"'}
LINUX_ONLY = {"linux": True, "windows": False}
BOTH = {"linux": True, "windows": True}


def test_a_box_is_checked_on_a_runner_of_its_own_and_disabled_with_why() -> None:
    """Without a runner of its system, or on macOS."""
    marks = canone.job_marks(
        FOUND, VALUES, SYSTEMS, private=True, machines=LINUX_ONLY, build_tools=None
    )
    assert marks.checked == {"RUNNER_ANDROID"}
    assert marks.disabled == {"RUNNER_DESKTOP_WINDOWS", "RUNNER_DESKTOP_MACOS", "RUNNER_IOS"}
    assert "Windows" in marks.reasons["RUNNER_DESKTOP_WINDOWS"]
    assert "macOS" in marks.reasons["RUNNER_DESKTOP_MACOS"]
    assert "macOS" in marks.reasons["RUNNER_IOS"]


def test_a_job_with_no_variable_can_be_checked(tmp_path: Path) -> None:
    """Its warning says it is created; an unpublished one, why not."""
    root = _repo(tmp_path)
    found, systems = canone.runner_variables(root), canone.job_systems(root)
    values = {"RELEASE_DESKTOP_LINUX": "true"}
    marks = canone.job_marks(
        found, values, systems, private=True, machines=LINUX_ONLY, build_tools=None
    )
    assert marks.checked == frozenset()
    assert marks.disabled == {"RUNNER_DESKTOP_WINDOWS", "RUNNER_DESKTOP_MACOS"}
    assert "RELEASE_DESKTOP_WINDOWS" in marks.reasons["RUNNER_DESKTOP_WINDOWS"]
    assert marks.labels["RUNNER_CANONE"] == "canone · Linux"
    assert set(marks.warnings) == {"RUNNER_CANONE", "RUNNER_ANDROID", "RUNNER_DESKTOP_LINUX"}


def test_a_job_that_builds_for_ios_needs_macos(tmp_path: Path) -> None:
    """The rest of the jobs with no variable are of Linux."""
    workflows = tmp_path / ".github" / "workflows"
    workflows.mkdir(parents=True)
    (workflows / "ci.yml").write_text(
        "jobs:\n"
        "  ios:\n"
        "    runs-on: ${{ fromJSON(vars.RUNNER_IOS) }}\n"
        "    steps:\n"
        "      - run: flutter build ios --no-codesign\n"
        "  web:\n"
        "    runs-on: ${{ fromJSON(vars.RUNNER_WEB) }}\n",
        encoding="utf-8",
    )
    assert canone.job_systems(tmp_path) == {"RUNNER_IOS": "macos", "RUNNER_WEB": "linux"}


def test_a_job_of_a_system_with_no_machine_is_unchecked_and_disabled() -> None:
    """Even asking for its runner: it runs on GitHub, or will."""
    values = {**VALUES, "RUNNER_DESKTOP_WINDOWS": '["self-hosted", "windows"]'}
    marks = canone.job_marks(
        FOUND, values, SYSTEMS, private=True, machines=LINUX_ONLY, build_tools=None
    )
    assert "RUNNER_DESKTOP_WINDOWS" not in marks.checked
    assert "RUNNER_DESKTOP_WINDOWS" in marks.disabled
    assert "Windows" in marks.reasons["RUNNER_DESKTOP_WINDOWS"]


def test_the_windows_installers_need_the_build_tools() -> None:
    """Only them: the other Windows jobs do not build the .exe."""
    without = canone.job_marks(
        FOUND, VALUES, SYSTEMS, private=True, machines=BOTH, build_tools=False
    )
    unknown = canone.job_marks(
        FOUND, VALUES, SYSTEMS, private=True, machines=BOTH, build_tools=None
    )
    assert "Build Tools" in without.reasons["RUNNER_DESKTOP_WINDOWS"]
    assert "RUNNER_DESKTOP_WINDOWS" in without.disabled
    assert "RUNNER_DESKTOP_WINDOWS" not in unknown.disabled


def test_a_public_repo_only_lets_a_job_back_to_github() -> None:
    """In it, anyone's pull request would run on the machine."""
    marks = canone.job_marks(
        FOUND, VALUES, SYSTEMS, private=False, machines=LINUX_ONLY, build_tools=None
    )
    assert set(marks.reasons) == set(FOUND)
    assert marks.disabled == set(FOUND) - {"RUNNER_ANDROID"}


class _GitHub:
    """Answer the gh calls of «Jobs propios», and keep what it sets.

    The repo has a runner of Linux; without `private`, it is public.
    """

    def __init__(self, values: dict[str, str], *, private: bool = True) -> None:
        self.values = values
        self.private = private
        self.set: list[Sequence[str]] = []

    def capture(self, argv: Sequence[str], **_: object) -> str:
        if "list" in argv:
            return json.dumps([{"name": k, "value": v} for k, v in self.values.items()])
        if argv[-1] == ".runners":
            return json.dumps(LINUX)
        return "true" if self.private else "false"

    def run(self, argv: Sequence[str], **_: object) -> int:
        self.set.append(argv)
        return 0


def _context(
    root: Path, messages: list[str], github: _GitHub, monkeypatch: pytest.MonkeyPatch
) -> TaskContext:
    ctx = TaskContext(
        "runner_jobs",
        project=Project("repo", str(root), ""),
        log_sink=lambda text, level: messages.append(text),
    )
    monkeypatch.setattr(runners, "_gh", lambda: ["gh"])
    monkeypatch.setattr(runners, "_build_tools", lambda: None)

    def repo(root: Path) -> tuple[str, str]:
        del root
        return "dueno/repo", "repo"

    monkeypatch.setattr(runners, "_repo", repo)
    monkeypatch.setattr(ctx, "capture", github.capture)
    monkeypatch.setattr(ctx, "run", github.run)
    _machines(monkeypatch, linux="wsl")
    return ctx


def _set(variable: str, value: str) -> list[str]:
    return ["gh", "variable", "set", variable, "--repo", "dueno/repo", "--body", value]


def test_checked_goes_to_its_runner_unchecked_to_github_and_disabled_stays(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Only what changes is set; a disabled box is left as it is."""
    messages: list[str] = []
    values = {"RUNNER_CANONE": '"ubuntu-latest"', "RUNNER_ANDROID": '["self-hosted","linux"]'}
    github = _GitHub(values)
    ctx = _context(_repo(tmp_path), messages, github, monkeypatch)
    runners.runner_jobs(ctx, ["RUNNER_CANONE"], ["RUNNER_DESKTOP_WINDOWS"])
    assert github.set == [
        _set("RUNNER_CANONE", '["self-hosted", "linux"]'),
        _set("RUNNER_ANDROID", '"ubuntu-latest"'),
    ]
    assert "RUNNER_DESKTOP_WINDOWS" not in str(github.set)
    assert "canone · Linux: runner propio" in messages
    assert any(m.startswith("desktop · macOS: GitHub") for m in messages)


def test_a_missing_variable_is_created_where_its_box_says(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Checked, on its runner; not, on GitHub; unpublished, nowhere."""
    messages: list[str] = []
    github = _GitHub({"RELEASE_DESKTOP_LINUX": "true"})
    ctx = _context(_repo(tmp_path), messages, github, monkeypatch)
    _follows(monkeypatch)
    runners.runner_jobs(ctx, ["RUNNER_ANDROID"], ["RUNNER_DESKTOP_WINDOWS"])
    assert github.set == [
        _set("RUNNER_CANONE", '"ubuntu-latest"'),
        _set("RUNNER_ANDROID", '["self-hosted", "linux"]'),
        _set("RUNNER_DESKTOP_LINUX", '"ubuntu-latest"'),
    ]
    assert "canone · Linux: GitHub" in messages


def test_a_missing_variable_with_no_machine_is_created_on_github(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Checked by hand, the job has no runner to go to."""
    github = _GitHub({"RUNNER_CANONE": '"ubuntu-latest"'})
    ctx = _context(_repo(tmp_path), [], github, monkeypatch)
    _machines(monkeypatch)
    runners.runner_jobs(ctx, ["RUNNER_ANDROID"])
    assert github.set == [_set("RUNNER_ANDROID", '"ubuntu-latest"')]


def test_a_job_does_not_go_to_a_system_with_no_machine(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Checked again by hand, the task leaves it on GitHub."""
    values = {**ON_GITHUB, "RUNNER_DESKTOP_WINDOWS": '"windows-latest"'}
    github = _GitHub(values)
    ctx = _context(_repo(tmp_path), [], github, monkeypatch)
    _machines(monkeypatch)
    runners.runner_jobs(ctx, release=["RUNNER_DESKTOP_WINDOWS"])
    assert github.set == []


def test_a_job_of_a_system_with_no_machine_passes_to_github_and_waits(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Asking for its runner, it is set to GitHub and kept waiting."""
    values = {"RUNNER_ANDROID": '["self-hosted", "linux"]', "RUNNER_CANONE": '"ubuntu-latest"'}
    github = _GitHub(values)
    ctx = _context(_repo(tmp_path), [], github, monkeypatch)
    _machines(monkeypatch)
    runners.runner_jobs(ctx, ["RUNNER_ANDROID", "RUNNER_CANONE"])
    assert github.set == [_set("RUNNER_ANDROID", '"ubuntu-latest"')]
    assert runners.own_runners.wished("repo") == {"RUNNER_ANDROID"}


def _follows(monkeypatch: pytest.MonkeyPatch) -> list[tuple[str, str, list[str]]]:
    """Keep what is registered and removed, and on which machine."""
    done: list[tuple[str, str, list[str]]] = []

    def install(
        ctx: TaskContext, machine: str, login: str, repositories: list[str], prepare: bool
    ) -> None:
        del ctx, login
        # «Jobs propios» only registers: «Máquinas de runners»
        # prepares.
        assert not prepare
        done.append(("install", machine, repositories))

    def remove(
        ctx: TaskContext, machine: str, login: str, repositories: list[str], *, uninstall: bool
    ) -> None:
        del ctx, login
        assert not uninstall
        done.append(("remove", machine, repositories))

    monkeypatch.setattr(runners, "_install", install)
    monkeypatch.setattr(runners, "_remove", remove)
    return done


def test_the_runner_of_a_system_follows_its_jobs(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """A job that asks registers it; with none left, it is removed."""
    values = {**ON_GITHUB, "RUNNER_DESKTOP_WINDOWS": '"windows-latest"'}
    github = _GitHub(values)
    ctx = _context(_repo(tmp_path), [], github, monkeypatch)
    _machines(monkeypatch, linux="ssh", windows="windows")
    done = _follows(monkeypatch)
    runners.runner_jobs(ctx, release=["RUNNER_DESKTOP_WINDOWS"])
    assert github.set == [_set("RUNNER_DESKTOP_WINDOWS", '["self-hosted", "windows"]')]
    assert done == [("remove", "ssh", ["repo"]), ("install", "windows", ["repo"])]


def test_a_public_repo_only_gives_its_runner_up(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Its checked job stays, but no job of it can keep the runner."""
    values = {**ON_GITHUB, "RUNNER_ANDROID": '["self-hosted", "linux"]'}
    github = _GitHub(values, private=False)
    ctx = _context(_repo(tmp_path), [], github, monkeypatch)
    done = _follows(monkeypatch)
    runners.runner_jobs(ctx, ["RUNNER_ANDROID"])
    assert github.set == []
    assert done == [("remove", "wsl", ["repo"])]


def _machines(
    monkeypatch: pytest.MonkeyPatch, names: dict[str, str] | None = None, **chosen: str
) -> dict[str, str]:
    """Give «Máquinas de runners» those machines, and keep changes.

    Each saved with its runner name from `names`, NAMES if not given.
    The waiting jobs (`own_runners.wished`) are kept here too, out of
    the developer's settings.
    """
    saved = {"linux": "", "windows": "", **chosen}
    named = {system: (names or NAMES).get(machine, "") for system, machine in saved.items()}

    def machine(system: str) -> str:
        return saved[system]

    def runner(system: str) -> str:
        return named[system]

    def choose(system: str, machine: str, name: str) -> None:
        saved[system] = machine
        named[system] = name

    waiting: dict[str, set[str]] = {}

    def wished(repository: str) -> set[str]:
        return set(waiting.get(repository, set()))

    def wish(repository: str, variables: set[str]) -> None:
        waiting[repository] = set(variables)

    monkeypatch.setattr(runners.own_runners, "machine", machine)
    monkeypatch.setattr(runners.own_runners, "runner", runner)
    monkeypatch.setattr(runners.own_runners, "choose", choose)
    monkeypatch.setattr(runners.own_runners, "wished", wished)
    monkeypatch.setattr(runners.own_runners, "wish", wish)
    return saved


def _programs(
    monkeypatch: pytest.MonkeyPatch, machine: dict[str, str], answer: str = "si"
) -> tuple[TaskContext, list[tuple[str, list[str]]]]:
    """Return a context whose runner programs say where they ran.

    As on Windows, where «Linux local» is a distro of WSL: on
    Linux it would be a container, which these tests do not create.
    Every question is answered with `answer`.
    """
    monkeypatch.setattr(runners.HOST, "system", "Windows")
    called: list[tuple[str, list[str]]] = []

    def ask(question: str, shape: str, danger: bool, expect: str) -> str:
        del question, shape, danger, expect
        return answer

    ctx = TaskContext(
        "runner_machines",
        project=Project("repo", ".", ""),
        config=Config(machine),
        ask_sink=ask,
    )

    def tokens(ctx: TaskContext, login: str, chosen: list[str], kind: str) -> str:
        del ctx, login, chosen, kind
        return "token\n"

    def in_wsl(ctx: TaskContext, distro: str, arguments: list[str], tokens: str) -> None:
        del ctx, tokens
        called.append((distro, arguments))

    def on_windows(ctx: TaskContext, arguments: list[str], tokens: str) -> None:
        del ctx, tokens
        called.append(("windows", arguments))

    def ssh_entry(ctx: TaskContext, host: str, user: str, key: str, port: int) -> str:
        del ctx
        return f"{user}@{host}:{port} {key}"

    def by_ssh(ctx: TaskContext, entry: str, arguments: list[str], tokens: str) -> None:
        del ctx, tokens
        called.append((entry, arguments))

    def start(distro: str) -> None:
        del distro

    def wsl_power(ctx: TaskContext, distro: str, wanted: str) -> None:
        del ctx, distro, wanted

    monkeypatch.setattr(runners, "_gh", lambda: ["gh"])
    monkeypatch.setattr(runners, "_tokens", tokens)
    monkeypatch.setattr(runners, "_in_wsl", in_wsl)
    monkeypatch.setattr(runners, "_on_windows", on_windows)
    monkeypatch.setattr(runners, "_ssh_entry", ssh_entry)
    monkeypatch.setattr(runners, "_by_ssh", by_ssh)
    monkeypatch.setattr(runners.own_runners, "start", start)
    monkeypatch.setattr(runners.own_runners, "forget_wsl", returns(None))
    # The distro exists: «Linux local» does not create it.
    monkeypatch.setattr(runners.own_runners, "exists", returns(True))
    monkeypatch.setattr(runners, "_wsl_power", wsl_power)
    return ctx, called


def test_the_runners_of_linux_go_to_their_machine(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Each Linux machine with its data, jobs at a time and memory."""
    machine = {
        "WSL_RUNNER_DISTRO": "Runner",
        "WSL_RUNNER_JOBS": "2",
        "WSL_RUNNER_MEMORY": "50 %",
        "LINUX_RUNNER_JOBS": "3",
        "LINUX_RUNNER_MEMORY": "4 GB",
        "LINUX_RUNNER_HOST": "vps",
        "LINUX_RUNNER_KEY": "llave",
    }
    ctx, called = _programs(monkeypatch, machine)
    runners._install(ctx, "wsl", "dueno", ["a", "b"], prepare=True)
    runners._install(ctx, "ssh", "dueno", ["a"], prepare=True)
    assert called == [
        ("Runner", ["install", "dueno", "a", "b", "--prepare", "--jobs", "2", "--memory", "50%"]),
        (
            "root@vps:22 llave",
            ["install", "dueno", "a", "--prepare", "--jobs", "3", "--memory", "4G"],
        ),
    ]


def test_the_memory_of_the_jobs_is_a_size_or_a_percentage(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """90 % if empty; anything else stops before the machine."""
    ctx, called = _programs(monkeypatch, {"WINDOWS_PC_RUNNER_MEMORY": "6gb"})
    runners._install(ctx, "windows", "dueno", [], prepare=True)
    runners._install(ctx, "wsl", "dueno", [], prepare=True)
    assert called == [
        ("windows", ["prepare", "-Jobs", "1", "-Memory", "6G"]),
        ("runner", ["prepare", "--jobs", "1", "--memory", "90%"]),
    ]
    ctx, called = _programs(monkeypatch, {"LINUX_RUNNER_MEMORY": "mucha"})
    with pytest.raises(TaskError, match="no es un tope de memoria"):
        runners._memory(ctx, "ssh")
    for wrong in ("0G", "150%", "4X"):
        with pytest.raises(ValueError, match="no es un tope"):
            memory.normalize(wrong)
    assert memory.to_bytes("1.5G", 0) == 1536 * 2**20
    assert memory.to_bytes("25%", 8 * 2**30) == 2 * 2**30


def test_jobs_of_this_pc_above_wsl_are_warned(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    """WSL's cap holds first: one of the jobs above it is said."""
    monkeypatch.setattr(runners.HOST, "system", "Windows")
    monkeypatch.setattr(memory, "total_ram", lambda: 16 * 2**30)
    config = tmp_path / ".wslconfig"
    monkeypatch.setattr(wsl_config, "path", lambda: config)
    ctx = TaskContext("x", config=Config({}))
    warned: list[str] = []
    monkeypatch.setattr(ctx, "warn", warned.append)
    runners._over_wsl(ctx, "6G")
    runners._over_wsl(ctx, "50%")
    assert warned == []
    config.write_text("[wsl2]\nmemory=4GB\n", encoding="utf-8")
    runners._over_wsl(ctx, "6G")
    assert len(warned) == 1
    assert "6.0 GB" in warned[0]
    assert "4.0 GB" in warned[0]


def test_the_runners_of_linux_need_their_machine_and_one_job(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """A machine without its data stops, and so do zero jobs.

    The distro of this PC is `runner` if none is given.
    """
    ctx, called = _programs(monkeypatch, {})
    with pytest.raises(MissingConfig):
        runners._install(ctx, "ssh", "dueno", ["a"], prepare=True)
    runners._install(ctx, "wsl", "dueno", ["a"], prepare=True)
    assert called == [
        ("runner", ["install", "dueno", "a", "--prepare", "--jobs", "1", "--memory", "90%"])
    ]
    ctx, _ = _programs(monkeypatch, {"WSL_RUNNER_DISTRO": "Runner", "WSL_RUNNER_JOBS": "0"})
    with pytest.raises(TaskError, match="al menos un job"):
        runners._install(ctx, "wsl", "dueno", ["a"], prepare=True)


def test_registering_alone_does_not_prepare(monkeypatch: pytest.MonkeyPatch) -> None:
    """Without `prepare`, neither `--prepare` nor the jobs at a time."""
    ctx, called = _programs(monkeypatch, {"WSL_RUNNER_DISTRO": "runner", "WSL_RUNNER_JOBS": "2"})
    monkeypatch.setattr(runners.own_runners, "mode", returns("always"))
    runners._install(ctx, "wsl", "dueno", ["a"], prepare=False)
    runners._install(ctx, "windows", "dueno", ["a"], prepare=False)
    assert called == [
        ("runner", ["install", "dueno", "a"]),
        ("windows", ["install", "-Owner", "dueno", "-Repositories", "a"]),
    ]


def test_a_machine_with_no_repo_is_only_prepared(monkeypatch: pytest.MonkeyPatch) -> None:
    """`prepare`, with no owner, no repo and no token."""
    ctx, called = _programs(monkeypatch, {"WSL_RUNNER_DISTRO": "runner", "WSL_RUNNER_JOBS": "2"})
    runners._install(ctx, "wsl", "dueno", [], prepare=True)
    runners._install(ctx, "windows", "dueno", [], prepare=True)
    assert called == [
        ("runner", ["prepare", "--jobs", "2", "--memory", "90%"]),
        ("windows", ["prepare", "-Jobs", "1", "-Memory", "90%"]),
    ]


def test_each_windows_pc_runs_its_jobs_at_a_time(monkeypatch: pytest.MonkeyPatch) -> None:
    """This PC and the one by SSH, each with its key; 1 if empty."""
    ctx, called = _programs(monkeypatch, {"WINDOWS_PC_RUNNER_JOBS": "2"})
    runners._install(ctx, "windows", "dueno", [], prepare=True)
    assert called == [("windows", ["prepare", "-Jobs", "2", "-Memory", "90%"])]
    by_ssh = TaskContext("x", config=Config({"WINDOWS_RUNNER_JOBS": "3"}))
    assert runners._jobs(by_ssh, "windows_ssh") == 3
    assert runners._jobs(TaskContext("x", config=Config({})), "windows_ssh") == 1


def test_the_runners_of_windows_take_the_mode_of_the_pc(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """`-Manual` unless the runners of Windows are always on."""
    ctx, called = _programs(monkeypatch, {})
    modes = iter(["consola", "always"])

    def mode(system: str) -> str:
        assert system == "windows"
        return next(modes)

    monkeypatch.setattr(runners.own_runners, "mode", mode)
    runners._install(ctx, "windows", "dueno", ["a", "b"], prepare=True)
    runners._install(ctx, "windows", "dueno", ["a"], prepare=True)
    assert called == [
        (
            "windows",
            ["install", "-Owner", "dueno", "-Repositories", "a,b"]
            + ["-Prepare", "-Jobs", "1", "-Memory", "90%", "-Manual"],
        ),
        (
            "windows",
            [
                "install",
                "-Owner",
                "dueno",
                "-Repositories",
                "a",
                "-Prepare",
                "-Jobs",
                "1",
                "-Memory",
                "90%",
            ],
        ),
    ]


def test_a_runner_of_this_pc_takes_the_mode_chosen_before(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Installing it puts the saved mode on the distro."""
    ctx, _ = _programs(monkeypatch, {"WSL_RUNNER_DISTRO": "Runner"})
    put: list[tuple[str, str]] = []

    def wsl_power(ctx: TaskContext, distro: str, wanted: str) -> None:
        del ctx
        put.append((distro, wanted))

    monkeypatch.setattr(runners, "_wsl_power", wsl_power)
    monkeypatch.setattr(runners.own_runners, "saved_mode", returns("always"))
    runners._install(ctx, "wsl", "dueno", ["a"], prepare=True)
    runners._install(ctx, "wsl", "dueno", [], prepare=True)
    assert put == [("Runner", "always")]


def test_the_runners_of_windows_by_ssh_run_runner_ps1_there(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """It uploads runner.ps1, runs it with the tokens, deletes it."""
    machine = {"WINDOWS_RUNNER_HOST": "pc", "WINDOWS_RUNNER_USER": "admin"}
    ctx, _ = _programs(monkeypatch, {**machine, "WINDOWS_RUNNER_KEY": "llave"})
    done: list[str] = []
    stdin: list[object] = []

    def program(ctx: TaskContext, name: str) -> Path:
        del ctx
        return Path(name)

    def identity(key: str) -> Path:
        return Path(key)

    def reachable(remote: object) -> bool:
        del remote
        return True

    def upload(ctx: TaskContext, remote: object, local: Path, path: str, **_: object) -> str:
        del ctx, remote
        done.append(f"upload {local} {path}")
        return path

    def run(ctx: TaskContext, remote: object, command: str, **kwargs: object) -> int:
        del ctx, remote
        done.append(command)
        stdin.append(kwargs.get("stdin_text"))
        return 0

    monkeypatch.setattr(runners, "program", program)
    monkeypatch.setattr(runners.ssh, "resolve_identity", identity)
    monkeypatch.setattr(runners.ssh, "reachable", reachable)
    monkeypatch.setattr(runners.ssh, "upload", upload)
    monkeypatch.setattr(runners.ssh, "run", run)
    runners._install(ctx, "windows_ssh", "dueno", ["repo"], prepare=True)
    assert done == [
        "upload runner.ps1 consola-runner.ps1",
        "powershell -NoProfile -ExecutionPolicy Bypass -File consola-runner.ps1 install "
        "-Owner dueno -Repositories repo -Prepare -Jobs 1 -Memory 90%",
        "del consola-runner.ps1",
    ]
    assert stdin == ["token\n", None]


# The repos of the account: `a` private and `b` public, whose jobs ask
# for a runner of Linux, and `c` private, all on GitHub.
ACCOUNT = {
    "a": (True, {"RUNNER_SERVER": '["self-hosted", "linux"]', "OTRA": "x"}),
    "b": (False, {"RUNNER_SERVER": '["self-hosted","linux"]'}),
    "c": (
        True,
        {"RUNNER_SERVER": '"ubuntu-latest"', "RUNNER_DESKTOP_WINDOWS": '"windows-latest"'},
    ),
}


def _account(
    monkeypatch: pytest.MonkeyPatch, ctx: TaskContext, names: dict[str, str], *serves: str
) -> list[list[str]]:
    """Give the account ACCOUNT, the machines those runner names.

    Each old machine serves the repos `serves`. Return what is set on
    GitHub.
    """
    ran: list[list[str]] = []
    # GitHub has `serves` with the runner name of the machines chosen
    # now, the old ones, and nothing with another.
    old = {runners.own_runners.runner(system) for system in ("linux", "windows")} - {""}

    def account(ctx: TaskContext, login: str) -> dict[str, tuple[bool, dict[str, str]]]:
        del ctx
        assert login == "dueno"
        return {name: (private, dict(values)) for name, (private, values) in ACCOUNT.items()}

    def name(config: Config, machine: str) -> str:
        del config
        return names[machine]

    def on(capture: object, login: str, runner: str) -> list[str]:
        del capture, login
        return list(serves) if runner in old else []

    def run(argv: Sequence[str], **_: object) -> int:
        ran.append(list(argv))
        return 0

    monkeypatch.setattr(runners, "owner", returns("dueno"))
    monkeypatch.setattr(runners, "_account", account)
    monkeypatch.setattr(runners, "runner_name", name)
    monkeypatch.setattr(runners, "repositories_on", on)
    monkeypatch.setattr(ctx, "run", run)
    return ran


LINUX_MACHINES = {
    "WSL_RUNNER_DISTRO": "runner",
    "LINUX_RUNNER_HOST": "vps",
    "LINUX_RUNNER_KEY": "llave",
}
NAMES = {"wsl": "pc-linux", "ssh": "vps-linux", "windows": "pc-windows"}


def test_a_machine_takes_the_private_repos_whose_jobs_ask_for_it(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Not the public one, nor the one on GitHub; Windows, prepared."""
    saved = _machines(monkeypatch)
    ctx, called = _programs(monkeypatch, LINUX_MACHINES)
    _account(monkeypatch, ctx, NAMES)
    runners.runner_machines(ctx, linux="wsl", windows="windows")
    assert called == [
        ("runner", ["install", "dueno", "a", "--prepare", "--jobs", "1", "--memory", "90%"]),
        ("windows", ["prepare", "-Jobs", "1", "-Memory", "90%"]),
    ]
    assert saved == {"linux": "wsl", "windows": "windows"}
    # Chosen again, it is not touched; with «Preparar de nuevo», it
    # prepares again and registers what is missing.
    called.clear()

    # Nor is GitHub asked: nothing changes.
    def asked(*_args: object) -> NoReturn:
        pytest.fail("asked")

    monkeypatch.setattr(runners, "_account", asked)
    monkeypatch.setattr(runners, "owner", asked)
    runners.runner_machines(ctx, linux="wsl", windows="windows")
    assert called == []
    _account(monkeypatch, ctx, NAMES)
    runners.runner_machines(ctx, linux="wsl", windows="windows", again=True)
    assert called == [
        ("runner", ["install", "dueno", "a", "--prepare", "--jobs", "1", "--memory", "90%"]),
        ("windows", ["prepare", "-Jobs", "1", "-Memory", "90%"]),
    ]
    assert saved == {"linux": "wsl", "windows": "windows"}


def test_only_the_system_that_changes_is_touched(monkeypatch: pytest.MonkeyPatch) -> None:
    """Windows added, Linux is not prepared again; the log says so.

    A distro that no longer exists is created and prepared anyway.
    """
    _machines(monkeypatch, linux="wsl")
    ctx, called = _programs(monkeypatch, LINUX_MACHINES)
    _account(monkeypatch, ctx, NAMES, "a")
    said: list[str] = []
    monkeypatch.setattr(ctx, "info", said.append)
    runners.runner_machines(ctx, linux="wsl", windows="windows")
    assert called == [("windows", ["prepare", "-Jobs", "1", "-Memory", "90%"])]
    assert said[0] == "Linux. Sigue en Linux local: no se toca."
    called.clear()
    created: list[str] = []
    monkeypatch.setattr(runners.own_runners, "exists", returns(False))

    def create(ctx: TaskContext, distro: str, folder: str) -> None:
        created.append(distro)

    monkeypatch.setattr(runners, "create_machine", create)
    runners.runner_machines(ctx, linux="wsl", windows="windows")
    assert created == ["runner"]
    assert called == [("runner", ["prepare", "--jobs", "1", "--memory", "90%"])]


def test_linux_local_writes_the_memory_of_wsl(
    monkeypatch: pytest.MonkeyPatch, wslconfig: Path
) -> None:
    """On Windows, also if Linux keeps it; another machine, never."""
    _machines(monkeypatch, linux="wsl")
    ctx, _ = _programs(monkeypatch, {**LINUX_MACHINES, "WSL_MEMORY": "6 GB"})
    _account(monkeypatch, ctx, NAMES, "a")
    said: list[str] = []
    monkeypatch.setattr(ctx, "info", said.append)
    runners.runner_machines(ctx, linux="wsl")
    assert wsl_config.read(wslconfig.read_text(encoding="utf-8"), "wsl2", "memory") == "6144MB"
    assert said[-1].startswith("WSL lo lee al arrancar")
    said.clear()
    runners.runner_machines(ctx, linux="wsl")
    assert f"{wslconfig} ya dice que WSL toma a lo sumo 6.0 GB." in said
    assert not any(line.startswith("WSL lo lee") for line in said)
    wslconfig.unlink()
    runners.runner_machines(ctx, linux="ssh")
    assert not wslconfig.exists()
    ctx, _ = _programs(monkeypatch, {**LINUX_MACHINES, "WSL_MEMORY": "mucha"})
    _machines(monkeypatch, linux="wsl")
    _account(monkeypatch, ctx, NAMES, "a")
    with pytest.raises(TaskError, match="no es un tope"):
        runners.runner_machines(ctx, linux="wsl")


def test_restarting_wsl_shuts_it_down_and_starts_its_runners(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Only with «Linux local»; not while its runner runs a job."""
    _machines(monkeypatch, linux="wsl")
    ctx, _ = _programs(monkeypatch, LINUX_MACHINES)
    ran = _account(monkeypatch, ctx, NAMES, "a")
    started: list[str] = []

    def start_now(distro: str) -> list[str]:
        started.append(distro)
        return []

    running = [True]

    def busy(ctx: TaskContext, distro: str) -> bool:
        del ctx
        assert distro == "runner"
        return running[0]

    monkeypatch.setattr(runners.own_runners, "start_now", start_now)
    monkeypatch.setattr(runners, "busy", busy)
    with pytest.raises(TaskError, match="corriendo un job"):
        runners.runner_machines(ctx, linux="wsl", restart=True)
    assert ["wsl.exe", "--shutdown"] not in ran
    running[0] = False
    runners.runner_machines(ctx, linux="wsl", restart=True)
    assert (ran[-1], started) == (["wsl.exe", "--shutdown"], ["runner"])
    with pytest.raises(TaskError, match="Reiniciar WSL"):
        runners.runner_machines(ctx, linux="ssh", restart=True)


def test_restarting_wsl_is_enabled_only_with_linux_local() -> None:
    """It depends on the machine of Linux, in the same panel."""

    def why(linux: str) -> str:
        return catalog.box_check(catalog.LOCAL_LINUX, {"linux": linux}, config=Config(), root=None)

    assert why("wsl") == ""
    assert why("ssh") == why("") == "Solo con «Linux local»."


def test_a_machine_registers_only_what_github_lacks_with_its_name(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Chosen again with every runner on GitHub, it is only prepared.

    One that GitHub lost, left there while it did not answer, is given
    to the program, which registers it anew.
    """
    _machines(monkeypatch, linux="wsl")
    ctx, called = _programs(monkeypatch, LINUX_MACHINES)
    _account(monkeypatch, ctx, NAMES, "a")
    runners.runner_machines(ctx, linux="wsl", again=True)
    assert called == [("runner", ["prepare", "--jobs", "1", "--memory", "90%"])]
    called.clear()
    _account(monkeypatch, ctx, NAMES)
    runners.runner_machines(ctx, linux="wsl", again=True)
    assert called == [
        ("runner", ["install", "dueno", "a", "--prepare", "--jobs", "1", "--memory", "90%"])
    ]


def test_moving_registers_on_the_new_machine_before_leaving_the_old(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """The old one gives up the runners it had and is uninstalled."""
    saved = _machines(monkeypatch, linux="ssh")
    ctx, called = _programs(monkeypatch, LINUX_MACHINES)
    ran = _account(monkeypatch, ctx, NAMES, "a", "b")
    runners.runner_machines(ctx, linux="wsl")
    assert called == [
        ("runner", ["install", "dueno", "a", "--prepare", "--jobs", "1", "--memory", "90%"]),
        ("root@vps:22 llave", ["remove", "dueno", "a", "b", "--uninstall"]),
    ]
    assert saved["linux"] == "wsl"
    assert ran == []


def test_no_machine_uninstalls_it_and_passes_its_jobs_to_github(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """In every repo, also the public one; the other system stays."""
    saved = _machines(monkeypatch, linux="wsl", windows="windows")
    ctx, called = _programs(monkeypatch, LINUX_MACHINES)
    ran = _account(monkeypatch, ctx, NAMES, "a")
    runners.runner_machines(ctx, linux="", windows="windows")
    assert called == [("runner", ["remove", "dueno", "a", "--uninstall"])]
    assert ran == [
        [
            "gh",
            "variable",
            "set",
            "RUNNER_SERVER",
            "--repo",
            "dueno/a",
            "--body",
            '"ubuntu-latest"',
        ],
        [
            "gh",
            "variable",
            "set",
            "RUNNER_SERVER",
            "--repo",
            "dueno/b",
            "--body",
            '"ubuntu-latest"',
        ],
    ]
    assert saved == {"linux": "", "windows": "windows"}
    assert runners.own_runners.wished("a") == {"RUNNER_SERVER"}
    assert runners.own_runners.wished("b") == {"RUNNER_SERVER"}


def test_the_waiting_jobs_come_back_with_a_machine(monkeypatch: pytest.MonkeyPatch) -> None:
    """Only in a private repo; a public one stops waiting on GitHub.

    With no machine before, the jobs still asking pass first to GitHub.
    """
    saved = _machines(monkeypatch)
    ctx, called = _programs(monkeypatch, LINUX_MACHINES)
    ran = _account(monkeypatch, ctx, NAMES)
    runners.runner_machines(ctx)
    assert [argv[3] + " " + argv[5] for argv in ran] == [
        "RUNNER_SERVER dueno/a",
        "RUNNER_SERVER dueno/b",
    ]
    runners.own_runners.wish("c", {"RUNNER_SERVER", "RUNNER_DESKTOP_WINDOWS", "RUNNER_GONE"})
    ran.clear()
    runners.runner_machines(ctx, linux="wsl")
    assert ran == [
        ["gh", "variable", "set", "RUNNER_SERVER", "--repo", "dueno/c"]
        + ["--body", '["self-hosted", "linux"]'],
    ]
    assert called == [
        ("runner", ["install", "dueno", "a", "c", "--prepare", "--jobs", "1", "--memory", "90%"])
    ]
    assert saved["linux"] == "wsl"
    assert runners.own_runners.wished("b") == set()
    assert runners.own_runners.wished("c") == {"RUNNER_DESKTOP_WINDOWS"}


def test_leaving_a_machine_asks_nothing(monkeypatch: pytest.MonkeyPatch) -> None:
    """A «no» to any question does not stop it: the log says it."""
    saved = _machines(monkeypatch, linux="wsl")
    ctx, called = _programs(monkeypatch, LINUX_MACHINES, answer="no")
    _account(monkeypatch, ctx, NAMES, "a")
    runners.runner_machines(ctx, linux="ssh")
    assert [where for where, _ in called] == ["root@vps:22 llave", "runner"]
    assert saved["linux"] == "ssh"


def test_two_machines_with_one_name_do_not_move(monkeypatch: pytest.MonkeyPatch) -> None:
    """GitHub would not tell their runners apart."""
    saved = _machines(monkeypatch, {"ssh": "PC-linux"}, linux="ssh")
    ctx, called = _programs(monkeypatch, LINUX_MACHINES)
    _account(monkeypatch, ctx, NAMES, "a")
    with pytest.raises(TaskError, match="se llaman"):
        runners.runner_machines(ctx, linux="wsl")
    assert (called, saved["linux"]) == ([], "ssh")


def test_the_distro_is_created_with_linux_here_and_deleted_when_asked(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """On Windows, `wsl --install Debian` and `wsl --unregister`.

    Created on choosing «Linux local» if it does not exist, and
    deleted once Linux is on another machine.
    """
    saved = _machines(monkeypatch)
    ctx, called = _programs(monkeypatch, LINUX_MACHINES)
    _account(monkeypatch, ctx, NAMES, "a")
    ran: list[list[str]] = []

    def run(argv: Sequence[str], **_: object) -> int:
        ran.append(list(argv))
        return 0

    there = {"runner": False}
    monkeypatch.setattr(ctx, "run", run)
    monkeypatch.setattr(runners.own_runners, "exists", there.__getitem__)
    runners.runner_machines(ctx, linux="wsl")
    there["runner"] = True
    runners.runner_machines(ctx, linux="ssh", drop=True)
    assert ran == [
        ["wsl.exe", "--install", "Debian", "--name", "runner", "--no-launch"],
        ["wsl.exe", "--unregister", "runner"],
    ]
    assert [where for where, _ in called] == ["runner", "root@vps:22 llave", "runner"]
    assert saved["linux"] == "ssh"
    with pytest.raises(TaskError, match="no se borra"):
        runners.runner_machines(ctx, linux="wsl", drop=True)
    with pytest.raises(TaskError, match="no sirve"):
        runners.create_machine(ctx, "../etc")


def test_the_distro_is_deleted_without_asking(monkeypatch: pytest.MonkeyPatch) -> None:
    """The red box is enough: a «no» to a question does not stop it."""
    _machines(monkeypatch)
    ctx, called = _programs(monkeypatch, LINUX_MACHINES, answer="no")
    _account(monkeypatch, ctx, NAMES)
    dropped: list[str] = []
    monkeypatch.setattr(runners.own_runners, "exists", returns(True))

    def drop(ctx: TaskContext, distro: str) -> None:
        dropped.append(distro)

    monkeypatch.setattr(runners, "drop_machine", drop)
    runners.runner_machines(ctx, drop=True)
    assert (called, dropped) == ([], ["runner"])


def _unreachable(
    monkeypatch: pytest.MonkeyPatch, ctx: TaskContext, called: list[tuple[str, list[str]]]
) -> list[list[str]]:
    """Make «Linux por SSH» not answer, and GitHub list its runners.

    Return what is run against GitHub.
    """
    ran: list[list[str]] = []

    def by_ssh(ctx: TaskContext, entry: str, arguments: list[str], tokens: str) -> None:
        del ctx, entry, tokens
        if arguments[0] == "remove":
            raise TaskError("No se entra a root@vps con la llave llave.")
        called.append(("vps", arguments))

    def capture(argv: Sequence[str], **_: object) -> str:
        assert argv[-3].endswith("/actions/runners")
        return json.dumps([{"id": 7, "name": "VPS-linux"}, {"id": 8, "name": "pc-linux"}])

    def run(argv: Sequence[str], **_: object) -> int:
        ran.append(list(argv))
        return 0

    monkeypatch.setattr(runners, "_by_ssh", by_ssh)
    monkeypatch.setattr(ctx, "capture", capture)
    monkeypatch.setattr(ctx, "run", run)
    return ran


def test_a_machine_that_does_not_answer_is_left_on_github(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Unasked, GitHub deletes its runners by the saved name.

    The machine is not asked its name: it may never answer again.
    """
    saved = _machines(monkeypatch, linux="ssh")
    ctx, called = _programs(monkeypatch, LINUX_MACHINES, answer="no")
    _account(monkeypatch, ctx, {"wsl": "pc-linux"}, "a", "b")
    ran = _unreachable(monkeypatch, ctx, called)
    runners.runner_machines(ctx, linux="wsl")
    assert called == [
        ("runner", ["install", "dueno", "a", "--prepare", "--jobs", "1", "--memory", "90%"])
    ]
    assert ran == [
        ["gh", "api", "-X", "DELETE", "repos/dueno/a/actions/runners/7"],
        ["gh", "api", "-X", "DELETE", "repos/dueno/b/actions/runners/7"],
    ]
    assert saved["linux"] == "wsl"


def test_the_build_tools_are_looked_for_on_the_pc_of_the_runners(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """This PC here, another by SSH; with no machine, unknown."""
    saved = _machines(monkeypatch, windows="windows")

    def remote(config: Config) -> bool:
        del config
        return False

    monkeypatch.setattr(runners, "_build_tools", lambda: True)
    monkeypatch.setattr(runners, "_remote_build_tools", remote)
    assert runners._windows_build_tools(Config()) is True
    saved["windows"] = "windows_ssh"
    assert runners._windows_build_tools(Config()) is False
    saved["windows"] = ""
    assert runners._windows_build_tools(Config()) is None


def _usr_bin(tool: str) -> str:
    """Find every tool in /usr/bin, as `shutil.which` would."""
    return f"/usr/bin/{tool}"


def _root(monkeypatch: pytest.MonkeyPatch) -> list[tuple[list[str], str]]:
    """Log what runs as root on this Linux, with its stdin."""
    done: list[tuple[list[str], str]] = []

    def as_root(ctx: TaskContext, argv: list[str], *, text: str = "", **_: object) -> int:
        del ctx
        done.append((argv, text))
        return 0

    monkeypatch.setattr(runners, "as_root", as_root)
    return done


def test_the_container_boots_debian_13_with_the_name_of_the_pc(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """debootstrap, the .nspawn, /proc/sys writable, the polkit rule."""
    done = _root(monkeypatch)
    monkeypatch.setattr(runners.shutil, "which", _usr_bin)
    monkeypatch.setattr(runners.socket, "gethostname", lambda: "pc")
    monkeypatch.setattr(runners.getpass, "getuser", lambda: "ana")
    runners._create_container(TaskContext("install_runner"), "runner")
    argv = [" ".join(command) for command, _ in done]
    assert argv[1].startswith("debootstrap --variant=minbase --include=systemd,")
    assert "trixie /var/lib/machines/runner http://deb.debian.org/debian" in argv[1]
    assert not any("ln -sfn" in command for command in argv)
    files = {
        command[2].split("cat > ")[1]: text
        for command, text in done
        if "cat >" in " ".join(command)
    }
    nspawn = files[str(runners.own_runners.NSPAWN / "runner.nspawn")]
    assert "Boot=yes" in nspawn
    assert "PrivateUsers=no" in nspawn
    assert "Hostname=pc" in nspawn
    assert "VirtualEthernet=no" in nspawn
    drop_in = files["/etc/systemd/system/systemd-nspawn@runner.service.d/consola.conf"]
    assert "SYSTEMD_NSPAWN_API_VFS_WRITABLE=1" in drop_in
    rule = files["/etc/polkit-1/rules.d/50-consola-runner.rules"]
    assert '"systemd-nspawn@runner.service"' in rule
    assert 'subject.user == "ana"' in rule
    monkeypatch.setattr(runners.HOST, "system", "Linux")
    assert runners.runner_name(Config(), "wsl") == "pc-linux"


def test_the_distro_goes_to_its_folder_if_one_is_given(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """`--location` in WSL; on Linux, linked from /var/lib/machines."""
    ctx = TaskContext("install_runner")
    ran: list[list[str]] = []

    def run(argv: Sequence[str], **_: object) -> int:
        ran.append(list(argv))
        return 0

    monkeypatch.setattr(ctx, "run", run)
    monkeypatch.setattr(runners.own_runners, "exists", returns(False))
    monkeypatch.setattr(runners.HOST, "system", "Windows")
    runners.create_machine(ctx, "runner", r"D:\wsl\runner")
    assert ran == [
        ["wsl.exe", "--install", "Debian", "--name", "runner"]
        + ["--location", r"D:\wsl\runner", "--no-launch"]
    ]
    done = _root(monkeypatch)
    monkeypatch.setattr(runners.shutil, "which", _usr_bin)
    runners._create_container(ctx, "runner", "/srv/runner")
    argv = [" ".join(command) for command, _ in done]
    assert "trixie /srv/runner http" in argv[1]
    assert (
        argv[2]
        == "sh -c mkdir -p /var/lib/machines && ln -sfn /srv/runner /var/lib/machines/runner"
    )
    with pytest.raises(TaskError, match="ruta completa"):
        runners._create_container(ctx, "runner", "runner")
    done.clear()
    runners._drop_container(ctx, "runner")
    assert any("readlink -f /var/lib/machines/runner" in " ".join(argv) for argv, _ in done)


def test_the_container_takes_sudo_only_to_or_from_always(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Enabling or disabling its unit; the rest, the polkit rule."""
    done = _root(monkeypatch)
    now: list[str] = []
    modes = iter(["always", "consola"])

    def mode(*_args: object) -> str:
        return next(modes)

    def container_now(distro: str, wanted: str) -> None:
        now.append(wanted)

    monkeypatch.setattr(runners.own_runners, "mode", mode)
    monkeypatch.setattr(runners.own_runners, "container_now", container_now)
    ctx = TaskContext("runner_machines")
    runners._container_mode(ctx, "runner", "always")
    runners._container_mode(ctx, "runner", "off")
    runners._container_mode(ctx, "runner", "consola")
    assert [command for command, _ in done] == [
        ["systemctl", "enable", "machines.target"],
        ["systemctl", "enable", "systemd-nspawn@runner.service"],
        ["systemctl", "start", "systemd-nspawn@runner.service"],
        ["systemctl", "disable", "systemd-nspawn@runner.service"],
    ]
    assert now == ["off", "consola"]


def test_on_a_nixos_the_unit_of_the_container_goes_where_it_can_be_written(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Its /etc/systemd/system is read-only: neither files nor links."""
    done = _root(monkeypatch)
    monkeypatch.setattr(runners.HOST, "nixos", True)
    unit = "systemd-nspawn@runner.service"
    control = "/etc/systemd/system.control"
    link = f"{control}/machines.target.wants/{unit}"
    assert f"{control}/{unit}.d/consola.conf" in runners._container_files("runner")
    ctx = TaskContext("runner_machines")
    runners._enable(ctx, "runner")
    template = runners.own_runners.NIXOS_UNIT
    assert ["ln", "-sfn", template, link] in [argv for argv, _ in done]
    runners._drop_container(ctx, "runner")
    argvs = [argv for argv, _ in done]
    assert ["rm", "-f", link] in argvs
    assert ["systemctl", "stop", unit] in argvs
    assert not any("/etc/systemd/system/" in " ".join(argv) for argv in argvs)
    assert not any(
        argv[:2] in (["systemctl", "enable"], ["systemctl", "disable"]) for argv in argvs
    )
    monkeypatch.setattr(runners.shutil, "which", returns(None))
    with pytest.raises(TaskError, match="Preparar este equipo"):
        runners._create_container(ctx, "runner")


def _modes(
    monkeypatch: pytest.MonkeyPatch, windows: str, present: bool = True
) -> tuple[TaskContext, list[object], dict[str, str]]:
    """Return a context whose PC is in that mode, and what changed.

    Without `present`, the PC has no runner.
    """
    done: list[object] = []
    saved: dict[str, str] = {}
    ctx = TaskContext(
        "runner_machines",
        project=Project("repo", ".", ""),
        config=Config({"WSL_RUNNER_DISTRO": "Runner"}),
    )

    def on_windows(ctx: TaskContext, arguments: list[str], tokens: str) -> None:
        del ctx, tokens
        done.append(arguments)

    def mode(system: str, distro: str) -> str:
        del system, distro
        return windows

    def save_mode(system: str, mode: str) -> None:
        saved[system] = mode

    def windows_now(wanted: str) -> list[str]:
        done.append(f"windows {wanted}")
        return []

    def wsl_mode(distro: str, wanted: str) -> None:
        done.append(f"{distro} {wanted}")

    def installed(system: str, distro: str) -> bool:
        del system, distro
        return present

    monkeypatch.setattr(runners.HOST, "system", "Windows")
    monkeypatch.setattr(runners.own_runners, "installed", installed)
    monkeypatch.setattr(runners, "_on_windows", on_windows)
    monkeypatch.setattr(runners.own_runners, "mode", mode)
    monkeypatch.setattr(runners.own_runners, "save_mode", save_mode)
    monkeypatch.setattr(runners.own_runners, "windows_now", windows_now)
    monkeypatch.setattr(runners.own_runners, "wsl_mode", wsl_mode)
    # Both machines of «Máquinas de runners» are this PC.
    monkeypatch.setattr(runners.own_runners, "here", returns(True))
    return ctx, done, saved


def test_windows_asks_for_the_administrator_only_to_or_from_always(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Between «con Consola» and «apagados» it only starts or stops."""
    ctx, done, saved = _modes(monkeypatch, "consola")
    runners._put_mode(ctx, "windows", "off")
    runners._put_mode(ctx, "windows", "always")
    assert done == ["windows off", ["mode"]]
    ctx, done, _ = _modes(monkeypatch, "always")
    runners._put_mode(ctx, "windows", "consola")
    assert done == [["mode", "-Manual"], "windows consola"]
    assert saved == {"windows": "always"}


def test_wsl_takes_its_mode_and_the_same_one_changes_nothing(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """The panel always gives one: only a change touches anything."""
    ctx, done, saved = _modes(monkeypatch, "consola")
    runners._put_mode(ctx, "wsl", "always")
    runners._put_mode(ctx, "wsl", "consola")
    assert done == ["Runner always"]
    assert saved == {"wsl": "always"}


def test_a_system_without_runner_only_saves_its_mode(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Nothing to start or stop: the first runner takes it."""
    ctx, done, saved = _modes(monkeypatch, "consola", present=False)
    messages: list[str] = []
    ctx.log_sink = lambda text, level: messages.append(text)
    runners._put_mode(ctx, "windows", "always")
    runners._put_mode(ctx, "wsl", "off")
    assert done == []
    assert saved == {"windows": "always", "wsl": "off"}
    assert sum("el modo se aplica al instalar el primero" in m for m in messages) == 2


def test_only_the_runners_of_this_pc_take_a_mode(monkeypatch: pytest.MonkeyPatch) -> None:
    """With its machine elsewhere, a system keeps the mode it has.

    One that comes to this PC saves it before installing, which reads
    it.
    """
    ctx, _, saved = _modes(monkeypatch, "consola")
    put: list[tuple[str, str]] = []
    moved: list[tuple[str, str, dict[str, str]]] = []

    def move(ctx: TaskContext, login: str, system: str, machine: str, *_: object) -> None:
        del ctx, login
        moved.append((system, machine, dict(saved)))

    def put_mode(ctx: TaskContext, system: str, wanted: str) -> None:
        del ctx
        put.append((system, wanted))

    monkeypatch.setattr(runners.own_runners, "here", returns(False))
    monkeypatch.setattr(runners.own_runners, "machine", returns(""))
    monkeypatch.setattr(runners, "owner", returns("dueno"))
    monkeypatch.setattr(runners, "_account", returns({}))
    monkeypatch.setattr(runners, "_move", move)
    monkeypatch.setattr(runners, "_put_mode", put_mode)
    runners.runner_machines(
        ctx, linux="ssh", windows="windows", linux_mode="always", windows_mode="off"
    )
    assert moved[0] == ("linux", "ssh", {"windows": "off"})
    assert put == [("windows", "off")]


def test_the_status_of_a_machine_reads_its_counts_and_runners() -> None:
    """runner.py and runner.ps1 say their counts and their runners."""
    linux = "jobs 2\nbusy 1\nwaiting 0\nrunner web active\nrunner app inactive\n"
    assert runners.parse_status(linux) == (
        {"jobs": 2, "busy": 1, "waiting": 0},
        {"web": "active", "app": "inactive"},
    )
    windows = "jobs 1\r\nbusy 0\r\nwaiting 0\r\nrunner web running\r\n"
    assert runners.parse_status(windows) == (
        {"jobs": 1, "busy": 0, "waiting": 0},
        {"web": "running"},
    )


def test_the_runs_of_every_repo_in_a_status_go_oldest_first(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """A repo that cannot be read is skipped; each reads since when."""
    answers = {
        "dueno/a": [
            {"databaseId": 2, "status": "in_progress", "startedAt": "2026-12-16T10:05:00Z"},
            {"databaseId": 3, "status": "queued", "startedAt": "2026-12-16T10:06:00Z"},
            {"databaseId": 4, "status": "queued", "startedAt": "2026-12-16T10:07:00Z"},
        ],
        "dueno/b": [
            {"databaseId": 1, "status": "in_progress", "startedAt": "2026-12-16T10:00:00Z"}
        ],
    }

    def capture(argv: Sequence[str], **_: object) -> str:
        if argv[1] == "api":
            # GitHub says `queued` of a run while any of its jobs waits.
            return "completed\nin_progress\nqueued" if "/4/" in argv[2] else "queued"
        repo = argv[argv.index("--repo") + 1]
        if repo not in answers:
            raise TaskError("sin acceso")
        return json.dumps(answers[repo])

    monkeypatch.setattr(runners, "_gh", returns(["gh"]))
    found = runners.account_runs(capture, "dueno", ["a", "b", "c"])
    runs = runners.runs_in(found, "in_progress")
    assert [(run["repository"], run["databaseId"]) for run in runs] == [
        ("b", 1),
        ("a", 2),
        ("a", 4),
    ]
    assert [run["databaseId"] for run in runners.runs_in(found, "queued")] == [3]
    assert runners.run_since(runs[0]) == "desde 2026-12-16 10:00:00"


def test_a_run_failed_only_while_no_later_one_says_otherwise() -> None:
    """By workflow and branch; the tags of version are one line."""

    def run(number: int, workflow: str, branch: str, conclusion: str) -> dict[str, object]:
        return {
            "repository": "a",
            "databaseId": number,
            "workflowName": workflow,
            "headBranch": branch,
            "conclusion": conclusion,
            "startedAt": f"2026-12-16T10:{number:02}:00Z",
        }

    runs = [
        run(1, "CI", "main", "failure"),
        run(2, "CI", "main", "success"),
        run(3, "CI", "otra", "failure"),
        run(4, "CI", "otra", "cancelled"),
        run(5, "Release", "v0.1.0", "failure"),
        run(6, "Release", "v0.1.1", "success"),
        run(7, "Infra", "main", "timed_out"),
        run(8, "Fuentes", "main", "failure"),
        run(9, "Fuentes", "main", ""),
    ]
    assert [r["databaseId"] for r in runners.runs_in(runs, "failed")] == [7, 3]


def test_the_log_of_a_failed_job_is_only_of_the_step_that_failed() -> None:
    """GitHub prints the whole job when it does not know the step."""
    time = "2026-12-27T10:51:42.4496751Z"
    lines = [
        f"web\tUNKNOWN STEP\t\ufeff{time} ##[group]Run pnpm build",
        f"web\tUNKNOWN STEP\t{time} listo",
        f"web\tUNKNOWN STEP\t{time} ##[group]Run pnpm test",
        f"web\tUNKNOWN STEP\t{time} \x1b[36;1m1 failed\x1b[0m",
        f"web\tUNKNOWN STEP\t{time} ##[error]Process completed with exit code 1.",
        f"web\tUNKNOWN STEP\t{time} Cleaning up orphan processes",
        f"app\tCompila\t{time} sin marca",
    ]
    assert runners.failed_steps("\n".join(lines)) == {
        "web": [
            "##[group]Run pnpm test",
            "1 failed",
            "##[error]Process completed with exit code 1.",
        ],
        "app": ["sin marca"],
    }


def test_the_checked_runs_open_on_github(monkeypatch: pytest.MonkeyPatch) -> None:
    """Each one in the browser of the system, from any list."""
    opened: list[str] = []

    def owner(ctx: TaskContext) -> str:
        del ctx
        return "dueno"

    def browser(url: str) -> bool:
        opened.append(url)
        return "/c/" not in url

    monkeypatch.setattr(runners, "owner", owner)
    monkeypatch.setattr(runners.webbrowser, "open", browser)
    ctx = TaskContext("manage_runs")
    runners.manage_runs(ctx, "open", queued=["b#7"], failed=["a#12"])
    assert opened == [
        "https://github.com/dueno/b/actions/runs/7",
        "https://github.com/dueno/a/actions/runs/12",
    ]
    with pytest.raises(TaskError, match="No se pudo abrir el navegador"):
        runners.manage_runs(ctx, "open", running=["c#3"])


def test_what_failed_runs_again_or_shows_its_log(monkeypatch: pytest.MonkeyPatch) -> None:
    """Only the failed jobs; the rest go on after one GitHub refuses."""
    ran: list[list[str]] = []
    said: list[tuple[str, str]] = []

    def owner(ctx: TaskContext) -> str:
        del ctx
        return "dueno"

    def run(argv: Sequence[str], **_: object) -> int:
        ran.append(list(argv))
        return 1 if argv[3] == "3" else 0

    def capture(argv: Sequence[str], **_: object) -> str:
        assert argv[-1] == "--log-failed"
        return "web\tprueba\t2026-12-27T10:51:42.4Z ##[error]se rompió"

    monkeypatch.setattr(runners, "_gh", lambda: ["gh"])
    monkeypatch.setattr(runners, "owner", owner)
    ctx = TaskContext("manage_runs", log_sink=lambda text, level: said.append((level, text)))
    monkeypatch.setattr(ctx, "run", run)
    monkeypatch.setattr(ctx, "capture", capture)
    with pytest.raises(TaskError, match=r"GitHub no volvió a correr: c#3\."):
        runners.manage_runs(ctx, "rerun", failed=["c#3", "a#12"])
    assert ran == [
        ["gh", "run", "rerun", "3", "--repo", "dueno/c", "--failed"],
        ["gh", "run", "rerun", "12", "--repo", "dueno/a", "--failed"],
    ]
    runners.manage_runs(ctx, "log", failed=["a#12"])
    assert said == [
        ("info", "a#12  https://github.com/dueno/a/actions/runs/12"),
        ("warn", "─── web ───"),
        ("error", "se rompió"),
    ]


def test_cancelling_stops_each_checked_run(monkeypatch: pytest.MonkeyPatch) -> None:
    """`<repo>#<id>` is the run of that repo of the account."""
    ran: list[list[str]] = []

    def owner(ctx: TaskContext) -> str:
        del ctx
        return "dueno"

    def run(argv: Sequence[str], **_: object) -> int:
        ran.append(list(argv))
        return 0

    monkeypatch.setattr(runners, "_gh", lambda: ["gh"])
    monkeypatch.setattr(runners, "owner", owner)
    ctx = TaskContext("manage_runs")
    monkeypatch.setattr(ctx, "run", run)
    runners.manage_runs(ctx, "cancel", running=["c#3"], queued=["a#12", "b#7"])
    assert ran == [
        ["gh", "run", "cancel", "3", "--repo", "dueno/c"],
        ["gh", "run", "cancel", "12", "--repo", "dueno/a"],
        ["gh", "run", "cancel", "7", "--repo", "dueno/b"],
    ]


def test_cancelling_skips_a_run_that_ended(monkeypatch: pytest.MonkeyPatch) -> None:
    """GitHub refuses it: the rest are cancelled, a real fault said."""
    status = {"3": "completed", "7": "in_progress"}
    said: list[str] = []

    def owner(ctx: TaskContext) -> str:
        del ctx
        return "dueno"

    def run(argv: Sequence[str], **_: object) -> int:
        return 1 if argv[3] in status else 0

    def capture(argv: Sequence[str], **_: object) -> str:
        return status[argv[3]]

    monkeypatch.setattr(runners, "_gh", lambda: ["gh"])
    monkeypatch.setattr(runners, "owner", owner)
    ctx = TaskContext("manage_runs")
    ctx.log_sink = lambda text, level: said.append(text)
    monkeypatch.setattr(ctx, "run", run)
    monkeypatch.setattr(ctx, "capture", capture)
    runners.manage_runs(ctx, "cancel", running=["c#3"], queued=["a#12"])
    assert said == ["c#3 ya había terminado.", "1 jobs cancelados."]
    with pytest.raises(TaskError, match=r"1 jobs cancelados\. Sin cancelar: b#7\."):
        runners.manage_runs(ctx, "cancel", running=["b#7"], queued=["a#12"])


def test_the_checked_runs_go_first_on_each_chosen_machine(monkeypatch: pytest.MonkeyPatch) -> None:
    """Every machine is told, also after one that fails."""
    said: list[str] = []
    asked: list[tuple[str, list[str]]] = []
    chosen = {"linux": "ssh", "windows": "windows_ssh"}

    def linux(ctx: TaskContext, arguments: list[str]) -> str:
        del ctx
        asked.append(("ssh", arguments))
        return "waits 7\nwaits 7\nwaits 40\n"

    def windows(ctx: TaskContext, arguments: list[str]) -> str:
        del ctx
        asked.append(("windows_ssh", arguments))
        raise TaskError("no contesta")

    monkeypatch.setattr(own_runners, "machine", chosen.__getitem__)
    monkeypatch.setattr(runners, "_ask_linux", linux)
    monkeypatch.setattr(runners, "_ask_windows", windows)
    ctx = TaskContext("manage_runs")
    ctx.log_sink = lambda text, level: said.append(text)
    with pytest.raises(TaskError, match="No cambió el orden en Windows por SSH"):
        runners.manage_runs(ctx, running=["c#3"], queued=["b#7"])
    assert asked == [
        ("ssh", ["first", "3", "7"]),
        ("windows_ssh", ["first", "-Runs", "3,7"]),
    ]
    assert said[:3] == ["Linux por SSH: esperan lugar, en este orden:", "  b#7", "  40"]
    chosen["windows"] = ""
    runners.manage_runs(ctx, running=["c#3"])
    assert said[-1] == "Los jobs marcados toman lugar antes que los demás."
    chosen["linux"] = ""
    with pytest.raises(TaskError, match="ninguna máquina elegida"):
        runners.manage_runs(ctx, running=["c#3"])


def test_ordering_on_wsl_does_not_end_the_distro(monkeypatch: pytest.MonkeyPatch) -> None:
    """Its jobs run: only `first` runs in it."""
    ran: list[list[str]] = []

    def capture(argv: Sequence[str], **_: object) -> str:
        ran.append(list(argv))
        return ""

    def program(ctx: TaskContext, name: str) -> Path:
        del ctx, name
        return Path(__file__)

    monkeypatch.setattr(runners.HOST, "system", "Windows")
    monkeypatch.setattr(runners.process, "capture", capture)
    monkeypatch.setattr(runners, "program", program)
    ctx = TaskContext("manage_runs", config=Config({"WSL_RUNNER_DISTRO": "runner"}))
    assert runners._first_on(ctx, "wsl", ["3"]) == ""
    assert [argv[-4:] for argv in ran] == [["python3", "-", "first", "3"]]


def test_the_status_says_each_runner_of_a_machine(monkeypatch: pytest.MonkeyPatch) -> None:
    """The service of the machine and what GitHub sees, per repo."""
    config = Config({"LINUX_RUNNER_HOST": "198.51.100.4", "LINUX_RUNNER_KEY": "runner"})
    said: list[tuple[str, str]] = []

    def log(text: str, level: str) -> None:
        said.append((level, text))

    registered = {
        "web": [{"name": "vps-linux", "status": "online", "busy": True}],
        "app": [{"name": "vps-linux", "status": "offline", "busy": False}],
        "otro": [{"name": "vps-linux", "status": "online", "busy": False}],
    }
    waiting: list[dict[str, Any]] = []

    def owner(ctx: TaskContext) -> str:
        del ctx
        return "dueno"

    def account(capture: object, login: str) -> list[str]:
        del capture, login
        return ["web", "app"]

    def found(capture: object, login: str, repos: list[str]) -> dict[str, list[dict[str, Any]]]:
        del capture, login, repos
        return registered

    def queued(capture: object, login: str, repos: list[str]) -> list[dict[str, Any]]:
        del capture, login, repos
        return waiting

    def name(config: Config, machine: str) -> str:
        del config, machine
        return "vps-linux"

    def status(ctx: TaskContext, machine: str) -> str:
        del ctx, machine
        return (
            "jobs 2\nbusy 1\nwaiting 0\nrunner web active\nrunner app active\nrunner otro active\n"
        )

    monkeypatch.setattr(runners, "owner", owner)
    monkeypatch.setattr(runners, "account_repositories", account)
    monkeypatch.setattr(runners, "registered_runners", found)
    monkeypatch.setattr(runners, "account_runs", queued)
    monkeypatch.setattr(runners, "runner_name", name)
    monkeypatch.setattr(runners, "_machine_status", status)
    chosen = {"linux": "ssh", "windows": ""}
    monkeypatch.setattr(runners.own_runners, "machine", chosen.__getitem__)
    runners.runners_status(TaskContext("runners_status", config=config, log_sink=log))
    assert said == [
        ("info", "Linux por SSH · 1 de 2 lugares ocupados"),
        ("warn", "  Con problemas (1):"),
        ("warn", "    app: servicio active; GitHub lo ve desconectado"),
        ("info", "  Corriendo: web"),
        ("info", "  Libres (1): otro"),
        ("ok", "Ningún job espera en la cola de GitHub."),
    ]

    # with none at fault, and a run that waits
    said.clear()
    registered["app"][0]["status"] = "online"
    since = datetime.now(UTC) - timedelta(minutes=47, seconds=5)
    waiting.append(
        {
            "repository": "web",
            "workflowName": "CI",
            "headBranch": "main",
            "status": "queued",
            "startedAt": since.isoformat(),
        }
    )
    runners.runners_status(TaskContext("runners_status", config=config, log_sink=log))
    assert said[1:] == [
        ("ok", "  Con problemas: ninguno"),
        ("info", "  Corriendo: web"),
        ("info", "  Libres (2): app, otro"),
        ("warn", "En la cola de GitHub (1)"),
        ("info", "  web · CI · main · hace 47 min"),
    ]

    # with its data, but Linux has no machine by SSH: it is not asked
    said.clear()
    chosen["linux"] = "wsl"
    runners.runners_status(TaskContext("runners_status", config=config, log_sink=log))
    assert not [text for _, text in said if "Corriendo" in text]


def test_a_runner_key_shows_only_with_its_machine(monkeypatch: pytest.MonkeyPatch) -> None:
    """«Estado de runners» asks for Windows by SSH only if chosen."""
    chosen = {"linux": "ssh", "windows": "windows"}
    monkeypatch.setattr(own_runners, "machine", chosen.__getitem__)
    keys = settings.relevant_keys_for("runners_status")
    assert "LINUX_RUNNER_HOST" in keys
    assert "WINDOWS_RUNNER_HOST" not in keys
    assert "WINDOWS_RUNNER_HOST" not in settings.relevant_keys_for("runner_jobs")
    chosen.update(linux="wsl", windows="windows_ssh")
    keys = settings.relevant_keys_for("runners_status")
    assert "LINUX_RUNNER_HOST" not in keys
    assert "WINDOWS_RUNNER_HOST" in keys
    assert "WINDOWS_RUNNER_HOST" in settings.relevant_keys_for("runner_jobs")


def test_canone_is_required_only_with_a_machine(monkeypatch: pytest.MonkeyPatch) -> None:
    """Its runner programs are for a machine: none chosen, no folder."""
    chosen = {"linux": "", "windows": ""}
    monkeypatch.setattr(own_runners, "machine", chosen.__getitem__)
    assert "CANONE_DIR" not in settings.required_keys_for("runners_status")
    assert "CANONE_DIR" not in settings.required_keys_for("runner_jobs")
    assert "CANONE_DIR" in settings.required_keys_for("runner_machines")
    chosen["windows"] = "windows"
    assert "CANONE_DIR" not in settings.required_keys_for("runners_status")
    assert "CANONE_DIR" in settings.required_keys_for("runner_jobs")
    chosen["linux"] = "ssh"
    assert "CANONE_DIR" in settings.required_keys_for("runners_status")
