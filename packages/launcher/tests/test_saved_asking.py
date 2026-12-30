"""`saved_asking`: what each harness's own settings files hold about asking, the
person's, the administrator's and a project's, read and never judged."""

from __future__ import annotations

import json
import os
import subprocess
import sys
from pathlib import Path

import pytest

from moxi import modules
from moxi import paths as core_paths

# keep-sorted start
from moxi_launcher import api
from moxi_launcher import doctor
from moxi_launcher import module
from moxi_launcher import saved_asking
from moxi_launcher.compose import claude_sandbox
# keep-sorted end

from moxi_launcher.saved_asking import SavedFile, SavedRule, SavedUnread, SavedValue

#: The systems where a harness's place isn't confirmed, which `every_place_confirmed`
#: empties.
UNCONFIRMED = saved_asking.UNCONFIRMED
#: The registry's own reader, which the `registry` fixture stands in for.
REGISTRY_TEXT = saved_asking._registry_text


@pytest.fixture
def home(tmp_path) -> Path:
    found = tmp_path / "home"    # the test fence's home
    found.mkdir(exist_ok=True)
    return found


@pytest.fixture
def env(home) -> dict[str, str]:
    return {"HOME": str(home), "USERPROFILE": str(home), "MOXI_HOME": str(home / "moxi")}


@pytest.fixture(autouse=True)
def managed(tmp_path, monkeypatch) -> dict[str, Path]:
    """The administrator's folders of Claude Code, Codex and OpenCode, in the test's
    folder."""
    claude = tmp_path / "claude-managed"
    monkeypatch.setattr(claude_sandbox, "MANAGED_DIRS",
                        {system: str(claude) for system in claude_sandbox.MANAGED_DIRS})
    monkeypatch.setattr(claude_sandbox, "MANAGED_PREFERENCES",
                        str(tmp_path / "claude-preferences"))
    opencode = tmp_path / "opencode-managed"
    dirs = saved_asking._opencode_dirs
    monkeypatch.setattr(saved_asking, "_opencode_dirs",
                        lambda env: {**dirs(env), "managed": opencode})
    codex = tmp_path / "codex-managed"
    monkeypatch.setattr(saved_asking, "_codex_managed", lambda env: codex)
    return {"claude": claude, "codex": codex, "opencode": opencode}


@pytest.fixture(autouse=True)
def every_place_confirmed(monkeypatch):
    """Muse's file is read on macOS too, so that its cases hold wherever they run."""
    monkeypatch.setattr(saved_asking, "UNCONFIRMED", {})


@pytest.fixture(autouse=True)
def registry(monkeypatch) -> dict[str, str]:
    """The registry's policy values, by place: none until a test adds one."""
    held: dict[str, str] = {}

    def text(place: str) -> str:
        if place not in held:
            raise FileNotFoundError(place)
        return held[place]

    monkeypatch.setattr(saved_asking, "_registry_text", text)
    return held


def write(path: Path, text: str | bytes) -> Path:
    path.parent.mkdir(parents=True, exist_ok=True)
    if isinstance(text, bytes):
        path.write_bytes(text)
    else:
        path.write_text(text, encoding="utf-8")
    return path


def mode(value: object) -> str:
    return json.dumps({"permissions": {"defaultMode": value}})


def repo(tmp_path: Path, name: str = "repo") -> Path:
    top = tmp_path / name
    (top / ".git").mkdir(parents=True)
    return top


def trust(home: Path, project_dir: Path, level: str = "trusted", extra: str = "") -> Path:
    key = json.dumps(str(project_dir.resolve()))
    return write(home / ".codex" / "config.toml",
                 f'{extra}\n[projects.{key}]\ntrust_level = "{level}"\n')


def shown(reading) -> list[tuple[str, str, object]]:
    return [(value.file, value.key, value.value) for value in reading.values]


# -- Claude Code ------------------------------------------------------------------------

