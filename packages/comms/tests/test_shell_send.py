"""`shell_send.answer`: whether an agent's shell can send, for each harness, from the
launch's own words and the harness's saved settings as the launcher reads them, in a
made-up home and project. Yes leaves comms' tools off; no and can't tell give them.

Every launch here may write in the folder for words files, so what a test changes decides.
What the folder decides has its own part, at the end."""

from __future__ import annotations

import json
import os
import tomllib
from pathlib import Path
from types import SimpleNamespace

import pytest

from moxi import modules
from moxi_comms.adapters import shell_send
from needs_launcher import reads_saved_settings

pytestmark = reads_saved_settings

BARE = "moxi comms"
FULL = "/opt/tools/bin/moxi comms"
SPACED = "'/opt/my tools/bin/moxi' comms"


@pytest.fixture
def home(tmp_path) -> Path:
    found = tmp_path / "home"
    found.mkdir(exist_ok=True)
    return found


@pytest.fixture
def project(tmp_path) -> Path:
    found = tmp_path / "project"
    (found / ".git").mkdir(parents=True)
    return found


@pytest.fixture
def env(home, tmp_path) -> dict[str, str]:
    scratch = tmp_path / "scratch"
    scratch.mkdir()
    return {"HOME": str(home), "USERPROFILE": str(home), "MOXI_LAUNCHER_SCRATCH": str(scratch)}


def write_json(path: Path, value) -> Path:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(value), encoding="utf-8")
    return path


def claude(env, cwd, *flags, command=BARE, platform="linux"):
    return shell_send.answer("claude", cwd=cwd, env=env, command=command,
                             flags=[f"--add-dir={env['MOXI_LAUNCHER_SCRATCH']}", *flags],
                             platform=platform)


def codex(env, cwd, options, command=BARE, platform="linux"):
    """Codex's answer, off Windows unless `platform` names it."""
    options = {**options, "config": {**options.get("config", {})}}
    if (sandbox := options["config"].get("sandbox_workspace_write")) is not None:
        options["config"]["sandbox_workspace_write"] = {
            **sandbox, "writable_roots": [env["MOXI_LAUNCHER_SCRATCH"]]}
    return shell_send.answer("codex", cwd=cwd, env=env, command=command, options=options,
                             platform=platform)


def opencode(env, cwd, options=None, command=BARE):
    options = {**(options or {})}
    options["permission"] = {"external_directory": "allow", **options.get("permission", {})}
    return shell_send.answer("opencode", cwd=cwd, env=env, command=command, options=options)


def full_access():
    return {"sandbox": "danger-full-access"}


def open_network():
    return {"sandbox": "workspace-write",
            "config": {"sandbox_workspace_write": {"network_access": True}}}


def saved_reading(harness, *, known, values=(), rules=(), unread=(), files=()):
    """A stand-in for the launcher's `SavedReading`, field for field."""
    return SimpleNamespace(harness=harness, known=known, values=values, rules=rules,
                           unread=unread, files=files)


def saved_rule(action, tool, pattern, file, source, key, agent=None):
    return SimpleNamespace(action=action, tool=tool, pattern=pattern, file=file,
                           source=source, key=key, agent=agent)


def saved_value(kind, file, source, key, value):
    return SimpleNamespace(kind=kind, file=file, source=source, key=key, value=value)


def saved_unread(file, reason, key=None):
    return SimpleNamespace(file=file, reason=reason, key=key)


def saved_file(file, source, *, is_there, harness, rules_only=False):
    return SimpleNamespace(file=file, source=source, is_there=is_there, harness=harness,
                           rules_only=rules_only)


def administrator(tmp_path, harness) -> Path:
    """Where the suite's conftest puts the administrator's folder for `harness`."""
    return tmp_path / "administrator" / harness


def reading(harness="claude", **kw):
    return lambda *_args: saved_reading(harness, known=True, **kw)


# ======================================================================== every harness

@pytest.mark.parametrize("harness, extra", [
    ("claude", {"flags": ["--permission-mode", "bypassPermissions"]}),
    ("codex", {"options": full_access()}),
    ("opencode", {"options": {"permission": {"external_directory": "allow"}}}),
    ("pi", {}),
])
@pytest.mark.usefixtures("pi_shell_available")
def test_a_tool_limit_gives_the_tools_whatever_its_list_holds(env, project, harness, extra):
    plain = shell_send.answer(harness, cwd=project, env=env, command=BARE, **extra)
    assert plain.sends is True and not plain.needs_tools
    limited = shell_send.answer(harness, cwd=project,
                                env={**env, "MOXI_TURNS_TOOLS": "Bash,Write"},
                                command=BARE, **extra)
    assert limited.needs_tools and "limits its tools" in limited.why


@pytest.mark.parametrize("harness, extra", [
    ("claude", {"flags": ["--permission-mode", "bypassPermissions"]}),
    ("codex", {"options": full_access()}),
    ("opencode", {}),
    ("pi", {}),
])
def test_no_launcher_an_older_one_and_one_that_fails_give_the_tools(
        env, project, monkeypatch, harness, extra):
    real = modules.load

    def absent(name, *, interface=None):
        if name == "launcher":
            return modules.Found(name=name, state=modules.ABSENT, reason="moxi-launcher isn't installed")
        return real(name, interface=interface)

    monkeypatch.setattr(modules, "load", absent)
    got = shell_send.answer(harness, cwd=project, env=env, command=BARE, **extra)
    assert got.sends is None
    assert got.why == "Moxi's launcher, an optional module, isn't installed"
    monkeypatch.setattr(modules, "load", real)

    found = real("launcher", interface=18)
    assert found.ok
    older = real("launcher", interface=17)

    def below(name, *, interface=None):
        if name == "launcher" and interface == 18:
            return modules.Found(name=name, state=modules.BROKEN, reason="it offers no interface 18")
        return real(name, interface=interface)

    assert older.ok
    monkeypatch.setattr(modules, "load", below)
    got = shell_send.answer(harness, cwd=project, env=env, command=BARE, **extra)
    assert got.needs_tools and "interface 18" in got.why
    monkeypatch.setattr(modules, "load", real)

    def raises(*_args):
        raise RuntimeError("the reading broke")

    got = shell_send.answer(harness, cwd=project, env=env, command=BARE, read=raises,
                            **extra)
    assert got.sends is None and "failed" in got.why


