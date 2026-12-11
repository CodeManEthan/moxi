"""The Codex command forms, their reader, the hook-shell mirror, and run checks.

The run checks exercise every supported shell installed on this machine.
"""

from __future__ import annotations

import os
import json
import shlex
import shutil
import subprocess
import sys
import time
from pathlib import Path
from types import SimpleNamespace

import psutil
import pytest

from moxi_dev.testing import PROC_WAIT_S
from moxi_turns import codex_hooks, codex_shell, codex_user, guards_ping, opencode_shell


def stand_in_ping(root: Path) -> list[str]:
    """A real guards-only ping at a path with spaces and non-ASCII text."""
    from moxi import paths

    program_dir = root / "dir with space" / "it's ü"
    program_dir.mkdir(parents=True)
    if os.name == "nt":
        program = program_dir / "moxi-turns-ping.exe"
        shutil.copy2(paths.script("moxi-turns-ping"), program)
    else:
        program = program_dir / "moxi-turns-ping"
        call = [sys.executable, "-c",
                "import sys; from moxi_turns.guards_ping import main; sys.exit(main())"]
        program.write_text("#!/bin/sh\nexec " + shlex.join(call) + ' "$@"\n')
        program.chmod(0o755)
    return [str(program), "--guards-only", "--harness", "codex"]


def answered(ran: codex_shell.Ran) -> bool:
    """Whether a run returned the guards-only ping's cannot-check refusal."""
    lines = [line.strip() for line in ran.stdout.splitlines() if line.strip()]
    if ran.error is not None or ran.returncode != 0 or not lines:
        return False
    try:
        answer = json.loads(lines[-1])
    except ValueError:
        return False
    return answer == json.loads(guards_ping.codex_deny(guards_ping.CANNOT_CHECK))


def run_env() -> dict[str, str]:
    env = dict(os.environ)
    env.pop(codex_hooks.HOST_ENV, None)
    return env


def ping_when_ready(shell: codex_shell.HookShell, root: Path,
                    *, ready_wait_s: float = PROC_WAIT_S) -> codex_shell.Ran:
    """Run the stand-in ping through ``shell`` once the shell answers a trivial command.

    The shell's first start (Windows PowerShell 5.1 on a loaded machine is slow) is waited
    for under the kit's process wait, so only the ping itself runs under the doctor's
    budget. A shell that never answers fails the row here, named. ``ready_wait_s`` is a
    test input the stand-in row passes short for that row only; it is not a new bound
    on a real wait.
    """
    recorded: dict[str, object] = {}
    descendants: list[psutil.Process] = []

    class ReadyPopen(subprocess.Popen):
        """A process that records its state just before it is killed."""

        def kill(self):  # noqa: A003 -- the Popen method it overrides
            recorded["killed"] = True
            try:
                polled = self.poll()
                recorded["poll"] = polled
                recorded["machine_cpu_percent"] = psutil.cpu_percent()
                if polled is None:
                    try:
                        proc = psutil.Process(self.pid)
                        times = proc.cpu_times()
                        recorded["status"] = proc.status()
                        recorded["cpu_s"] = times.user + times.system
                        recorded["threads"] = proc.num_threads()
                        recorded["children"] = [child.pid for child in proc.children()]
                        descendants.extend(proc.children(recursive=True))
                    except psutil.Error as exc:
                        recorded["psutil_error"] = f"{type(exc).__name__}: {exc}"
            except Exception as exc:  # noqa: BLE001 -- recorded, not raised
                recorded["psutil_error"] = f"{type(exc).__name__}: {exc}"
            super().kill()
            for child in descendants:
                try:
                    child.kill()
                except psutil.Error:
                    pass

        def communicate(self, input=None, timeout=None):  # noqa: A002 -- Popen's name
            out, err = super().communicate(input, timeout=timeout)
            if recorded.get("killed"):
                recorded["drain_stdout"] = (out or b"").decode("utf-8", "replace")
                recorded["drain_stderr"] = (err or b"").decode("utf-8", "replace")
            return out, err

    psutil.cpu_percent()
    started = time.monotonic()
    with pytest.MonkeyPatch.context() as patch:
        patch.setattr(codex_shell.subprocess, "Popen", ReadyPopen)
        ready = codex_shell.run_command("exit 0", shell, stdin="", timeout_s=ready_wait_s,
                                        env=run_env())
    ready_s = time.monotonic() - started
    print(f"{shell.program}: ready in {ready_s:.2f} s")
    readings = (
        f"poll={recorded.get('poll')} status={recorded.get('status')} "
        f"cpu_s={recorded.get('cpu_s')} threads={recorded.get('threads')} "
        f"children={recorded.get('children')} "
        f"machine_cpu_percent={recorded.get('machine_cpu_percent')} "
        f"drain_stdout={recorded.get('drain_stdout')!r} "
        f"drain_stderr={recorded.get('drain_stderr')!r} "
        f"psutil_error={recorded.get('psutil_error')}"
    )
    if ready.error is not None:
        raise AssertionError(
            f"{shell.program} never answered 'exit 0' within {ready_wait_s:g} s "
            f"after {ready_s:.2f} s: {ready}; {readings}")
    assert ready.returncode == 0, \
        f"{shell.program} answered 'exit 0' with returncode {ready.returncode} " \
        f"after {ready_s:.2f} s: {ready}; {readings}"
    command = codex_shell.command_line(stand_in_ping(root), shell)
    started = time.monotonic()
    ran = codex_shell.run_command(command, shell, stdin="{}",
                                  timeout_s=codex_shell.RUN_CHECK_S, env=run_env())
    print(f"{shell.program}: ping in {time.monotonic() - started:.2f} s")
    return ran