def test_claude_gives_each_mode_in_its_order_of_weight(tmp_path, home, env, managed):
    project = repo(tmp_path)
    user = write(home / ".claude" / "settings.json", mode("plan"))
    shared = write(project / ".claude" / "settings.json", mode("acceptEdits"))
    local = write(project / ".claude" / "settings.local.json", mode("auto"))
    admin = write(managed["claude"] / "managed-settings.json", mode("default"))
    reading = saved_asking.saved_asking("claude", project, env)
    assert reading.known and reading.harness == "claude"
    assert [(v.kind, v.file, v.source, v.key, v.value) for v in reading.values] == [
        ("mode", str(admin), "managed", "permissions.defaultMode", "default"),
        ("mode", str(local), "local", "permissions.defaultMode", "auto"),
        ("mode", str(shared), "project", "permissions.defaultMode", "acceptEdits"),
        ("mode", str(user), "user", "permissions.defaultMode", "plan")]
    assert reading.unread == ()
    assert [(f.file, f.source, f.is_there) for f in reading.files][-3:] == [
        (str(local), "local", True), (str(shared), "project", True), (str(user), "user", True)]


def test_a_claude_drop_in_weighs_over_the_managed_file(home, env, managed):
    base = write(managed["claude"] / "managed-settings.json", mode("plan"))
    first = write(managed["claude"] / "managed-settings.d" / "10-a.json", mode("default"))
    later = write(managed["claude"] / "managed-settings.d" / "20-b.json", mode("auto"))
    write(managed["claude"] / "managed-settings.d" / "notes.txt", "not read")
    reading = saved_asking.saved_asking("claude", None, env)
    assert [v.file for v in reading.values] == [str(later), str(first), str(base)]
    assert {v.source for v in reading.values} == {"managed"}


def test_claude_rules_from_two_files_stand_together(tmp_path, home, env):
    project = repo(tmp_path)
    user = write(home / ".claude" / "settings.json", json.dumps({"permissions": {
        "ask": ["Bash(moxi comms:*)"], "allow": ["Read", "mcp__notes__read(x"]}}))
    shared = write(project / ".claude" / "settings.json", json.dumps({"permissions": {
        "deny": ["WebFetch(domain:example.com)"], "ask": ["Edit"]}}))
    reading = saved_asking.saved_asking("claude", project, env)
    assert reading.rules == (
        SavedRule("ask", "Edit", None, str(shared), "project", "permissions.ask"),
        SavedRule("deny", "WebFetch", "domain:example.com", str(shared), "project",
                  "permissions.deny"),
        SavedRule("ask", "Bash", "moxi comms:*", str(user), "user", "permissions.ask"),
        SavedRule("allow", "Read", None, str(user), "user", "permissions.allow"),
        SavedRule("allow", "mcp__notes__read(x", None, str(user), "user",
                  "permissions.allow"))


def test_claude_sandbox_switched_on_in_the_project_is_there(tmp_path, env):
    project = repo(tmp_path)
    shared = write(project / ".claude" / "settings.json", '{"sandbox": {"enabled": true}}')
    reading = saved_asking.saved_asking("claude", project, env)
    assert reading.values == (
        SavedValue("sandbox", str(shared), "project", "sandbox.enabled", value=True),)


def test_a_claude_managed_dir_that_cant_be_listed_is_said(home, env, managed):
    drop_ins = write(managed["claude"] / "managed-settings.d", "a file, not a folder")
    user = write(home / ".claude" / "settings.json", mode("plan"))
    reading = saved_asking.saved_asking("claude", None, env)
    assert [(u.file, u.key) for u in reading.unread] == [(str(drop_ins), None)]
    assert reading.unread[0].reason.startswith(saved_asking.UNREADABLE)
    assert shown(reading) == [(str(user), "permissions.defaultMode", "plan")]


def test_claudes_registry_policies_stand_around_the_managed_files(
        monkeypatch, home, env, managed, registry):
    monkeypatch.setattr(saved_asking.sys, "platform", "win32")
    machine = saved_asking.CLAUDE_MACHINE_POLICY
    account = saved_asking.CLAUDE_ACCOUNT_POLICY
    registry.update({machine: mode("plan"), account: mode("auto")})
    file = write(managed["claude"] / "managed-settings.json", mode("default"))
    user = write(home / ".claude" / "settings.json", mode("acceptEdits"))
    reading = saved_asking.saved_asking("claude", None, env)
    assert [(v.file, v.source, v.value) for v in reading.values] == [
        (machine, "managed", "plan"), (str(file), "managed", "default"),
        (account, "managed", "auto"), (str(user), "user", "acceptEdits")]
    registry[machine] = "{ not JSON"
    del registry[account]
    reading = saved_asking.saved_asking("claude", None, env)
    assert [u.file for u in reading.unread] == [machine]
    assert reading.unread[0].reason.startswith(saved_asking.UNPARSED)
    assert (account, False) in [(f.file, f.is_there) for f in reading.files]


