"""`codex.program`: which Codex program turns' host, its window, the rate-limit pull and
the doctor's "Codex binary" row run."""

from __future__ import annotations

import json
import os
import shutil
import subprocess
import tempfile
import tomllib
from pathlib import Path

import pytest

import fake_codex
import moxi_turns
from conftest import write_config
from moxi_dev.testing import toml_string
from moxi.doctor import Row
from moxi_turns import codex_appserver, codex_hooks, codex_shell, codex_user
from moxi_turns.codex import CodexHarness, rows
from moxi_turns.procs import with_stdin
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
    write_config(turns_env, f"[codex]\nprogram = {toml_string(value)}\n")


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
    assert (_binary_row().state, _binary_row().detail) == ("ok", str(path))
    reading = moxi_turns.codex_rate_limits(timeout_s=10)
    assert reading is not None and reading.via == "app-server"
    assert len(fake_codex.events(records, "app-server")) == 1


def test_a_bare_name_is_looked_up_on_path(turns_env, stub, monkeypatch):
    path, _records = stub
    monkeypatch.setenv("PATH", str(path.parent))
    _program(turns_env, "other-codex")
    assert Path(codex_appserver.program()).resolve() == path.resolve()


#: npm's generated Codex 0.170.0 shim on Windows. The last command line runs node
#: on the `@openai/codex` package entry. Copied from that install.
NPM_SHIM = (
    "@ECHO off\r\n"
    "GOTO start\r\n"
    ":find_dp0\r\n"
    "SET dp0=%~dp0\r\n"
    "EXIT /b\r\n"
    ":start\r\n"
    "SETLOCAL\r\n"
    "CALL :find_dp0\r\n"
    "\r\n"
    'IF EXIST "%dp0%\\node.exe" (\r\n'
    '  SET "_prog=%dp0%\\node.exe"\r\n'
    ") ELSE (\r\n"
    '  SET "_prog=node"\r\n'
    "  SET PATHEXT=%PATHEXT:;.JS;=;%\r\n"
    ")\r\n"
    "\r\n"
    "endLocal & goto #_undefined_# 2>NUL || title %COMSPEC% & "
    '"%_prog%"  "%dp0%\\node_modules\\@openai\\codex\\bin\\codex.js" %*\r\n'
)
#: A custom program whose comments name the shim's tokens. The command it runs
#: does not.
COMMENTED = (
    "@echo off\r\n"
    'rem "%_prog%"  "%dp0%\\node_modules\\@openai\\codex\\bin\\codex.js" %*\r\n'
    '@rem "%_prog%"  "%dp0%\\node_modules\\@openai\\codex\\bin\\codex.js" %*\r\n'
    ':: "%_prog%"  "%dp0%\\node_modules\\@openai\\codex\\bin\\codex.js" %*\r\n'
    "C:\\tools\\codex.exe %*\r\n"
)
SPACED = "with space"
META = "a & b | c < d > e ^ f"


def _quoted(word: str) -> str:
    quoted = ['"']
    backslashes = 0
    for char in word:
        if char == "\\":
            backslashes += 1
        elif char == '"':
            quoted.append("\\" * (backslashes * 2 + 1))
            quoted.append('"')
            backslashes = 0
        elif char == "%":
            quoted.append('"')
            quoted.append("\\" * backslashes)
            quoted.append("^%")
            quoted.append('"')
            backslashes = 0
        else:
            quoted.append("\\" * backslashes)
            quoted.append(char)
            backslashes = 0
    quoted.append("\\" * (backslashes * 2))
    quoted.append('"')
    return "".join(quoted)


CMD_QUOTE_CASES = [
    ("trailing backslash", ["C:\\with space\\"]),
    ("runs of backslashes", ["slashes\\\\\\\\end"]),
    ("spaces", [SPACED]),
    ("ampersand", ["&"]),
    ("pipe", ["|"]),
    ("less-than", ["<"]),
    ("greater-than", [">"]),
    ("caret", ["^"]),
    ("percent", ["%"]),
    ("percent expansion text", ["%PATH%"]),
    ("backslash before percent", ["a\\%PATH%"]),
    ("backslash percent trailing", ["C:\\with space\\%PATH%\\"]),
]


def test_each_windows_machine_names_the_npm_package_and_triple_codex_ships():
    assert codex_appserver._VENDOR_PACKAGES == {
        "amd64": ("codex-win32-x64", "x86_64-pc-windows-msvc"),
        "x86_64": ("codex-win32-x64", "x86_64-pc-windows-msvc"),
        "arm64": ("codex-win32-arm64", "aarch64-pc-windows-msvc"),
        "aarch64": ("codex-win32-arm64", "aarch64-pc-windows-msvc"),
    }


