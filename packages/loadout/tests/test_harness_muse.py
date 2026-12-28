"""Muse's own files and the copies it reads from other harnesses."""

from __future__ import annotations

import json

import loadout_kit as kit
import pytest

from moxi import paths

from moxi_loadout import borrowed, globalfile, harness, install
from moxi_loadout.planner import Scope


@pytest.fixture
def loadout(loadout_dir):
    kit.configure(loadout_dir)
    kit.skill(loadout_dir / "skills", "review")
    kit.skill(loadout_dir / "skills", "deploy")
    return loadout_dir


def _settings(data):
    path = harness.home("muse") / "settings.json"
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps({"schema_version": 1, **data}), encoding="utf-8")
    return path


def _rows(outcome):
    return {(r.kind, r.name): r for r in outcome.rows if r.harness == "muse"}


def _global(loadout, mode, text):
    kit.manifest(loadout, f'[global]\nmode = "{mode}"\n')
    (loadout / "global.md").write_bytes(text.encode("utf-8"))
    return harness.global_file("muse")


@pytest.mark.parametrize("before", [None, b"", b"Mine", b"Mine\r\n", b"Mine\n\n"])
def test_muse_removes_only_its_block_and_the_empty_file_it_created(loadout, before):
    _settings({})
    target = _global(loadout, "managed", "Shared\n")
    if before is not None:
        target.write_bytes(before)
    assert _rows(install.install())["global", "global"].state == "ok"
    (loadout / "global.md").write_bytes(b"Shared again\n")
    assert _rows(install.install())["global", "global"].state == "ok"
    assert b"Shared again" in target.read_bytes()
    _global(loadout, "off", "")
    install.install(Scope(item=("global", "global")))
    if before is None:
        assert not target.exists()
    else:
        assert target.read_bytes() == before


@pytest.mark.parametrize("mode", ["managed", "if-absent"])
def test_muse_global_empty_text_does_not_shadow_the_fallback(loadout, mode):
    _settings({})
    target = _global(loadout, mode, " \n")
    install.install()
    assert not target.exists()


@pytest.mark.parametrize("mode", ["managed", "if-absent"])
@pytest.mark.parametrize("own", [None, "AGENTS.md", "CLAUDE.md", "switch"])
def test_muse_warns_when_new_global_text_replaces_a_read_claude_fallback(loadout, mode, own):
    _settings({"context": {"foreign_personal_rules": False}} if own == "switch" else {})
    target = _global(loadout, mode, "Shared\n")
    claude = paths.home() / ".claude" / "CLAUDE.md"
    claude.parent.mkdir(parents=True, exist_ok=True)
    claude.write_bytes(b"My instructions\n")
    if own and own.endswith(".md"):
        target.with_name(own).touch()
    for result in (install.status(), install.install()):
        assert any("Muse stops reading" in line and str(claude) in line
                   for _, line in result.global_lines) == (own is None)


@pytest.mark.parametrize("size_bytes, limits", [
    (31_727, ()), (31_728, ("31,727",)), (65_264, ("31,727", "65,263")),
])
def test_muse_counts_the_escaped_managed_file_including_its_markers(loadout, size_bytes, limits):
    _settings({})
    target = _global(loadout, "managed", "Shared")
    original = "Own é<&>\"'\n\n"
    target.write_bytes(original.encode("utf-8"))
    block = globalfile.block([loadout / "global.md"], "Shared") + "\n"
    # The original text adds 20 escaped bytes and the marker brackets add 12.
    path_extra = sum(str(loadout).count(char) * extra
                     for char, extra in (("&", 4), ("<", 3), (">", 3), ('"', 5), ("'", 5)))
    overhead = len((original + block).encode("utf-8")) + 32 + path_extra
    (loadout / "global.md").write_bytes(b"Shared" + b"a" * (size_bytes - overhead))
    for result in (install.install(), install.status()):
        row = _rows(result)["global", "global"]
        assert row.state == ("partly" if limits else "ok"), row.reason
        if limits:
            assert f"{size_bytes:,} bytes after escaping" in row.reason
            assert all(limit in row.reason for limit in limits)