def test_the_registry_is_looked_at_on_windows_alone(monkeypatch, env, registry):
    monkeypatch.setattr(saved_asking.sys, "platform", "linux")
    registry[saved_asking.CLAUDE_MACHINE_POLICY] = mode("plan")
    assert saved_asking.saved_asking("claude", None, env).values == ()


@pytest.mark.skipif(sys.platform != "win32", reason="reads Windows' registry")
def test_a_registry_value_is_read_as_its_text():
    version = "HKLM\\SOFTWARE\\Microsoft\\Windows NT\\CurrentVersion\\"
    assert REGISTRY_TEXT(version + "ProductName").startswith("Windows")
    with pytest.raises(FileNotFoundError):
        REGISTRY_TEXT(version + "moxi-names-no-such-value")
    with pytest.raises(ValueError):
        REGISTRY_TEXT(version + "InstallDate")    # a number


# -- Codex ------------------------------------------------------------------------------

def test_a_trusted_codex_project_comes_before_the_user(tmp_path, home, env):
    project = repo(tmp_path)
    user = trust(home, project, extra='sandbox_mode = "read-only"\napproval_policy = "never"')
    own = write(project / ".codex" / "config.toml",
                'sandbox_mode = "danger-full-access"\napproval_policy = "on-request"\n'
                '[sandbox_workspace_write]\nnetwork_access = true\n')
    reading = saved_asking.saved_asking("codex", project, env)
    assert [(v.kind, v.file, v.source, v.key, v.value) for v in reading.values] == [
        ("sandbox", str(own), "project", "sandbox_mode", "danger-full-access"),
        ("sandbox", str(user), "user", "sandbox_mode", "read-only"),
        ("network", str(own), "project", "sandbox_workspace_write.network_access", True),
        ("approval", str(own), "project", "approval_policy", "on-request"),
        ("approval", str(user), "user", "approval_policy", "never")]
    assert [(f.file, f.source) for f in reading.files if not f.rules_only] == [
        (str(own), "project"), (str(user), "user")]


@pytest.mark.parametrize("level", ["untrusted", None])
def test_an_untrusted_codex_project_is_not_read(tmp_path, home, env, level):
    project = repo(tmp_path)
    if level is None:
        user = write(home / ".codex" / "config.toml", 'sandbox_mode = "read-only"\n')
    else:
        user = trust(home, project, level, extra='sandbox_mode = "read-only"')
    write(project / ".codex" / "config.toml", 'sandbox_mode = "danger-full-access"\n')
    write(project / "sub" / ".codex" / "config.toml", "not = = toml")
    reading = saved_asking.saved_asking("codex", project / "sub", env)
    assert shown(reading) == [(str(user), "sandbox_mode", "read-only")]
    assert [f.file for f in reading.files if not f.rules_only] == [str(user)]
    assert reading.unread == ()


def test_a_codex_profile_comes_before_the_files_own(home, env):
    user = write(home / ".codex" / "config.toml",
                 'profile = "wide"\nsandbox_mode = "read-only"\n'
                 'approvals_reviewer = "user"\n'
                 '[profiles.wide]\nsandbox_mode = "danger-full-access"\n'
                 '[profiles.wide.sandbox_workspace_write]\nnetwork_access = true\n'
                 '[profiles.other]\nsandbox_mode = "workspace-write"\n')
    reading = saved_asking.saved_asking("codex", None, env)
    assert [(v.kind, v.key, v.value) for v in reading.values] == [
        ("sandbox", "profiles.wide.sandbox_mode", "danger-full-access"),
        ("network", "profiles.wide.sandbox_workspace_write.network_access", True),
        ("sandbox", "sandbox_mode", "read-only"),
        ("reviewer", "approvals_reviewer", "user")]
    assert {v.file for v in reading.values} == {str(user)}


def test_codex_default_permissions_comes_before_sandbox_mode(home, env):
    write(home / ".codex" / "config.toml",
          'sandbox_mode = "read-only"\ndefault_permissions = ":workspace"\n')
    reading = saved_asking.saved_asking("codex", None, env)
    assert [v.key for v in reading.values] == ["default_permissions", "sandbox_mode"]
    assert {v.kind for v in reading.values} == {"sandbox"}