def _vendor(wrapper: Path, relative: str, *, machine: str,
            entrypoint: str | None) -> Path:
    """Plant `relative` under the 0.170 package triple for `machine` beside `wrapper`."""
    package, target = codex_appserver._VENDOR_PACKAGES[machine.lower()]
    triple = (wrapper.parent / "node_modules" / "@openai" / "codex" / "node_modules"
              / "@openai" / package / "vendor" / target)
    native = triple / relative
    native.parent.mkdir(parents=True, exist_ok=True)
    native.write_bytes(b"native")
    if entrypoint is not None:
        (triple / "codex-package.json").write_text(json.dumps({
            "layoutVersion": 1, "version": "0.170.0",
            "target": target, "variant": "codex",
            "entrypoint": entrypoint, "resourcesDir": "codex-resources",
            "pathDir": "codex-path",
        }))
    return native


def _assert_named_cmd(custom: Path, args: list[str], monkeypatch) -> None:
    """`custom` is launched as named, and every launch path carries one string."""
    assert all('"' not in word for word in args)
    assert codex_appserver.native_program(
        str(custom), windows=True, machine="AMD64") == str(custom)
    argv = codex_appserver.launch_argv(
        str(custom), args, windows=True, machine="AMD64")
    inner = " ".join(_quoted(word) for word in (str(custom), *args))
    assert argv == ["cmd.exe", "/d", "/s", "/c", f'"{inner}"']
    line = codex_appserver.windows_command_line(argv)
    assert line == " ".join(argv)
    assert line != subprocess.list2cmdline(argv)
    heard = codex_appserver.listen_argv(
        "app.sock", str(custom), args, windows=True, machine="AMD64")
    assert heard == codex_appserver.launch_argv(
        str(custom),
        ["app-server", "--listen", "unix://app.sock", *args],
        windows=True, machine="AMD64",
    )
    assert codex_appserver.windows_command_line(heard) == " ".join(heard)

    def which(cmd, mode=os.F_OK, path=None):
        if cmd == "cmd.exe":
            return r"C:\Windows\System32\cmd.exe"
        return None

    monkeypatch.setattr("moxi_turns.procs.shutil.which", which)
    wrapped = with_stdin(os.devnull, argv, {})
    assert wrapped[-len(argv):] == argv
    assert " ".join(wrapped[-len(argv):]) == line


@pytest.mark.parametrize("_name,args", CMD_QUOTE_CASES, ids=[case[0] for case in CMD_QUOTE_CASES])
def test_cmd_quote_cases_are_one_argument_on_every_launch_route(
        tmp_path, monkeypatch, _name, args):
    custom = tmp_path / "dir with space" / "custom.cmd"
    custom.parent.mkdir()
    custom.write_text(COMMENTED)
    _assert_named_cmd(custom, args, monkeypatch)


def test_real_session_flags_are_quote_free_on_every_cmd_launch_route(
        tmp_path, monkeypatch):
    custom = tmp_path / "dir with space" / "custom.cmd"
    custom.parent.mkdir()
    custom.write_text(COMMENTED)
    flags, _keys = codex_hooks.session_flags(
        [r"C:\tools\moxi-turns-ping.exe"], r"C:\run\hooks.sock",
        pre_matcher="Bash", shell=codex_shell.HookShell(
            codex_shell.CMD, "cmd.exe", ("/c",)),
    )
    assert all('"' not in word for word in flags)
    _assert_named_cmd(custom, flags, monkeypatch)


def test_literal_config_paths_cross_cmd_with_spaces_metacharacters_and_percent(
        tmp_path, monkeypatch):
    custom = tmp_path / "dir with space & 50%" / "custom.cmd"
    custom.parent.mkdir()
    custom.write_text(COMMENTED)
    flag = r"config_path='C:\with space\R&D\50%\config.toml'"
    assert tomllib.loads(flag)["config_path"] == r"C:\with space\R&D\50%\config.toml"
    _assert_named_cmd(custom, ["-c", flag], monkeypatch)


@pytest.mark.parametrize("machine", ["AMD64", "ARM64"])
def test_a_double_quote_in_a_config_value_refuses_only_the_cmd_route(tmp_path, machine):
    custom = tmp_path / "custom.cmd"
    custom.write_text(COMMENTED)
    native = tmp_path / "codex.exe"
    native.write_bytes(b"native")
    flag = "config_path='C:\\\\user\"files\\\\config.toml'"

    with pytest.raises(codex_appserver.ProgramLaunchError) as caught:
        codex_appserver.launch_argv(
            str(custom), ["-c", flag], windows=True, machine=machine)
    assert "config_path" in str(caught.value)
    assert "double quote character" in str(caught.value)
    assert ".exe or npm's Codex shim" in str(caught.value)
    assert codex_appserver.launch_argv(
        str(native), ["-c", flag], windows=True, machine=machine,
    ) == [str(native), "-c", flag]
    shim = tmp_path / "codex.cmd"
    shim.write_text(NPM_SHIM)
    packaged = _vendor(shim, "bin/codex.exe", machine=machine,
                       entrypoint="bin/codex.exe")
    assert codex_appserver.launch_argv(
        str(shim), ["-c", flag], windows=True, machine=machine,
    ) == [str(packaged), "-c", flag]


