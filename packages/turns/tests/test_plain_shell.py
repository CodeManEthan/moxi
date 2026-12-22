"""The plain-shell check: what opens a plain shell, on `sh` text and on PowerShell text,
the check's pre-filter, its words, the dialect it reads a Codex call in, and the
guards-only ping for Codex with and without the launcher's stamp. Nothing is run."""

from __future__ import annotations

import io
import json
import os
import re

import pytest

from conftest import write_config
from moxi_turns import guards_ping
from moxi_turns.guards import Guard, ToolCall, plain_shell, regex_problem
from moxi_turns.guards.shell import call_dialects, opens_plain_shell

NAMES = ("sh", "bash", "zsh", "dash", "ksh", "mksh", "ash", "fish", "csh", "tcsh", "pwsh",
         "powershell", "cmd")
MATCH = re.compile(plain_shell.MATCH, re.ASCII | re.IGNORECASE)


def refused(text: str, dialect: str) -> bool:
    return opens_plain_shell(text, dialect=dialect)


# -- names: a folder, .exe, any case, quotes --------------------------------------------

def name_forms_sh(name: str) -> list[str]:
    return [name, f"/usr/bin/{name}", f"/opt/x/bin/{name} ", name.upper(), f"{name}.exe",
            f"{name.title()}.EXE", f"'{name}'", f'"{name}"', f"'C:\\Tools\\{name}.exe'",
            f"{name[0]}'{name[1:]}'"]


def name_forms_ps(name: str) -> list[str]:
    return [name, f"C:\\Tools\\{name}.exe", name.upper(), f"{name}.exe",
            f"& '{name}'", f'& "C:\\Program Files\\{name}.exe"', f"& {name}"]


@pytest.mark.parametrize("name", NAMES)
def test_each_name_in_each_form_is_a_plain_shell(name):
    for text in name_forms_sh(name):
        assert refused(text, "sh"), text
    for text in name_forms_ps(name):
        assert refused(text, "powershell"), text


@pytest.mark.parametrize("text", ["$SHELL", "${SHELL}", '"$SHELL"', '"${SHELL}"',
                                  "$SHELL -i", "$shell"])
def test_the_users_shell_by_its_variable_is_a_plain_shell(text):
    assert refused(text, "sh")
    assert refused(text, "powershell")


@pytest.mark.parametrize("text", ["bashful", "shx", "basher -i", "/bin/zshx", "pwsh7",
                                  "cmdx", "my-bash"])
def test_a_name_that_only_holds_a_shells_name_is_not_one(text):
    assert not refused(text, "sh") and not refused(text, "powershell")


# -- tools that open the user's shell -----------------------------------------------------

TOOLS_REFUSED = [
    # su with no -c or --command
    "su", "su -", "su -l", "su root", "su - root", "su -l root", "su --login root",
    "su -s /bin/zsh root", "su --shell=/bin/zsh root", "su --shell /bin/zsh", "su -m",
    "su -p -g wheel root",
    # sudo and doas with an option that opens the shell and no command
    "sudo -i", "sudo -s", "sudo --login", "sudo --shell", "sudo -u root -i",
    "sudo -uroot -i", "sudo --user=root -s", "sudo --user root --login", "sudo -iu root",
    "sudo -Es", "sudo -E -H -s", "sudo -g wheel -h host -p pw -i", "sudo -i --",
    "doas -s", "doas -u root -s", "doas -su root", "doas -n -s",
    # wsl alone or with what picks where it opens
    "wsl", "wsl ~", "wsl -d Ubuntu", "wsl --distribution Ubuntu", "wsl -u root",
    "wsl --user root", "wsl --cd /tmp", "wsl -d Ubuntu -u root --cd /srv ~",
]
TOOLS_PASS = [
    "su -c ls", "su --command ls", "su --command=ls", "su -lc ls", "su root -c ls",
    "su - root -c 'make test'",
    "sudo ls", "sudo -u root ls", "sudo -i ls", "sudo -s ls", "sudo --login ls", "sudo -l",
    "sudo -v", "sudo", "sudo -u root", "sudo -E", "doas ls", "doas -u root ls", "doas -s ls",
    "doas",
    "wsl -l", "wsl -l -v", "wsl --list", "wsl --status", "wsl --shutdown", "wsl -e ls",
    "wsl --exec ls", "wsl ls", "wsl -d Ubuntu ls", "wsl --install",
]