def test_codex_reads_from_the_repository_top_down_to_a_subfolder(tmp_path, home, env):
    project = repo(tmp_path)
    trust(home, project)
    top = write(project / ".codex" / "config.toml", 'sandbox_mode = "read-only"\n')
    middle = project / "a" / ".codex" / "config.toml"
    near = write(project / "a" / "b" / ".codex" / "config.toml",
                 'sandbox_mode = "workspace-write"\n')
    reading = saved_asking.saved_asking("codex", project / "a" / "b", env)
    assert shown(reading) == [(str(near), "sandbox_mode", "workspace-write"),
                              (str(top), "sandbox_mode", "read-only")]
    assert (str(middle), False) in [(f.file, f.is_there) for f in reading.files]
    outside = write(tmp_path / ".codex" / "config.toml", 'sandbox_mode = "x"\n')
    assert str(outside) not in [f.file for f in reading.files]


def test_codex_reads_a_git_worktree_of_a_trusted_repository(tmp_path, home, env):
    main = repo(tmp_path, "main")
    git_dir = main / ".git" / "worktrees" / "wt"
    git_dir.mkdir(parents=True)
    tree = tmp_path / "wt"
    write(tree / ".git", f"gitdir: {git_dir}\n")
    trust(home, main)
    own = write(tree / ".codex" / "config.toml", 'approvals_reviewer = "auto_review"\n')
    write(main / ".codex" / "config.toml", 'sandbox_mode = "danger-full-access"\n')
    reading = saved_asking.saved_asking("codex", tree / "src", env)
    assert shown(reading) == [(str(own), "approvals_reviewer", "auto_review")]
    assert reading.values[0].kind == "reviewer"


def test_codex_command_rules_from_every_place_stand_together(tmp_path, home, env, managed):
    project = repo(tmp_path)
    user_config = trust(home, project)
    required = write(managed["codex"] / "requirements.toml",
                     '[rules]\nprefix_rules = [{pattern = [{token = "moxi"}, '
                     '{any_of = ["comms", "cache"]}], decision = "prompt-user"}]\n')
    own = write(project / ".codex" / "rules" / "team.rules",
                'prefix_rule(pattern=["moxi", "comms"], decision="forbidden",\n'
                '            justification="not here", match=["moxi comms send x"])\n')
    first = write(home / ".codex" / "rules" / "a.rules",
                  '# kept by Codex\nprefix_rule(pattern=["git", ["log", "diff"]])\n'
                  'network_rule(host="example.com", protocol="https", decision="deny")\n'
                  'host_executable(name="git", paths=["/usr/bin/git"])\n')
    second = write(home / ".codex" / "rules" / "b.rules",
                   'prefix_rule(["rm"], "prompt")\n')
    write(home / ".codex" / "rules" / "notes.txt", "not read")
    admin = write(managed["codex"] / "rules" / "x.rules",
                  'prefix_rule(pattern=["moxi"], decision="prompt")')
    reading = saved_asking.saved_asking("codex", project, env)
    rule = (lambda action, pattern, file, source, key="prefix_rule":
            SavedRule(action, "shell", pattern, str(file), source, key))
    assert reading.rules == (
        rule("ask", '["moxi", ["comms", "cache"]]', required, "managed",
             "rules.prefix_rules"),
        rule("deny", '["moxi", "comms"]', own, "project"),
        rule("allow", '["git", ["log", "diff"]]', first, "user"),
        rule("ask", '["rm"]', second, "user"),
        rule("ask", '["moxi"]', admin, "managed"))
    assert reading.unread == () and reading.values == ()
    assert [f.file for f in reading.files if not f.rules_only] == [
        str(project / ".codex" / "config.toml"), str(user_config)]


def test_an_untrusted_codex_projects_rules_are_not_read(tmp_path, home, env):
    project = repo(tmp_path)
    trust(home, project, "untrusted")
    own = write(project / ".codex" / "rules" / "team.rules",
                'prefix_rule(pattern=["moxi"], decision="forbidden")')
    reading = saved_asking.saved_asking("codex", project, env)
    assert reading.rules == () and str(own) not in [f.file for f in reading.files]