@pytest.mark.parametrize("harness, extra", [
    ("claude", {"flags": ["--permission-mode", "bypassPermissions"]}),
    ("codex", {"options": full_access()}),
    ("opencode", {}),
])
def test_a_reading_that_does_not_know_the_harness_gives_the_tools(env, project, harness,
                                                                   extra):
    got = shell_send.answer(harness, cwd=project, env=env, command=BARE,
                            read=lambda *_a: saved_reading(harness, known=False), **extra)
    assert got.sends is None and "doesn't know" in got.why


@pytest.mark.usefixtures("pi_shell_available")
def test_pi_is_no_harness_the_reading_knows_and_sends(env, project):
    got = shell_send.answer("pi", cwd=project, env=env, command=BARE,
                            read=lambda *_a: saved_reading("pi", known=False))
    assert got.sends is True


@pytest.mark.parametrize("harness, extra, place", [
    ("claude", {"flags": ["--permission-mode", "bypassPermissions"]},
     ".claude/settings.json"),
    ("codex", {"options": full_access()}, ".codex/config.toml"),
    ("opencode", {}, ".config/opencode/opencode.json"),
])
def test_a_settings_file_that_cannot_be_read_gives_the_tools(env, home, project, harness,
                                                              extra, place):
    path = home / place
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text("{ this does not parse", encoding="utf-8")
    got = shell_send.answer(harness, cwd=project, env=env, command=BARE, **extra)
    assert got.sends is None and "can't be read" in got.why and str(path) in got.why


def test_no_moxi_script_of_this_install_is_cant_tell(env, project):
    got = shell_send.answer("pi", cwd=project, env=env, command=None)
    assert got.sends is None and "no `moxi` script" in got.why


def test_the_answer_never_raises(env, project):
    got = shell_send.answer("claude", cwd=project, env=env, command=BARE,
                            flags=[object()])
    assert got.sends is None and got.needs_tools


def test_a_harness_comms_does_not_judge_is_cant_tell(env, project):
    got = shell_send.answer("grok", cwd=project, env=env, command=BARE,
                            read=reading("grok"))
    assert got.sends is None


def test_the_acp_host_always_gives_the_tools():
    assert shell_send.on_acp_host().needs_tools
    assert "ACP host" in shell_send.on_acp_host().why


# ======================================================================== Claude Code

@pytest.mark.parametrize("flags, mode", [
    (("--permission-mode", "acceptEdits"), "acceptEdits"),
    (("--permission-mode=bypassPermissions",), "bypassPermissions"),
    (("--dangerously-skip-permissions",), "bypassPermissions"),
    (("--permission-mode", "default", "--dangerously-skip-permissions"),
     "bypassPermissions"),
])
def test_claude_sends_in_accept_edits_and_bypass(env, project, flags, mode):
    got = claude(env, project, *flags)
    assert (got.sends, got.mode) == (True, mode)


@pytest.mark.parametrize("flags", [
    (), ("--permission-mode", "default"), ("--permission-mode", "plan"),
    ("--permission-mode", "dontAsk"), ("--permission-mode", "auto"),
    ("--permission-mode", "someNewMode"),
    ("--dangerously-skip-permissions", "--permission-mode", "plan"),
])
def test_claude_gets_the_tools_in_any_other_mode(env, project, flags):
    got = claude(env, project, *flags)
    assert got.needs_tools and "mode" in got.why


def test_the_last_mode_the_launch_passes_counts(env, project):
    assert claude(env, project, "--permission-mode", "plan", "--permission-mode",
                  "acceptEdits").sends is True


def test_the_launch_settings_mode_comes_before_the_saved_one(env, home, project):
    write_json(home / ".claude" / "settings.json",
               {"permissions": {"defaultMode": "plan"}})
    assert claude(env, project).needs_tools
    launch = json.dumps({"permissions": {"defaultMode": "acceptEdits"}})
    assert claude(env, project, "--settings", launch).sends is True
    assert claude(env, project, "--settings", launch, "--permission-mode",
                  "default").needs_tools


def test_the_first_saved_mode_counts(env, home, project):
    write_json(home / ".claude" / "settings.json",
               {"permissions": {"defaultMode": "plan"}})
    write_json(project / ".claude" / "settings.local.json",
               {"permissions": {"defaultMode": "acceptEdits"}})
    assert claude(env, project).sends is True


def test_a_mode_that_is_no_text_gives_the_tools(env, home, project):
    write_json(home / ".claude" / "settings.json", {"permissions": {"defaultMode": 3}})
    got = claude(env, project)
    assert got.sends is None and "no text" in got.why


@pytest.mark.parametrize("where", ["saved", "launch"])
def test_a_sandbox_switched_on_gives_the_tools(env, home, project, where):
    settings = {"permissions": {"defaultMode": "bypassPermissions"},
                "sandbox": {"enabled": True}}
    if where == "saved":
        write_json(home / ".claude" / "settings.json", settings)
        got = claude(env, project)
    else:
        got = claude(env, project, "--settings", json.dumps(settings))
    assert got.needs_tools and "sandbox" in got.why


@pytest.mark.parametrize("rule, covers", [
    ("Bash", True), ("Bash(*)", True), ("Bash(moxi comms send:*)", True),
    ("Bash(moxi:*)", True), ("PowerShell", True), ("Write", True), ("Edit(*.json)", True),
    ("Write(/elsewhere/**)", True), ("Bash(*git push*)", True), ("Bash(FOO=1 git:*)", True),
    ("Bash(git push:*)", False), ("Bash(npm run test)", False), ("Read", False),
    ("WebFetch", False),
])
@pytest.mark.parametrize("action", ["ask", "deny"])
def test_an_ask_or_deny_rule_on_the_shell_or_a_write_gives_the_tools(
        env, home, project, rule, covers, action):
    write_json(home / ".claude" / "settings.json",
               {"permissions": {"defaultMode": "acceptEdits", action: [rule]}})
    got = claude(env, project)
    assert got.needs_tools is covers
    if covers:
        assert action in got.why