def test_the_posix_form_reads_back_to_the_same_words():
    argv = ["/p/a b/ping", "it's", 'say "hi"', "$HOME", "`x`", "a;b", "a&b",
            "50%", "[1]", "(c)", "Zoë ünï 名前"]
    assert shlex.split(codex_shell.command_line(argv, codex_shell.POSIX)) == argv


def test_the_powershell_form_is_exact():
    word = "/p/it's ‘a’ ‚b‛ $x `t/moxi-turns-ping"
    assert codex_shell.command_line([word, "--guards-only"], codex_shell.POWERSHELL) == (
        "& '/p/it''s ‘‘a’’ ‚‚b‛‛ $x `t/moxi-turns-ping' '--guards-only'"
    )


def test_the_cmd_form_is_list2cmdline():
    argv = ["C:\\a b\\ping.exe", "it's", "Zoë", "plain"]
    assert codex_shell.command_line(argv, codex_shell.CMD) == subprocess.list2cmdline(argv)


def test_split_command_reads_each_form_back():
    posix = ["/p/a b/ping", "it's", 'say "hi"', "$HOME", "`x`", "a;b", "a&b",
             "50%", "[1]", "(c)", "Zoë ünï 名前"]
    assert codex_shell.split_command(
        codex_shell.command_line(posix, codex_shell.POSIX), windows=False
    ) == posix
    powershell = ["/p/it's ‘a’ ‚b‛ $x `t/moxi-turns-ping", "--guards-only"]
    command = codex_shell.command_line(powershell, codex_shell.POWERSHELL)
    assert codex_shell.split_command(command, windows=False) == powershell
    assert codex_shell.split_command(command, windows=True) == powershell
    cmd = ["C:\\a b\\ping.exe", "it's", "Zoë", "plain", "back\\\\slash"]
    assert codex_shell.split_command(
        codex_shell.command_line(cmd, codex_shell.CMD), windows=True
    ) == cmd


def test_split_command_reads_the_list2cmdline_form_already_on_machines():
    argv = ["C:\\Program Files\\moxi\\moxi-turns-ping.exe", "--guards-only",
            "--harness", "codex"]
    assert codex_shell.split_command(subprocess.list2cmdline(argv), windows=True) == argv


@pytest.mark.parametrize(("command", "windows"), [
    ("& 'a' b", False),
    ("& 'a'  'b'", False),
    ("& 'a’b'", False),
    ("& 'a", False),
    ("'a", False),
    ('"a', True),
    ("a  b", False),
    ('"a" b', False),
])
def test_split_command_gives_nothing_for_a_command_turns_didnt_write(command, windows):
    assert codex_shell.split_command(command, windows=windows) == []