def test_a_codex_rule_file_with_more_than_plain_rules_is_said_and_never_run(home, env):
    mark = home / "made"
    file = write(home / ".codex" / "rules" / "a.rules",
                 'NAME = "moxi"\nprefix_rule(pattern=[NAME], decision="forbidden")\n'
                 'prefix_rule(pattern=["ls"], decision="allow")\n'
                 f'open({json.dumps(str(mark))}, "w")\n')
    reading = saved_asking.saved_asking("codex", None, env)
    assert [(r.action, r.pattern) for r in reading.rules] == [("allow", '["ls"]')]
    assert [(u.file, u.key) for u in reading.unread] == [(str(file), "")]
    assert reading.unread[0].reason.endswith("on line 1, 2, 4")
    assert not mark.exists()


@pytest.mark.parametrize("text", [
    "prefix_rule(pattern=[)", 'prefix_rule(pattern=[], decision="prompt")',
    'prefix_rule(pattern=["a", 3])', 'prefix_rule(pattern=["a"], decision="maybe")',
    'prefix_rule(decision="prompt")', "for x in [1]:\n    prefix_rule(pattern=['a'])"])
def test_a_codex_rule_that_cant_be_read_is_said(home, env, text):
    file = write(home / ".codex" / "rules" / "a.rules", text)
    good = write(home / ".codex" / "rules" / "b.rules", 'prefix_rule(pattern=["ls"])')
    reading = saved_asking.saved_asking("codex", None, env)
    assert [r.file for r in reading.rules] == [str(good)]
    assert {u.file for u in reading.unread} == {str(file)}


@pytest.mark.parametrize(("text", "key"), [
    ("not = = toml", None), ("rules = 3\n", "rules"),
    ("[rules]\nprefix_rules = 3\n", "rules.prefix_rules"),
    ('[rules]\nprefix_rules = [{pattern = [{token = "a"}]}]\n', "rules.prefix_rules")])
def test_codex_requirements_that_cant_be_read_are_said(env, managed, text, key):
    file = write(managed["codex"] / "requirements.toml", text)
    reading = saved_asking.saved_asking("codex", None, env)
    assert reading.rules == ()
    assert [(u.file, u.key) for u in reading.unread] == [(str(file), key)]


def test_a_codex_rules_dir_that_cant_be_listed_is_said(home, env):
    in_place = write(home / ".codex" / "rules", "a file, not a folder")
    reading = saved_asking.saved_asking("codex", None, env)
    assert [(u.file, u.key) for u in reading.unread] == [(str(in_place), None)]


def test_codex_rules_change_no_doctor_row(home, env, managed):
    write(home / ".codex" / "config.toml", 'model = "m"\n')
    saved = {s.harness: s for s in doctor.SAVED}["codex"]
    before = doctor.asking_row(saved, env=env, system="linux")
    write(home / ".codex" / "rules" / "a.rules", "prefix_rule(pattern=[)")
    write(managed["codex"] / "requirements.toml", "not = = toml")
    assert doctor.asking_row(saved, env=env, system="linux") == before


# -- OpenCode ---------------------------------------------------------------------------

def test_opencode_rules_in_each_form(home, env):
    file = write(home / ".config" / "opencode" / "opencode.jsonc", """{
      // the person's own
      "permission": {"edit": "ask", "bash": {"git *": "allow", "*": "ask",},},
      "agent": {"plan": {"permission": "deny", "tools": {"write": false}},},
      /* the older form */
      "tools": {"bash": false, "read": true},
    }""")
    reading = saved_asking.saved_asking("opencode", None, env)
    rule = (lambda action, tool, pattern, key, agent=None:
            SavedRule(action, tool, pattern, str(file), "user", key, agent))
    assert reading.rules == (
        rule("ask", "edit", None, "permission.edit"),
        rule("allow", "bash", "git *", "permission.bash"),
        rule("ask", "bash", "*", "permission.bash"),
        rule("deny", "bash", None, "tools.bash"),
        rule("deny", "*", None, "agent.plan.permission", "plan"),
        rule("deny", "write", None, "agent.plan.tools.write", "plan"))
    assert reading.values == (SavedValue(
        "mode", str(file), "user", "permission",
        {"edit": "ask", "bash": {"git *": "allow", "*": "ask"}}),)


def test_an_opencode_word_is_one_rule_for_every_tool(home, env):
    file = write(home / ".config" / "opencode" / "opencode.json", '{"permission": "allow"}')
    reading = saved_asking.saved_asking("opencode", None, env)
    assert reading.rules == (SavedRule("allow", "*", None, str(file), "user", "permission"),)
    assert shown(reading) == [(str(file), "permission", "allow")]