def test_muse_is_present_only_with_files_it_uses_or_already_has(loadout):
    kit.manifest(loadout, '[user]\nskills = ["review", "deploy"]\n'
                          '[skill.review]\nharnesses = ["muse"]\n')
    target = harness.home("muse") / "skills" / "review"
    first = install.install()
    assert set(_rows(first)) == {("skill", "review")}
    assert kit.placed(target, loadout / "skills" / "review")
    assert not harness.present(["muse"])
    _settings({})
    assert harness.present(["muse"]) == ["muse"]
    assert _rows(install.install())["skill", "deploy"].state == "ok"


def test_without_muse_loadout_leaves_its_home_absent(loadout):
    kit.manifest(loadout, '[user]\nskills = ["review"]\n')
    assert not _rows(install.install())
    assert not harness.home("muse").exists()


def test_muse_keeps_its_own_skill_even_when_claude_has_a_copy(loadout):
    _settings({})
    kit.manifest(loadout, '[user]\nskills = ["review"]\n')
    assert _rows(install.install())["skill", "review"].state == "ok"
    for name in ("claude", "muse"):
        assert kit.placed(harness.home(name) / "skills" / "review", loadout / "skills" / "review")


def test_muse_blocks_a_skill_without_description(loadout):
    source = loadout / "skills" / "review" / "SKILL.md"
    source.write_text("---\nname: review\n---\nBody\n", encoding="utf-8")
    kit.manifest(loadout, '[user]\nskills = ["review"]\n[skill.review]\nharnesses = ["muse"]\n')
    row = _rows(install.install())["skill", "review"]
    assert row.state == "blocked"
    assert "Add one" in row.reason and str(source) in row.reason
    assert not (harness.home("muse") / "skills" / "review").exists()


def test_muse_hides_a_native_skill_by_the_vendor_key_and_keeps_its_placement(loadout):
    key = "$CONFIG_DIR/skills/review/SKILL.md"
    settings = _settings({"skills": {"activation": {"user": {key: "off"}}}})
    before = settings.read_bytes()
    kit.manifest(loadout, '[user]\nskills = ["review"]\n[skill.review]\nharnesses = ["muse"]\n')
    for result in (install.install(), install.status()):
        row = _rows(result)["skill", "review"]
        assert row.state == "off"
        assert key in row.reason
    assert settings.read_bytes() == before
    assert kit.placed(harness.home("muse") / "skills" / "review", loadout / "skills" / "review")


def test_muse_names_only_the_selected_borrowed_skill(loadout, monkeypatch, tmp_path):
    kit.manifest(loadout, '[user]\nskills = ["review"]\ndisabled = ["skill:review@muse"]\n'
                          '[skill.review]\nharnesses = ["muse"]\n')
    default_claude = paths.home() / ".claude"
    monkeypatch.setenv("CLAUDE_CONFIG_DIR", str(tmp_path / "claude"))
    monkeypatch.setenv("CODEX_HOME", str(tmp_path / "codex"))
    claude = kit.skill(default_claude / "skills", "review") / "SKILL.md"
    codex = kit.skill(harness.codex_home() / "skills", "review") / "SKILL.md"
    shared = kit.skill(paths.home() / ".agents" / "skills", "review") / "SKILL.md"
    key = "$HOME/.agents/skills/review/SKILL.md"
    _settings({"skills": {"activation": {"user": {
        str(shared): "off", "~/.agents/skills/review/SKILL.md": "off",
        "$HOME/.claude/skills/review/SKILL.md": "off",
    }}}})
    reason = _rows(install.status())["skill", "review"].reason
    assert str(shared) in reason and key in reason and "other copies" in reason
    assert str(claude) not in reason and str(codex) not in reason

    _settings({"skills": {"activation": {"user": {key: "off"}}}})
    assert _rows(install.status())["skill", "review"].reason == "disabled"

    shared.unlink()
    assert str(claude) in _rows(install.status())["skill", "review"].reason
    claude.unlink()
    reason = _rows(install.status())["skill", "review"].reason
    assert str(codex) in reason and "$CODEX_HOME/skills/review/SKILL.md" in reason

    _settings({"context": {"foreign_personal_skills": False}})
    assert _rows(install.status())["skill", "review"].reason == "disabled"
    assert {rule.path for rule in borrowed.sources("muse", "skill", project=True)} == {
        ".agents/skills", ".claude/skills", ".codex/skills",
    }
    assert {rule.path for rule in borrowed.sources("muse", "skill")} == {"~/.agents/skills"}
    assert borrowed.sources("muse", "global")
    _settings({"context": {"foreign_personal_rules": False}})
    assert not borrowed.sources("muse", "global")