@pytest.mark.parametrize(("kind", "word"), [
    (codex_shell.POWERSHELL, 'a"b'),
    (codex_shell.CMD, "50%"),
    (codex_shell.CMD, 'a"b'),
    (codex_shell.POSIX, ""),
    (codex_shell.POWERSHELL, ""),
    (codex_shell.CMD, ""),
    (codex_shell.POWERSHELL, "C:\\dir with space\\"),
    (codex_shell.CMD, "C:\\dir with space\\"),
])
def test_each_form_refuses_the_words_its_shell_cant_carry(kind, word):
    with pytest.raises(codex_shell.CommandFormError) as caught:
        codex_shell.command_line([word], kind)
    assert repr(word) in str(caught.value)


def test_a_refusal_names_the_shells_program():
    shell = codex_shell.HookShell(codex_shell.CMD, "cmd.exe", ("/c",))
    with pytest.raises(codex_shell.CommandFormError) as named:
        codex_shell.command_line(["50%"], shell)
    assert "cmd.exe" in str(named.value)


@pytest.mark.parametrize("character", "&|<>^")
def test_the_cmd_form_refuses_command_metacharacters_without_a_space(character):
    word = f"C:\\R{character}D\\moxi-turns-ping.exe"
    with pytest.raises(codex_shell.CommandFormError) as caught:
        codex_shell.command_line([word], codex_shell.CMD)
    assert repr(word) in str(caught.value)


def test_a_trailing_backslash_without_a_space_and_any_word_under_posix_are_written():
    codex_shell.command_line(["C:\\nospace\\"], codex_shell.POWERSHELL)
    codex_shell.command_line(["C:\\nospace\\"], codex_shell.CMD)
    codex_shell.command_line(["/a b/\\", 'q"', "50%"], codex_shell.POSIX)


def test_hook_shell_on_windows_follows_codexs_order():
    pwsh_fallback = codex_shell.WINDOWS_FALLBACKS["pwsh"][0]
    powershell_fallback = codex_shell.WINDOWS_FALLBACKS["powershell"][0]

    def picked(paths, files=()):
        return codex_shell.hook_shell(
            {}, system="windows", which=lambda name, path=None: paths.get(name),
            isfile=set(files).__contains__,
        )

    assert picked({"pwsh": "P:/pwsh", "powershell": "P:/powershell"}) == \
        codex_shell.HookShell(codex_shell.POWERSHELL, "P:/pwsh", ("-NoProfile", "-Command"))
    assert picked({}, {pwsh_fallback}) == codex_shell.HookShell(
        codex_shell.POWERSHELL, pwsh_fallback, ("-NoProfile", "-Command"))
    assert picked({"powershell": "P:/powershell"}) == codex_shell.HookShell(
        codex_shell.POWERSHELL, "P:/powershell", ("-NoProfile", "-Command"))
    assert picked({}, {powershell_fallback}) == codex_shell.HookShell(
        codex_shell.POWERSHELL, powershell_fallback, ("-NoProfile", "-Command"))
    assert picked({"cmd": "P:/cmd"}) == codex_shell.HookShell(
        codex_shell.CMD, "P:/cmd", ("/c",))
    assert picked({}) == codex_shell.HookShell(codex_shell.CMD, "cmd.exe", ("/c",))


def test_hook_shell_passes_the_env_path_to_which():
    calls = []

    def recorder(name, path=None):
        calls.append((name, path))
        return None

    codex_shell.hook_shell({"PATH": "/x:/y"}, system="linux",
                           login_shell="/bin/bash", which=recorder,
                           isfile=lambda path: False)
    assert calls
    assert all(path == "/x:/y" for _name, path in calls)