def test_an_allow_rule_does_not_undo_an_ask(env, home, project):
    write_json(home / ".claude" / "settings.json",
               {"permissions": {"ask": ["Bash"], "allow": ["Bash(moxi comms send:*)"]}})
    assert claude(env, project, "--permission-mode", "bypassPermissions").needs_tools


def test_a_rule_naming_the_full_path_covers_it(env, home, project):
    write_json(home / ".claude" / "settings.json",
               {"permissions": {"deny": ["Bash(/opt/tools/bin/moxi comms:*)"]}})
    assert claude(env, project, "--permission-mode", "acceptEdits",
                  command=FULL).needs_tools


@pytest.mark.parametrize("flag", ["--disallowedTools", "--disallowed-tools"])
def test_the_launchs_own_disallowed_rules_count(env, project, flag):
    assert claude(env, project, "--permission-mode", "acceptEdits", flag,
                  "Bash(git push:*),Edit").needs_tools
    assert claude(env, project, "--permission-mode", "acceptEdits", flag,
                  "Bash(git push:*)", "WebFetch").sends is True


def test_the_launchs_settings_rules_count(env, project):
    settings = json.dumps({"permissions": {"defaultMode": "bypassPermissions",
                                           "ask": ["Bash(moxi comms:*)"]}})
    assert claude(env, project, "--settings", settings).needs_tools


def test_settings_from_a_file_count_and_one_that_cannot_be_read_gives_the_tools(
        env, project):
    write_json(project / "launch.json", {"permissions": {"defaultMode": "acceptEdits"}})
    assert claude(env, project, "--settings", "launch.json").sends is True
    got = claude(env, project, "--permission-mode", "acceptEdits", "--settings",
                 "missing.json")
    assert got.sends is None and "--settings" in got.why


@pytest.mark.parametrize("listed, sends", [
    ("Bash,Write,Read", True), ("Bash Write", True), ("default", True),
    ("Write,Read", False), ("Bash,Read", False), ("", False),
])
def test_a_tools_list_without_the_shell_or_write_gives_the_tools(env, project, listed,
                                                                  sends):
    got = claude(env, project, "--permission-mode", "bypassPermissions", "--tools", listed)
    assert got.sends is sends or (not sends and got.needs_tools)


def test_a_managed_settings_file_that_is_there_gives_the_tools(env, project, tmp_path):
    managed = administrator(tmp_path, "claude")
    write_json(managed / "managed-settings.json", {})
    got = claude(env, project, "--permission-mode", "bypassPermissions")
    assert got.sends is None and "managed" in got.why


@pytest.mark.parametrize("mode, sends", [("acceptEdits", None), ("default", False),
                                         ("bypassPermissions", True)])
def test_on_windows_only_bypass_sends(env, project, mode, sends):
    got = claude(env, project, "--permission-mode", mode, platform="win32")
    assert got.sends is sends


@pytest.mark.parametrize("command, sends", [(BARE, True), (FULL, True), (SPACED, None)])
def test_accept_edits_with_a_command_that_needs_quotes_gives_the_tools(env, project,
                                                                       command, sends):
    got = claude(env, project, "--permission-mode", "acceptEdits", command=command)
    assert got.sends is sends
    assert claude(env, project, "--permission-mode", "bypassPermissions",
                  command=command).sends is True


def test_accept_edits_with_a_saved_ask_on_the_shell_gives_the_tools(env, project):
    write_json(project / ".claude" / "settings.json", {"permissions": {"ask": ["Bash"]}})
    assert claude(env, project, "--permission-mode", "acceptEdits").needs_tools


def test_bypass_with_a_saved_sandbox_gives_the_tools(env, home, project):
    write_json(home / ".claude" / "settings.json", {"sandbox": {"enabled": True}})
    assert claude(env, project, "--dangerously-skip-permissions").needs_tools


def test_a_projects_own_file_that_asks_turns_them_on_there_only(env, project, tmp_path):
    other = tmp_path / "other"
    (other / ".git").mkdir(parents=True)
    write_json(project / ".claude" / "settings.json", {"permissions": {"deny": ["Write"]}})
    assert claude(env, project, "--permission-mode", "acceptEdits").needs_tools
    assert claude(env, other, "--permission-mode", "acceptEdits").sends is True


@pytest.mark.parametrize("words", [
    ["--agent", "reviewer"], ["--agent=reviewer"], ["--bare"], ["--restricted"],
    ["--setting-sources", "user"],
])
def test_a_flag_that_changes_the_tools_or_the_settings_gives_the_tools(env, project, words):
    got = claude(env, project, "--permission-mode", "bypassPermissions", *words)
    assert got.sends is None and words[0].partition("=")[0] in got.why


def test_the_simple_mode_in_its_env_gives_the_tools(env, project):
    got = claude({**env, "CLAUDE_CODE_SIMPLE": "1"}, project, "--permission-mode",
                 "bypassPermissions")
    assert got.sends is None and "CLAUDE_CODE_SIMPLE" in got.why


@pytest.mark.parametrize("name", ["settings.json", "settings.local.json"])
def test_a_projects_own_bypass_is_cant_tell_and_its_accept_edits_counts(env, home, project,
                                                                        name):
    path = project / ".claude" / name
    write_json(path, {"permissions": {"defaultMode": "bypassPermissions"}})
    got = claude(env, project)
    assert got.sends is None and "project's own" in got.why
    write_json(path, {"permissions": {"defaultMode": "acceptEdits"}})
    assert claude(env, project).sends is True
    path.unlink()
    write_json(home / ".claude/settings.json",
               {"permissions": {"defaultMode": "bypassPermissions"}})
    assert claude(env, project).sends is True