def _agent(loadout, name="review", fields="", extra=""):
    kit.manifest(loadout, f'[user]\nagents = ["{name}"]\n'
                          f'[agent.{name}]\nharnesses = ["muse"]\n{extra}')
    kit.agent(loadout / "agents" / f"{name}.md", name, fields)
    return harness.home("muse") / "agents" / f"{name}.md"


def test_muse_agent_copies_only_its_keys_and_names_lost_limits(loadout):
    from moxi import config
    from moxi_loadout import convert

    config.set_value("moxi", "skills.form", "link", by="test")
    target = _agent(loadout, fields="model: opus\neffort: high\ncolor: green\n"
                                   "permissionMode: plan\nisolation: worktree\n"
                                   "mcpServers: [local]\nhooks: {Stop: []}\n"
                                   "tools: [Read, WebFetch, Bash(git:*), mcp__local__ping]\n",
                    extra='[agent.review.muse]\neffort = "low"\n')
    result = install.install()
    row = _rows(result)["agent", "review"]
    assert row.state == "partly"
    for word in ("Agent", "work_status", "permissionMode", "isolation", "mcpServers", "hooks"):
        assert word in row.reason
    assert "left out mcp__local__ping" in "\n".join(result.notes)
    assert "requires web_search" in "\n".join(result.notes)
    assert not target.is_symlink()
    fields, body = convert.read(target)
    assert fields == {"name": "review", "description": "An agent.", "effort": "low",
                      "tools": ["read_file"]}
    assert body == "You help.\n"
    assert _rows(install.status())["agent", "review"].state == "partly"


@pytest.mark.parametrize(("platform", "shell", "other"), [
    ("linux", "bash", "powershell"),
    ("darwin", "bash", "powershell"),
    ("win32", "powershell", "bash"),
])
def test_muse_agent_shell_group_and_mcp_denial(platform, shell, other):
    from moxi_loadout import muse_agents

    group = [shell, f"{shell}_input", "monitor"]
    base = {"description": "An agent."}
    allowed, _, _, _ = muse_agents.keep("review", {**base, "tools": "Bash"}, {},
                                        platform=platform)
    assert allowed["tools"] == group
    denied, notes, _, _ = muse_agents.keep(
        "review", {**base, "disallowedTools": "Bash(git:*)"}, {}, platform=platform)
    assert denied["disallowedTools"] == group
    assert "denied all of Bash for Bash(git:*)" in notes
    no_servers, notes, reason, _ = muse_agents.keep(
        "review", {**base, "disallowedTools": "mcp__local__ping"}, {}, platform=platform)
    assert len(no_servers["tools"]) == 13
    assert not any(n.startswith("mcp__") for n in no_servers["tools"])
    assert "all MCP tools" in notes[0] and not reason
    with pytest.raises(muse_agents.Invalid, match=f"Use {shell}"):
        muse_agents.keep("review", base, {"disallowedTools": [other]}, platform=platform)