def test_hook_shell_on_linux_and_macos():
    def picked(system, login, paths=None, files=()):
        paths = paths or {}
        return codex_shell.hook_shell(
            {}, system=system, login_shell=login,
            which=lambda name, path=None: paths.get(name), isfile=set(files).__contains__,
        )

    assert picked("linux", "/bin/zsh", files={"/bin/zsh"}) == codex_shell.HookShell(
        codex_shell.POSIX, "/bin/zsh", ("-c",))
    assert picked("linux", "/usr/bin/fish", {"bash": "/x/bash"}) == \
        codex_shell.HookShell(codex_shell.POSIX, "/x/bash", ("-c",))
    assert picked("linux", "/usr/bin/fish", {"zsh": "/x/zsh"}) == \
        codex_shell.HookShell(codex_shell.POSIX, "/x/zsh", ("-c",))
    assert picked("linux", "/usr/bin/fish") == codex_shell.HookShell(
        codex_shell.POSIX, "/bin/sh", ("-c",))
    assert picked("macos", "/usr/bin/fish", {"bash": "/x/bash", "zsh": "/x/zsh"}) == \
        codex_shell.HookShell(codex_shell.POSIX, "/x/zsh", ("-c",))
    assert picked("linux", "/usr/local/bin/pwsh", files={"/usr/local/bin/pwsh"}) == \
        codex_shell.HookShell(codex_shell.POWERSHELL, "/usr/local/bin/pwsh",
                              ("-NoProfile", "-Command"))
    assert picked("linux", "/opt/gone/zsh", {"zsh": "/x/zsh"}) == \
        codex_shell.HookShell(codex_shell.POSIX, "/x/zsh", ("-c",))


def test_codex_model_command_reuses_selection_with_its_own_arguments():
    posix = codex_shell.model_command_shell(
        {}, system="linux", login_shell="/bin/bash",
        which=lambda name, path=None: f"/x/{name}" if name == "bash" else None,
        isfile=lambda path: False,
    )
    powershell = codex_shell.model_command_shell(
        {}, system="windows",
        which=lambda name, path=None: "P:/pwsh" if name == "pwsh" else None,
        isfile=lambda path: False,
    )
    assert posix.args == ("-lc",)
    assert powershell.args == ("-Command",)


@pytest.mark.parametrize("ran", [
    codex_shell.Ran(1, "", "missing", None),
    codex_shell.Ran(0, "moxi\n", "", None),
    codex_shell.Ran(0, "/one/moxi\n/two/moxi\n", "", None),
    codex_shell.Ran(None, "", "", "no answer within 5 s"),
    codex_shell.Ran(None, "", "", "shell did not start"),
])
def test_lookup_accepts_only_one_absolute_application_path(ran):
    shell = codex_shell.HookShell(codex_shell.POSIX, "/bin/sh", ("-lc",))
    found = codex_shell.lookup_moxi(
        shell, {}, run=lambda *args, **kwargs: ran)
    assert found.path is None


def test_lookup_returns_one_absolute_application_path():
    shell = codex_shell.HookShell(codex_shell.POSIX, "/bin/sh", ("-lc",))
    ran = codex_shell.Ran(0, "/one/moxi\n", "", None)
    found = codex_shell.lookup_moxi(shell, {}, run=lambda *args, **kwargs: ran)
    assert found.path == "/one/moxi"


def test_lookup_exception_is_unavailable():
    shell = codex_shell.HookShell(codex_shell.POSIX, "/bin/sh", ("-lc",))

    def broken(*args, **kwargs):
        raise RuntimeError("broken")

    found = codex_shell.lookup_moxi(shell, {}, run=broken)
    assert found.path is None and "broken" in found.ran.error


def test_opencode_pinned_selector_reads_configured_shell():
    config = SimpleNamespace(returncode=0, stdout='{"shell": "/x/zsh"}')
    ran = codex_shell.Ran(0, "/x/moxi\n", "", None)
    found = opencode_shell.command_lookup(
        "opencode", "1.18.34", {"PATH": "/x"},
        config_run=lambda *args, **kwargs: config,
        lookup_run=lambda *args, **kwargs: ran,
        system="linux", which=lambda name, path=None: None,
        isfile=lambda path: path == "/x/zsh",
    )
    assert found.shell == codex_shell.HookShell(codex_shell.POSIX, "/x/zsh", ("-c",))
    assert found.path == "/x/moxi"


def test_opencode_pinned_selector_uses_the_process_shell_before_os_fallbacks():
    shell = opencode_shell.pinned_shell(
        {}, {"PATH": "/x", "SHELL": "/x/zsh"}, system="linux",
        which=lambda name, path=None: f"/fallback/{name}",
        isfile=lambda path: path == "/x/zsh",
    )
    assert shell == codex_shell.HookShell(codex_shell.POSIX, "/x/zsh", ("-c",))


