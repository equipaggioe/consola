"""Where each job runs, and the runners of its own it needs."""

import json
from collections.abc import Sequence
from pathlib import Path
from typing import Any

import pytest

from app.services import canone
from app.services.context import TaskContext
from app.services.envfile import Config
from app.services.errors import MissingConfig, TaskError
from app.services.projects import Project
from app.services.tasks import runners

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


def test_a_job_reads_by_what_it_does_its_system_and_its_workflows() -> None:
    """The box shows no variable (12_interfaz.md, §5)."""
    jobs = ["android (ci.yml)", "android (release.yml)"]
    assert canone.job_label("RUNNER_ANDROID", jobs, "linux") == (
        "Android · Linux · también el del release"
    )
    assert (
        canone.job_label("RUNNER_DESKTOP_WINDOWS", ["desktop windows (release.yml)"])
        == "Instaladores de escritorio · Windows"
    )
    assert canone.job_label("RUNNER_LINT", ["lint (ci.yml)"], "linux") == "lint · Linux"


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
LINUX = [_runner("offline", "self-hosted", "Linux", "X64")]


def test_a_box_is_checked_on_a_runner_of_its_own_and_disabled_with_why() -> None:
    """Without a runner of its system, on macOS or with no variable."""
    marks = canone.job_marks(FOUND, VALUES, private=True, registered=LINUX, build_tools=None)
    assert marks.checked == {"RUNNER_ANDROID"}
    assert marks.disabled == {"RUNNER_DESKTOP_WINDOWS", "RUNNER_DESKTOP_MACOS", "RUNNER_IOS"}
    assert "Windows" in marks.reasons["RUNNER_DESKTOP_WINDOWS"]
    assert "macOS" in marks.reasons["RUNNER_DESKTOP_MACOS"]
    assert "RUNNER_IOS" in marks.reasons["RUNNER_IOS"]


def test_a_job_on_a_missing_runner_can_still_go_back_to_github() -> None:
    """Its box stays enabled, checked, and says why it waits."""
    values = {**VALUES, "RUNNER_DESKTOP_WINDOWS": '["self-hosted", "windows"]'}
    marks = canone.job_marks(FOUND, values, private=True, registered=LINUX, build_tools=None)
    assert "RUNNER_DESKTOP_WINDOWS" in marks.checked
    assert "RUNNER_DESKTOP_WINDOWS" not in marks.disabled
    assert "Windows" in marks.reasons["RUNNER_DESKTOP_WINDOWS"]


def test_the_windows_installers_need_the_build_tools() -> None:
    """Only them: the other Windows jobs do not build the .exe."""
    windows = [*LINUX, _runner("offline", "self-hosted", "Windows")]
    without = canone.job_marks(FOUND, VALUES, private=True, registered=windows, build_tools=False)
    unknown = canone.job_marks(FOUND, VALUES, private=True, registered=windows, build_tools=None)
    assert "Build Tools" in without.reasons["RUNNER_DESKTOP_WINDOWS"]
    assert "RUNNER_DESKTOP_WINDOWS" in without.disabled
    assert "RUNNER_DESKTOP_WINDOWS" not in unknown.disabled


def test_a_public_repo_only_lets_a_job_back_to_github() -> None:
    """In it, anyone's pull request would run on the machine."""
    marks = canone.job_marks(FOUND, VALUES, private=False, registered=LINUX, build_tools=None)
    assert set(marks.reasons) == set(FOUND)
    assert marks.disabled == set(FOUND) - {"RUNNER_ANDROID"}


class _GitHub:
    """Answer the gh calls of «Dónde corre», and keep what it sets."""

    def __init__(self, values: dict[str, str]) -> None:
        self.values = values
        self.set: list[Sequence[str]] = []

    def capture(self, argv: Sequence[str], **_: object) -> str:
        if "list" in argv:
            return json.dumps([{"name": k, "value": v} for k, v in self.values.items()])
        if argv[-1] == ".runners":
            return json.dumps(LINUX)
        return "true"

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
    assert "Comprobación de canone · Linux: runner propio" in messages
    assert any(m.startswith("Instaladores de escritorio · macOS: GitHub") for m in messages)