def test_opencode_reads_the_project_above_cwd_and_its_opencode_dir(
        tmp_path, home, env, managed):
    project = repo(tmp_path)
    above = write(project / "opencode.json", '{"permission": {"bash": "deny"}}')
    own_dir_file = write(project / "app" / ".opencode" / "opencode.jsonc",
                   '{"permission": {"bash": "allow"},}')
    user = write(home / ".config" / "opencode" / "opencode.json", '{"permission": "ask"}')
    named = write(tmp_path / "named.json", '{"permission": "deny"}')
    admin = write(managed["opencode"] / "opencode.json", '{"permission": {"edit": "ask"}}')
    reading = saved_asking.saved_asking("opencode", project / "app",
                                        {**env, "OPENCODE_CONFIG": str(named)})
    assert [(v.file, v.source) for v in reading.values] == [
        (str(admin), "managed"), (str(own_dir_file), "project"), (str(above), "project"),
        (str(named), "named"), (str(user), "user")]
    assert [(r.tool, r.action, r.file) for r in reading.rules] == [
        ("edit", "ask", str(admin)), ("bash", "allow", str(own_dir_file)),
        ("bash", "deny", str(above)), ("*", "deny", str(named)), ("*", "ask", str(user))]
    assert str(tmp_path / "opencode.json") not in [f.file for f in reading.files]


def test_opencode_files_weigh_as_opencode_merges_them(tmp_path, home, env, managed):
    project = repo(tmp_path)
    own_dir = tmp_path / "own"
    named = tmp_path / "named.json"
    user_dir = home / ".config" / "opencode"
    places = [managed["opencode"] / "opencode.jsonc", managed["opencode"] / "opencode.json",
              own_dir / "opencode.jsonc", own_dir / "opencode.json",
              home / ".opencode" / "opencode.jsonc", home / ".opencode" / "opencode.json",
              project / ".opencode" / "opencode.jsonc",
              project / ".opencode" / "opencode.json",
              project / "app" / ".opencode" / "opencode.jsonc",
              project / "app" / ".opencode" / "opencode.json",
              project / "app" / "opencode.jsonc", project / "app" / "opencode.json",
              project / "opencode.jsonc", project / "opencode.json", named,
              user_dir / "opencode.jsonc", user_dir / "opencode.json",
              user_dir / "config.json"]
    for index, place in enumerate(places):
        write(place, json.dumps({"default_agent": f"a{index}"}))
    reading = saved_asking.saved_asking("opencode", project / "app", {
        **env, "OPENCODE_CONFIG": str(named), "OPENCODE_CONFIG_DIR": str(own_dir)})
    assert [(v.kind, v.key, v.value, v.file) for v in reading.values] == [
        ("agent", "default_agent", f"a{index}", str(place))
        for index, place in enumerate(places)]


def test_an_opencode_agent_in_the_older_form_gives_its_rules(home, env):
    file = write(home / ".config" / "opencode" / "opencode.json",
                 '{"mode": {"review": {"tools": {"bash": false}, "permission": "ask"}}}')
    reading = saved_asking.saved_asking("opencode", None, env)
    assert reading.rules == (
        SavedRule("ask", "*", None, str(file), "user", "mode.review.permission", "review"),
        SavedRule("deny", "bash", None, str(file), "user", "mode.review.tools.bash",
                  "review"))


# -- what can't be read -----------------------------------------------------------------

BROKEN = {"claude": (".claude/settings.json", "{ not json"),
          "codex": (".codex/config.toml", "not = = toml"),
          "grok": (".grok/config.toml", "[ui"),
          "muse": (".config/muse/settings.json", "{ not json"),
          "opencode": (".config/opencode/opencode.json", '{"permission": "allow" /* open')}


def good_files(tmp_path: Path, home: Path, harness: str) -> tuple[Path | None, list[str]]:
    """A project and good files beside the broken one; the files whose values stand."""
    project = repo(tmp_path)
    if harness == "claude":
        return project, [str(write(project / ".claude" / "settings.json", mode("plan"))),
                         str(write(project / ".claude" / "settings.local.json",
                                   mode("auto")))]
    if harness == "codex":
        user = trust(home, project, extra='sandbox_mode = "read-only"')
        return project, [str(user), str(write(project / ".codex" / "config.toml",
                                              'approval_policy = "never"\n'))]
    if harness == "grok":
        return None, [str(write(home / ".claude" / "settings.json", mode("auto")))]
    if harness == "muse":
        return None, []
    return project, [str(write(home / ".config" / "opencode" / "opencode.jsonc",
                               '{"permission": "ask"}')),
                     str(write(project / "opencode.json", '{"permission": "deny"}'))]


