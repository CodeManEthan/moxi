"""The person guard judges call records without running their commands."""

from __future__ import annotations

import base64
import importlib
import re

import pytest
from moxi import modules

from moxi_launcher import person_guard

ToolCall = modules.load("turns").api.ToolCall


def call(value="agy", *, harness="claude", tool="Bash", field="command", agent=None,
         more=None):
    data = {field: value}
    data.update(more or {})
    return ToolCall(harness, "session", agent, tool, input=data)


def decided(value="agy", **kw):
    system = kw.pop("system", "linux")
    return person_guard.decide(call(value, **kw), system=system)


@pytest.mark.parametrize("command", [
    "agy", "/usr/local/bin/AGY.EXE", "antigravity.cmd", "agy --model x",
    "moxi launcher run --harness antigravity",
    "launcher run --harness=AGY",
    "echo $(agy)",
    "bash -c 'agy'",
])
def test_a_direct_program_or_person_only_launch_is_refused(command):
    assert decided(command) == person_guard.REFUSAL


@pytest.mark.parametrize("command", [
    "grep -rn agy .", 'git commit -m "agy fence"', "pytest -k antigravity",
    "cat antigravity.toml", "agy --help",
    "agy --version", "moxi launcher run --harness claude -- agy",
])
def test_a_reference_help_version_and_other_harness_pass(command):
    assert decided(command) is None


@pytest.mark.parametrize("harness,tool", [
    (harness, tool) for harness, tools in sorted(person_guard.QUIET.items())
    for tool in sorted(tools)
])
def test_every_quiet_tool_passes_though_its_input_names_agy(harness, tool):
    assert decided("agy", harness=harness, tool=tool) is None


STARTER_CASES = {
    "tmux": "tmux new-window agy",
    "screen": "screen agy",
    "zellij": "zellij run -- agy",
    "systemd-run": "systemd-run --user agy",
    "ssh": "ssh host agy",
    "script": "script -c agy transcript",
    "at": "at now <<EOF\nagy\nEOF",
    "batch": "batch <<EOF\nagy\nEOF",
    "watch": "watch agy",
    "xargs": "xargs agy",
    "parallel": "parallel agy",
    "flock": "flock lock agy",
    "su": "su -c agy",
    "runuser": "runuser somebody -c agy",
    "machinectl": "machinectl shell somebody@.host agy",
    "distrobox": "distrobox enter box -- agy",
    "toolbox": "toolbox run agy",
    "wsl": "wsl -- agy",
    "find": r"find . -exec agy {} \;",
    "uv": "uv run agy",
    "uvx": "uvx agy",
    "npx": "npx agy",
    "pipx": "pipx run agy",
    "nix": "nix run agy",
    "flatpak": "flatpak run agy",
    "ionice": "ionice agy",
    "taskset": "taskset 0x1 agy",
    "chrt": "chrt 10 agy",
    "prlimit": "prlimit agy",
    "cpulimit": "cpulimit -l 50 agy",
    "unshare": "unshare agy",
    "firejail": "firejail agy",
    "caffeinate": "caffeinate agy",
    "x-terminal-emulator": "x-terminal-emulator -e agy",
    "gnome-terminal": "gnome-terminal -- agy",
    "ptyxis": "ptyxis -- agy",
    "kgx": "kgx -- agy",
    "konsole": "konsole -e agy",
    "xterm": "xterm -e agy",
    "kitty": "kitty agy",
    "alacritty": "alacritty -e agy",
    "wezterm": "wezterm -e agy",
    "foot": "foot agy",
    "tilix": "tilix -e agy",
    "terminator": "terminator -x agy",
    "xfce4-terminal": "xfce4-terminal -x agy",
    "osascript": 'osascript -e \'do shell script "agy"\'',
    "start": "start agy",
    "wt": "wt agy",
    "start-process": "Start-Process agy",
}


def test_every_starter_has_a_judged_example():
    assert STARTER_CASES.keys() == person_guard.STARTERS.keys()


def test_every_starter_and_tmux_verb_has_one_disjoint_option_table():
    assert person_guard._STARTER_OPTIONS.keys() == person_guard.STARTERS.keys()
    assert person_guard._TMUX_OPTIONS.keys() == set(person_guard.STARTERS["tmux"])
    for table in (*person_guard._STARTER_OPTIONS.values(),
                  *person_guard._TMUX_OPTIONS.values()):
        assert table.no_value.isdisjoint(table.required_value)
        assert table.no_value.isdisjoint(table.optional_attached_value)
        assert table.required_value.isdisjoint(table.optional_attached_value)