def _install(
    monkeypatch: pytest.MonkeyPatch, machine: dict[str, str], private: bool = True
) -> tuple[TaskContext, list[tuple[str, list[str]]]]:
    """Return a context whose runner programs say where they ran.

    As on Windows, where «Linux en esta PC» is a distro of WSL: on
    Linux it would be a container, which these tests do not create.
    """
    monkeypatch.setattr(runners.HOST, "system", "Windows")
    called: list[tuple[str, list[str]]] = []
    ctx = TaskContext("install_runner", project=Project("repo", ".", ""), config=Config(machine))

    def tokens(ctx: TaskContext, login: str, chosen: list[str], kind: str) -> str:
        del ctx, login, chosen, kind
        return "token\n"

    def in_wsl(ctx: TaskContext, distro: str, arguments: list[str], tokens: str) -> None:
        del ctx, tokens
        called.append((distro, arguments))

    def on_windows(ctx: TaskContext, arguments: list[str], tokens: str) -> None:
        del ctx, tokens
        called.append(("windows", arguments))

    def repo(root: Path) -> tuple[str, str]:
        del root
        return "dueno/repo", "repo"

    monkeypatch.setattr(runners, "_gh", lambda: ["gh"])
    monkeypatch.setattr(runners, "_repo", repo)
    monkeypatch.setattr(runners, "_tokens", tokens)
    monkeypatch.setattr(runners, "_in_wsl", in_wsl)
    monkeypatch.setattr(runners, "_on_windows", on_windows)

    def start(distro: str) -> None:
        del distro

    def capture(argv: Sequence[str], **_: object) -> str:
        del argv
        return "true" if private else "false"

    def wsl_power(ctx: TaskContext, distro: str, wanted: str) -> None:
        del ctx, distro, wanted

    monkeypatch.setattr(runners.own_runners, "start", start)
    monkeypatch.setattr(runners, "_wsl_power", wsl_power)
    monkeypatch.setattr(ctx, "capture", capture)
    return ctx, called