@pytest.mark.parametrize("where", ["user", "project", "launch"])
@pytest.mark.parametrize("held, why", [
    ({"permissions": {"disableBypassPermissionsMode": "disable"}}, "off"),
    ({"agent": "reviewer"}, "agent"),
])
def test_settings_that_switch_bypass_off_or_name_an_agent_give_the_tools(
        env, home, project, where, held, why):
    flags = ["--permission-mode", "bypassPermissions"]
    assert claude(env, project, *flags).sends is True
    if where == "launch":
        flags += ["--settings", json.dumps(held)]
    else:
        write_json({"user": home, "project": project}[where] / ".claude/settings.json", held)
    got = claude(env, project, *flags)
    assert got.sends is None and why in got.why


def test_bypass_switched_off_does_not_count_in_accept_edits(env, home, project):
    write_json(home / ".claude/settings.json",
               {"permissions": {"disableBypassPermissionsMode": "disable"}})
    assert claude(env, project, "--permission-mode", "acceptEdits").sends is True


@pytest.mark.parametrize("rule, sends", [
    ("*", False), ("B*", False), ("Wri?e", False), ("mcp__*", True), ("Web*", True),
])
def test_a_rule_on_tools_by_a_wildcard_covers_the_shell_and_a_write(env, home, project,
                                                                    rule, sends):
    write_json(home / ".claude/settings.json", {"permissions": {"ask": [rule]}})
    assert claude(env, project, "--permission-mode", "bypassPermissions").sends is sends


def test_the_allow_rules_name_the_command_as_the_start_text_does():
    assert shell_send.allow_rules(BARE) == [
        f"--allowedTools=Bash(moxi comms {verb}:*)" for verb in
        ("send", "reply", "agents", "whoami", "history", "remove", "help")]
    assert shell_send.allow_rules(FULL)[0] == \
        "--allowedTools=Bash(/opt/tools/bin/moxi comms send:*)"


# ======================================================================== Codex

@pytest.mark.parametrize("options, sends", [
    (full_access(), True),
    (open_network(), True),
    ({"sandbox": "workspace-write"}, False),
    ({"sandbox": "workspace-write",
      "config": {"sandbox_workspace_write": {"network_access": False}}}, False),
    ({"sandbox": "read-only"}, False),
    ({"permissions": "mine"}, None),
    ({"sandbox": "something-new"}, None),
])
def test_codex_sends_with_full_access_or_an_open_network(env, project, options, sends):
    assert codex(env, project, options).sends is sends


def test_on_windows_codexs_sandbox_keeps_the_shell_from_comms_pipe(env, project):
    got = codex(env, project, open_network(), platform="win32")
    assert got.sends is False
    assert got.why == shell_send.CODEX_WINDOWS_SANDBOX
    assert got.needs_tools
    assert codex(env, project, full_access(), platform="win32").sends is True
    assert codex(env, project, open_network(), platform="darwin").sends is True


def test_codexs_saved_sandbox_and_network_never_count(env, home, project):
    (home / ".codex").mkdir()
    (home / ".codex" / "config.toml").write_text(
        'sandbox_mode = "read-only"\n[sandbox_workspace_write]\nnetwork_access = false\n',
        encoding="utf-8")
    assert codex(env, project, full_access()).sends is True


def write_rules(home: Path, text: str) -> Path:
    rules = home / ".codex" / "rules" / "mine.rules"
    rules.parent.mkdir(parents=True, exist_ok=True)
    rules.write_text(text, encoding="utf-8")
    return rules


@pytest.mark.parametrize("pattern, counts", [
    ('["moxi"]', True), ('["moxi", "comms"]', True), ('["moxi", "comms", "send"]', True),
    ('[["moxi", "git"]]', True), ('["bash", "-lc"]', True), ('["pwsh"]', True),
    ('["/opt/tools/bin/moxi", "comms"]', True), ('["moxi", "launcher"]', False),
    ('["git", "push"]', False), ('["npm"]', False),
])
@pytest.mark.parametrize("decision", ["forbidden", "prompt"])
def test_a_codex_rule_on_the_comms_command_holds_under_full_access(env, home, project,
                                                                   pattern, counts,
                                                                   decision):
    write_rules(home, f'prefix_rule(pattern={pattern}, decision="{decision}")\n')
    got = codex(env, project, full_access())
    assert got.needs_tools is counts
    if counts:
        assert pattern.strip("[]").split(",")[0].strip('"[ ') in got.why


def test_a_codex_rule_on_the_full_path_by_its_base_name_counts(env, home, project):
    write_rules(home, 'prefix_rule(pattern=["moxi"], decision="forbidden")\n')
    assert codex(env, project, full_access(), command=FULL).needs_tools


def test_an_allow_beside_a_forbidden_rule_does_not_undo_it(env, home, project):
    write_rules(home, 'prefix_rule(pattern=["moxi"], decision="allow")\n'
                      'prefix_rule(pattern=["moxi", "comms"], decision="forbidden")\n')
    assert codex(env, project, open_network()).needs_tools


def test_a_codex_rule_file_that_cannot_be_read_gives_the_tools(env, home, project):
    write_rules(home, "load('elsewhere.star')\n")
    got = codex(env, project, full_access())
    assert got.sends is None and "can't be read" in got.why


def test_a_requirements_file_that_is_there_gives_the_tools(env, project, tmp_path):
    managed = administrator(tmp_path, "codex")
    managed.mkdir(parents=True)
    (managed / "requirements.toml").write_text("", encoding="utf-8")
    got = codex(env, project, full_access())
    assert got.sends is None and "requirements.toml" in got.why


CODEX_GAPS = [
    ("[features]\nshell_tool = false\n", "shell tool off"),
    ("[shell_environment_policy]\ninherit = 'core'\n", "variables"),
    ("[shell_environment_policy]\ninclude_only = ['PATH']\n", "variables"),
    ("[shell_environment_policy]\nexclude = ['MOXI_*']\n", "variables"),
    ("[shell_environment_policy.filters]\n'MOXI_*' = 'exclude'\n", "variables"),
    ("shell_environment_policy = 'none'\n", "variables"),
    ("[profiles.lean.shell_environment_policy]\ninherit = 'none'\n", "variables"),
]


