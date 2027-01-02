"""The Codex host entry, `moxi-turns-codex-host`: its flags, the settings check it keeps,
and the host as a process of its own over the stub `codex` binary."""

from __future__ import annotations

import json
import logging
import os
import signal
import subprocess
import sys
import threading
import time
from pathlib import Path

import pytest

from moxi import proc as moxi_proc
from moxi_dev.testing import PROC_WAIT_S, wait_for
from moxi_turns import client as turns_client
from moxi_turns import codex as codex_module
from moxi_turns import codex_appserver
from moxi_turns import codex_host
from moxi_turns.additions import LaunchAdditions
from moxi_turns.codex import CodexHarness, launch_args, verify_options
from moxi_turns.codex_host import UsageError, main
from moxi_turns.codex_window import RESTORE_SCREEN
from moxi_turns.endpoint import Endpoint

from conftest import end_endpoint, write_config
from fake_codex import calls, end_recorded, events, install
from test_codex_host import FakeAppServer, FakeClient

LINUX = pytest.mark.skipif(not sys.platform.startswith("linux"),
                           reason="the host's process tests read /proc and use a pty")
HOST = Path(sys.executable).parent / "moxi-turns-codex-host"
#: The host with its own pid recorded first, which the process tests run on Windows.
RUN_HOST = Path(__file__).resolve().with_name("run_codex_host.py")
WINDOWS = sys.platform == "win32"
#: How long a host gets to come up, or to end once asked.
WAIT = 30.0


# -- the flags ---------------------------------------------------------------------------

def _args(tmp_path, *flags) -> dict:
    return launch_args(["--cwd", str(tmp_path), *flags])


def _roster_flags(roots, *, allow_network=True):
    return ["--option", "agents.enabled=false",
            "--option", f"sandbox_workspace_write.writable_roots={json.dumps(roots)}",
            "--option", f"sandbox_workspace_write.network_access={str(allow_network).lower()}"]


# Today's roster shapes: the flags comms' wrapper passes for each row, and the options
# its `launch_options()` builds for that row, which the flags must give unchanged.
ROSTER_ROWS = {
    "default row with the record's root added": (
        ["--sandbox", "workspace-write", *_roster_flags(["/srv/record"])],
        {"sandbox": "workspace-write", "config": {
            "agents": {"enabled": False},
            "sandbox_workspace_write": {"writable_roots": ["/srv/record"],
                                        "network_access": True}}}),
    "roots, a model and the network off": (
        ["--sandbox", "workspace-write", "--model", "gpt-sample",
         *_roster_flags(["/srv/row", "/srv/record"], allow_network=False)],
        {"sandbox": "workspace-write", "model": "gpt-sample", "config": {
            "agents": {"enabled": False},
            "sandbox_workspace_write": {"writable_roots": ["/srv/row", "/srv/record"],
                                        "network_access": False}}}),
    "read-only": (
        ["--sandbox", "read-only", *_roster_flags([])],
        {"sandbox": "read-only", "config": {
            "agents": {"enabled": False},
            "sandbox_workspace_write": {"writable_roots": [], "network_access": True}}}),
    "danger-full-access": (
        ["--sandbox", "danger-full-access", *_roster_flags(["/srv/record"])],
        {"sandbox": "danger-full-access", "config": {
            "agents": {"enabled": False},
            "sandbox_workspace_write": {"writable_roots": ["/srv/record"],
                                        "network_access": True}}}),
    "a permission profile with its table": (
        ["--permissions", "locked", "--model", "gpt-sample",
         "--option", "agents.enabled=false",
         "--option", "permissions.locked={network = {enabled = true}}"],
        {"permissions": "locked", "model": "gpt-sample", "config": {
            "agents": {"enabled": False},
            "permissions": {"locked": {"network": {"enabled": True}}}}}),
    "a permission profile alone": (
        ["--permissions", "locked", "--option", "agents.enabled=false"],
        {"permissions": "locked", "config": {"agents": {"enabled": False}}}),
}


@pytest.mark.parametrize("row", sorted(ROSTER_ROWS))
def test_the_flags_for_each_roster_row_give_the_options_comms_builds(tmp_path, row):
    flags, options = ROSTER_ROWS[row]
    got = _args(tmp_path, *flags)
    assert got["options"] == options
    assert got == {"cwd": str(tmp_path), "options": options, "instructions": None,
                   "resume": None, "fork": None, "window": True}


@pytest.mark.parametrize("row", sorted(ROSTER_ROWS))
def test_an_options_file_carries_the_same_options_whole(tmp_path, row):
    options = ROSTER_ROWS[row][1]
    path = tmp_path / "options.json"
    path.write_text(json.dumps(options))
    assert _args(tmp_path, "--options-file", str(path))["options"] == options


def test_flags_beside_an_options_file_replace_its_keys(tmp_path):
    path = tmp_path / "options.json"
    path.write_text(json.dumps({"permissions": "locked", "model": "old", "config": {
        "agents": {"enabled": True}, "keep": {"me": 1}}}))
    got = _args(tmp_path, "--options-file", str(path), "--sandbox", "workspace-write",
                "--model", "new", "--option", "agents.enabled=false")
    # --sandbox replaces the file's choice: a profile and a sandbox are one choice.
    assert got["options"] == {"sandbox": "workspace-write", "model": "new", "config": {
        "agents": {"enabled": False}, "keep": {"me": 1}}}


@pytest.mark.parametrize(("text", "value"), [
    ("true", True), ("3", 3), ("1.5", 1.5), ('"quoted"', "quoted"),
    ('["/a", "/b"]', ["/a", "/b"]), ("{ x = 1 }", {"x": 1}),
    ("gpt-5", "gpt-5"), ("'single'", "single"), ("plain words", "plain words"),
])
def test_an_option_value_is_read_as_codex_reads_a_config_override(tmp_path, text, value):
    got = _args(tmp_path, "--option", f"a.b={text}")["options"]
    assert got == {"config": {"a": {"b": value}}}


@pytest.mark.parametrize(("key", "path"), [
    ('projects."/home/x/my dir.d".trust_level',
     ["projects", "/home/x/my dir.d", "trust_level"]),
    ("sandbox_workspace_write.network_access", ["sandbox_workspace_write", "network_access"]),
    ("projects.'/srv/a.b'.trust_level", ["projects", "/srv/a.b", "trust_level"]),
    ('a . "b.c" . d', ["a", "b.c", "d"]),
    ('"x=y".z', ["x=y", "z"]),
    ("model", ["model"]),
])
def test_an_option_key_is_read_as_a_toml_dotted_key(tmp_path, key, path):
    config = _args(tmp_path, "--option", f'{key}="trusted"')["options"]["config"]
    for part in path:
        assert list(config) == [part]
        config = config[part]
    assert config == "trusted"


def test_options_under_one_quoted_key_share_its_table(tmp_path):
    cwd = "/home/x/my.dir"
    got = _args(tmp_path, "--option", f'projects."{cwd}".trust_level="trusted"',
                "--option", f'projects."{cwd}".note=1')["options"]
    assert got == {"config": {"projects": {cwd: {"trust_level": "trusted", "note": 1}}}}


def test_the_rest_of_the_flags(tmp_path):
    text = "You are the planner.\n"
    path = tmp_path / "instructions.md"
    path.write_text(text)
    got = _args(tmp_path, "--instructions-file", str(path), "--resume", "thread-9",
                "--no-window")
    assert got == {"cwd": str(tmp_path), "options": {}, "instructions": text,
                   "resume": "thread-9", "fork": None, "window": False}


