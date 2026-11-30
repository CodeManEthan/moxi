"""`codex.program`: which Codex program turns' host, its window, the rate-limit pull and
the doctor's "Codex binary" row run."""

from __future__ import annotations

import shutil
import tempfile
import tomllib
from pathlib import Path

import pytest

import fake_codex
import moxi_turns
from conftest import write_config
from moxi_turns import codex_appserver, codex_hooks, codex_shell
from moxi_turns.codex import CodexHarness, rows
from moxi_turns.endpoint import Endpoint
from test_codex_host import FakeAppServer, FakeClient


@pytest.fixture
def bare_path(monkeypatch, tmp_path):
    """A PATH with no `codex` on it, and a short temporary root for a pull's socket."""
    empty = tmp_path / "empty-bin"
    empty.mkdir()
    monkeypatch.setenv("PATH", str(empty))
    short = Path(tempfile.mkdtemp(prefix="mtp"))
    monkeypatch.setattr(tempfile, "tempdir", str(short))
    yield empty
    shutil.rmtree(short, ignore_errors=True)


@pytest.fixture
def stub(bare_path, monkeypatch, tmp_path):
    """A stub Codex named `other-codex`, off PATH, recording into a folder of its own."""
    path = fake_codex.install(tmp_path / "elsewhere", "other-codex")
    records = tmp_path / "records"
    records.mkdir()
    monkeypatch.setenv("FAKE_CODEX_DIR", str(records))
    return path, records


def _program(turns_env, value: str) -> None:
    write_config(turns_env, f"[codex]\nprogram = {value!r}\n")


class Recording(FakeAppServer):
    argvs: list[list[str]] = []

    def __init__(self, socket_path, **kwargs):
        super().__init__(socket_path, **kwargs)
        Recording.argvs.append(list(kwargs.get("argv") or ()))


def _host(turns_env):
    harness = None
    Recording.argvs = []

    def clients(**kwargs):
        return FakeClient(harness, **kwargs)

    harness = CodexHarness(turns_env, window=False, ping=["/env/bin/moxi-turns-ping"],
                           client_factory=clients, app_server_factory=Recording)
    endpoint = Endpoint(harness, session_id=None, env=harness.env).open()
    return endpoint, harness


def _binary_row():
    return next(r for r in rows() if r.name == "Codex binary")


def test_with_a_full_path_set_the_host_and_the_pull_run_it(turns_env, stub):
    path, records = stub
    _program(turns_env, str(path))
    endpoint, harness = _host(turns_env)
    try:
        assert harness.binary == str(path)
        assert Recording.argvs[0][0] == str(path)
    finally:
        endpoint.stop("the test ended")
    reading = moxi_turns.codex_rate_limits(timeout_s=10)
    assert reading is not None and reading.via == "app-server"
    assert len(fake_codex.events(records, "app-server")) == 1
    row = _binary_row()
    assert (row.state, row.detail) == ("ok", str(path))


def test_a_bare_name_is_looked_up_on_path(turns_env, stub, monkeypatch):
    path, _records = stub
    monkeypatch.setenv("PATH", str(path.parent))
    _program(turns_env, "other-codex")
    assert Path(codex_appserver.program()).resolve() == path.resolve()


#: The text npm generates for a Codex shim on Windows: it finds node beside it
#: or on PATH and runs the `@openai/codex` package's entry with every argument.
NPM_SHIM = (
    "@ECHO off\r\n"
    "GOTO start\r\n"
    ":find_dp0\r\n"
    "SET dp0=%~dp0\r\n"
    "EXIT /b\r\n"
    ":start\r\n"
    "SETLOCAL\r\n"
    "CALL :find_dp0\r\n"
    'IF EXIST "%dp0%\\node.exe" (\r\n'
    '  SET "_prog=%dp0%\\node.exe"\r\n'
    ") ELSE (\r\n"
    '  SET "_prog=node"\r\n'
    ")\r\n"
    '"%_prog%"  "%dp0%\\..\\@openai\\codex\\bin\\codex.js" %*\r\n'
)


def _native_beside(wrapper: Path) -> Path:
    native = (wrapper.parent / "node_modules" / "@openai" / "codex-win32-x64" /
              "vendor" / "x86_64-pc-windows-msvc" / "codex" / "codex.exe")
    native.parent.mkdir(parents=True)
    native.write_bytes(b"native")
    return native


def test_an_npm_cmd_wrapper_resolves_to_its_native_windows_binary(tmp_path):
    wrapper = tmp_path / "npm" / "codex.CMD"
    wrapper.parent.mkdir()
    wrapper.write_text(NPM_SHIM)
    native = _native_beside(wrapper)

    assert codex_appserver.native_program(
        str(wrapper), windows=True, machine="AMD64"
    ) == str(native)
    assert codex_appserver.launch_argv(
        str(wrapper), ["app-server"], windows=True, machine="AMD64"
    ) == [str(native), "app-server"]


def test_an_npm_cmd_wrapper_without_its_native_binary_refuses(tmp_path):
    wrapper = tmp_path / "npm" / "codex.CMD"
    wrapper.parent.mkdir()
    wrapper.write_text(NPM_SHIM)

    with pytest.raises(codex_appserver.ProgramMissing, match="npm Codex wrapper"):
        codex_appserver.native_program(str(wrapper), windows=True, machine="AMD64")