@pytest.mark.parametrize("text, why", CODEX_GAPS)
def test_a_codex_config_that_takes_the_shell_or_its_variables_gives_the_tools(
        env, home, project, text, why):
    got = codex(env, project, {**full_access(), "config": tomllib.loads(text)})
    assert got.sends is None and why in got.why and "launch config" in got.why
    path = home / ".codex/config.toml"
    path.parent.mkdir(parents=True)
    path.write_text(text, encoding="utf-8")
    got = codex(env, project, full_access())
    assert got.sends is None and why in got.why and str(path) in got.why


@pytest.mark.parametrize("text", [
    "[features]\nshell_tool = true\n",
    "[shell_environment_policy]\ninherit = 'all'\nignore_default_excludes = false\n"
    "exclude = []\n[shell_environment_policy.set]\nPLACE = 'x'\n",
])
def test_a_codex_config_that_keeps_the_shell_and_its_variables_sends(env, home, project,
                                                                     text):
    path = home / ".codex/config.toml"
    path.parent.mkdir(parents=True)
    path.write_text(text, encoding="utf-8")
    options = {**full_access(), "config": tomllib.loads(text)}
    assert codex(env, project, options).sends is True


@pytest.mark.parametrize(("platform", "key", "given"), [
    ("win32", "moxi_comms_claim_socket", True),
    ("linux", "moxi_comms_claim_socket", False),
    ("linux", "PATH", True),
])
def test_codex_shell_override_uses_the_platforms_env_names(env, project, platform, key, given):
    options = {**full_access(), "config": {"shell_environment_policy": {"set": {key: ""}}}}
    found = shell_send.answer("codex", cwd=project, env=env, command=BARE, options=options,
                              platform=platform)
    assert found.needs_tools is given


def test_full_access_with_a_tool_limit_gives_the_tools(env, project):
    got = shell_send.answer("codex", cwd=project, env={**env, "MOXI_TURNS_TOOLS": ""},
                            command=BARE, options=full_access())
    assert got.sends is True
    got = shell_send.answer("codex", cwd=project,
                            env={**env, "MOXI_TURNS_TOOLS": "shell"},
                            command=BARE, options=full_access())
    assert got.needs_tools


# ======================================================================== OpenCode

def opencode_file(home: Path, value) -> Path:
    return write_json(home / ".config" / "opencode" / "opencode.json", value)


def test_opencode_with_no_file_at_all_sends(env, project):
    assert opencode(env, project).sends is True


def test_a_file_with_no_agent_named_and_no_rule_sends(env, home, project):
    opencode_file(home, {"model": "x/y"})
    assert opencode(env, project).sends is True


@pytest.mark.parametrize("permission, sends", [
    ("ask", False), ({"bash": "ask"}, False), ({"edit": "deny"}, False),
    ({"write": {"*.json": "ask"}}, False), ({"bash": {"git push": "deny"}}, False),
    ({"webfetch": "deny"}, True), ({"bash": "allow"}, True),
])
def test_an_ask_or_deny_on_the_shell_or_a_write_gives_the_tools(env, home, project,
                                                                permission, sends):
    opencode_file(home, {"permission": permission})
    assert opencode(env, project).sends is sends


def test_a_later_allow_does_not_undo_an_ask(env, home, project):
    opencode_file(home, {"permission": {"bash": "ask"}})
    write_json(project / "opencode.json", {"permission": {"bash": "allow"}})
    assert opencode(env, project).needs_tools


def test_an_agent_with_rules_of_its_own(env, home, project):
    opencode_file(home, {"agent": {"careful": {"permission": {"bash": "ask"}},
                                   "free": {"permission": {"webfetch": "deny"}}}})
    assert opencode(env, project, {"default_agent": "careful"}).needs_tools
    assert opencode(env, project, {"default_agent": "free"}).sends is True
    assert opencode(env, project, {"default_agent": "build"}).sends is True


def test_an_agent_the_reading_does_not_name_is_cant_tell_but_build(env, home, project):
    opencode_file(home, {"agent": {"free": {"permission": {"webfetch": "deny"}}}})
    got = opencode(env, project, {"default_agent": "described-in-markdown"})
    assert got.sends is None and "described-in-markdown" in got.why
    assert opencode(env, project, {"default_agent": "build"}).sends is True


def test_the_default_agent_with_rules_of_its_own(env, home, project):
    opencode_file(home, {"default_agent": "careful",
                         "agent": {"careful": {"permission": {"edit": "deny"}}}})
    assert opencode(env, project).needs_tools
    assert opencode(env, project, {"default_agent": "build"}).sends is True


def test_a_default_agent_that_is_no_text_is_cant_tell(env, home, project):
    opencode_file(home, {"default_agent": 7})
    assert opencode(env, project).sends is None


def test_opencodes_own_plan_agent_is_cant_tell_with_rules_too(env, home, project):
    assert opencode(env, project, {"default_agent": "plan"}).sends is None
    opencode_file(home, {"agent": {"plan": {"permission": {"webfetch": "allow"}}}})
    got = opencode(env, project, {"default_agent": "plan"})
    assert got.sends is None and "plan" in got.why


@pytest.mark.parametrize("agent", ["build", "free"])
@pytest.mark.parametrize("place", [".config/opencode/agent", ".config/opencode/agents"])
def test_an_agent_a_markdown_file_describes_is_cant_tell(env, home, project, agent, place):
    opencode_file(home, {"agent": {"free": {"permission": {"webfetch": "allow"}}}})
    assert opencode(env, project, {"default_agent": agent}).sends is True
    described = home / place / f"{agent}.md"
    described.parent.mkdir(parents=True)
    described.write_text("---\npermission:\n  bash: deny\n---\n", encoding="utf-8")
    got = opencode(env, project, {"default_agent": agent})
    assert got.sends is None and str(described) in got.why


@pytest.mark.parametrize("rule, sends", [("ba*", False), ("web*", True)])
def test_an_opencode_rule_on_tools_by_a_wildcard_counts(env, home, project, rule, sends):
    opencode_file(home, {"permission": {rule: "ask"}})
    assert opencode(env, project).sends is sends