@pytest.mark.parametrize("harness", sorted(BROKEN))
def test_one_broken_file_among_good_ones_is_said_and_the_rest_read(
        tmp_path, home, env, harness):
    project, good = good_files(tmp_path, home, harness)
    if harness == "codex":    # the person's file holds the trust, so the project's breaks
        assert project is not None
        project = project / "sub"
        broken = write(project / ".codex" / "config.toml", BROKEN[harness][1])
    else:
        broken = write(home / BROKEN[harness][0], BROKEN[harness][1])
    reading = saved_asking.saved_asking(harness, project, env)
    assert [(u.file, u.key) for u in reading.unread] == [(str(broken), None)]
    assert reading.unread[0].reason.startswith(saved_asking.UNPARSED)
    assert {v.file for v in reading.values} == set(good)
    assert (str(broken), True) in [(f.file, f.is_there) for f in reading.files]


@pytest.mark.parametrize("harness", sorted(BROKEN))
def test_a_file_with_a_byte_order_mark_reads_well(home, env, harness):
    place = BROKEN[harness][0]
    text = {"claude": mode("auto"), "codex": 'sandbox_mode = "read-only"\n',
            "grok": '[ui]\npermission_mode = "ask"\n',
            "muse": '{"permissions": {"default_profile": ":ask-me"}}',
            "opencode": '{"permission": "ask", // set\n}'}[harness]
    file = write(home / place, "\ufeff" + text)
    reading = saved_asking.saved_asking(harness, None, env)
    assert reading.unread == () and [v.file for v in reading.values] == [str(file)]


@pytest.mark.parametrize("harness", sorted(BROKEN))
def test_a_dir_in_a_files_place_is_said(home, env, harness):
    in_place_dir = home / BROKEN[harness][0]
    in_place_dir.mkdir(parents=True)
    reading = saved_asking.saved_asking(harness, None, env)
    assert [(u.file, u.key) for u in reading.unread] == [(str(in_place_dir), None)]
    assert reading.unread[0].reason.startswith(saved_asking.UNREADABLE)


@pytest.mark.skipif(sys.platform == "win32" or os.geteuid() == 0,
                    reason="file modes don't refuse a read on Windows or to root")
@pytest.mark.parametrize("harness", sorted(BROKEN))
def test_a_file_without_read_rights_is_said(home, env, harness):
    file = write(home / BROKEN[harness][0], "{}")
    file.chmod(0)
    try:
        reading = saved_asking.saved_asking(harness, None, env)
    finally:
        file.chmod(0o600)
    assert [(u.file, u.key) for u in reading.unread] == [(str(file), None)]
    assert reading.unread[0].reason.startswith(saved_asking.UNREADABLE)


@pytest.mark.parametrize(("harness", "text", "where"), [
    ("claude", '{"permissions": "ask"}', "permissions"),
    ("claude", '{"sandbox": [], "permissions": {"ask": "Bash", "deny": [3]}}', "sandbox"),
    ("claude", "[]", ""),
    ("codex", 'profile = "p"\nprofiles = 3\nsandbox_workspace_write = "x"\n', "profiles"),
    ("codex", "profile = 3\n", "profile"),
    ("grok", "ui = 3\n", "ui"),
    ("muse", '{"permissions": ["x"]}', "permissions"),
    ("opencode", '{"permission": {"bash": 3, "edit": {"x": "sometimes"}}, "agent": "x",'
                 ' "tools": []}', "permission.bash"),
    ("opencode", '{"permission": 3}', "permission"),
])
def test_something_else_where_a_table_or_a_word_belongs_is_said(
        home, env, harness, text, where):
    file = write(home / BROKEN[harness][0], text)
    reading = saved_asking.saved_asking(harness, None, env)
    assert where in [u.key for u in reading.unread if u.file == str(file)]
    assert all(u.reason.startswith("holds ") for u in reading.unread)