def test_fork_names_the_thread_a_launch_forks(tmp_path):
    got = _args(tmp_path, "--fork", "thread-9")
    assert (got["fork"], got["resume"]) == ("thread-9", None)


@pytest.mark.parametrize(("flags", "words"), [
    (["--option", "sandbox_mode=workspace-write"], "--sandbox"),
    (["--sandbox", "read-only", "--permissions", "locked"], "not allowed with"),
    (["--sandbox", "open"], "invalid choice"),
    (["--option", "no-equals"], "KEY=VALUE"),
    (["--option", "a..b=1"], "KEY=VALUE"),
    (["--option", "=1"], "KEY=VALUE"),
    (["--option", 'projects."/open.trust_level=1'], "KEY=VALUE"),
    (["--option", "projects./home/x.trust_level=1"], "KEY=VALUE"),
    (["--option", "a.=1"], "KEY=VALUE"),
    (["--option", "[t]\nb=1"], "KEY=VALUE"),
    (["--option", '"a\nb"=1'], "KEY=VALUE"),
    (["--option", "when=1979-05-27"], "date"),
    (["--resume", " "], "thread id"),
    (["--fork", " "], "thread id"),
    (["--fork", "thread-9", "--resume", "thread-8"], "not allowed with"),
    (["--surprise"], "unrecognized"),
])
def test_a_refused_flag_exits_2_before_anything_starts(tmp_path, capsys, flags, words):
    assert main(["--cwd", str(tmp_path), *flags]) == 2
    err = capsys.readouterr().err
    assert err.startswith("moxi-turns-codex-host: ") and words in err


@pytest.mark.parametrize(("options", "words"), [
    ({"approvalPolicy": "on-request"}, "keys turns owns: approvalPolicy"),
    ({"cwd": "/elsewhere", "threadId": "t"}, "keys turns owns: cwd, threadId"),
    ({"sandbox": "read-only", "permissions": "locked"}, "one choice"),
    ({"sandbox": "open"}, "is not one of"),
    ({"config": {"sandbox_mode": "read-only"}}, "--sandbox"),
    ({"config": []}, "config is a JSON object"),
    ([], "not a JSON object"),
])
def test_an_options_file_the_host_refuses_exits_2(tmp_path, capsys, options, words):
    path = tmp_path / "options.json"
    path.write_text(json.dumps(options))
    assert main(["--cwd", str(tmp_path), "--options-file", str(path)]) == 2
    assert words in capsys.readouterr().err


def test_missing_files_and_dirs_are_usage_errors(tmp_path):
    with pytest.raises(UsageError, match="not a directory"):
        launch_args(["--cwd", str(tmp_path / "nowhere")])
    with pytest.raises(UsageError, match="--options-file"):
        _args(tmp_path, "--options-file", str(tmp_path / "none.json"))
    with pytest.raises(UsageError, match="--instructions-file"):
        _args(tmp_path, "--instructions-file", str(tmp_path / "none.md"))
    with pytest.raises(UsageError, match="--cwd"):
        launch_args([])


# -- the settings check ------------------------------------------------------------------

def _options(tmp_path, roots=(), *, allow_network=True):
    return _args(tmp_path, "--sandbox", "workspace-write",
                 *_roster_flags([str(r) for r in roots], allow_network=allow_network))["options"]


@pytest.mark.parametrize(("reported", "reason"), [
    ({"type": "readOnly", "networkAccess": True, "writableRoots": []},
     "sandbox is 'readOnly', not 'workspaceWrite'"),
    ({"type": "workspaceWrite", "networkAccess": False, "writableRoots": []},
     "network access is off, not on"),
    ({"type": "workspaceWrite", "networkAccess": True, "writableRoots": []},
     "writable roots lack"),
])
def test_the_check_names_each_mismatch(tmp_path, reported, reason):
    options = _options(tmp_path, [tmp_path / "row"])
    answer = {"cwd": str(tmp_path), "sandbox": reported}
    assert reason in verify_options(options, answer, tmp_path)


def test_the_check_counts_the_working_dir_as_writable(tmp_path):
    options = _options(tmp_path, [tmp_path])
    answer = {"sandbox": {"type": "workspaceWrite", "networkAccess": True,
                          "writableRoots": []}}
    assert verify_options(options, answer, tmp_path) is None
    assert verify_options(options, {**answer, "cwd": str(tmp_path)}, "/elsewhere") is None


def test_a_permission_profile_or_an_unreported_sandbox_is_not_checked(tmp_path):
    profile = _args(tmp_path, "--permissions", "locked")["options"]
    assert verify_options(profile, {"sandbox": {"type": "readOnly"}}, tmp_path) is None
    assert verify_options(_options(tmp_path, [tmp_path / "x"]), {}, tmp_path) is None


class _Reporting(FakeClient):
    """The fake client, whose load answers report `report` as the loaded sandbox."""

    report: dict = {}

    def call(self, method, params=None, timeout=None):
        result = super().call(method, params, timeout)
        if method in ("thread/start", "thread/resume"):
            result = {**result, "sandbox": self.report, "cwd": self.harness.cwd}
        return result


def _checked_host(turns_env, report, *, ran=(), **kwargs):
    """A host on a reporting client; `ran` are the turns the thread has had."""
    made = []
    harness = None

    def clients(**kw):
        client = type("Client", (_Reporting,), {"report": report})(harness, **kw)
        made.append(client)
        return client

    harness = CodexHarness(turns_env, window=False, ping=["/env/bin/moxi-turns-ping"],
                           client_factory=clients, app_server_factory=FakeAppServer,
                           backoff_factory=lambda: iter(lambda: 60.0, None), **kwargs)
    harness._fake_ran = list(ran)
    endpoint = Endpoint(harness, session_id=None).open()
    harness.start()
    return endpoint, harness, made


OFF = {"type": "workspaceWrite", "networkAccess": False, "writableRoots": []}


def test_a_resume_whose_answer_reports_other_settings_fails_its_load(turns_env):
    options = _options(turns_env)              # asks for the network on
    endpoint, harness, made = _checked_host(turns_env, OFF, options=options,
                                            resume="thread-1")
    try:
        assert made[0].calls[1] == ("thread/resume", {
            **options, "threadId": "thread-1", "excludeTurns": True,
            "approvalPolicy": "never"})
        assert harness.trouble == "network access is off, not on"
        assert not harness.app_server.alive        # the load failed; the server stopped
        assert endpoint.facts().ready is None
    finally:
        endpoint.stop("the test ended")


def test_a_new_threads_other_settings_are_logged_and_the_load_stands(turns_env, caplog):
    options = _options(turns_env)
    with caplog.at_level(logging.WARNING, logger="moxi.turns.codex"):
        endpoint, harness, made = _checked_host(turns_env, OFF, options=options)
    try:
        assert "thread/start reports different settings: network access is off" \
            in caplog.text
        assert harness.session_id == "thread-1" and harness.app_server.alive
        assert endpoint.facts().ready is not None
    finally:
        endpoint.stop("the test ended")


def test_a_resume_that_matches_loads_the_named_thread(turns_env):
    options = _options(turns_env)
    report = {"type": "workspaceWrite", "networkAccess": True, "writableRoots": []}
    endpoint, harness, made = _checked_host(turns_env, report, options=options,
                                            resume="thread-1", ran=["turn-0"])
    try:
        assert harness.trouble is None and harness.session_id == "thread-1"
        assert endpoint.facts().ready.source == "resume"
        assert [m for m, _ in made[0].calls].count("thread/start") == 0
    finally:
        endpoint.stop("the test ended")