def test_a_custom_cmd_next_to_an_npm_layout_is_run_as_named(tmp_path):
    custom = tmp_path / "npm" / "custom.cmd"
    custom.parent.mkdir()
    custom.write_text("@echo off\nC:\\tools\\codex.exe %*\n")
    _native_beside(custom)

    assert codex_appserver.native_program(
        str(custom), windows=True, machine="AMD64"
    ) == str(custom)
    argv = codex_appserver.launch_argv(
        str(custom), ["app-server"], windows=True, machine="AMD64"
    )
    assert argv == ["cmd.exe", "/c", f'"{custom}" "app-server"']


def test_a_custom_cmd_alone_is_run_as_named(tmp_path):
    custom = tmp_path / "custom.cmd"
    custom.write_text("@echo off\nC:\\tools\\codex.exe %*\n")

    assert codex_appserver.native_program(
        str(custom), windows=True, machine="AMD64"
    ) == str(custom)
    argv = codex_appserver.launch_argv(
        str(custom), ["app-server"], windows=True, machine="AMD64"
    )
    assert argv == ["cmd.exe", "/c", f'"{custom}" "app-server"']


def test_a_custom_cmds_arguments_reach_it_whole(tmp_path):
    custom = tmp_path / "dir with space" / "custom.cmd"
    custom.parent.mkdir()
    custom.write_text("@echo off\nC:\\tools\\codex.exe %*\n")
    flag = "hooks.PreToolUse=& 'C:\\R&D\\moxi-turns-ping.exe' '--guards-only'"

    argv = codex_appserver.listen_argv(
        "app.sock", str(custom), ["-c", flag], windows=True, machine="AMD64"
    )

    assert argv == [
        "cmd.exe", "/c",
        f'"{custom}" "app-server" "--listen" "unix://app.sock" "-c" "{flag}"',
    ]
    assert f'"{flag}"' in argv[2]


def test_the_host_launches_the_native_binary_with_each_hook_flag_whole(
        turns_env, monkeypatch, tmp_path):
    wrapper = tmp_path / "codex.CMD"
    native = tmp_path / "codex.exe"
    wrapper.write_text("@echo off\n")
    native.write_bytes(b"native")
    monkeypatch.setattr(
        codex_appserver, "native_program",
        lambda given, **_kw: str(native) if given == str(wrapper) else given,
    )
    shell = codex_shell.HookShell(
        codex_shell.POWERSHELL, "powershell.exe", ("-NoProfile", "-Command")
    )
    monkeypatch.setattr(codex_shell, "hook_shell", lambda env=None, **kw: shell)

    harness = None
    Recording.argvs = []

    def clients(**kwargs):
        return FakeClient(harness, **kwargs)

    harness = CodexHarness(
        turns_env, window=False, binary=str(wrapper),
        ping=["C:\\tools\\moxi-turns-ping.exe"], client_factory=clients,
        app_server_factory=Recording,
    )
    endpoint = Endpoint(harness, session_id=None, env=harness.env).open()
    try:
        argv = Recording.argvs[0]
        assert argv[0] == str(native)
        hook_flags = [argv[index + 1] for index, word in enumerate(argv[:-1])
                      if word == "-c" and argv[index + 1].startswith("hooks.")]
        assert hook_flags
        commands = [tomllib.loads(f"value = {flag.partition('=')[2]}")["value"][0]
                    ["hooks"][0]["command"] for flag in hook_flags
                    if not flag.startswith("hooks.state=")]
        assert commands
        assert all(command.startswith("& 'C:\\tools\\moxi-turns-ping.exe'")
                   for command in commands)
    finally:
        endpoint.stop("the test ended")


def test_with_it_empty_the_host_runs_codex_from_path(turns_env, bare_path, monkeypatch,
                                                     tmp_path):
    path = fake_codex.install(tmp_path / "bin")
    monkeypatch.setenv("PATH", str(path.parent))
    endpoint, harness = _host(turns_env)
    try:
        assert Path(harness.binary).resolve() == path.resolve()
    finally:
        endpoint.stop("the test ended")
    assert (_binary_row().state, Path(_binary_row().detail).resolve()) == (
        "ok", path.resolve())


def test_empty_with_no_codex_on_path_is_off(turns_env, bare_path):
    assert codex_appserver.program() is None
    row = _binary_row()
    assert (row.state, row.detail) == ("off", "codex is not on PATH")


def test_a_program_that_is_not_there_refuses_the_host_and_fails_the_row(
        turns_env, bare_path, tmp_path, caplog):
    missing = tmp_path / "no-such-codex"
    _program(turns_env, str(missing))
    words = f"codex.program names {missing}, which is not a program here"
    with pytest.raises(codex_appserver.ProgramMissing) as caught:
        _host(turns_env)
    assert str(caught.value) == words
    row = _binary_row()
    assert (row.state, row.detail) == ("fail", words)
    caplog.set_level("INFO", logger="moxi.turns.codex.appserver")
    assert moxi_turns.codex_rate_limits() is None
    assert words in caplog.text


def test_a_relative_path_or_a_bare_name_not_on_path_is_not_a_program(turns_env, bare_path):
    for value in ("bin/codex", "no-such-codex"):
        _program(turns_env, value)
        with pytest.raises(codex_appserver.ProgramMissing, match="codex.program names"):
            codex_appserver.program()