@pytest.mark.parametrize("dialect", ["sh", "powershell"])
def test_the_tools_that_open_the_users_shell(dialect):
    # The tools are read the same way in both dialects.
    for text in TOOLS_REFUSED:
        assert refused(text, dialect), text
    for text in TOOLS_PASS:
        assert not refused(text, dialect), text


# -- what takes a shell out -----------------------------------------------------------------

OUT_SH = [
    "bash script.sh", "sh ./configure", "zsh x.zsh", "bash -x script.sh", "bash -c ls",
    "bash -lc ls", "bash -ic ls", "bash -xc ls", "bash +c ls", "dash -ec ls", "csh -c ls",
    "tcsh -fc ls", "fish -c ls", "fish --command ls", "fish --command=ls", "ksh -c ls",
    "bash --version", "bash --help", "bash -?", "bash /?", "zsh --version",
    "bash -o pipefail script.sh", "bash --rcfile x script.sh",
]
OUT_PS = [
    "pwsh -Command ls", "pwsh -command ls", "pwsh -c ls", "pwsh -com ls",
    "pwsh -CommandWithArgs ls x", "pwsh -cwa ls x", "pwsh -EncodedCommand AAA",
    "pwsh -e AAA", "pwsh -ec AAA", "pwsh -enc AAA", "pwsh -File x.ps1", "pwsh -f x.ps1",
    "pwsh -fi x.ps1", "pwsh x.ps1", "powershell Get-Date", "powershell -Command Get-Date",
    "powershell -File x.ps1", "pwsh -Help", "pwsh -h", "pwsh -?", "pwsh /?",
    "powershell -Help", "powershell -?", "pwsh --help", "pwsh --version",
    "cmd /c dir", "cmd /C dir", "cmd /cdir", "cmd //c dir", "cmd /?", "cmd /d /c dir",
    "cmd /e:on /c dir",
]


@pytest.mark.parametrize("dialect", ["sh", "powershell"])
def test_something_to_run_or_a_flag_that_prints_and_ends_takes_it_out(dialect):
    for text in OUT_SH + OUT_PS:
        assert not refused(text, dialect), text


# -- every other flag, and valued flags ------------------------------------------------------

PLAIN_FLAGS = [
    "bash -i", "bash -x", "bash -l -x -e", "bash --debugger", "bash --norc", "bash --login",
    "bash --noprofile --posix", "zsh -f", "sh -e", "bash -X", "bash +x", "fish -i",
    "pwsh -Interactive", "pwsh -i", "pwsh -NoProfile", "pwsh -nop -nol", "pwsh -NoLogo",
    "powershell -NonInteractive", "pwsh -Login", "pwsh -sta", "pwsh -mta", "pwsh -Frob",
    "cmd /x", "cmd /d /q", "cmd /e:on", "cmd /v:on /t:fg", "cmd /a /u /s",
]
VALUED_FLAGS = [
    "bash --rcfile x", "bash --init-file x", "bash --rcfile=x", "bash -o pipefail",
    "bash -O extglob", "bash +o posix", "bash -xo pipefail", "bash -oO pipefail extglob",
    "pwsh -ExecutionPolicy Bypass", "pwsh -ep Bypass", "pwsh -ex Bypass",
    "pwsh -exec Bypass", "pwsh -WindowStyle Hidden", "pwsh -w Hidden", "pwsh -win Hidden",
    "pwsh -WorkingDirectory C:/x", "pwsh -wd C:/x", "pwsh -wo C:/x",
    "pwsh -ConfigurationName x", "pwsh -config x", "pwsh -ConfigurationFile x",
    "pwsh -InputFormat Text", "pwsh -if Text", "pwsh -inp Text",
    "pwsh -OutputFormat Text", "pwsh -of Text", "pwsh -o Text", "pwsh -out Text",
    "pwsh -SettingsFile x", "pwsh -settings x", "pwsh -CustomPipeName x",
    "pwsh -PSConsoleFile x", "powershell -Version 5", "powershell -v 5",
    "powershell -ExecutionPolicy Bypass -NoProfile",
]


@pytest.mark.parametrize("dialect", ["sh", "powershell"])
def test_every_other_flag_and_a_listed_flags_value_leave_it_plain(dialect):
    for text in PLAIN_FLAGS + VALUED_FLAGS:
        assert refused(text, dialect), text