def test_a_given_verify_replaces_the_default_check(turns_env):
    seen = []

    def verify(answer):
        seen.append(answer)
        return None

    endpoint, harness, _ = _checked_host(turns_env, OFF, options=_options(turns_env),
                                         resume="thread-1", verify=verify)
    try:
        assert harness.trouble is None and seen
    finally:
        endpoint.stop("the test ended")
    profile = CodexHarness(turns_env, window=False, options={"permissions": "locked"})
    assert profile.verify is None


def test_resume_must_name_a_thread(turns_env):
    with pytest.raises(ValueError, match="thread id"):
        CodexHarness(turns_env, window=False, resume="")


def test_the_entry_is_declared_and_gated_by_the_codex_extra():
    from importlib.metadata import entry_points

    from moxi_turns import module

    found = {e.name: e.value for e in entry_points(group="console_scripts")}
    assert found["moxi-turns-codex-host"] == "moxi_turns.codex_host:main"
    assert module.GATED["moxi-turns-codex-host"] == "codex"
    # The host asks the core which lifeline it holds; only the core reads the variable.
    assert moxi_proc.LIFELINE_ENV not in module.INTERNAL_ENV
    assert codex_module.launch_args is launch_args



@pytest.mark.parametrize("found", [True, False])
def test_the_host_is_available_when_the_extra_can_be_found(monkeypatch, found):
    """Whether the Codex host can start, read from a look for the extra's import that
    never imports it; the doctor's extra row gives the same answer."""
    import importlib.util

    import moxi_turns

    looked = []

    def find_spec(name, package=None):
        looked.append(name)
        return object() if found else None

    monkeypatch.setattr(importlib.util, "find_spec", find_spec)
    monkeypatch.setattr(codex_host, "codex_host_refusal", lambda env=None: None)
    assert moxi_turns.codex_host_available is codex_host.codex_host_available
    assert moxi_turns.codex_extra_installed is codex_host.codex_extra_installed
    assert moxi_turns.codex_host_available() is found
    assert moxi_turns.codex_extra_installed() is found
    assert set(looked) == {codex_host.EXTRA_IMPORT} == {"websockets"}
    extra = next(row for row in codex_module.rows() if row.name == "Codex extra")
    assert extra.state == ("ok" if found else "off")
    assert extra.needs == (None if found else "turns[codex]")
    assert not any(row.name == "Codex host" for row in codex_module.rows())
    for name in ("codex_extra_installed", "codex_host_available", "codex_host_refusal"):
        assert name in moxi_turns.__all__


# -- the refusal on Windows --------------------------------------------------------------

#: turns' reason for the Codex below the least one it runs on Windows.
TOO_OLD = "it needs Codex 0.172.0 or later on Windows, and this one is 0.150.0"
NO_UNIX = ("this Windows has no Unix sockets; Windows 10 version 1803 is the first with "
           "them")
#: The version read and the program lookup, before conftest and the tests stand in.
REAL_VERSION_OUTPUT_FN = codex_host._version_output
REAL_PROGRAM = codex_appserver.program


class FakeWinsock:
    """Winsock as `unix_link` asks it: `open` gives a handle, or raises Winsock's
    `error`."""

    def __init__(self, error=None):
        self.error = error
        self.opened: list[int] = []
        self.shut: list[int] = []

    def open(self) -> int:
        if self.error is not None:
            raise OSError(self.error, f"Winsock error {self.error}")
        self.opened.append(7)
        return 7

    def close(self, handle: int) -> None:
        self.shut.append(handle)


class StandIn:
    """Windows stood in for, on any system: the system, Winsock, a Codex program file
    whose `--version` prints `said` (None: nothing can be read), and each read's argv."""

    def __init__(self, monkeypatch, tmp_path, name="codex.exe"):
        from moxi_turns import unix_link

        self.winsock = FakeWinsock()
        self.program = tmp_path / "bin" / name
        self.program.parent.mkdir(parents=True, exist_ok=True)
        self.program.write_text("codex")
        self.said: str | None = "codex-cli 0.172.0"
        self.runs: list[list[str]] = []
        monkeypatch.setattr(sys, "platform", "win32")
        monkeypatch.setattr(unix_link, "_WINDOWS", True)
        monkeypatch.setattr(unix_link, "_windows_api", lambda: self.winsock)
        monkeypatch.setattr(codex_appserver, "program", lambda env=None: str(self.program))
        monkeypatch.setattr(codex_host, "_version_output", self._read)

    def _read(self, argv, env):
        self.runs.append(list(argv))
        return self.said

    def replace(self, text: str, said: str) -> None:
        """The program file replaced by one of another size, printing `said`."""
        self.program.write_text(text)
        self.said = said


@pytest.fixture
def windows(monkeypatch, tmp_path, turns_env):
    return StandIn(monkeypatch, tmp_path)


def test_windows_with_unix_sockets_and_a_good_codex_gives_no_reason(windows):
    assert codex_host.codex_host_refusal() is None
    assert windows.winsock.opened == windows.winsock.shut == [7]
    assert windows.runs == [[str(windows.program), "--version"]]


def test_no_unix_sockets_is_the_first_reason(windows, monkeypatch):
    """Winsock's "address family not supported" refuses, before the path or the version
    is asked, and Winsock is asked once in a process."""
    windows.winsock.error = 10047
    windows.said = "codex-cli 0.150.0"
    monkeypatch.setenv("MOXI_TURNS_RUNTIME_DIR", "/r" * 60)
    assert codex_host.codex_host_refusal() == NO_UNIX == codex_host.NO_UNIX_SOCKETS
    windows.winsock.error = None
    assert codex_host.codex_host_refusal() == NO_UNIX
    assert windows.winsock.opened == [] and windows.runs == []


@pytest.mark.parametrize("error", [10093, 10055, 10013])
def test_any_other_winsock_error_refuses_nothing(windows, error):
    windows.winsock.error = error
    assert codex_host.codex_host_refusal() is None
    assert len(windows.runs) == 1


def test_a_socket_path_too_long_is_the_second_reason(windows, monkeypatch):
    """The path's refusal comes before the version, which is then not read."""
    windows.said = "codex-cli 0.150.0"
    monkeypatch.setenv("MOXI_TURNS_RUNTIME_DIR", "/r" * 60)
    path = Path("/r" * 60, "turns", "v2", "codex-xxxxxxxxxxxx", "codex-app.sock")
    assert codex_host.codex_host_refusal() == (
        f"the Codex app-server socket path '{path}' is {len(os.fsencode(str(path)))} "
        "UTF-8 bytes, which reaches or exceeds the 108-byte limit; set a shorter "
        "MOXI_HOME or MOXI_TURNS_RUNTIME_DIR")
    assert len(os.fsencode(str(path))) == 163
    assert windows.runs == []


def _app_socket(env) -> str:
    """The path an endpoint of Codex's under `env` gives its app-server's socket: the
    one `CodexHarness.attach` takes."""
    from moxi_turns import listeners, protocol

    from fake_harness import FakeHarness

    class Named(FakeHarness):
        name = CodexHarness.name

    endpoint = Endpoint(Named(), registry=listeners.Registry(), env=env)
    return protocol.endpoint_socket(endpoint.dir, protocol.CODEX_APP_SOCK)