@pytest.mark.parametrize(("name", "fields", "extra", "reason"), [
    ("review1", "", "", "lowercase letters"),
    ("review", "description: ''\n", "", "nonempty description"),
    ("review", "", 'color = "blue"', "key color"),
    ("review", "", 'effort = "auto"', "effort 'auto'"),
    ("review", "", 'tools = ["subagent_spawn"]', "'subagent_spawn'"),
    ("review", "", 'disallowedTools = ["work_status"]', "'work_status'"),
    ("review", "", 'disallowedTools = ["mcp__some-server__ping"]', "'mcp__some-server__ping'"),
    ("review", "", 'tools = ["mcp__server__*"]', "'mcp__server__*'"),
])
def test_muse_blocks_invalid_agent_before_writing(loadout, name, fields, extra, reason):
    table = f"[agent.{name}.muse]\n{extra}\n" if extra else ""
    target = _agent(loadout, name, fields, table)
    row = _rows(install.install())["agent", name]
    assert row.state == "blocked" and reason in row.reason
    assert not target.exists()


@pytest.mark.parametrize("tools", ["[]", "[WebFetch]", "[mcp__server__ping]"])
def test_muse_skips_agents_with_no_usable_tool_left(loadout, tools):
    target = _agent(loadout, fields=f"tools: {tools}\n")
    outcome = install.install()
    assert _rows(outcome)["agent", "review"].state == "off"
    assert not target.exists()


def test_muse_mcp_tool_override_is_partly_and_lists_are_unique(loadout):
    from moxi_loadout import convert

    target = _agent(loadout, extra='[agent.review.muse]\n'
                                   'tools = ["read_file", "mcp__two_b__ping", "read_file"]\n'
                                   'disallowedTools = ["web_search"]\n')
    row = _rows(install.install())["agent", "review"]
    assert row.state == "partly" and "only when" in row.reason
    fields, _ = convert.read(target)
    assert fields["tools"] == ["read_file", "mcp__two_b__ping"]
    assert fields["disallowedTools"] == ["web_search"]


@pytest.mark.parametrize("case", ["nested", "agents", "muse", "config"])
def test_muse_checks_links_at_the_depths_that_affect_agent_discovery(loadout, tmp_path, case):
    from test_linked_accounts import link_dir

    target = _agent(loadout)
    muse_dir = harness.home("muse")
    agents_dir = target.parent
    link = {"nested": agents_dir / ".hidden" / "notes", "agents": agents_dir,
            "muse": muse_dir, "config": muse_dir.parent}[case]
    link.parent.mkdir(parents=True, exist_ok=True)
    elsewhere = tmp_path / "elsewhere"
    elsewhere.mkdir()
    link_dir(link, elsewhere)
    for result in (install.status(), install.install()):
        row = _rows(result)["agent", "review"]
        if case == "config":
            assert row.state in ("missing", "ok")
        else:
            assert row.state == "blocked" and str(link) in row.reason
            assert not target.exists()


def test_take_refuses_muse_agents(loadout):
    from moxi_loadout import strays

    target = kit.agent(harness.home("muse") / "agents" / "review.md", "review")
    kit.manifest(loadout, "[user]\n")
    status = install.status()
    stray = next(s for s in status.strays if s.path == str(target))
    assert stray.harness == "muse"
    assert strays.not_taken(stray)


def test_muse_replaces_an_old_loadout_link(loadout, tmp_path):
    from moxi import place

    target = _agent(loadout)
    old = kit.agent(tmp_path / "old" / "review.md", "review")
    item = place.Item(old, "muse", "review.md", "agent", dest=target)
    steps = place.plan("loadout", [item], form="link")
    assert place.apply(steps)
    if steps[0].form != "link":
        pytest.skip("this account cannot make a file symlink")
    assert target.is_symlink()
    assert _rows(install.status())["agent", "review"].state == "blocked"
    assert _rows(install.install())["agent", "review"].state == "ok"
    assert target.is_file() and not target.is_symlink()
    assert old.read_text(encoding="utf-8").endswith("You help.\n")


def _servers(loadout, *names):
    listed = json.dumps(list(names))
    items = "".join(f'[mcp.{name}]\ncommand = "serve-{name}"\nharnesses = ["muse"]\n'
                    for name in names)
    kit.manifest(loadout, f"[user]\nmcp = {listed}\n{items}")