@pytest.mark.parametrize(("system", "program", "kind"), [
    ("windows", "/x/powershell", codex_shell.POWERSHELL),
    ("macos", "/x/zsh", codex_shell.POSIX),
    ("linux", "/x/bash", codex_shell.POSIX),
])
def test_opencode_pinned_selector_uses_each_os_fallback_order(system, program, kind):
    shell = opencode_shell.pinned_shell(
        {}, {}, system=system,
        which=lambda name, path=None: f"/x/{name}", isfile=lambda path: False,
    )
    assert shell == codex_shell.HookShell(kind, program, opencode_shell.ARGS[kind])


@pytest.mark.parametrize(("system", "kind"), [
    ("linux", codex_shell.POSIX),
    ("windows", codex_shell.POWERSHELL),
])
@pytest.mark.parametrize("version", ["2.0.0", "unknown"])
def test_opencode_unpinned_version_uses_the_os_default(version, system, kind):
    ran = codex_shell.Ran(1, "", "", None)
    found = opencode_shell.command_lookup(
        "opencode", version, {}, lookup_run=lambda *args, **kwargs: ran,
        system=system, which=lambda name, path=None: None)
    assert found.shell.kind == kind and found.path is None


@pytest.mark.parametrize("version", ["", "   "])
def test_opencode_empty_version_is_unpinned(version):
    ran = codex_shell.Ran(1, "", "", None)
    found = opencode_shell.command_lookup(
        "opencode", version, {}, lookup_run=lambda *args, **kwargs: ran,
        system="linux", which=lambda name, path=None: None)
    assert found.shell == codex_shell.HookShell(codex_shell.POSIX, "/bin/sh", ("-c",))
    assert found.path is None


def test_opencode_unreadable_config_uses_the_os_default():
    config = SimpleNamespace(returncode=1, stdout="")
    ran = codex_shell.Ran(1, "", "", None)
    found = opencode_shell.command_lookup(
        "opencode", "1.18.34", {},
        config_run=lambda *args, **kwargs: config,
        lookup_run=lambda *args, **kwargs: ran,
        system="windows", which=lambda name, path=None: None)
    assert found.shell.kind == codex_shell.POWERSHELL


@pytest.mark.skipif(os.name == "nt", reason="no user database on Windows")
def test_a_user_with_no_login_shell_gets_bin_sh(monkeypatch):
    import pwd

    monkeypatch.setattr(pwd, "getpwuid", lambda _uid: (_ for _ in ()).throw(KeyError()))
    assert codex_shell._login_shell() == "/bin/sh"
    monkeypatch.setattr(pwd, "getpwuid", lambda _uid: SimpleNamespace(pw_shell=""))
    assert codex_shell._login_shell() == "/bin/sh"
    assert codex_shell.hook_shell(
        system="linux", which=lambda name, path=None: None,
        isfile={"/bin/sh"}.__contains__,
    ) == codex_shell.HookShell(codex_shell.POSIX, "/bin/sh", ("-c",))


@pytest.mark.parametrize(
    "name",
    ["pwsh", "powershell", "cmd"] if os.name == "nt" else ["sh", "bash", "zsh", "pwsh"],
)
def test_a_ping_at_a_spaced_path_runs_under_each_hook_shell_here(name, tmp_path):
    program = shutil.which(name)
    if program is None:
        pytest.skip(f"no {name} on this machine")
    kind = codex_shell.CMD if name == "cmd" else \
        codex_shell.POWERSHELL if name in {"pwsh", "powershell"} else codex_shell.POSIX
    shell = codex_shell.HookShell(kind, program, codex_shell.ARGS[kind])
    ran = ping_when_ready(shell, tmp_path)
    assert answered(ran), ran


def test_a_ping_at_a_spaced_path_runs_under_the_shell_codex_picks_here(tmp_path):
    shell = codex_shell.hook_shell()
    ran = ping_when_ready(shell, tmp_path)
    assert answered(ran), ran