def test_generated_apostrophe_value_crosses_cmd_and_codex_parses_it(tmp_path, monkeypatch):
    custom = tmp_path / "custom.cmd"
    custom.write_text(COMMENTED)
    native = tmp_path / "codex.exe"
    native.write_bytes(b"native")
    ping = r"C:\users\it's here\moxi-turns-ping.exe"
    flags, _keys = codex_hooks.session_flags(
        [ping], r"C:\run\hooks.sock",
        shell=codex_shell.HookShell(
            codex_shell.POWERSHELL, "powershell.exe", ("-NoProfile", "-Command")),
    )

    assert all('"' not in word for word in flags)
    commands = [tomllib.loads(f"value = {flag.partition('=')[2]}")["value"][0]
                ["hooks"][0]["command"] for flag in flags
                if flag.startswith("hooks.") and not flag.startswith("hooks.state=")]
    assert commands and all(codex_shell.split_command(command)[0] == ping
                            for command in commands)
    _assert_named_cmd(custom, ["app-server", *flags], monkeypatch)
    assert codex_appserver.launch_argv(
        str(native), ["app-server", *flags], windows=True, machine="AMD64"
    ) == [str(native), "app-server", *flags]


@pytest.mark.parametrize("value", ["'starts", "ends'", "'both'"],
                         ids=["starts", "ends", "both"])
def test_apostrophes_beside_multiline_literal_delimiters_round_trip(value):
    rendered = codex_hooks._toml(value)
    assert rendered == f"'''{value}'''"
    assert tomllib.loads(f"value = {rendered}")["value"] == value


@pytest.mark.parametrize("word", ['a\\"b', '"'], ids=("backslash quote", "quote"))
def test_a_double_quote_in_an_ordinary_argument_refuses_cmd(tmp_path, word):
    custom = tmp_path / "custom.cmd"
    custom.write_text(COMMENTED)

    with pytest.raises(codex_appserver.ProgramLaunchError, match="argument 1"):
        codex_appserver.launch_argv(str(custom), [word], windows=True, machine="AMD64")


def test_an_npm_0170_shim_resolves_to_the_package_executable(tmp_path):
    wrapper = tmp_path / "npm" / "codex.CMD"
    wrapper.parent.mkdir()
    wrapper.write_text(NPM_SHIM)
    native = _vendor(wrapper, "bin/codex.exe", machine="AMD64", entrypoint="bin/codex.exe")

    assert codex_appserver.native_program(
        str(wrapper), windows=True, machine="AMD64") == str(native)
    argv = codex_appserver.launch_argv(
        str(wrapper), ["app-server"], windows=True, machine="AMD64")
    assert argv == [str(native), "app-server"]
    assert codex_appserver.windows_command_line(argv) is None


def test_the_package_entrypoint_wins_over_the_older_executable(tmp_path):
    wrapper = tmp_path / "npm" / "codex.cmd"
    wrapper.parent.mkdir()
    wrapper.write_text(NPM_SHIM)
    named = _vendor(wrapper, "bin/from-package.exe", machine="AMD64",
                    entrypoint="bin/from-package.exe")
    older = named.parents[1] / "codex" / "codex.exe"
    older.parent.mkdir()
    older.write_bytes(b"older")

    assert codex_appserver.native_program(
        str(wrapper), windows=True, machine="AMD64") == str(named)


def test_an_older_layout_without_the_manifest_resolves(tmp_path):
    wrapper = tmp_path / "npm" / "codex.cmd"
    wrapper.parent.mkdir()
    wrapper.write_text(NPM_SHIM)
    native = _vendor(wrapper, "codex/codex.exe", machine="AMD64", entrypoint=None)

    assert codex_appserver.native_program(
        str(wrapper), windows=True, machine="AMD64") == str(native)


def test_bin_codex_exe_resolves_when_the_manifest_is_absent(tmp_path):
    wrapper = tmp_path / "npm" / "codex.cmd"
    wrapper.parent.mkdir()
    wrapper.write_text(NPM_SHIM)
    native = _vendor(wrapper, "bin/codex.exe", machine="AMD64", entrypoint=None)

    assert codex_appserver.native_program(
        str(wrapper), windows=True, machine="AMD64") == str(native)