@pytest.mark.parametrize("text", ["bash --frob value", "pwsh -Frob value", "zsh -y value",
                                  "cmd /x value"])
def test_a_value_after_a_flag_nobody_listed_reads_as_a_script(text):
    assert not refused(text, "sh") and not refused(text, "powershell")


# -- what stays open ------------------------------------------------------------------------

STAYS_OPEN = [
    "cmd /k", "cmd /k dir", "cmd /K dir", "cmd /kdir", "cmd //k", "cmd //k dir",
    "cmd /d /k dir", "cmd /k dir /c x",
    "pwsh -NoExit", "pwsh -NoExit -Command ls", "pwsh -noe -c ls", "pwsh -noexit x.ps1",
    "powershell -NoProfile -NoExit -File x.ps1", "pwsh -Command -", "pwsh -c -",
    "pwsh -File -", "powershell -Command -", "powershell -File -",
]


@pytest.mark.parametrize("dialect", ["sh", "powershell"])
def test_what_stays_open(dialect):
    for text in STAYS_OPEN:
        assert refused(text, dialect), text


# -- in front ---------------------------------------------------------------------------------

@pytest.mark.parametrize("text", [
    "X=1 bash", "X=1 Y=2 bash", "env bash", "env -i bash", "env X=1 bash", "env -u X bash",
    "exec bash", "exec -l bash", "exec -a name bash", "command bash", "command -p bash",
    "sudo bash", "sudo -u root bash", "doas bash", "nohup bash", "timeout 10 bash",
    "timeout -s KILL 10 bash", "nice bash", "nice -n 5 bash", "nice -5 bash",
    "setsid bash", "stdbuf -o0 bash", "builtin bash", "time bash", "time -p bash",
    "! bash", "env nohup timeout 5 bash", "X=1 env Y=2 exec bash"])
def test_a_shell_behind_assignments_and_wrappers_sh(text):
    assert refused(text, "sh")


@pytest.mark.parametrize("text", ["$x = bash", "$x=bash", "& bash", ". bash",
                                  "$x = & pwsh", "& cmd /k"])
def test_a_shell_behind_what_powershell_skips(text):
    # PowerShell has no wrappers: in front is an assignment, `&` and `.`.
    assert refused(text, "powershell")


@pytest.mark.parametrize("text", ["command -v bash", "env --frob bash", "nice -q bash"])
def test_a_wrapper_option_the_reader_doesnt_name_ends_the_read(text):
    assert not refused(text, "sh")


# -- place ------------------------------------------------------------------------------------

@pytest.mark.parametrize("text", [
    "cd x && bash", "cd . && bash", "bash; ls", "ls || bash", "ls & bash", "ls\nbash",
    "{ bash; }", "(bash)", "(cd x; bash)", "echo $(bash)", "echo `bash`", "x=$(bash)",
    'echo "$(bash)"', "cat <(bash)", "ls > $(bash)",
    "for i in 1; do bash; done", "while true; do bash; done", "until false; do bash; done",
    "if true; then bash; fi", "if true; then ls; else bash; fi",
    "case x in x) bash;; esac"])
def test_a_shell_anywhere_in_sh_text(text):
    assert refused(text, "sh"), text


@pytest.mark.parametrize("text", [
    "cd x; bash", "ls && bash", "Set-Location x; pwsh", "$(bash)", "echo $(cmd)",
    "if ($true) { bash }", "foreach ($i in 1) { pwsh }", "while ($true) { cmd /k }",
    "& { bash }"])
def test_a_shell_anywhere_in_powershell_text(text):
    assert refused(text, "powershell"), text


# -- inside a script argument ------------------------------------------------------------------

LEVEL_1 = "bash -c 'bash; true'"
LEVEL_2 = """bash -c "bash -c 'bash; true'" """
LEVEL_3 = """bash -c "bash -c \\"bash -c 'bash; true'\\"" """
LEVEL_4 = """bash -c "bash -c \\"bash -c \\\\\\"bash -c 'bash; true'\\\\\\"\\"" """


def test_script_arguments_are_read_three_levels_deep_and_no_further():
    for text in (LEVEL_1, LEVEL_2, LEVEL_3, "sh -c 'cd x && bash'", "cmd /c bash",
                 "bash -c 'sudo -i'"):
        assert refused(text, "sh"), text
    assert not refused(LEVEL_4, "sh")
    assert opens_plain_shell(LEVEL_4, dialect="sh", depth=4)
    assert not opens_plain_shell(LEVEL_1, dialect="sh", depth=0)