def test_the_path_limit_is_the_one_a_real_endpoint_meets(windows, turns_env):
    """The last length that fits, 107 bytes, and the first that doesn't, against the path
    an endpoint really makes, which the refusal names with a made-up nonce of its length."""
    env = dict(os.environ)
    tail = len(os.fsencode(_app_socket(env))) - len(os.fsencode(str(turns_env)))
    for length, refused in ((107, False), (108, True)):
        root = turns_env / ("p" * (length - tail - len(os.fsencode(str(turns_env))) - 1))
        env["MOXI_TURNS_RUNTIME_DIR"] = str(root)
        real = _app_socket(env)
        assert len(os.fsencode(real)) == length
        reason = codex_host.codex_host_refusal(env)
        if not refused:
            assert reason is None
            continue
        example = real[:-len("xxxxxxxxxxxx/codex-app.sock")] + "xxxxxxxxxxxx" \
            + real[-len("/codex-app.sock"):]
        assert reason == (f"the Codex app-server socket path '{example}' is 108 UTF-8 "
                          "bytes, which reaches or exceeds the 108-byte limit; set a "
                          "shorter MOXI_HOME or MOXI_TURNS_RUNTIME_DIR")


@pytest.mark.parametrize("said, reason", [
    ("codex-cli 0.150.0", TOO_OLD),
    ("codex-cli 0.171.9", "it needs Codex 0.172.0 or later on Windows, and this one is "
                          "0.171.9"),
    ("codex-cli 0.171.0-beta.1", "it needs Codex 0.172.0 or later on Windows, and this "
                                 "one is 0.171.0"),
    ("codex-cli 0.172.0", None),
    ("codex-cli 0.172.0-alpha.3", None),
    ("codex-cli 0.172.1", None),
    ("codex-cli 0.173.0", None),
    ("codex-cli 1.0.0", None),
    ("0.150.0 (built 2.0.0)", TOO_OLD),
])
def test_the_version_is_the_third_reason(windows, said, reason):
    windows.said = said
    assert codex_host.codex_host_refusal() == reason
    assert codex_host.WINDOWS_LEAST_CODEX == "0.172.0"


@pytest.mark.parametrize("said", [None, "", "codex-cli", "codex-cli 0.150", "v-next"])
def test_a_version_that_cant_be_read_refuses_nothing(windows, said):
    windows.said = said
    assert codex_host.codex_host_refusal() is None
    # A read that gave nothing is kept too, so it costs its time once.
    assert codex_host.codex_host_refusal() is None
    assert len(windows.runs) == 1


def test_a_missing_program_refuses_nothing(windows, monkeypatch):
    monkeypatch.setattr(codex_appserver, "program", lambda env=None: None)
    assert codex_host.codex_host_refusal() is None

    def missing(env=None):
        raise codex_appserver.ProgramMissing("codex.program names nothing here")

    monkeypatch.setattr(codex_appserver, "program", missing)
    assert codex_host.codex_host_refusal() is None
    gone = f"{windows.program}.gone"
    monkeypatch.setattr(codex_appserver, "program", lambda env=None: gone)
    assert codex_host.codex_host_refusal() is None
    assert windows.runs == []


def test_a_config_that_cant_be_read_refuses_nothing(windows, monkeypatch, turns_env):
    monkeypatch.setattr(codex_appserver, "program", REAL_PROGRAM)
    write_config(turns_env, "codex = [not toml\n")
    with pytest.raises(Exception):  # noqa: B017, PT011 - whichever the config raises
        REAL_PROGRAM()
    assert codex_host.codex_host_refusal() is None
    assert windows.runs == []


def test_any_other_error_in_a_question_refuses_nothing(windows, monkeypatch):
    def broken(env):
        raise RuntimeError("no")

    monkeypatch.setattr(codex_host, "_socket_path_refusal", broken)
    windows.said = "codex-cli 0.150.0"
    assert codex_host.codex_host_refusal() == TOO_OLD
    monkeypatch.setattr(codex_host, "_version_refusal", broken)
    assert codex_host.codex_host_refusal() is None


def test_a_custom_cmd_is_read_by_the_one_command_line(monkeypatch, tmp_path, turns_env):
    """A `.cmd` that is not npm's shim runs as named, through the line
    `windows_command_line` builds, in a job with no console window and its input
    closed; the job is closed once the read ends, at the time limit too."""
    windows = StandIn(monkeypatch, tmp_path, name="my codex.cmd")
    windows.program.write_text("@echo off\r\nC:\\tools\\codex.exe %*\r\n")
    monkeypatch.setattr(codex_host, "_version_output", REAL_VERSION_OUTPUT_FN)
    monkeypatch.setattr(codex_host, "_IN_JOB", True)
    started = []

    class Job:
        ends = 0

        def close(self):
            Job.ends += 1

    class Child:
        returncode = 0

        def __init__(self, hang):
            self.hang = hang
            self.lifeline = Job()

        def communicate(self, timeout=None):
            if self.hang:
                self.hang = False
                raise subprocess.TimeoutExpired("codex", timeout)
            return b"codex-cli 0.150.0\r\n", None

    hang = [False]

    def tie(args, **options):
        started.append((args, options))
        return Child(hang[0])

    monkeypatch.setattr(moxi_proc, "tie", tie)
    assert codex_host.codex_host_refusal() == TOO_OLD
    argv = codex_appserver.launch_argv(str(windows.program), ["--version"], windows=True)
    line = codex_appserver.windows_command_line(argv)
    assert line is not None and line.startswith('cmd.exe /d /s /c "')
    (args, options), = started
    assert args == line
    assert options["stdin"] == subprocess.DEVNULL
    assert options["creationflags"] == codex_host._CREATE_NO_WINDOW == 0x08000000
    assert Job.ends == 1
    # At the time limit nothing is read, and the job is closed all the same.
    windows.program.write_text("@echo off\r\nC:\\tools\\codex.exe %* \r\n")
    hang[0] = True
    assert codex_host.codex_host_refusal() is None
    assert len(started) == 2 and Job.ends == 2


def test_an_old_codex_replaced_by_a_new_one_is_taken_without_a_restart(windows):
    windows.said = "codex-cli 0.150.0"
    assert codex_host.codex_host_refusal() == TOO_OLD
    windows.replace("codex, upgraded", "codex-cli 0.172.0")
    assert codex_host.codex_host_refusal() is None
    assert len(windows.runs) == 2


def test_a_new_codex_replaced_by_an_old_one_is_refused(windows):
    assert codex_host.codex_host_refusal() is None
    windows.replace("codex, downgraded", "codex-cli 0.150.0")
    assert codex_host.codex_host_refusal() == TOO_OLD
    assert len(windows.runs) == 2


def test_a_second_question_about_the_same_file_starts_no_process(windows):
    assert codex_host.codex_host_refusal() is None
    assert codex_host.codex_host_refusal({**os.environ}) is None
    assert codex_host.codex_host_available() is codex_host.codex_extra_installed()
    assert len(windows.runs) == 1