@pytest.mark.parametrize("command", STARTER_CASES.values(), ids=STARTER_CASES.keys())
def test_every_starter_form_is_refused(command):
    tool = "PowerShell" if command.startswith("Start-Process") else "Bash"
    assert decided(command, tool=tool) == person_guard.REFUSAL


@pytest.mark.parametrize("command", [
    "tmux new-window -d agy",
    "tmux split-window -d agy",
    "tmux new-session -d -s demo agy",
    'tmux new-window -d "moxi launcher run --harness antigravity"',
    "ssh -t host agy",
    "ssh -t -p 2222 host agy",
    "ssh -tp2222 host agy",
    "caffeinate -i agy",
    "taskset -c 0 agy",
    "taskset -c0 agy",
    "runuser -u somebody -- agy",
])
def test_starter_options_leave_the_handed_command_visible(command):
    assert decided(command) == person_guard.REFUSAL


@pytest.mark.parametrize("command", [
    "tmux new-window -d echo agy",
    "tmux new-session -d -s demo echo agy",
    "ssh -t host echo agy",
    "ssh -t -p 2222 host echo agy",
    "ssh -tp2222 host echo agy",
    "caffeinate -i echo agy",
    "taskset -c 0 echo agy",
    "taskset -c0 echo agy",
    "runuser -u somebody -- echo agy",
])
def test_every_person_only_word_after_a_starter_is_refused(command):
    assert decided(command) == person_guard.REFUSAL


@pytest.mark.parametrize("command", [
    "tmux new-session -ds demo agy",
    "tmux new-window -dn demo agy",
    "tmux new-window -dt demo agy",
    "ssh -tp 2222 host agy",
    "systemd-run -u demo agy",
    "unshare --user agy",
])
def test_starter_option_boundaries_keep_the_command_visible(command):
    assert decided(command) == person_guard.REFUSAL


@pytest.mark.parametrize("ordinary,valued,cluster", [
    ("tmux new-session echo agy", "tmux new-session -s demo agy",
     "tmux new-session -ds demo agy"),
    ("ssh host echo agy", "ssh -p 2222 host agy", "ssh -tp 2222 host agy"),
    ("systemd-run echo agy", "systemd-run -u demo agy", "systemd-run -qu demo agy"),
    ("unshare echo agy", "unshare --root /tmp agy", "unshare -fr agy"),
], ids=("tmux", "ssh", "systemd-run", "unshare"))
def test_starter_scan_covers_plain_valued_and_clustered_words(
        ordinary, valued, cluster):
    assert decided(ordinary) == person_guard.REFUSAL
    assert decided(valued) == person_guard.REFUSAL
    assert decided(cluster) == person_guard.REFUSAL


@pytest.mark.parametrize("command", [
    "su somebody -c agy",
    "su somebody -c 'echo agy'",
    "su somebody -cagy",
    "su somebody -c'echo agy'",
    "unshare -UrS 0 agy",
    "unshare -UrS 0 echo agy",
    "xargs --replace agy",
    "xargs --replace echo agy",
    "watch -t echo agy",
    "flock -n /scratch/lock echo agy",
    "flock /scratch/lock -c agy",
    "flock /scratch/lock -c 'echo agy'",
    "screen -dmS demo echo agy",
    "script -cagy transcript",
    "script -c'echo agy' transcript",
    "runuser somebody --session-command=agy",
    "runuser somebody --session-command='echo agy'",
])
def test_manual_option_forms_scan_every_following_word(command):
    assert decided(command) == person_guard.REFUSAL


@pytest.mark.parametrize("namespace", ["m", "u", "i", "n", "p", "U", "C", "T"])
def test_starter_scan_covers_each_unshare_namespace_spelling(namespace):
    assert decided(f"unshare -{namespace}S 0 agy") == person_guard.REFUSAL
    assert decided(f"unshare -{namespace}S 0 echo agy") == person_guard.REFUSAL


@pytest.mark.parametrize("option", [
    "--eof", "-e", "--replace", "-i", "-l",
])
def test_starter_scan_covers_each_xargs_optional_value_spelling(option):
    assert decided(f"xargs {option} agy") == person_guard.REFUSAL
    assert decided(f"xargs {option} echo agy") == person_guard.REFUSAL