def test_script_arguments_in_powershell_text():
    assert refused("pwsh -Command bash", "powershell")
    assert refused("pwsh -Command 'pwsh -Command bash'", "powershell")
    assert refused("cmd /c bash", "powershell")
    assert refused("pwsh -Command \"cmd /c 'pwsh -c bash'\"", "powershell")
    assert not refused("pwsh -Command ls", "powershell")


# -- input of its own -----------------------------------------------------------------------------

@pytest.mark.parametrize("text", [
    "curl x | bash", "echo ls | bash", "cat x | sh -s", "echo ls |& bash", "bash < script",
    "bash 0< script", "bash <<< ls", "bash <<EOF\nls\nEOF\n", "bash <<-EOF\n\tls\n\tEOF\n",
    "bash <&3", "echo ls | cmd /k", "echo ls | pwsh -Command -", "echo pw | sudo -S -i",
    "echo x | su", "sudo -i < x", "echo | wsl", "echo ls | env X=1 bash",
    "bash <(curl x)", "bash -x <(curl x)", "zsh <(cat x.zsh)"])
def test_input_of_its_own_takes_it_out_sh(text):
    assert not refused(text, "sh"), text


@pytest.mark.parametrize("text", ["'ls' | pwsh", "Get-Content x | bash", "'ls' | cmd",
                                  "'ls' | pwsh -Command -", "'ls' | cmd /k",
                                  "'pw' | sudo -i"])
def test_input_of_its_own_takes_it_out_powershell(text):
    # PowerShell has no input redirect, here-string to a command or heredoc: a pipe is its
    # only form of input.
    assert not refused(text, "powershell"), text


@pytest.mark.parametrize("text", ["echo ls | (bash)", "bash 2> err", "bash > out",
                                  "bash 2>&1", "echo ls | (cd x; bash)", "bash 2< x",
                                  "bash 3< x", "pwsh -NoExit <(echo ls)"])
def test_a_shell_without_input_of_its_own_is_refused(text):
    # A shell alone in a group that is fed reads the terminal: the reader gives it no pipe.
    assert refused(text, "sh"), text


# -- readings that decide a command -------------------------------------------------------------

@pytest.mark.parametrize("dialect", ["sh", "powershell"])
@pytest.mark.parametrize("text", ["su --help", "su --version", "sudo --version",
                                  "sudo -i --help", "doas --help", "wsl --help",
                                  "sudo -?", "su /?"])
def test_the_flags_that_print_and_end_take_the_tools_out(text, dialect):
    assert not refused(text, dialect)


@pytest.mark.parametrize("text, is_refused", [
    ("sudo -s bash", True), ("sudo X=1 bash", True), ("sudo -s ls", False),
    ("env X=1 sudo -i", True), ("sudo -u root env bash", True), ("sudo -- bash", True),
    ("sudo -i X=1", True), ("nohup sudo -s", True), ("sudo -s sudo -i", True),
    ("doas -u root X=1 zsh", True), ("sudo -u root X=1 ls", False)])
def test_sudo_and_doas_skip_options_and_assignments_then_read_a_command(text, is_refused):
    assert refused(text, "sh") is is_refused


@pytest.mark.parametrize("text, is_refused", [
    ("pwsh -File -", True), ("powershell -File -", True), ("pwsh -Version", False),
    ("pwsh -v", False), ("powershell -Version 5", True),
    ("powershell -Version 5 -Command ls", False), ("pwsh -Version 7 -NoExit", False)])
def test_file_dash_reads_input_and_version_differs_by_powershell(text, is_refused):
    assert refused(text, "powershell") is is_refused
    assert refused(text, "sh") is is_refused


@pytest.mark.parametrize("text, is_refused", [
    ("cmd /kdir", True), ("cmd /cdir", False), ("cmd //k", True), ("cmd //c dir", False),
    ("cmd /c dir /k", False), ("cmd /k dir /c x", True), ("cmd /Kdir", True),
    ("cmd /kdir /c x", True), ("cmd //kdir /c x", True)])
def test_cmds_switches_count_written_against_text_or_doubled_and_the_first_decides(
        text, is_refused):
    assert refused(text, "sh") is is_refused
    assert refused(text, "powershell") is is_refused