@pytest.mark.parametrize("system", ["linux", "darwin"])
def test_linux_and_macos_give_no_reason_and_start_nothing(windows, monkeypatch, system):
    """Whatever Codex and Winsock would say, and whether or not Python has Unix sockets."""
    import socket

    windows.winsock.error = 10047
    windows.said = "codex-cli 0.150.0"
    monkeypatch.setattr(sys, "platform", system)
    assert codex_host.codex_host_refusal() is None
    monkeypatch.delattr(socket, "AF_UNIX", raising=False)
    assert codex_host.codex_host_refusal({"PATH": ""}) is None
    assert windows.runs == [] and windows.winsock.opened == []


def test_windows_is_keyed_on_itself_not_on_unix_sockets_in_python(windows, monkeypatch):
    import socket

    windows.said = "codex-cli 0.150.0"
    monkeypatch.setattr(socket, "AF_UNIX", 1, raising=False)
    assert codex_host.codex_host_refusal() == TOO_OLD
    import moxi_turns

    assert moxi_turns.codex_host_refusal is codex_host.codex_host_refusal


# -- the version read as a process ---------------------------------------------------------

def _fake_program(monkeypatch, tmp_path, **variables):
    """Windows stood in for by the refusal alone, so `moxi.proc` runs as on this system,
    and the stub `codex` as the program the host would run: its records, and the
    environment it is read in."""
    from moxi_turns import unix_link

    monkeypatch.setattr(codex_host, "_on_windows", lambda: True)
    monkeypatch.setattr(unix_link, "_windows_api", FakeWinsock)
    records = tmp_path / "records"
    records.mkdir()
    binary = install(tmp_path / "bin")
    monkeypatch.setattr(codex_appserver, "program", lambda env=None: str(binary))
    monkeypatch.setattr(codex_host, "_version_output", REAL_VERSION_OUTPUT_FN)
    env = dict(os.environ)
    env.pop(moxi_proc.LIFELINE_ENV, None)
    env.update(FAKE_CODEX_DIR=str(records), **variables)
    return records, env


def _running(records: Path) -> list[int]:
    """The pids the events name (each event's process and its `child`) that still run."""
    left = []
    for item in events(records):
        for pid in (item["pid"], item.get("child")):
            found = moxi_proc.identity(pid) if pid else None
            if found is not None and found.started <= item["t"] + 1 \
                    and moxi_proc.alive(found):
                left.append(pid)
    return left


@pytest.mark.parametrize("said, reason", [
    (None, None),
    ("codex-cli 0.150.0 (stub)", TOO_OLD),
])
def test_the_stub_codex_is_read_as_a_process(monkeypatch, tmp_path, turns_env, said,
                                             reason):
    records, env = _fake_program(monkeypatch, tmp_path,
                                 **({"FAKE_CODEX_VERSION": said} if said else {}))
    assert codex_host.codex_host_refusal(env) == reason


def test_a_codex_that_hangs_is_ended_at_the_time_limit(monkeypatch, tmp_path, turns_env):
    """Nothing it started is left running once the read has given up (on Windows the
    job's processes end a moment after it returns), and it is kept: the second question
    starts nothing."""
    records, env = _fake_program(monkeypatch, tmp_path, FAKE_CODEX_VERSION="hang",
                                 FAKE_CODEX_CHILD="1")
    monkeypatch.setattr(codex_host, "VERSION_READ_S", 2.0)
    try:
        began = time.monotonic()
        assert codex_host.codex_host_refusal(env) is None
        took = time.monotonic() - began
        hung = events(records, "version")
        assert len(hung) == 1 and hung[0]["child"]
        assert took < 2.0 + PROC_WAIT_S
        wait_for(lambda: not _running(records), timeout=PROC_WAIT_S,
                 what=lambda: f"the recorded processes to end: {_running(records)} run")
        assert codex_host.codex_host_refusal(env) is None
        assert len(events(records, "version")) == 1
    finally:
        end_recorded(records)


def test_a_refusal_makes_the_host_unavailable_with_the_extra_installed(monkeypatch,
                                                                      windows):
    """With the extra there, a Codex too old on Windows still says the host can't start;
    the doctor keeps the extra row `ok`, so it never asks for an extra that is installed,
    and adds the host's row, `off`, with turns' own sentence. A good Codex adds no row,
    and the host is available."""
    import importlib.util

    monkeypatch.setattr(importlib.util, "find_spec", lambda name, package=None: object())
    windows.said = "codex-cli 0.150.0"
    assert codex_host.codex_extra_installed() is True
    assert codex_host.codex_host_available() is False
    rows = {row.name: row for row in codex_module.rows()}
    assert rows["Codex extra"].state == "ok" and rows["Codex extra"].needs is None
    assert rows["Codex host"].state == "off"
    assert rows["Codex host"].detail == f"the Codex host can't start here: {TOO_OLD}"
    windows.replace("codex, upgraded", "codex-cli 0.172.0")
    assert codex_host.codex_host_available() is True
    assert not any(row.name == "Codex host" for row in codex_module.rows())


def test_the_entry_exits_1_with_the_reason_before_any_endpoint_opens(tmp_path, capsys,
                                                                    monkeypatch,
                                                                    turns_env):
    """`moxi-turns-codex-host` asks for the refusal once its flags are read: a bad flag
    still exits 2, and good ones exit 1 with the reason and launch nothing."""
    launched = []
    monkeypatch.setattr(codex_module, "_launch", lambda **kw: launched.append(kw))
    windows = StandIn(monkeypatch, tmp_path / "w")
    windows.said = "codex-cli 0.150.0"
    assert main(["--cwd", str(tmp_path), "--surprise"]) == 2
    capsys.readouterr()
    assert windows.runs == []
    assert main(["--cwd", str(tmp_path), "--no-window"]) == 1
    assert capsys.readouterr().err == ("moxi-turns-codex-host: turns' Codex host can't "
                                       f"start here: {TOO_OLD}\n")
    assert launched == [] and len(windows.runs) == 1


NO_CONSOLE = ("a Codex window needs a console, and standard input is not one: run the "
              "host in a console window, or give --no-window")


def _no_console(monkeypatch):
    """The host as on Windows with no console on its standard input, and nothing past
    its refusals allowed to run."""
    from moxi_turns import codex_window

    asked = []

    def console_mode(fd):
        asked.append(fd)
        return None if fd == 0 else 503

    monkeypatch.setattr(codex_host, "codex_host_refusal", lambda env=None: None)
    monkeypatch.setattr(codex_window, "_windows", lambda: True)
    monkeypatch.setattr(codex_window, "_console_mode", console_mode)
    launched = []
    monkeypatch.setattr(codex_module, "_launch", lambda **kw: launched.append(kw))
    monkeypatch.setattr(codex_host, "_log_to",
                        lambda **kw: launched.append(("log", kw)))
    return asked, launched


def test_a_host_with_no_console_for_its_window_exits_1_before_anything_starts(
        tmp_path, capsys, monkeypatch):
    asked, launched = _no_console(monkeypatch)
    assert main(["--cwd", str(tmp_path)]) == 1
    assert capsys.readouterr().err == f"moxi-turns-codex-host: {NO_CONSOLE}\n"
    assert asked == [0] and launched == []
    state_home = Path(os.environ["MOXI_TURNS_STATE_HOME"])
    assert not list(state_home.rglob(codex_host.LOG_FILE))