def test_the_launchs_own_options_count(env, project):
    assert opencode(env, project, {"permission": {"bash": "ask"}}).needs_tools
    assert opencode(env, project, {"default_agent": "careful",
                                   "agent": {"careful": {"tools": {"write": False}}}}
                    ).needs_tools
    assert opencode(env, project, {"default_agent": "free",
                                   "agent": {"free": {"permission": {"read": "ask"}}}}
                    ).sends is True


@pytest.mark.parametrize("name", ["OPENCODE_PERMISSION", "OPENCODE_CONFIG_CONTENT",
                                  "OPENCODE_DISABLE_PROJECT_CONFIG"])
def test_opencode_settings_in_its_env_are_cant_tell(env, project, name):
    got = opencode({**env, name: "1"}, project)
    assert got.sends is None and name in got.why


def test_an_opencode_projects_file_turns_them_on_there_only(env, project, tmp_path):
    other = tmp_path / "other"
    (other / ".git").mkdir(parents=True)
    write_json(project / "opencode.json", {"permission": {"bash": "ask"}})
    assert opencode(env, project).needs_tools
    assert opencode(env, other).sends is True


# ======================================================================== Pi

def pi(env, cwd, *flags):
    return shell_send.answer("pi", cwd=cwd, env=env, command=BARE, flags=flags)


@pytest.mark.parametrize("words", [
    ["--tools", "read,grep"], ["--tools=read"], ["-t", "read"], ["--no-tools"], ["-nt"],
    ["--no-builtin-tools"], ["-nbt"], ["--exclude-tools", "bash"], ["-xt", "bash"],
])
def test_a_pi_flag_that_picks_its_tools_gives_comms_tools(env, project, words):
    got = pi(env, project, *words)
    assert got.sends is None and words[0].partition("=")[0] in got.why


@pytest.mark.usefixtures("pi_shell_available")
def test_other_pi_flags_and_words_after_the_separator_send(env, project):
    assert pi(env, project, "--model", "m", "--no-skills").sends is True
    assert pi(env, project, "--", "--no-tools").sends is True


@pytest.mark.parametrize("where", ["home", "named", "project"])
@pytest.mark.parametrize("listed, sends", [
    (["read"], None), ([], None), (["-bash"], None), (["+codemode", "-bash"], None),
    ("read", None), (["+codemode"], True),
])
@pytest.mark.usefixtures("pi_shell_available")
def test_pis_saved_default_tools_count(env, home, project, tmp_path, where, listed, sends):
    if where == "named":
        env = {**env, "PI_CODING_AGENT_DIR": str(tmp_path / "pi-named")}
    settings_dir = {"home": home / ".pi/agent", "named": tmp_path / "pi-named",
                    "project": project / ".pi"}[where]
    write_json(settings_dir / "settings.json", {"theme": "dark"})
    assert pi(env, project).sends is True
    write_json(settings_dir / "settings.json", {"defaultTools": listed})
    assert pi(env, project).sends is sends


def test_pi_settings_that_cannot_be_read_give_the_tools(env, home, project):
    path = write_json(home / ".pi/agent/settings.json", {})
    path.write_text("{", encoding="utf-8")
    assert pi(env, project).sends is None


def test_pi_windows_needs_a_known_default_shell(env, project, tmp_path):
    def answer():
        return shell_send.answer("pi", cwd=project, env=env, command=BARE, platform="win32")

    assert answer().needs_tools
    env["PROGRAMFILES"] = str(tmp_path)
    bash = tmp_path / "Git/bin/bash.exe"
    bash.parent.mkdir(parents=True)
    bash.touch()
    assert answer().sends is True


# ======================================================================== the pieces

@pytest.mark.parametrize("command, names", [
    (BARE, {"moxi"}),
    (FULL, {"moxi", "/opt/tools/bin/moxi"}),
    (SPACED, {"moxi", "/opt/my tools/bin/moxi"}),
    ("& 'C:\\Tools\\moxi.exe' comms", {"moxi", "C:\\Tools\\moxi.exe"}),
])
def test_the_names_a_rule_can_give_the_command(command, names):
    assert shell_send.command_names(command) == names


def test_rules_in_one_word_split_outside_parentheses():
    assert shell_send.split_rules("Bash(git push:*),Edit Write") == [
        "Bash(git push:*)", "Edit", "Write"]


def test_a_fake_reading_is_judged_as_the_real_one(env, project):
    added = f"--add-dir={env['MOXI_LAUNCHER_SCRATCH']}"
    rules = (saved_rule("ask", "Bash", None, "f", "user", "permissions.ask"),)
    got = shell_send.answer("claude", cwd=project, env=env, command=BARE,
                            flags=[added, "--permission-mode", "acceptEdits"],
                            read=reading(rules=rules), platform="linux")
    assert got.needs_tools
    got = shell_send.answer("claude", cwd=project, env=env, command=BARE, flags=[added],
                            read=reading(values=(saved_value("mode", "f", "user",
                                                            "permissions.defaultMode",
                                                            "acceptEdits"),)),
                            platform="linux")
    assert got.sends is True
    got = shell_send.answer("claude", cwd=project, env=env, command=BARE,
                            flags=[added, "--permission-mode", "acceptEdits"],
                            read=reading(unread=(saved_unread("f", "does not parse"),)),
                            platform="linux")
    assert got.sends is None
    got = shell_send.answer("claude", cwd=project, env=env, command=BARE,
                            flags=[added, "--permission-mode", "acceptEdits"],
                            read=reading(files=(saved_file("m", "managed", is_there=True, harness="claude"),)),
                            platform="linux")
    assert got.sends is None
    assert os.path.isdir(project)


# ================================================================ the folder for words files

def add_dir(*dirs):
    return ["--add-dir", *map(str, dirs)]


ACCEPT = ["--permission-mode", "acceptEdits"]
BYPASS = ["--permission-mode", "bypassPermissions"]
BLOCKS = {"permissions": {"blockWritesOutsideWorkingDirectories": True}}


def judged(env, project, flags, **kw):
    return shell_send.answer("claude", cwd=project, env=env, command=BARE, flags=flags,
                             platform="linux", **kw)


@pytest.fixture
def scratch(env) -> Path:
    return Path(env["MOXI_LAUNCHER_SCRATCH"])