def _read_settings(path):
    return json.loads(path.read_bytes())


def test_muse_server_values_survive_rewriting_settings(loadout):
    kit.manifest(loadout, r"""
[user]
mcp = ["local", "remote"]
[mcp.local]
harnesses = ["muse"]
command = 'tool$'
args = ['a$$b', '${']
env = { TOKEN = 'x${TOKEN}y', DEFAULT = '${READY:-none}', DOLLARS = 'a$$${a b}', N = 2, B = false }
[mcp.remote]
harnesses = ["muse"]
url = 'https://example.test/${PART}/$tail'
headers = { Authorization = 'Bearer ${TOKEN}', Other = '$${' }
[mcp.remote.muse]
mode = "optional"
""")
    target = harness.settings_file("muse")
    out = install.install()
    assert out.code == 0
    rows = _rows(out)
    for name in ("local", "remote"):
        assert rows["mcp", name].state == "ok"
        assert rows["mcp", name].reason.count("unset variable") == 1
    data = _read_settings(target)
    assert data == {"schema_version": 1, "mcpServers": {
        "local": {"mode": "optional", "command": "tool$", "args": ["a$$b", "${"],
                  "env": {"TOKEN": "x${TOKEN:-}y", "DEFAULT": "${READY:-none}",
                          "DOLLARS": "a$$$$$${a b}", "N": "2", "B": "false"}},
        "remote": {"mode": "optional", "url": "https://example.test/${PART:-}/$$tail",
                   "headers": {"Authorization": "Bearer ${TOKEN:-}", "Other": "$$$${"}},
    }}
    assert not harness.present(["muse"])
    data["tui"] = {"foreign_context_notice_shown": True}
    rewritten = json.dumps(data, sort_keys=True).encode()
    target.write_bytes(rewritten)
    assert harness.present(["muse"]) == ["muse"]
    assert all(r.state == "ok" for r in _rows(install.status()).values())
    assert install.install().code == 0
    assert target.read_bytes() == rewritten


@pytest.mark.parametrize("before, afterwards", [
    (None, None),
    ({}, {"schema_version": 1}),
    ({"mcpServers": {}}, {"schema_version": 1, "mcpServers": {}}),
    ({"tui": {"foreign_context_notice_shown": True}},
     {"schema_version": 1, "tui": {"foreign_context_notice_shown": True}}),
])
def test_muse_server_removal_preserves_settings_ownership_across_records(
    loadout, before, afterwards,
):
    target = harness.settings_file("muse") if before is None else _settings(before)
    _servers(loadout, "first")
    assert install.install().code == 0
    _servers(loadout, "first", "second")
    assert install.install(Scope(item=("mcp", "second"))).code == 0
    _servers(loadout, "second")
    assert install.install(Scope(item=("mcp", "first"))).code == 0
    assert set(_read_settings(target)["mcpServers"]) == {"second"}
    _servers(loadout)
    assert install.install(Scope(item=("mcp", "second"))).code == 0
    if afterwards is None:
        assert not target.exists()
    else:
        assert _read_settings(target) == afterwards


def test_muse_keeps_settings_after_muse_adds_a_personal_key(loadout):
    target = harness.settings_file("muse")
    _servers(loadout, "ours")
    assert install.install().code == 0
    data = _read_settings(target)
    data["tui"] = {"foreign_context_notice_shown": True}
    _settings(data)
    _servers(loadout)
    assert install.install().code == 0
    assert _read_settings(target) == {
        "schema_version": 1, "tui": {"foreign_context_notice_shown": True},
    }