@pytest.mark.parametrize("text, is_refused", [
    ("bash -s a b", True), ("bash -s", True), ("bash -", True), ("bash - a", True),
    ("bash --", True), ("bash -c", False), ("bash -- script.sh", False),
    ("bash -is", True), ("bash -sc ls", False)])
def test_no_script_operand_is_plain_and_a_bare_dash_c_is_not(text, is_refused):
    assert refused(text, "sh") is is_refused


def test_the_variable_single_quoted_in_sh_is_literal_text_and_powershell_reads_it():
    assert not refused("'$SHELL'", "sh") and not refused("'${SHELL}'", "sh")
    for text in ("$SHELL", "${SHELL}", "& $SHELL", "& '$SHELL'", "$x = $SHELL"):
        assert refused(text, "powershell"), text


@pytest.mark.parametrize("text, is_refused", [
    ("$x = bash", True), ("& bash", True), (". bash", True), ("sudo -i", True),
    ("su", True), ("wsl", True), ("doas -s", True), ("sudo ls", False),
    ("env bash", False), ("exec bash", False)])
def test_in_front_in_powershell_is_what_the_reader_skips(text, is_refused):
    # `env` and `exec` are no wrappers in PowerShell: the command word is theirs.
    assert refused(text, "powershell") is is_refused


@pytest.mark.parametrize("text", [
    "echo ls | bash -c 'bash'", "bash <<< 'bash'", "echo bash | bash",
    "bash <<EOF\nbash\nEOF\n", "cat <<EOF | bash\nbash\nEOF\n", "bash -c 'echo ls | bash'"])
def test_scripts_are_read_from_their_argument_only(text):
    assert not refused(text, "sh"), text


@pytest.mark.parametrize("text", ["wsl bash", "su -c bash", "fish -c bash",
                                  "ssh host bash", "docker exec -it x bash",
                                  "kubectl exec -it pod -- bash", "script -q /dev/null",
                                  "tmux", "screen"])
def test_what_no_row_reads_passes(text):
    assert not refused(text, "sh") and not refused(text, "powershell")


# -- ordinary commands agents use ----------------------------------------------------------------

ORDINARY = ["bash script.sh", "bash -lc 'make test'", "sh ./configure", "command -v bash",
            "which zsh", "cat ~/.bashrc", 'git commit -m "fix bash"', "python3 -q",
            "powershell -NoProfile -File x.ps1", "cmd /c dir", "wsl -l -v", "sudo ls",
            "ls -la", "make test", "git status", "echo $SHELL", "grep -r bash .",
            "chsh -s /bin/zsh", "type bash", "man bash"]


@pytest.mark.parametrize("dialect", ["sh", "powershell"])
@pytest.mark.parametrize("text", ORDINARY)
def test_ordinary_commands_pass(text, dialect):
    assert not refused(text, dialect)


# -- the check's pre-filter, words and dialect ----------------------------------------------------

def every_refused() -> list[tuple[str, str]]:
    texts = [(t, "sh") for name in NAMES for t in name_forms_sh(name)]
    texts += [(t, "powershell") for name in NAMES for t in name_forms_ps(name)]
    texts += [(t, d) for t in TOOLS_REFUSED + PLAIN_FLAGS + VALUED_FLAGS + STAYS_OPEN
              for d in ("sh", "powershell")]
    texts += [(t, "sh") for t in ("$SHELL", "${SHELL}", '"$SHELL"', LEVEL_1, LEVEL_2,
                                  LEVEL_3, "echo ls | (bash)", "sudo X=1 bash",
                                  "env X=1 sudo -i", "x=$(bash)", "b\\ash", "b''ash",
                                  'ba""sh', "/bin/ba'sh'", "BaSh.ExE")]
    texts += [(t, "powershell") for t in ("& $SHELL", "${SHELL}", "& 'C:\\x\\PwSh.exe'",
                                          "ba`sh", "p`wsh")]
    return texts


def test_the_match_lets_every_refused_text_through_to_the_judge():
    for text, dialect in every_refused():
        assert refused(text, dialect), (text, dialect)
        assert MATCH.search(text), (text, dialect)


@pytest.mark.parametrize("text", ["ls -la", "make test", "git status", "python3 -q",
                                  "cat README.md", "pytest -q -n 4", "node build.js",
                                  "npm run build", "cargo test", "push", "flash"])
def test_the_match_sends_a_command_that_names_no_shell_nowhere(text):
    assert MATCH.search(text) is None