@pytest.mark.parametrize("words, sends", [
    (lambda at, other: add_dir(at), True),
    (lambda at, other: add_dir(at.parent), True),
    (lambda at, other: add_dir(other, at), True),
    (lambda at, other: [*add_dir(other), *add_dir(at)], True),
    (lambda at, other: [f"--add-dir={at}"], True),
    (lambda at, other: add_dir(os.path.join(at.parent, "other", "..", at.name)), True),
    (lambda at, other: [], False),
    (lambda at, other: add_dir(other), False),
    (lambda at, other: add_dir(at / "below"), False),
    (lambda at, other: add_dir(f"{at}-more"), False),
    (lambda at, other: ["--", *add_dir(at)], False),
], ids=["itself", "above", "several-values", "repeated", "joined", "unresolved", "none",
        "another", "below", "same-start", "after-the-separator"])
def test_accept_edits_sends_only_with_the_dir_among_its_add_dirs(
        env, project, tmp_path, scratch, words, sends):
    other = tmp_path / "other"
    for files_dir in (other, scratch / "below", Path(f"{scratch}-more")):
        files_dir.mkdir()
    got = judged(env, project, [*ACCEPT, *words(scratch, other)])
    assert got.sends is sends and got.lacks_only_dir is not sends
    if not sends:
        assert got.why == f"it can't write a message file in {scratch} unasked"


def test_an_add_dir_is_read_from_the_working_dir_and_through_links(env, project, tmp_path,
                                                                      scratch):
    assert judged(env, project, [*ACCEPT, *add_dir(os.path.join("..", "scratch"))]).sends
    try:
        os.symlink(scratch, tmp_path / "link", target_is_directory=True)
    except OSError:
        pytest.skip("this account can't make links")
    assert judged(env, project, [*ACCEPT, *add_dir(tmp_path / "link")]).sends


def test_an_add_dirs_case_goes_by_the_disks_own_rule(env, project, scratch):
    shouted = scratch.with_name(scratch.name.upper())
    assert judged(env, project, [*ACCEPT, *add_dir(shouted)]).sends is shouted.exists()


def test_a_scratch_dir_of_another_launch_is_judged_by_this_ones_add_dirs(env, project,
                                                                            tmp_path):
    own = tmp_path / "own"
    own.mkdir()
    assert not judged(env, project, [*ACCEPT, *add_dir(own)]).sends


def test_without_the_launchers_dir_comms_own_is_the_place(env, home, project):
    from moxi_comms import message_dir

    del env["MOXI_LAUNCHER_SCRATCH"]
    env["MOXI_HOME"] = str(home / "moxi")
    own = message_dir.own_dir(env)
    got = judged(env, project, ACCEPT)
    assert got.sends is False and str(own) in got.why and got.lacks_only_dir
    assert not own.exists(), "asking makes nothing"
    assert judged(env, project, [*ACCEPT, *add_dir(home)]).sends, "it would lie under it"
    assert not judged(env, project, [*ACCEPT, *add_dir(own)]).sends, \
        "Claude Code passes over a folder that isn't there"
    assert judged(env, project, BYPASS).sends


def test_another_sessions_stamp_changes_nothing(env, project, scratch):
    env["MOXI_COMMS_MESSAGE_FILE_DIR"] = "cwd"
    assert judged(env, project, ACCEPT).sends is False
    assert judged(env, project, [*ACCEPT, *add_dir(scratch)]).sends


def test_with_no_dir_at_all_the_working_dir_is_judged(env, project, monkeypatch):
    from moxi_comms import message_dir

    monkeypatch.setattr(message_dir, "unstamped_dir", lambda env, *, cwd=None: None)
    assert judged(env, project, ACCEPT).sends
    assert shell_send.answer("opencode", cwd=project, env=env, command=BARE).sends


def test_only_a_launch_that_lacks_nothing_else_says_so(env, project):
    for flags in ([], [*ACCEPT, "--disallowedTools", "Bash"], [*ACCEPT, "--tools", "Read"]):
        got = judged(env, project, flags)
        assert got.needs_tools and not got.lacks_only_dir
    assert not shell_send.answer("claude", cwd=project, env=env, command=SPACED,
                                 flags=ACCEPT, platform="linux").lacks_only_dir


@pytest.mark.parametrize("where", ["user", "project", "launch"])
def test_a_setting_that_keeps_the_file_tools_inside_binds_bypass_too(env, home, project,
                                                                    scratch, where):
    flags = list(BYPASS)
    if where == "launch":
        flags += ["--settings", json.dumps(BLOCKS)]
    else:
        write_json((home if where == "user" else project) / ".claude" / "settings.json",
                   BLOCKS)
    assert judged(env, project, flags).sends is False
    assert judged(env, project, [*flags, *add_dir(scratch)]).sends


def test_that_setting_switched_off_binds_nothing(env, home, project):
    write_json(home / ".claude" / "settings.json",
               {"permissions": {"blockWritesOutsideWorkingDirectories": False}})
    assert judged(env, project, BYPASS).sends


def test_a_dir_a_launch_will_have_needs_not_be_there(env, project, tmp_path):
    later = tmp_path / "later"
    assert judged(env, project, [*ACCEPT, *add_dir(later)], files_dir=later).sends
    assert not judged(env, project, [*ACCEPT, *add_dir(later)]).sends
    assert not judged(env, project, ACCEPT, files_dir=later).sends


@pytest.mark.parametrize("roots, sends", [
    (lambda at: [str(at)], True), (lambda at: [str(at.parent)], True),
    (lambda at: ["/nowhere", str(at)], True), (lambda at: [], False),
    (lambda at: [str(at / "below")], False), (lambda at: "no list", False),
], ids=["itself", "above", "second", "none", "below", "no-list"])
def test_workspace_write_sends_only_with_the_dir_among_its_roots(env, project, scratch,
                                                                    roots, sends):
    (scratch / "below").mkdir()
    options = {"sandbox": "workspace-write", "config": {"sandbox_workspace_write": {
        "network_access": True, "writable_roots": roots(scratch)}}}
    got = shell_send.answer("codex", cwd=project, env=env, command=BARE, options=options,
                            platform="linux")
    assert got.sends is sends
    assert shell_send.answer("codex", cwd=project, env=env, command=BARE,
                             options=full_access()).sends