def test_a_host_with_no_window_is_not_asked_for_a_console(tmp_path, capsys, monkeypatch):
    asked, launched = _no_console(monkeypatch)

    class Life:
        reason = None
        install = disarm = on_lifeline = staticmethod(lambda *args: None)

    def launch(**kwargs):
        launched.append(kwargs)
        raise RuntimeError("stopped here")

    monkeypatch.setattr(codex_host, "_Life", Life)
    monkeypatch.setattr(moxi_proc, "lifeline_kind", lambda: None)
    monkeypatch.setattr(codex_module, "_launch", launch)
    assert main(["--cwd", str(tmp_path), "--no-window"]) == 1
    assert "the Codex launch failed: stopped here" in capsys.readouterr().err
    assert asked == []
    assert launched[0] == ("log", {"window": False})
    assert launched[1]["window"] is False


def test_a_bad_flag_still_exits_2_before_the_console_is_asked(tmp_path, capsys,
                                                             monkeypatch):
    asked, launched = _no_console(monkeypatch)
    assert main(["--cwd", str(tmp_path), "--surprise"]) == 2
    assert asked == [] and launched == []


def test_the_systems_refusal_is_said_first_and_the_console_is_not_asked(
        tmp_path, capsys, monkeypatch):
    asked, launched = _no_console(monkeypatch)
    monkeypatch.setattr(codex_host, "codex_host_refusal", lambda env=None: TOO_OLD)
    assert main(["--cwd", str(tmp_path)]) == 1
    assert capsys.readouterr().err == ("moxi-turns-codex-host: turns' Codex host can't "
                                       f"start here: {TOO_OLD}\n")
    assert asked == [] and launched == []

# -- the host as a process ---------------------------------------------------------------

class Rig:
    def __init__(self, tmp_path: Path):
        self.records = tmp_path / "records"
        self.records.mkdir()
        self.work = tmp_path / "work"
        self.work.mkdir()
        self.logs = tmp_path / "logs"
        self.logs.mkdir()
        binary = install(tmp_path / "bin")
        self.env = dict(os.environ)
        # A lifeline is the test's to give: none inherited from whatever runs the tests.
        self.env.pop(moxi_proc.LIFELINE_ENV, None)
        self.env.update({"PATH": f"{binary.parent}{os.pathsep}{self.env.get('PATH', '')}",
                         "FAKE_CODEX_DIR": str(self.records)})
        self.procs: list[subprocess.Popen] = []
        self.started = 0

    def argv(self, *flags) -> list[str]:
        if WINDOWS:
            # The script records the host's PID before it runs the entry point.
            return [sys.executable, str(RUN_HOST), "--cwd", str(self.work), *flags]
        return [str(HOST), "--cwd", str(self.work), *flags]

    def host_pid(self, proc) -> int:
        """The host's own pid. On Windows a virtual environment's `python.exe` runs the
        host as its child, so the host's own `host` event names it."""
        if not WINDOWS:
            return proc.pid
        found = _until(lambda: [e for e in events(self.records, "host")
                                if proc.pid in (e["pid"], e["ppid"])])
        assert found, proc.out.read_text(encoding="utf-8", errors="replace")
        return found[0]["pid"]

    def kill(self, proc) -> None:
        """The host's own process killed outright (TerminateProcess on Windows)."""
        if WINDOWS:
            os.kill(self.host_pid(proc), signal.SIGTERM)
        else:
            proc.kill()

    def log(self) -> Path:
        self.started += 1
        return self.logs / f"host-{self.started}.log"

    def spawn(self, *flags, lifeline=None, env=None, **kwargs) -> subprocess.Popen:
        out = self.log().open("wb")
        if lifeline is not None:
            proc = moxi_proc.spawn(self.argv(*flags), lifeline=lifeline,
                                   env=env or self.env, stdout=out, stderr=out)
        else:
            proc = subprocess.Popen(self.argv(*flags), env=env or self.env, stdout=out,
                                    stderr=out, **kwargs)
        out.close()
        proc.out = self.logs / f"host-{self.started}.log"
        self.procs.append(proc)
        return proc

    def app_server(self, n: int = -1) -> dict:
        found = _until(lambda: events(self.records, "app-server"))
        return found[n]

    def close(self) -> None:
        for proc in self.procs:
            if proc.poll() is None:
                # Windows has no SIGTERM to send: terminating is all there is.
                proc.send_signal(signal.SIGTERM)
                try:
                    proc.wait(timeout=WAIT)
                except subprocess.TimeoutExpired:
                    proc.kill()
                    proc.wait()
        left = end_recorded(self.records)
        for path in sorted(self.logs.iterdir()):
            # pytest shows it for a test that failed.
            print(f"{path}:", path.read_text(encoding="utf-8", errors="replace"), sep="\n")
        assert left == [], "still running after the test"


@pytest.fixture
def rig(turns_env, tmp_path):
    made = Rig(tmp_path)
    yield made
    made.close()


def _until(read, timeout: float = WAIT):
    deadline = time.monotonic() + timeout
    while True:
        value = read()
        if value or time.monotonic() > deadline:
            return value
        time.sleep(0.05)


def _gone(pid: int) -> bool:
    """Whether `pid` has ended (an ended child not yet reaped counts)."""
    found = moxi_proc.identity(pid)
    return found is None or not moxi_proc.alive(found)


def _exit(proc, timeout: float = WAIT) -> int:
    try:
        return proc.wait(timeout=timeout)
    except subprocess.TimeoutExpired:
        pytest.fail(f"the host did not end: {proc.out.read_text()}")


def test_a_host_spawned_with_a_lifeline_is_found_by_pid_and_ends_with_the_pipe(rig):
    instructions = rig.work.parent / "instructions.md"
    instructions.write_text("Answer in one line.", encoding="utf-8")
    env = {**rig.env, "FAKE_CODEX_ECHO": "MOXI_TEST_STAMP", "MOXI_TEST_STAMP": "agent-7"}
    host = rig.spawn("--no-window", "--sandbox", "workspace-write",
                     *_roster_flags([str(rig.work)]), "--model", "gpt-sample",
                     "--instructions-file", str(instructions), lifeline="fd", env=env)
    host_pid = rig.host_pid(host)
    session = turns_client.wait_ready(pid=host_pid, timeout_s=WAIT)
    try:
        assert session.pid == session.endpoint_pid == host_pid
        assert session.harness == "codex" and session.session_id
        server = rig.app_server()
        # A watched child: the host's own, in its process group and session, with
        # /dev/null for stdin, and the host's environment passed through.
        if not WINDOWS:     # no process groups there, and NUL reads as a terminal
            assert (server["ppid"], server["pgid"], server["sid"]) == (
                host.pid, os.getpgid(host.pid), os.getsid(host.pid))
            assert server["stdin_tty"] is False
        assert server["echo"] == "agent-7"
        start = next(c for c in calls(rig.records) if c["method"] == "thread/start")
        assert start["params"]["developerInstructions"] == "Answer in one line."
        assert start["params"]["sandbox"] == "workspace-write"
        assert start["params"]["model"] == "gpt-sample"
        assert start["params"]["config"]["agents"] == {"enabled": False}
    finally:
        session.close()
    host.lifeline.close()
    assert _exit(host) == 0
    assert "the Codex host was stopped (its lifeline closed)" in host.out.read_text(
        encoding="utf-8", errors="replace")
    assert _gone(server["pid"])
    if not WINDOWS:     # terminated there, the app-server writes nothing as it goes
        assert events(rig.records, "app-server-exit")
    assert turns_client.find(pid=host_pid) is None