@pytest.mark.parametrize("before, reason", [
    (b"", "plain JSON"),
    (b'{"schema_version":1, /*mine*/}', "plain JSON"),
    (b'{"schema_version":1, "other":NaN}', "plain JSON"),
    (b"{}", "schema_version"),
    (b'{"schema_version":2}', "schema_version"),
    (b'{"schema_version":true}', "schema_version"),
    (b'{"schema_version":1,"mcp_servers":{}}', 'rename "mcp_servers"'),
    (b'{"schema_version":1,"mcpServers":[]}', "an object"),
])
def test_muse_refuses_an_unreadable_settings_file(loadout, before, reason):
    target = _settings({})
    target.write_bytes(before)
    _servers(loadout, "ours")
    for out in (install.status(), install.install(replace=["mcp:ours@muse"])):
        row = _rows(out)["mcp", "ours"]
        assert row.state == "blocked"
        assert reason in row.reason
    assert target.read_bytes() == before


@pytest.mark.parametrize("native, command, reason", [
    ('mode = "required"', '"serve"', 'Muse drops "required"'),
    ('mode = "zork"', '"serve"', 'mode to "optional"'),
    ('mode = 2', '"serve"', 'mode to "optional"'),
    ('unexpected = true', '"serve"', "Remove unexpected"),
    ('transport = "sse"', '"serve"', "does not support SSE"),
    ("", "'${PROGRAM:-serve}'", "command and args"),
    ("args = ['${ARG}']", '"serve"', "command and args"),
])
def test_muse_refuses_only_the_server_with_invalid_source(loadout, native, command, reason):
    # An args line belongs to the portable table, while mode belongs to Muse's.
    table = native if native.startswith("args") else f"[mcp.bad.muse]\n{native}"
    kit.manifest(loadout, f'[user]\nmcp = ["bad", "good"]\n'
                          f'[mcp.good]\ncommand = "serve"\nharnesses = ["muse"]\n'
                          f'[mcp.bad]\ncommand = {command}\nharnesses = ["muse"]\n{table}\n')
    out = install.install()
    rows = _rows(out)
    assert rows["mcp", "bad"].state == "blocked"
    assert reason in rows["mcp", "bad"].reason
    assert rows["mcp", "good"].state == "ok"
    assert set(_read_settings(harness.settings_file("muse"))["mcpServers"]) == {"good"}


@pytest.mark.parametrize("server, partly", [
    ({"mode": "zork"}, True),
    ({"mode": "zork", "enabled": False}, True),
    ({"env": {"X": 1}, "enabled": False}, True),
    ({"env": {"X": "${MOXI_MUSE_TEST_MISSING}"}}, True),
    ({"env": {"X": "${MOXI_MUSE_TEST_MISSING}"}, "enabled": False}, False),
    ({"headers": {"X": "${a b}"}}, True),
    ({"headers": {"X": "${a b}"}, "enabled": False}, False),
    ({"env": {"X": "$${MOXI_MUSE_TEST_MISSING}"}}, False),
    ({"url": "https://example.test/${MOXI_MUSE_TEST_MISSING:-}"}, False),
])
def test_muse_names_the_personal_server_that_can_stop_its_servers(
    loadout, server, partly, monkeypatch,
):
    monkeypatch.delenv("MOXI_MUSE_TEST_MISSING", raising=False)
    server = {"command": "serve", **server}
    target = _settings({"mcpServers": {"mine": server}})
    _servers(loadout, "ours")
    for out in (install.install(), install.status()):
        row = _rows(out)["mcp", "ours"]
        assert row.state == ("partly" if partly else "ok")
        assert row.mendable == partly
        if partly:
            assert "'mine'" in row.reason
    assert _read_settings(target)["mcpServers"]["mine"] == server


def test_muse_replace_keeps_a_copy_of_personal_settings(loadout):
    from moxi_loadout import stores

    target = _settings({"mcpServers": {"ours": {"command": "mine"}}, "tui": {"mine": 1}})
    before = target.read_bytes()
    _servers(loadout, "ours")
    assert _rows(install.install())["mcp", "ours"].state == "blocked"
    assert target.read_bytes() == before
    assert _rows(install.install(replace=["mcp:ours@muse"]))["mcp", "ours"].state == "ok"
    assert any(path.read_bytes() == before for path in (stores.backups_dir() / "muse").iterdir())
    assert _read_settings(target)["tui"] == {"mine": 1}