def test_the_match_is_held_to_the_loaders_rules():
    assert regex_problem(plain_shell.MATCH) is None
    guard = Guard(name=plain_shell.NAME, calls={"codex": ("Bash",)},
                  match={"command": plain_shell.MATCH}, match_flags="i",
                  judge=plain_shell.JUDGE, on_error="allow",
                  deadline_ms=plain_shell.DEADLINE_MS)
    assert guard.problems("module") == []


def test_the_exact_words_end_with_no_full_stop():
    assert plain_shell.REFUSAL == (
        "Refused before it ran (turns plain-shell check). This opens a plain shell, and no "
        "guard sees what is typed into one. Run each command directly instead. Programs "
        "that need a terminal, such as python3 or a debugger, still open in one")
    assert not plain_shell.REFUSAL.endswith(".")


def codex_call(command: str, *, tool: str = "Bash") -> ToolCall:
    return ToolCall("codex", "s-1", None, tool, input={"command": command})


@pytest.mark.parametrize("system, dialects", [("win32", ("powershell",)),
                                              ("linux", ("sh",)), ("darwin", ("sh",))])
def test_codex_text_is_read_as_powershell_on_windows_and_sh_elsewhere(system, dialects):
    assert call_dialects(codex_call("x"), system) == dialects
    # Single-quoted `$SHELL` is literal text in `sh` and the variable in PowerShell.
    refusal = plain_shell.decide(codex_call("'$SHELL'"), system=system)
    assert refusal == (plain_shell.REFUSAL if system == "win32" else None)
    assert plain_shell.decide(codex_call("bash"), system=system) == plain_shell.REFUSAL
    assert plain_shell.decide(codex_call("ls"), system=system) is None


def test_the_shared_dialect_choice_for_other_harnesses_and_tools():
    other = ToolCall("opencode", "s", None, "bash", input={})
    assert call_dialects(other, "win32") == ("powershell", "cmd")
    assert call_dialects(other, "linux") == ("sh",)
    claude = ToolCall("claude", "s", None, "Bash", input={})
    assert call_dialects(claude, "win32") == ("sh",)
    tool = ToolCall("claude", "s", None, "PowerShell", input={})
    assert call_dialects(tool, "linux") == ("powershell",)


@pytest.mark.parametrize("given", [{}, {"command": 3}, {"cmd": "bash"}])
def test_a_call_with_no_command_text_is_not_judged(given):
    call = ToolCall("codex", "s", None, "Bash", input=given)
    assert plain_shell.decide(call, system="linux") is None


@pytest.mark.parametrize("value, stamped", [("req-1", True), ("", False), ("  ", False),
                                            (None, False)])
def test_the_stamp_counts_only_when_it_is_not_blank(value, stamped):
    env = {} if value is None else {plain_shell.LAUNCHER_REQUEST_ENV: value}
    assert plain_shell.stamped(env) is stamped


# -- the guards-only ping for Codex ----------------------------------------------------------------

def ping_codex(command: str, env: dict) -> str | None:
    out = io.StringIO()
    stream = io.StringIO(json.dumps({"tool_name": "Bash", "tool_input": {"command": command},
                                     "session_id": "s", "cwd": "/work"}))
    assert guards_ping.run("codex", stream=stream, out=out, env=env) == 0
    if not out.getvalue().strip():
        return None
    spec = json.loads(out.getvalue())["hookSpecificOutput"]
    return spec.get("permissionDecisionReason") \
        if spec.get("permissionDecision") == "deny" else None


@pytest.mark.parametrize("stamp", [True, False])
def test_the_guards_only_ping_for_codex_with_and_without_the_stamp(turns_env, monkeypatch,
                                                                   stamp):
    write_config(turns_env, "[kill_guard]\nenabled = true\n")
    env = {k: v for k, v in os.environ.items() if k != plain_shell.LAUNCHER_REQUEST_ENV}
    if stamp:
        env[plain_shell.LAUNCHER_REQUEST_ENV] = "req-1"
    want = plain_shell.REFUSAL if stamp else None
    assert ping_codex("bash", env) == want
    assert ping_codex(LEVEL_1, env) == want
    assert ping_codex("bash -c 'echo one'", env) is None
    assert ping_codex("python3 -q", env) is None
    write_config(turns_env, "")
    assert ping_codex("bash", env) is None
    write_config(turns_env, "[kill_guard\n")
    assert ping_codex("bash", env) == want