def test_an_entrypoint_that_leaves_the_package_is_ignored(tmp_path):
    wrapper = tmp_path / "npm" / "codex.cmd"
    wrapper.parent.mkdir()
    wrapper.write_text(NPM_SHIM)
    native = _vendor(wrapper, "bin/codex.exe", machine="AMD64", entrypoint="../outside.exe")
    outside = native.parents[1].parent / "outside.exe"
    outside.write_bytes(b"nope")

    assert codex_appserver.native_program(
        str(wrapper), windows=True, machine="AMD64") == str(native)


def test_a_shim_in_dot_bin_resolves_to_the_package_above_it(tmp_path):
    prefix = tmp_path / "prefix"
    wrapper = prefix / "node_modules" / ".bin" / "codex.cmd"
    wrapper.parent.mkdir(parents=True)
    wrapper.write_text(NPM_SHIM)
    native = _vendor(prefix / "codex.cmd", "bin/codex.exe", machine="AMD64",
                     entrypoint="bin/codex.exe")

    assert codex_appserver.native_program(
        str(wrapper), windows=True, machine="AMD64") == str(native)


def test_an_npm_cmd_wrapper_without_its_native_binary_refuses(tmp_path):
    wrapper = tmp_path / "npm" / "codex.CMD"
    wrapper.parent.mkdir()
    wrapper.write_text(NPM_SHIM)

    with pytest.raises(codex_appserver.ProgramMissing, match="npm Codex wrapper"):
        codex_appserver.native_program(str(wrapper), windows=True, machine="AMD64")


def test_an_exe_is_launched_directly(tmp_path):
    exe = tmp_path / "codex.exe"
    exe.write_bytes(b"native")
    argv = codex_appserver.launch_argv(
        str(exe), ["app-server"], windows=True, machine="AMD64")
    assert argv == [str(exe), "app-server"]
    assert codex_appserver.windows_command_line(argv) is None


@pytest.mark.parametrize("layout", ["alone", "beside"])
def test_a_custom_cmd_whose_comment_names_npms_tokens_runs_as_named(
        tmp_path, monkeypatch, layout):
    custom = tmp_path / "dir with space" / "custom.cmd"
    custom.parent.mkdir()
    custom.write_text(COMMENTED)
    if layout == "beside":
        _vendor(custom, "bin/codex.exe", machine="AMD64", entrypoint="bin/codex.exe")
    _assert_named_cmd(custom, [SPACED, META], monkeypatch)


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
    assert row.problem == "Turns cannot find the Codex program its settings name"
    assert row.fix_words == (
        "Correct codex.program in turns' settings, or clear it to use the codex on PATH")
    assert row.fix == row.fix_words and row.fix_command is None
    caplog.set_level("INFO", logger="moxi.turns.codex.appserver")
    assert moxi_turns.codex_rate_limits() is None
    assert words in caplog.text


def _quiet_hook_rows(monkeypatch):
    """Keep the hook rows from asking Codex while the binary row is under test."""
    monkeypatch.setattr(codex_user, "installed", lambda env=None: False)

    def off(name):
        return Row("turns", name, "off", "not this test")

    monkeypatch.setattr(codex_user, "row", lambda *args, **kwargs: off("Codex hook"))
    monkeypatch.setattr(codex_user, "run_row", lambda *args, **kwargs: off("Codex hook runs"))
    monkeypatch.setattr(codex_user, "switch_row", lambda *args, **kwargs: None)


@pytest.mark.parametrize(("kind", "problem", "fix"), [
    ("native", "Turns knows no Codex program for this machine's processor", None),
    ("executable",
     "Codex was installed with npm, but the program it should start is missing",
     "Install Codex again with npm"),
    ("settings",
     "Turns could not read its settings, so it cannot find the Codex program",
     "make the file a readable TOML file, or remove it"),
    ("other", "Turns could not find the Codex program", None),
])
def test_the_binary_row_names_which_fault_stopped_the_lookup(
        monkeypatch, kind, problem, fix):
    from moxi.config import ConfigError

    def refuse(env=None):
        if kind == "settings":
            raise ConfigError(None, None, "cannot be read (permission denied)", fix)
        if kind == "other":
            raise RuntimeError("the lookup blew up")
        if kind == "native":
            raise codex_appserver.ProgramMissing(
                "there is no known native Codex program for this npm wrapper")
        raise codex_appserver.ProgramMissing(
            "the native Codex executable is missing beside the wrapper")

    _quiet_hook_rows(monkeypatch)
    monkeypatch.setattr(codex_appserver, "program", refuse)
    row = _binary_row()
    assert row.state == "fail" and row.problem == problem
    assert row.fix == fix and row.fix_command is None
    assert row.fix_words == (fix if kind == "executable" else None)


def test_a_relative_path_or_a_bare_name_not_on_path_is_not_a_program(turns_env, bare_path):
    for value in ("bin/codex", "no-such-codex"):
        _program(turns_env, value)
        with pytest.raises(codex_appserver.ProgramMissing, match="codex.program names"):
            codex_appserver.program()