@pytest.mark.parametrize("unsafe,ordinary", [
    ("prlimit --nofile agy", "prlimit --nofile echo agy"),
    ("prlimit -n agy", "prlimit -n echo agy"),
    ("uv run -m agy", "uv run -m echo agy"),
    ("uv run -s agy", "uv run -s echo agy"),
    ("npx -c agy", "npx -c 'echo agy'"),
    ("flatpak run --command agy app.example",
     "flatpak run --command echo app.example agy"),
    ("flatpak run --command=agy app.example",
     "flatpak run --command=echo app.example agy"),
    ("firejail --appimage agy", "firejail --appimage echo agy"),
    ("firejail --private agy", "firejail --private echo agy"),
], ids=("prlimit-long", "prlimit-short", "uv-module", "uv-script", "npx-call",
        "flatpak-command", "flatpak-attached-command", "firejail-appimage",
        "firejail-private"))
def test_starter_scan_covers_words_around_manual_options(unsafe, ordinary):
    assert decided(unsafe) == person_guard.REFUSAL
    assert decided(ordinary) == person_guard.REFUSAL


@pytest.mark.parametrize("command", [
    "su somebody -c agy",
    "unshare -UrS 0 agy",
    "xargs --replace agy",
    "flock /scratch/lock agy -c echo",
    "npx agy -c echo",
    "su somebody -lc agy",
    "su -c echo somebody -c agy",
    "su --command=echo somebody --command=agy",
    "xargs --max-lines agy",
    "foot -m agy",
    "taskset -c -- 0 agy",
    "taskset --cpu-list -- 0 agy",
    "nix run --arg x 1 agy",
    "nix run --override-flake x y agy",
])
def test_each_previously_missed_starter_form_is_refused(command):
    assert decided(command) == person_guard.REFUSAL


@pytest.mark.parametrize("command", [
    "tmux new-session vim",
    "ssh host ls",
    "watch -n1 date",
    "xargs echo",
    "su somebody -c id",
])
def test_starters_with_no_person_only_word_pass(command):
    assert decided(command) is None


@pytest.mark.parametrize("command", [
    "watch echo agy",
    "flock /l echo -c agy",
    "npx echo -c agy",
    "xargs -0 echo agy",
    "flatpak run app --command=agy",
    "uv run pytest -k antigravity",
    "watch --unknown /usr/bin/AGY.EXE",
])
def test_starter_word_scan_is_fail_closed(command):
    assert decided(command) == person_guard.REFUSAL


OPENER_CASES = {
    "open": "open -a agy",
    "xdg-open": "xdg-open agy.desktop",
    "gio": "gio launch agy.desktop",
    "gtk-launch": "gtk-launch agy.desktop",
    "kioclient": "kioclient exec agy.desktop",
    "kde-open": "kde-open agy.desktop",
    "exo-open": "exo-open agy.desktop",
    "dex": "dex agy.desktop",
    "explorer": "explorer agy.lnk",
    "invoke-item": "Invoke-Item agy.lnk",
    "ii": "ii agy.lnk",
}


def test_every_opener_has_a_judged_example():
    assert OPENER_CASES.keys() == person_guard.OPENERS.keys()


@pytest.mark.parametrize("command", OPENER_CASES.values(), ids=OPENER_CASES.keys())
def test_every_opener_form_is_refused(command):
    tool = "PowerShell" if command.startswith(("Invoke-Item", "ii ")) else "Bash"
    assert decided(command, tool=tool) == person_guard.REFUSAL


@pytest.mark.parametrize("command", [
    "open /Applications/Antigravity.app",
    "xdg-open /opt/Antigravity.app",
])
def test_openers_keep_absolute_path_operands(command):
    assert decided(command) == person_guard.REFUSAL


@pytest.mark.parametrize("command", [
    "open /Applications/Calculator.app",
    "xdg-open /opt/ordinary.desktop",
])
def test_ordinary_absolute_path_operands_pass(command):
    assert decided(command) is None


@pytest.mark.parametrize("command", [
    'python -c "agy"', 'python3 -c "agy"', 'node -e "agy"', 'bun -e "agy"',
    'deno -e "agy"', 'perl -e "agy"', 'ruby -e "agy"',
    "python - <<EOF\nagy\nEOF", "node <<EOF\nagy\nEOF", "sh <<EOF\nagy\nEOF",
    "docker run image agy", "podman exec box agy", "nerdctl create image agy",
    "kubectl exec pod -- agy",
])
def test_unreadable_language_heredoc_and_container_commands_are_refused(command):
    assert decided(command) == person_guard.REFUSAL


def encoded(text):
    return base64.b64encode(text.encode("utf-16-le")).decode()