def test_a_value_of_a_type_the_harness_would_not_take_stands_as_it_is(home, env):
    file = write(home / ".claude" / "settings.json",
                 '{"permissions": {"defaultMode": {"a": 1}}, "sandbox": {"enabled": "yes"}}')
    reading = saved_asking.saved_asking("claude", None, env)
    assert shown(reading) == [(str(file), "permissions.defaultMode", {"a": 1}),
                              (str(file), "sandbox.enabled", "yes")]


@pytest.mark.parametrize("harness", sorted(BROKEN))
def test_no_cwd_a_missing_cwd_and_no_home_give_an_answer(tmp_path, env, harness,
                                                          monkeypatch):
    assert saved_asking.saved_asking(harness, None, env).known
    gone = tmp_path / "not" / "there"
    reading = saved_asking.saved_asking(harness, gone, env)
    assert reading.known and reading.unread == ()
    assert not any(f.is_there for f in reading.files)
    monkeypatch.setattr(core_paths, "_home", lambda env, windows=None: None)
    homeless = saved_asking.saved_asking(harness, gone, {})
    assert homeless.known and homeless.values == () and homeless.unread == ()


def test_muse_on_macos_and_an_unknown_harness_are_not_known(home, env, monkeypatch):
    write(home / ".config" / "muse" / "settings.json",
          '{"permissions": {"default_profile": ":unrestricted"}}')
    assert saved_asking.saved_asking("muse", None, env).values
    assert saved_asking.saved_asking("nobody", home, env) == saved_asking.SavedReading(
        "nobody", known=False)
    monkeypatch.setattr(saved_asking, "UNCONFIRMED", UNCONFIRMED)
    monkeypatch.setattr(saved_asking.sys, "platform", "darwin")
    assert saved_asking.saved_asking("muse", None, env) == saved_asking.SavedReading(
        "muse", known=False)


def test_a_file_named_twice_is_read_once(home, env):
    file = write(home / ".config" / "opencode" / "opencode.json", '{"permission": "ask"}')
    reading = saved_asking.saved_asking("opencode", None, {**env, "OPENCODE_CONFIG": str(file)})
    assert [f.file for f in reading.files].count(str(file)) == 1
    assert len(reading.values) == 1 and reading.values[0].source == "user"


def tree(*tops: Path) -> dict[str, tuple[bytes | None, int, float]]:
    out = {}
    for top in tops:
        for found in sorted(top.rglob("*")):
            stat = found.lstat()
            out[str(found)] = (found.read_bytes() if found.is_file() else None,
                               stat.st_mode, stat.st_mtime)
    return out


@pytest.mark.parametrize("harness", sorted(BROKEN))
def test_reading_changes_nothing_in_the_home_or_the_project(
        tmp_path, home, env, managed, harness):
    project, _ = good_files(tmp_path, home, harness)
    write(home / BROKEN[harness][0], BROKEN[harness][1])
    write(managed["claude"] / "managed-settings.json", mode("plan"))
    write(managed["opencode"] / "opencode.json", '{"permission": "ask"}')
    before = tree(tmp_path)
    saved_asking.saved_asking(harness, project or tmp_path / "repo", env)
    doctor.asking_row({s.harness: s for s in doctor.SAVED}[harness], env=env,
                      system="linux")
    assert tree(tmp_path) == before


# -- the API ----------------------------------------------------------------------------

def test_the_launcher_offers_saved_asking_on_interface_18(env):
    modules.reset()
    try:
        assert 18 in module.INTERFACES
        assert modules.load("launcher", interface=18).api is api
    finally:
        modules.reset()
    for name in ("SavedReading", "SavedRule", "SavedValue", "saved_asking"):
        assert name in api.__all__
    assert api.SavedReading is saved_asking.SavedReading
    assert api.SavedValue is SavedValue and api.SavedRule is SavedRule
    assert api.saved_asking("claude", None, env) == saved_asking.saved_asking(
        "claude", None, env)
    assert isinstance(api.saved_asking("muse", None, env).files[0], SavedFile)
    assert SavedUnread("f", "r").key is None


def test_importing_the_api_does_not_load_the_reading():
    found = subprocess.run(
        [sys.executable, "-c", "import sys, moxi_launcher.api; "
         "print('moxi_launcher.saved_asking' in sys.modules, "
         "'moxi_launcher.compose.claude_sandbox' in sys.modules)"],
        capture_output=True, text=True, timeout=60, check=True)
    assert found.stdout.split() == ["False", "False"]