def test_a_host_spawned_with_a_stdin_lifeline_ends_when_its_stdin_closes(rig):
    host = rig.spawn("--no-window", lifeline="stdin")
    session = turns_client.wait_ready(pid=rig.host_pid(host), timeout_s=WAIT)
    server = rig.app_server()
    session.close()
    time.sleep(0.5)
    assert host.poll() is None              # held open, the stdin lifeline keeps it
    host.lifeline.close()
    assert _exit(host) == 0
    assert "the Codex host was stopped (its lifeline closed)" in host.out.read_text(
        encoding="utf-8", errors="replace")
    assert _until(lambda: _gone(server["pid"]))


@LINUX
def test_a_host_forks_a_live_thread_into_a_new_one_a_later_host_resumes(rig):
    parent = rig.spawn("--no-window", stdin=subprocess.DEVNULL)
    session = turns_client.wait_ready(pid=parent.pid, timeout_s=WAIT)
    thread = session.session_id
    session.deliver("work", only_if_idle=True).wait_ended(WAIT)
    session.close()

    fork = rig.spawn("--no-window", "--fork", thread, stdin=subprocess.DEVNULL)
    forked = turns_client.wait_ready(pid=fork.pid, timeout_s=WAIT)
    new = forked.session_id
    try:
        assert new not in (None, thread)
        assert forked.facts().ready.source == "resume"
        forks = [c for c in calls(rig.records) if c["method"] == "thread/fork"]
        assert [c["params"]["threadId"] for c in forks] == [thread]
    finally:
        forked.close()
    fork.send_signal(signal.SIGTERM)
    assert _exit(fork) == 0
    assert parent.poll() is None            # the thread forked runs on

    again = rig.spawn("--no-window", "--resume", new, stdin=subprocess.DEVNULL)
    resumed = turns_client.wait_ready(pid=again.pid, timeout_s=WAIT)
    try:
        assert resumed.session_id == new
    finally:
        resumed.close()
    for host in (again, parent):
        host.send_signal(signal.SIGTERM)
        assert _exit(host) == 0


@LINUX
def test_a_host_without_a_lifeline_ignores_its_stdin_and_resumes_its_thread(rig):
    host = rig.spawn("--no-window", stdin=subprocess.PIPE)
    session = turns_client.wait_ready(pid=host.pid, timeout_s=WAIT)
    thread = session.session_id
    assert session.facts().ready.source == "startup"
    # A turn runs (the stub ends it), so the later load is a resume, not a start.
    session.deliver("work", only_if_idle=True).wait_ended(WAIT)
    session.close()
    host.stdin.close()                      # the end of stdin is not a lifeline
    time.sleep(1.0)
    assert host.poll() is None
    host.send_signal(signal.SIGTERM)
    assert _exit(host) == 0
    assert "the Codex host was stopped (SIGTERM)" in host.out.read_text()

    again = rig.spawn("--no-window", "--resume", thread, stdin=subprocess.DEVNULL)
    session = turns_client.wait_ready(pid=again.pid, timeout_s=WAIT)
    try:
        assert session.session_id == thread
        assert session.facts().ready.source == "resume"
        resumes = [c for c in calls(rig.records) if c["method"] == "thread/resume"]
        assert resumes and resumes[0]["pid"] == rig.app_server()["pid"]
        assert resumes[0]["params"]["threadId"] == thread
        assert not [c for c in calls(rig.records)
                    if c["method"] == "thread/start" and c["pid"] == resumes[0]["pid"]]
    finally:
        session.close()
    again.send_signal(signal.SIGTERM)
    assert _exit(again) == 0


def test_the_app_server_ends_when_its_host_is_killed(rig):
    host = rig.spawn("--no-window")
    turns_client.wait_ready(pid=rig.host_pid(host), timeout_s=WAIT).close()
    server = rig.app_server()
    rig.kill(host)
    host.wait()
    # No SIGTERM from the host, no parent-death signal: the watchdog ends it (on
    # Windows, the job the host held).
    assert _until(lambda: _gone(server["pid"]), PROC_WAIT_S)


def test_a_launch_that_fails_exits_1_with_the_reason_on_stderr(rig):
    host = rig.spawn("--no-window", env={**rig.env, "FAKE_CODEX_UNTRUSTED": "1"})
    assert _exit(host) == 1
    err = host.out.read_text(encoding="utf-8", errors="replace")
    assert "moxi-turns-codex-host: the Codex launch failed: " in err
    assert "not trusted" in err
    server = rig.app_server()
    assert _until(lambda: _gone(server["pid"]), PROC_WAIT_S)


def test_a_codex_without_inject_exits_1_with_the_line_and_sends_no_turn(rig):
    from moxi_turns.codex import INJECT_MISSING

    host = rig.spawn("--no-window", env={**rig.env, "FAKE_CODEX_NO_INJECT": "1"})
    assert _exit(host) == 1
    err = host.out.read_text(encoding="utf-8", errors="replace")
    assert f"moxi-turns-codex-host: the Codex launch failed: {INJECT_MISSING}" in err
    made = calls(rig.records)
    assert [c["method"] for c in made].count("thread/start") == 1   # no retry
    assert not [c for c in made if c["method"] == "turn/start"]
    server = rig.app_server()
    assert _until(lambda: _gone(server["pid"]), PROC_WAIT_S)


@LINUX
def test_a_stop_once_the_first_load_is_accepted_ends_the_session_with_0(
        rig, monkeypatch, capsys, caplog):
    """The first load raises Ready before the launch returns, and a caller may hold the
    session from then on. A SIGTERM in that gap, here while the launch looks its own
    session up, is an ordinary stop: exit 0, and the endpoint ends as stopped, not as a
    failed launch."""
    for key in ("PATH", "FAKE_CODEX_DIR"):
        monkeypatch.setenv(key, rig.env[key])
    monkeypatch.delenv(moxi_proc.LIFELINE_ENV, raising=False)
    real_find = turns_client.find
    ready = []

    def find(**kwargs):
        session = real_find(**kwargs)
        ready.append(session.facts().ready)
        session.close()
        os.kill(os.getpid(), signal.SIGTERM)
        time.sleep(WAIT)                    # the handler raises out of this
        return session

    monkeypatch.setattr(turns_client, "find", find)
    names = ("SIGTERM", "SIGINT", "SIGHUP")
    handlers = {name: signal.getsignal(getattr(signal, name)) for name in names}
    try:
        with caplog.at_level(logging.INFO, logger="moxi.turns"):
            status = main(["--cwd", str(rig.work), "--no-window"])
    finally:
        for name, handler in handlers.items():
            signal.signal(getattr(signal, name), handler)
    err = capsys.readouterr().err
    assert ready and ready[0] is not None and ready[0].source == "startup"
    assert status == 0, err
    assert "before the session was ready" not in err
    assert "the session ended: the Codex host was stopped (SIGTERM)" in caplog.text
    assert "the Codex launch failed" not in caplog.text
    server = rig.app_server()
    assert _until(lambda: _gone(server["pid"]), PROC_WAIT_S)