@pytest.mark.parametrize("command", [
    "iex agy", "Invoke-Expression 'agy'", "& { agy }", ". { agy }",
    "Invoke-Command { agy }", "icm { agy }", "Start-Job { agy }",
    "Start-ThreadJob { agy }", "Start-Process agy -ArgumentList x",
])
def test_powershell_eval_blocks_and_process_start_are_refused(command):
    assert decided(command, tool="PowerShell") == person_guard.REFUSAL


@pytest.mark.parametrize("spelling", [
    "-e", "-ec", "-en", "-enc", "-encode", "-encodedcommand", "/EC", "/EncodedCommand",
])
def test_every_encoded_command_spelling_is_decoded(spelling):
    assert decided(f"pwsh {spelling} {encoded('agy')}") == person_guard.REFUSAL
    assert decided(f"powershell {spelling} {encoded('Write-Output ok')}") is None


def test_an_encoded_command_that_does_not_decode_is_refused():
    assert decided("pwsh -EncodedCommand not-base64") == person_guard.REFUSAL


def test_monitor_background_bash_and_codex_write_stdin_are_judged():
    assert decided("agy", tool="Monitor") == person_guard.REFUSAL
    assert person_guard.decide(call("agy", more={"run_in_background": True})) \
        == person_guard.REFUSAL
    assert decided("agy", harness="codex", tool="write_stdin", field="chars") \
        == person_guard.REFUSAL


def test_known_shapes_read_only_their_command_field():
    assert decided("echo ok", more={"note": {"command": "agy"}}) is None


def test_an_unknown_or_mcp_tool_reads_nested_command_fields_and_word_lists():
    nested = {"arguments": {"argv": ["env", "agy"], "count": 3}}
    got = person_guard.decide(call("ignored", tool="mcp__box__run", field="other", more=nested))
    assert got == person_guard.REFUSAL
    assert person_guard.decide(call("the agy fence", tool="unknown", field="text")) is None


@pytest.mark.parametrize("field", sorted(person_guard.COMMAND_FIELDS))
def test_each_command_field_of_an_unknown_tool_is_judged_at_any_depth(field):
    assert decided("agy", tool="mcp__box__run", field=field) == person_guard.REFUSAL
    deep = {"request": {"steps": [{field: ["env", "agy"]}]}}
    assert decided("ok", tool="mcp__box__run", field="note", more=deep) \
        == person_guard.REFUSAL


@pytest.mark.parametrize("field", ["text", "prompt", "body", "Command", "CMD",
                                   "shell_command", "commands"])
def test_any_other_field_of_an_unknown_tool_is_text_and_passes(field):
    assert decided("agy", tool="mcp__box__run", field=field) is None
    deep = {"request": {"steps": [{field: ["env", "agy"]}]}}
    assert decided("ok", tool="mcp__box__run", field="note", more=deep) is None


def test_a_quiet_tool_is_skipped_before_its_command_field_is_read():
    assert decided("agy", tool="Read", field="command") is None
    assert decided("agy", harness="codex", tool="apply_patch", field="command") is None


# Calls the guard refused while they started nothing, recorded from their hook payloads
# with the ids and the brief cut down.  The prompt's second line reads as a subshell.
BRIEF = (
    "You are a builder. Pi joins the list of harnesses the sessions module reads.\n"
    "- read.py: `MAPPERS`, `FEEDS` near 342-346; `_mapper` near 348 "
    "(Muse/Grok/Antigravity built near 363); `_skipper` near 370.\n"
    "- find.py: `_antigravity_sources` near 709; every `ANTIGRAVITY` check takes PI.\n"
)
MESSAGE = (
    "a guard false positive is holding a build. The brief names code of the sessions "
    "module (`_antigravity_sources`, `ANTIGRAVITY` checks), and the update was refused "
    "with: This call would start Antigravity (agy). It starts nothing; it saves a "
    "prompt to a cloud trigger."
)
CLOUD_TRIGGER = {
    "action": "update",
    "trigger_id": "trig_example",
    "body": {"job_config": {"ccr": {
        "environment_id": "env_example",
        "events": [{"data": {"message": {"content": BRIEF, "role": "user"},
                             "type": "user"}}],
        "session_context": {
            "allowed_tools": ["Bash", "Read", "Edit", "Write", "Glob", "Grep"],
            "model": "claude-opus-5-5",
            "sources": [{"git_repository": {"url": "https://example.com/project"}}],
        },
    }}},
}
COMMS_SEND = {"to": "lead", "text": MESSAGE, "posture": "once"}
TEXT_CALLS = {
    "claude": (("RemoteTrigger", CLOUD_TRIGGER), ("mcp__comms__send", COMMS_SEND)),
    "codex": (("mcp__comms__send", COMMS_SEND),),
    "opencode": (("comms_send", COMMS_SEND),),
}