@pytest.mark.parametrize("matches", [False, True], ids=["redirected", "launchers-stamp"])
def test_codex_reach_accounts_for_the_scratch_path_in_the_tool_shell(
        env, project, scratch, tmp_path, matches):
    from moxi_comms import message_dir
    from moxi_comms.adapters import codex_wrapper

    other_dir = tmp_path / "other"
    other_dir.mkdir()
    shell_dir = scratch if matches else other_dir
    _flag, stamp = codex_wrapper.option(
        ["shell_environment_policy", "set", "MOXI_LAUNCHER_SCRATCH"], str(shell_dir))
    _flag, roots = codex_wrapper.option(
        ["sandbox_workspace_write", "writable_roots"], [str(scratch)])
    options = codex_wrapper.preview_options(
        "workspace-write", ["sandbox_workspace_write.network_access=true", roots, stamp],
        served=True)
    shell_env = {**env, **options["config"]["shell_environment_policy"]["set"]}
    assert message_dir.message_file_dir(shell_env) == shell_dir
    got = shell_send.answer("codex", cwd=project, env=env, command=BARE, options=options,
                            platform="linux")
    assert got.sends is (True if matches else None)
    if not matches:
        assert "MOXI_LAUNCHER_SCRATCH" in got.why


def outside(env, project, rules=None, **more):
    """OpenCode's answer with `rules` as the launch's `external_directory`."""
    permission = {} if rules is None else {"external_directory": rules}
    return shell_send.answer("opencode", cwd=project, env=env, command=BARE,
                             options={"permission": {**permission, **more}})


def test_opencode_sends_only_where_a_rule_allows_the_dir(env, project, scratch, tmp_path):
    at = scratch.as_posix()
    assert outside(env, project).sends is False, "it asks by itself"
    assert outside(env, project, "allow").sends
    assert outside(env, project, "ask").sends is False
    for pattern in (f"{at}/*", f"{at}/**", f"{at}*", "*", f"{tmp_path.as_posix()}/*",
                    f"{scratch}{os.sep}*"):
        assert outside(env, project, {pattern: "allow"}).sends, pattern
    for pattern in (at, f"{at}/one.json", f"{at}/below/*", f"{at}-more/*"):
        assert outside(env, project, {pattern: "allow"}).sends is False, pattern


def test_opencodes_last_rule_that_fits_decides(env, project, scratch):
    at = f"{scratch.as_posix()}/*"
    assert outside(env, project, {"*": "ask", at: "allow"}).sends
    assert outside(env, project, {at: "allow", "*": "ask"}).sends is False
    assert outside(env, project, {at: "allow", "/elsewhere/*": "deny"}).sends
    assert outside(env, project, {"*": "allow", at: "deny"}).sends is False


def test_opencodes_rule_for_every_tool_covers_a_file_outside(env, project, scratch):
    at = f"{scratch.as_posix()}/*"
    assert outside(env, project, **{"*": "allow"}).sends
    assert shell_send.answer("opencode", cwd=project, env=env, command=BARE,
                             options={"permission": "allow"}).sends
    # Before the named tool either way of ordering agrees; after it the two differ.
    first = {"permission": {"*": "allow", "external_directory": {at: "ask"}}}
    after = {"permission": {"external_directory": {at: "ask"}, "*": "allow"}}
    assert shell_send.answer("opencode", cwd=project, env=env, command=BARE,
                             options=first).sends is False
    assert shell_send.answer("opencode", cwd=project, env=env, command=BARE,
                             options=after).sends is None


def test_opencodes_agent_has_the_last_word(env, project, scratch):
    at = f"{scratch.as_posix()}/*"

    def run(everyone, own, agent="build"):
        return shell_send.answer("opencode", cwd=project, env=env, command=BARE, options={
            "permission": {"external_directory": everyone},
            "agent": {agent: {"permission": {"external_directory": own}}}}).sends

    assert run("ask", {at: "allow"}) and run("allow", {"/elsewhere/*": "ask"})
    assert run("allow", {at: "ask"}) is False
    assert run("allow", {at: "ask"}, agent="other"), "another agent's rules don't count"


def test_opencodes_rules_from_two_files_count_only_where_all_allow(env, home, project,
                                                                  scratch):
    at = f"{scratch.as_posix()}/*"
    opencode_file(home, {"permission": {"external_directory": {at: "allow"}}})
    assert outside(env, project).sends
    assert outside(env, project, "allow").sends
    for other in ({"/elsewhere/*": "allow"}, {"*": "ask"}, "ask"):
        assert outside(env, project, other).sends is None, other


def test_opencodes_home_in_a_pattern(env, project):
    del env["MOXI_LAUNCHER_SCRATCH"]
    env["MOXI_HOME"] = str(Path(env["HOME"]) / "moxi")
    for start in ("~", "$HOME"):
        assert outside(env, project, {f"{start}/*": "allow"}).sends, start
        assert outside(env, project, {f"{start}/elsewhere/*": "allow"}).sends is False, start


@pytest.mark.parametrize("text, pattern, platform, fits", [
    ("C:/Users/A/s/*", "c:\\users\\a\\*", "win32", True),
    ("/a/s/*", "/A/s/*", "linux", False), ("/a/s/*", "/?/s/*", "linux", True),
    ("/a.b/*", "/a?b/*", "linux", True), ("/axb/*", "/a.b/*", "linux", False),
    ("/a/b/c/*", "/a/*", "linux", True), ("moxi", "moxi *", "linux", True),
])
def test_opencodes_wildcards(text, pattern, platform, fits):
    assert shell_send._opencode_fits(text, pattern, platform) is fits


@pytest.mark.usefixtures("pi_shell_available")
def test_pi_writes_in_either_dir(env, project):
    assert pi(env, project).sends
    del env["MOXI_LAUNCHER_SCRATCH"]
    assert pi(env, project).sends