def test_ping_when_ready_leaves_the_tests_patches_in_place(tmp_path):
    names = ("MOXI_TURNS_STATE_HOME", "MOXI_TURNS_DATA_HOME",
             "MOXI_TURNS_CONFIG_HOME", "FAKE_CLAUDE_DIR")
    before = {name: os.environ.get(name) for name in names}
    ran = ping_when_ready(codex_shell.hook_shell(), tmp_path)
    assert answered(ran), ran
    assert {name: os.environ.get(name) for name in names} == before


def test_a_shell_that_never_answers_names_its_state_at_the_cut(tmp_path):
    # ready_wait_s here is a test input for this stand-in row only, not a bound on a real wait.
    stand_in_ready_wait_s = 2.0
    sleep = "import time; time.sleep(60)"
    if os.name == "nt":
        shell = codex_shell.HookShell(
            codex_shell.CMD, "cmd.exe",
            ("/c", sys.executable, "-c", sleep))
    else:
        shell = codex_shell.HookShell(
            codex_shell.POSIX, sys.executable, ("-c", sleep))
    with pytest.raises(AssertionError) as caught:
        ping_when_ready(shell, tmp_path, ready_wait_s=stand_in_ready_wait_s)
    message = str(caught.value)
    assert "never answered 'exit 0'" in message
    for field in ("poll=", "status=", "cpu_s=", "threads=", "children=",
                  "machine_cpu_percent=", "drain_stdout=", "drain_stderr=",
                  "psutil_error="):
        assert field in message, message
    # The drain is read, not left timed out by a child the kill left running.
    assert "drain_stdout=None" not in message, message
    assert "drain_stderr=None" not in message, message


def test_a_command_naming_a_missing_program_fails_the_check(tmp_path):
    name = "moxi-turns-ping.exe" if os.name == "nt" else "moxi-turns-ping"
    argv = [str(tmp_path / "dir with space" / name), "--guards-only", "--harness", "codex"]
    codex_user.place(ping=argv)
    ok, said = codex_user.run_check()
    assert not ok
    assert codex_shell.hook_shell().program in said
    assert "exit" in said


@pytest.mark.skipif(os.name == "nt", reason="a stand-in script is POSIX here")
def test_a_ping_whose_interpreter_wont_start_fails_the_check(tmp_path):
    program = tmp_path / "dir with space" / "moxi-turns-ping"
    program.parent.mkdir(parents=True)
    program.write_text(
        "#!/bin/sh\n"
        'exec /no-such-dir/moxi-turns-interpreter -c pass "$@"\n'
    )
    program.chmod(0o755)
    argv = [str(program), "--guards-only", "--harness", "codex"]
    codex_user.place(ping=argv)
    ok, said = codex_user.run_check()
    assert not ok
    assert codex_shell.hook_shell().program in said
    assert "exit" in said


@pytest.mark.skipif(
    os.name != "nt" or codex_shell.hook_shell().kind != codex_shell.POWERSHELL,
    reason="needs Windows, where Codex runs hooks through PowerShell",
)
def test_b3s_form_fails_under_powershell(tmp_path):
    argv = stand_in_ping(tmp_path)
    codex_user.place(ping=argv)
    path = codex_user.codex_dir() / codex_user.HOOKS_FILE
    data = json.loads(path.read_text())
    data["hooks"]["PreToolUse"][0]["hooks"][0]["command"] = subprocess.list2cmdline(argv)
    path.write_text(json.dumps(data))
    ok, said = codex_user.run_check()
    assert not ok
    assert codex_shell.hook_shell().program in said
    assert "exit " in said


@pytest.mark.skipif(
    os.name == "nt" or codex_shell.hook_shell().kind != codex_shell.POSIX,
    reason=f"needs a POSIX hook shell here; found {codex_shell.hook_shell().kind}",
)
def test_the_powershell_form_fails_under_sh(tmp_path):
    argv = stand_in_ping(tmp_path)
    codex_user.place(ping=argv)
    path = codex_user.codex_dir() / codex_user.HOOKS_FILE
    data = json.loads(path.read_text())
    data["hooks"]["PreToolUse"][0]["hooks"][0]["command"] = \
        codex_shell.command_line(argv, codex_shell.POWERSHELL)
    path.write_text(json.dumps(data))
    ok, said = codex_user.run_check()
    assert not ok
    assert codex_shell.hook_shell().program in said
    assert "exit " in said