def test_the_runner_of_linux_goes_to_the_chosen_machine(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Each Linux machine with its own data and jobs at a time."""
    machine = {
        "WSL_RUNNER_DISTRO": "Runner",
        "WSL_RUNNER_JOBS": "2",
        "LINUX_RUNNER_JOBS": "3",
        "LINUX_RUNNER_HOST": "vps",
        "LINUX_RUNNER_KEY": "llave",
    }
    ctx, called = _install(monkeypatch, machine)
    entries: list[tuple[str, list[str]]] = []

    def ssh_entry(ctx: TaskContext, host: str, user: str, key: str, port: int) -> str:
        del ctx
        return f"{user}@{host}:{port} {key}"

    def by_ssh(ctx: TaskContext, entry: str, arguments: list[str], tokens: str) -> None:
        del ctx, tokens
        entries.append((entry, arguments))

    monkeypatch.setattr(runners, "_ssh_entry", ssh_entry)
    monkeypatch.setattr(runners, "_by_ssh", by_ssh)
    runners.install_runner(ctx, machine="wsl")
    runners.install_runner(ctx, machine="ssh")
    assert called == [("Runner", ["install", "dueno", "repo", "--jobs", "2"])]
    assert entries == [("root@vps:22 llave", ["install", "dueno", "repo", "--jobs", "3"])]


def test_the_runner_of_linux_needs_its_machine_and_one_job(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """A chosen machine without its data stops, and so do zero jobs.

    The distro of this PC is `runner` if none is given.
    """
    ctx, called = _install(monkeypatch, {})
    with pytest.raises(MissingConfig):
        runners.install_runner(ctx, machine="ssh")
    monkeypatch.setattr(runners.HOST, "system", "Windows")
    runners.install_runner(ctx, machine="wsl")
    assert called == [("runner", ["install", "dueno", "repo", "--jobs", "1"])]
    ctx, _ = _install(monkeypatch, {"WSL_RUNNER_DISTRO": "Runner", "WSL_RUNNER_JOBS": "0"})
    with pytest.raises(TaskError, match="al menos un job"):
        runners.install_runner(ctx, machine="wsl")


def test_the_runner_of_windows_takes_the_mode_of_the_pc(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """`-Manual` unless the runners of Windows are always on."""
    ctx, called = _install(monkeypatch, {})
    modes = iter(["consola", "always"])

    def mode(system: str) -> str:
        assert system == "windows"
        return next(modes)

    monkeypatch.setattr(runners.own_runners, "mode", mode)
    runners.install_runner(ctx, machine="windows")
    runners.install_runner(ctx, machine="windows")
    assert called == [
        ("windows", ["install", "-Owner", "dueno", "-Repositories", "repo", "-Manual"]),
        ("windows", ["install", "-Owner", "dueno", "-Repositories", "repo"]),
    ]


def test_the_distro_is_created_and_deleted_only_when_asked(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """On Windows, `wsl --install Debian` and `wsl --unregister`."""
    ctx, called = _install(monkeypatch, {})
    ran: list[list[str]] = []

    def run(argv: Sequence[str], **_: object) -> int:
        ran.append(list(argv))
        return 0

    there = iter([False, True])
    monkeypatch.setattr(ctx, "run", run)
    monkeypatch.setattr(runners.HOST, "system", "Windows")
    monkeypatch.setattr(runners.own_runners, "exists", lambda distro: next(there))
    monkeypatch.setattr(runners.own_runners, "forget_wsl", lambda distro: None)
    _machine_serves(monkeypatch, "repo")
    runners.install_runner(ctx, machine="wsl", create=True)
    runners.remove_runner(ctx, machine="wsl", uninstall=True, drop=True)
    assert ran == [
        ["wsl.exe", "--install", "Debian", "--name", "runner", "--no-launch"],
        ["wsl.exe", "--unregister", "runner"],
    ]
    assert [distro for distro, _ in called] == ["runner", "runner"]
    with pytest.raises(TaskError, match="no sirve"):
        runners.create_machine(ctx, "../etc")


def _confirming(answer: str) -> TaskContext:
    """Return a context with no repo that answers every question so."""

    def ask(question: str, shape: str, danger: bool, expect: str) -> str:
        del question, shape, danger, expect
        return answer

    return TaskContext("uninstall_machine", config=Config({}), ask_sink=ask)


def test_the_distro_is_created_and_deleted_with_no_repo(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Deleting is «Borrar distro» of «Desinstalar máquina».

    With no runner, it deletes the distro without uninstalling.
    """
    _, called = _install(monkeypatch, {})
    ran: list[list[str]] = []

    def run(argv: Sequence[str], **_: object) -> int:
        ran.append(list(argv))
        return 0

    there = iter([False, True])
    monkeypatch.setattr(runners.HOST, "system", "Windows")
    monkeypatch.setattr(runners.own_runners, "exists", lambda distro: next(there))
    monkeypatch.setattr(runners, "owner", lambda ctx: "dueno")
    _machine_serves(monkeypatch)
    ctx = _confirming("pc-linux")
    monkeypatch.setattr(ctx, "run", run)
    runners.create_machine(ctx, "runner")
    runners.uninstall_machine(ctx, machine="wsl", drop=True)
    assert ran == [
        ["wsl.exe", "--install", "Debian", "--name", "runner", "--no-launch"],
        ["wsl.exe", "--unregister", "runner"],
    ]
    assert called == []


def test_uninstalling_the_machine_takes_every_runner_off(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """With no repo: every runner of the machine, its name typed."""
    _, called = _install(monkeypatch, {})
    _machine_serves(monkeypatch, "a", "b")
    monkeypatch.setattr(runners, "owner", lambda ctx: "dueno")
    monkeypatch.setattr(runners.HOST, "system", "Windows")
    monkeypatch.setattr(runners.own_runners, "forget_wsl", lambda distro: None)
    runners.uninstall_machine(_confirming("otra"), machine="wsl")
    assert called == []
    runners.uninstall_machine(_confirming("pc-linux"), machine="wsl")
    assert called == [("runner", ["remove", "dueno", "a", "b", "--uninstall"])]
    # With «Borrar distro», the distro goes after uninstalling.
    called.clear()
    dropped: list[str] = []
    monkeypatch.setattr(runners, "drop_machine", lambda ctx, distro: dropped.append(distro))
    runners.uninstall_machine(_confirming("pc-linux"), machine="wsl", drop=True)
    assert called == [("runner", ["remove", "dueno", "a", "b", "--uninstall"])]
    assert dropped == ["runner"]


def test_a_machine_with_no_runner_is_uninstalled(monkeypatch: pytest.MonkeyPatch) -> None:
    """With no repo to take off, `remove --uninstall` alone."""
    _, called = _install(monkeypatch, {})
    _machine_serves(monkeypatch)
    monkeypatch.setattr(runners, "owner", lambda ctx: "dueno")
    monkeypatch.setattr(runners.own_runners, "forget_wsl", lambda distro: None)
    runners.uninstall_machine(_confirming("pc-linux"), machine="wsl")
    assert called == [("runner", ["remove", "dueno", "--uninstall"])]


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
    monkeypatch.setattr(runners.shutil, "which", lambda tool: f"/usr/bin/{tool}")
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
    monkeypatch.setattr(runners.own_runners, "exists", lambda distro: False)
    monkeypatch.setattr(runners.HOST, "system", "Windows")
    runners.create_machine(ctx, "runner", r"D:\wsl\runner")
    assert ran == [
        ["wsl.exe", "--install", "Debian", "--name", "runner"]
        + ["--location", r"D:\wsl\runner", "--no-launch"]
    ]
    done = _root(monkeypatch)
    monkeypatch.setattr(runners.shutil, "which", lambda tool: f"/usr/bin/{tool}")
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
    assert "readlink -f /var/lib/machines/runner" in " ".join(done[1][0])


def test_the_container_takes_sudo_only_to_or_from_always(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Enabling or disabling its unit; the rest, the polkit rule."""
    done = _root(monkeypatch)
    now: list[str] = []
    modes = iter(["always", "consola"])
    monkeypatch.setattr(runners.own_runners, "mode", lambda system, distro: next(modes))
    monkeypatch.setattr(runners.own_runners, "container_now", lambda d, w: now.append(w))
    ctx = TaskContext("runners_power")
    runners._container_mode(ctx, "runner", "always")
    runners._container_mode(ctx, "runner", "off")
    runners._container_mode(ctx, "runner", "consola")
    assert [command for command, _ in done] == [
        ["systemctl", "enable", "machines.target"],
        ["systemctl", "enable", "--now", "systemd-nspawn@runner.service"],
        ["systemctl", "disable", "systemd-nspawn@runner.service"],
    ]
    assert now == ["off", "consola"]


def _modes(
    monkeypatch: pytest.MonkeyPatch, windows: str, present: bool = True
) -> tuple[TaskContext, list[object], dict[str, str]]:
    """Return a context whose PC is in that mode, and what changed.

    Without `present`, the PC has no runner.
    """
    done: list[object] = []
    saved: dict[str, str] = {}
    ctx = TaskContext(
        "runners_power",
        project=Project("repo", ".", ""),
        config=Config({"WSL_RUNNER_DISTRO": "Runner"}),
    )

    def on_windows(ctx: TaskContext, arguments: list[str], tokens: str) -> None:
        del ctx, tokens
        done.append(arguments)

    def mode(system: str) -> str:
        del system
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
    return ctx, done, saved


def test_windows_asks_for_the_administrator_only_to_or_from_always(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Between «con Consola» and «apagados» it only starts or stops."""
    ctx, done, saved = _modes(monkeypatch, "consola")
    runners.runners_power(ctx, windows="off")
    runners.runners_power(ctx, windows="always")
    assert done == ["windows off", ["mode"]]
    ctx, done, _ = _modes(monkeypatch, "always")
    runners.runners_power(ctx, windows="consola")
    assert done == [["mode", "-Manual"], "windows consola"]
    assert saved == {"windows": "always"}


def test_wsl_takes_its_mode_and_a_hidden_system_is_left(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """The axis of Windows, hidden outside Windows, changes nothing."""
    ctx, done, saved = _modes(monkeypatch, "consola")
    runners.runners_power(ctx, windows="", wsl="always")
    assert done == ["Runner always"]
    assert saved == {"wsl": "always"}


def test_a_system_without_runner_only_saves_its_mode(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Nothing to start or stop: the first runner takes it."""
    ctx, done, saved = _modes(monkeypatch, "consola", present=False)
    messages: list[str] = []
    ctx.log_sink = lambda text, level: messages.append(text)
    runners.runners_power(ctx, windows="always", wsl="off")
    assert done == []
    assert saved == {"windows": "always", "wsl": "off"}
    assert sum("el modo se aplica al instalar el primero" in m for m in messages) == 2


def test_a_runner_of_this_pc_takes_the_mode_chosen_before(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Installing it puts the saved mode on the distro."""
    ctx, _ = _install(monkeypatch, {"WSL_RUNNER_DISTRO": "Runner"})
    put: list[tuple[str, str]] = []

    def wsl_power(ctx: TaskContext, distro: str, wanted: str) -> None:
        del ctx
        put.append((distro, wanted))

    monkeypatch.setattr(runners, "_wsl_power", wsl_power)
    monkeypatch.setattr(runners.own_runners, "saved_mode", lambda system: "always")
    runners.install_runner(ctx, machine="wsl")
    assert put == [("Runner", "always")]


def test_a_public_repo_gets_no_runner_but_can_remove_one(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """In it, anyone's pull request would run on the machine."""
    ctx, called = _install(monkeypatch, {"WSL_RUNNER_DISTRO": "Runner"}, private=False)
    with pytest.raises(TaskError, match="público"):
        runners.install_runner(ctx, machine="wsl")
    runners.remove_runner(ctx, machine="wsl")
    assert called == [("Runner", ["remove", "dueno", "repo"])]


def test_a_job_does_not_go_to_a_runner_the_repo_lacks(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Checked again by hand, the task leaves it on GitHub."""
    values = {"RUNNER_DESKTOP_WINDOWS": '"windows-latest"'}
    github = _GitHub(values)
    ctx = _context(_repo(tmp_path), [], github, monkeypatch)
    runners.runner_jobs(ctx, release=["RUNNER_DESKTOP_WINDOWS"])
    assert github.set == []


def test_the_runner_of_windows_by_ssh_runs_runner_ps1_there(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """It uploads runner.ps1, runs it with the tokens, deletes it."""
    machine = {"WINDOWS_RUNNER_HOST": "pc", "WINDOWS_RUNNER_USER": "admin"}
    ctx, _ = _install(monkeypatch, {**machine, "WINDOWS_RUNNER_KEY": "llave"})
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
    runners.install_runner(ctx, machine="windows_ssh")
    assert done == [
        "upload runner.ps1 consola-runner.ps1",
        "powershell -NoProfile -ExecutionPolicy Bypass -File consola-runner.ps1 install "
        "-Owner dueno -Repositories repo",
        "del consola-runner.ps1",
    ]
    assert stdin == ["token\n", None]


def test_the_build_tools_are_looked_for_on_the_pc_of_the_runner(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """This PC by its name, another by SSH; with no runner, unknown."""
    here = _runner("offline", "self-hosted", "Windows") | {
        "name": f"{runners.socket.gethostname()}-windows"
    }
    other = _runner("offline", "self-hosted", "Windows") | {"name": "otra-windows"}

    def remote(config: Config) -> bool:
        del config
        return False

    monkeypatch.setattr(runners, "_build_tools", lambda: True)
    monkeypatch.setattr(runners, "_remote_build_tools", remote)
    with_host = Config({"WINDOWS_RUNNER_HOST": "pc"})
    assert runners._windows_build_tools([here], with_host) is True
    assert runners._windows_build_tools([other], with_host) is False
    assert runners._windows_build_tools([other], Config()) is None
    assert runners._windows_build_tools(LINUX, with_host) is None


def _machine_serves(monkeypatch: pytest.MonkeyPatch, *repositories: str) -> None:
    """Make the machine's runners be those of the repos given."""

    def name(config: Config, machine: str) -> str:
        del config, machine
        return "pc-linux"

    def on(capture: object, login: str, runner: str) -> list[str]:
        del capture, login
        assert runner == "pc-linux"
        return list(repositories)

    monkeypatch.setattr(runners, "runner_name", name)
    monkeypatch.setattr(runners, "repositories_on", on)


def test_removing_offers_only_the_machines_with_the_runner_of_the_repo(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """By the names GitHub gives; without data or answer, left out."""
    names = {"ssh": "vps-linux", "wsl": "pc-linux", "windows": "PC-windows"}

    def name(config: Config, machine: str) -> str:
        del config
        if machine == "windows_ssh":
            raise TaskError("no contesta")
        return names[machine]

    def capture(argv: Sequence[str], **_: object) -> str:
        assert argv[-3] == "repos/dueno/repo/actions/runners"
        return "pc-windows\nvps-linux\n"

    def repo(root: Path) -> tuple[str, str]:
        del root
        return "dueno/repo", "repo"

    monkeypatch.setattr(runners, "_gh", lambda: ["gh"])
    monkeypatch.setattr(runners, "_repo", repo)
    monkeypatch.setattr(runners, "runner_name", name)
    monkeypatch.setattr(runners.process, "capture", capture)
    monkeypatch.setattr(runners.HOST, "system", "Windows")
    config = Config(
        {
            "LINUX_RUNNER_HOST": "vps",
            "LINUX_RUNNER_KEY": "llave",
            "WSL_RUNNER_DISTRO": "Runner",
            "WINDOWS_RUNNER_HOST": "pc",
            "WINDOWS_RUNNER_USER": "admin",
            "WINDOWS_RUNNER_KEY": "llave",
        }
    )
    assert runners.installed_machines(config, Path(".")) == ["ssh", "windows"]
    assert runners.installed_machines(Config(), Path(".")) == ["windows"]


def test_removing_every_runner_and_the_machine(monkeypatch: pytest.MonkeyPatch) -> None:
    """The repos come from GitHub, by the name of the runners."""
    ctx, called = _install(monkeypatch, {"WSL_RUNNER_DISTRO": "Runner"})
    _machine_serves(monkeypatch, "otro", "repo")
    runners.remove_runner(ctx, machine="wsl", every=True, uninstall=True)
    runners.remove_runner(ctx, machine="windows", every=True)
    assert called == [
        ("Runner", ["remove", "dueno", "otro", "repo", "--uninstall"]),
        ("windows", ["remove", "-Owner", "dueno", "-Repositories", "otro,repo"]),
    ]


def test_the_machine_uninstalls_alone_only_without_other_runners(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Another repo's runner stops it; this one's alone goes with it."""
    ctx, called = _install(monkeypatch, {"WSL_RUNNER_DISTRO": "Runner"})
    _machine_serves(monkeypatch, "otro", "repo")
    with pytest.raises(TaskError, match="otro"):
        runners.remove_runner(ctx, machine="wsl", uninstall=True)
    assert called == []
    _machine_serves(monkeypatch, "repo")
    runners.remove_runner(ctx, machine="wsl", uninstall=True)
    _machine_serves(monkeypatch)
    runners.remove_runner(ctx, machine="wsl", uninstall=True)
    assert called == [
        ("Runner", ["remove", "dueno", "repo", "--uninstall"]),
        ("Runner", ["remove", "dueno", "--uninstall"]),
    ]


def test_preparing_the_machine_registers_no_runner(monkeypatch: pytest.MonkeyPatch) -> None:
    """`prepare`, with no owner, no repo and no token."""
    ctx, called = _install(monkeypatch, {"WSL_RUNNER_DISTRO": "runner", "WSL_RUNNER_JOBS": "2"})
    runners.prepare_machine(ctx, machine="wsl")
    runners.prepare_machine(ctx, machine="windows")
    assert called == [("runner", ["prepare", "--jobs", "2"]), ("windows", ["prepare"])]


def test_the_status_of_a_machine_reads_its_counts_and_runners() -> None:
    """runner.py says its counts; runner.ps1, only its runners."""
    linux = "jobs 2\nbusy 1\nwaiting 0\nrunner web active\nrunner app inactive\n"
    assert runners.parse_status(linux) == (
        {"jobs": 2, "busy": 1, "waiting": 0},
        {"web": "active", "app": "inactive"},
    )
    assert runners.parse_status("runner web running\r\n") == ({}, {"web": "running"})


def test_the_queue_lists_the_runs_of_every_repo_oldest_first() -> None:
    """A repo that cannot be read is skipped."""
    answers = {
        "dueno/a": [{"databaseId": 2, "workflowName": "CI", "createdAt": "2026-12-16T10:05:00Z"}],
        "dueno/b": [{"databaseId": 1, "workflowName": "CI", "createdAt": "2026-12-16T10:00:00Z"}],
    }

    def capture(argv: Sequence[str], **_: object) -> str:
        repo = argv[argv.index("--repo") + 1]
        assert argv[argv.index("--status") + 1] == "queued"
        if repo not in answers:
            raise TaskError("sin acceso")
        return json.dumps(answers[repo])

    runs = runners.queued_runs(capture, "dueno", ["a", "b", "c"])
    assert [(run["repository"], run["databaseId"]) for run in runs] == [("b", 1), ("a", 2)]


def test_cancelling_stops_each_checked_run(monkeypatch: pytest.MonkeyPatch) -> None:
    """`<repo>#<id>` is the run of that repo of the account."""
    ran: list[list[str]] = []

    def owner(ctx: TaskContext) -> str:
        del ctx
        return "dueno"

    def run(argv: Sequence[str], **_: object) -> None:
        ran.append(list(argv))

    monkeypatch.setattr(runners, "_gh", lambda: ["gh"])
    monkeypatch.setattr(runners, "owner", owner)
    ctx = TaskContext("cancel_queued")
    monkeypatch.setattr(ctx, "run", run)
    runners.cancel_queued(ctx, runs=["a#12", "b#7"])
    assert ran == [
        ["gh", "run", "cancel", "12", "--repo", "dueno/a"],
        ["gh", "run", "cancel", "7", "--repo", "dueno/b"],
    ]


def test_the_status_says_each_runner_of_a_machine(monkeypatch: pytest.MonkeyPatch) -> None:
    """The service of the machine and what GitHub sees, per repo."""
    config = Config({"LINUX_RUNNER_HOST": "198.51.100.4", "LINUX_RUNNER_KEY": "runner"})
    said: list[tuple[str, str]] = []

    def log(text: str, level: str) -> None:
        said.append((level, text))

    registered = {
        "web": [{"name": "vps-linux", "status": "online", "busy": True}],
        "app": [{"name": "vps-linux", "status": "offline", "busy": False}],
    }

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
        return []

    def name(config: Config, machine: str) -> str:
        del config, machine
        return "vps-linux"

    def status(ctx: TaskContext, machine: str) -> str:
        del ctx, machine
        return "jobs 2\nbusy 1\nwaiting 0\nrunner web active\nrunner app active\n"

    monkeypatch.setattr(runners, "owner", owner)
    monkeypatch.setattr(runners, "account_repositories", account)
    monkeypatch.setattr(runners, "registered_runners", found)
    monkeypatch.setattr(runners, "queued_runs", queued)
    monkeypatch.setattr(runners, "runner_name", name)
    monkeypatch.setattr(runners, "_machine_status", status)
    runners.runners_status(TaskContext("runners_status", config=config, log_sink=log))
    web = next(level for level, text in said if text.strip().startswith("web:"))
    app = next(level for level, text in said if text.strip().startswith("app:"))
    assert (web, app) == ("ok", "warn")