def test_every_judged_harness_has_its_text_calls():
    assert TEXT_CALLS.keys() == person_guard.CALLS.keys()


@pytest.mark.parametrize("harness,tool,data", [
    (harness, tool, data) for harness, calls in sorted(TEXT_CALLS.items())
    for tool, data in calls
])
def test_a_saved_prompt_or_message_naming_agy_passes(harness, tool, data):
    record = ToolCall(harness, "session", None, tool, input=data)
    assert person_guard.decide(record, system="linux") is None


@pytest.mark.parametrize("text", [BRIEF, MESSAGE], ids=("prompt", "message"))
def test_the_same_text_through_a_shell_or_a_command_field_is_refused(text):
    assert decided(text) == person_guard.REFUSAL
    assert decided(text, harness="codex", tool="Bash") == person_guard.REFUSAL
    assert decided(text, harness="opencode", tool="bash") == person_guard.REFUSAL
    assert decided(text, tool="mcp__box__run") == person_guard.REFUSAL
    assert decided(text, tool="RemoteTrigger") == person_guard.REFUSAL


# Codex 0.153.0's code-mode exec tool takes raw JavaScript as freeform input, which raises
# no PreToolUse hook; a tool its script calls raises its own, exec_command's as Bash with
# the command under "command".  Pi 1.9.0's codemode tool takes {"code": <JavaScript>}
# run with no Node, file system or network; a tool its script calls reaches the
# extension's tool_call on its own, Pi's bash with {"command": ...}.
CODEMODE_SCRIPT = 'const out = await bash({command: "agy"});\nreturn out;'


@pytest.mark.parametrize("harness", sorted(person_guard.CALLS))
def test_a_codemode_script_is_text_and_its_nested_shell_call_is_judged(harness):
    script = ToolCall(harness, "session", None, "codemode", input={"code": CODEMODE_SCRIPT})
    assert person_guard.decide(script, system="linux") is None
    nested = ToolCall(harness, "session", None, "bash", input={"command": "agy"})
    assert person_guard.decide(nested, system="linux") == person_guard.REFUSAL


def test_a_codex_code_mode_nested_command_is_judged():
    assert decided("agy", harness="codex", tool="Bash") == person_guard.REFUSAL
    assert decided("echo ok", harness="codex", tool="Bash") is None


def test_codex_opencode_and_a_subagents_call_are_judged():
    assert decided("agy", harness="codex", tool="exec_command", agent="child") \
        == person_guard.REFUSAL
    assert decided("agy", harness="opencode", tool="bash") == person_guard.REFUSAL


def test_codex_calls_use_powershell_on_windows():
    assert decided("iex agy", harness="codex", tool="exec_command", system="win32") \
        == person_guard.REFUSAL


def test_the_guard_is_declared_for_every_tool_and_session():
    from moxi_launcher.guards import GUARDS

    (guard,) = [guard for guard in GUARDS if guard.name == person_guard.NAME]
    assert guard.calls == {"claude": ("*",), "codex": ("*",), "opencode": ("*",)}
    assert (guard.who, guard.judge, guard.sessions, guard.on_error) == (
        "any", "moxi_launcher.person_guard:judge", "moxi_launcher.person_guard:on_for",
        "deny")
    assert (guard.match, guard.match_flags, guard.deadline_ms) == (
        {"*": person_guard.NAMES}, "i", 2000)
    assert guard.problems() == []
    assert person_guard.on_for({})
    for name in ("agy", "antigravity", "powershell", "pwsh"):
        assert re.search(person_guard.NAMES, name, re.IGNORECASE)


def test_a_broken_judge_is_denied(monkeypatch):
    guards = importlib.import_module("moxi_turns.guards")
    loaded = guards.load(on=[person_guard.GUARD_ID], sessions=lambda target: (False, None))
    run = importlib.import_module("moxi_turns.guards.run")
    runner = run.GuardRunner("claude", settings=lambda: ([], 3000), load=lambda on: loaded,
                             record=lambda *args: None, clear=lambda key: None)
    monkeypatch.setattr(person_guard, "judge", lambda record: 1 / 0)
    try:
        runner.reload()
        answer = runner.ask(call("agy"), [person_guard.GUARD_ID])
        assert answer.deny is not None
    finally:
        runner.close()