@LINUX
def test_the_window_shares_the_hosts_terminal_and_its_close_ends_the_host(rig):
    import fcntl
    import termios

    master, slave = os.openpty()
    out = bytearray()

    def drain():
        while True:
            try:
                chunk = os.read(master, 4096)
            except OSError:
                return
            if not chunk:
                return
            out.extend(chunk)

    host = subprocess.Popen(rig.argv(), env=rig.env, stdin=slave, stdout=slave,
                            stderr=slave, start_new_session=True,
                            preexec_fn=lambda: fcntl.ioctl(0, termios.TIOCSCTTY, 0))
    host.out = rig.logs / "unused"
    rig.procs.append(host)
    os.close(slave)
    threading.Thread(target=drain, daemon=True).start()
    try:
        window = _until(lambda: events(rig.records, "window"))
        assert window, bytes(out).decode(errors="replace")
        window = window[0]
        server = rig.app_server()
        # The window and the app-server stay in the host's group and session; the
        # window has the terminal as the host has it, and the foreground is not moved.
        assert (window["ppid"], window["pgid"], window["sid"]) == (
            host.pid, host.pid, host.pid)
        assert window["foreground"] is True and window["stdin_tty"] is True
        assert (server["pgid"], server["sid"], server["stdin_tty"]) == (
            host.pid, host.pid, False)
        session = turns_client.find(pid=host.pid)
        assert session is not None and window["thread"] == session.session_id
        session.close()
        (rig.records / "quit").touch()
        assert _exit(host) == 0
        assert _until(lambda: _gone(server["pid"]), PROC_WAIT_S)
        assert turns_client.find(pid=host.pid) is None
    finally:
        os.close(master)


# -- terminal shells ---------------------------------------------------------------------

REMOVAL_ON = "[guards]\nremoval = true\n"
TTY_KEY = "features.unified_exec_tty"
#: Words of a line about terminal shells a host could say.
TERMINAL_WORDS = ("terminal shell", "running shell", "unified_exec_tty")


def _started(turns_env, *, config_at_attach=None, **kwargs):
    """A host in this process: `(endpoint, harness, the app-server's argv)`.
    `config_at_attach` replaces turns' config once the endpoint has read it."""
    argv = []

    def app_server(socket_path, **given):
        argv.extend(given["argv"])
        return FakeAppServer(socket_path, **given)

    harness = CodexHarness(turns_env, window=False, ping=["/env/bin/moxi-turns-ping"],
                           client_factory=lambda **kw: FakeClient(harness, **kw),
                           app_server_factory=app_server,
                           backoff_factory=lambda: iter(lambda: 0.01, None), **kwargs)
    harness._fake_ran = ["turn-0"] if kwargs else []
    endpoint = Endpoint(harness, session_id=None)
    if config_at_attach is not None:
        write_config(turns_env, config_at_attach)
    endpoint.open()
    harness.start()
    return endpoint, harness, argv


def _never_asked(*_args, **_kwargs):
    raise AssertionError("Codex was asked about terminal shells")


@pytest.mark.parametrize("how", [{}, {"resume": "thread-1"}, {"fork": "thread-9"}])
@pytest.mark.parametrize("config", [
    "", REMOVAL_ON, '[guards]\nrun = ["turns.removal"]\n', "[guards\n"])
def test_the_host_neither_sets_the_terminal_key_nor_asks_codex(turns_env, monkeypatch,
                                                               how, config):
    monkeypatch.setattr(moxi_proc, "run", _never_asked)
    endpoint, harness, argv = _started(turns_env, config_at_attach=config,
                                       binary="/x/codex", **how)
    try:
        assert argv[1] == "app-server"
        assert not any(TTY_KEY in word for word in argv)
        assert not hasattr(harness, "unjudged")
    finally:
        end_endpoint(endpoint)


KEY_FORMS = [{"features": {"unified_exec_tty": True}}, {"features.unified_exec_tty": True},
             {"features": {"unified_exec_tty": False}}]


@pytest.mark.parametrize("config", KEY_FORMS)
@pytest.mark.parametrize("by", ["options", "additions"])
def test_a_launch_that_sets_the_key_is_not_refused_with_the_guard_on(
        turns_env, monkeypatch, config, by):
    given = ({"options": {"config": config}} if by == "options" else
             {"additions": LaunchAdditions("codex", options={"config": config})})
    started = []

    def refuse_start(self):
        started.append(self.argv)
        raise RuntimeError("stopped here")

    monkeypatch.setattr("moxi_turns.codex_appserver.AppServer.start", refuse_start)
    monkeypatch.setattr(CodexHarness, "start", lambda self: self.app_server.start())
    monkeypatch.setattr(moxi_proc, "run", _never_asked)
    write_config(turns_env, REMOVAL_ON)
    with pytest.raises(RuntimeError, match="stopped here"):
        codex_module.launch(turns_env, window=False, **given)
    assert started and not any(TTY_KEY in word for word in started[0])


@LINUX
@pytest.mark.parametrize("flags", [
    ["--option", "features.unified_exec_tty=true"],
    ["--option", '"features.unified_exec_tty"=true'],
    *KEY_FORMS,
])
def test_the_hosts_flags_and_options_file_setting_the_key_start(rig, turns_env, flags):
    write_config(turns_env, REMOVAL_ON)
    if isinstance(flags, dict):
        path = rig.work / "options.json"
        path.write_text(json.dumps({"config": flags}))
        flags = ["--options-file", str(path)]
    host = rig.spawn("--no-window", *flags)
    assert not any(TTY_KEY in word for word in rig.app_server()["argv"])
    assert turns_client.wait_ready(harness_pid=host.pid, timeout_s=WAIT)
    host.send_signal(signal.SIGTERM)
    assert _exit(host) == 0


@LINUX
def test_a_host_with_no_window_says_no_line_of_terminal_shells(rig, turns_env):
    write_config(turns_env, REMOVAL_ON)
    host = rig.spawn("--no-window")
    assert not any(TTY_KEY in word for word in rig.app_server()["argv"])
    assert turns_client.wait_ready(harness_pid=host.pid, timeout_s=WAIT)
    host.send_signal(signal.SIGTERM)
    _exit(host)
    said = host.out.read_text()
    assert not any(words in said for words in TERMINAL_WORDS), said


@LINUX
@pytest.mark.parametrize("end", ["it quits", "it is killed"])
def test_a_host_with_a_window_says_no_line_before_the_window_or_after_it(rig, turns_env, end):
    import fcntl
    import termios

    write_config(turns_env, REMOVAL_ON)
    master, slave = os.openpty()
    out = bytearray()

    def drain():
        while True:
            try:
                chunk = os.read(master, 4096)
            except OSError:
                return
            if not chunk:
                return
            out.extend(chunk)

    host = subprocess.Popen(rig.argv(), env=rig.env,
                            stdin=slave, stdout=slave, stderr=slave, start_new_session=True,
                            preexec_fn=lambda: fcntl.ioctl(0, termios.TIOCSCTTY, 0))
    host.out = rig.logs / "unused"
    rig.procs.append(host)
    reader = threading.Thread(target=drain, daemon=True)
    reader.start()
    try:
        assert _until(lambda: events(rig.records, "window"))
        assert turns_client.wait_ready(harness_pid=host.pid, timeout_s=WAIT)
        if end == "it quits":
            (rig.records / "quit").touch()
        else:
            os.kill(events(rig.records, "window")[0]["pid"], signal.SIGKILL)
        assert _exit(host) == 0, bytes(out).decode(errors="replace")
        assert _until(lambda: RESTORE_SCREEN in out), bytes(out).decode(errors="replace")
    finally:
        os.close(slave)
        os.close(master)
    said = bytes(out).decode(errors="replace")
    assert not any(words in said for words in TERMINAL_WORDS), said
    logs = list(Path(os.environ["MOXI_TURNS_STATE_HOME"]).rglob(codex_host.LOG_FILE))
    assert logs and not any(words in p.read_text() for p in logs for words in TERMINAL_WORDS)
