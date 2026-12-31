"""Antigravity's own files: its two folders, its skills and its global text."""

from __future__ import annotations

import json
import sys

import loadout_kit as kit
import pytest

from moxi import harnesses, paths

from moxi_loadout import globalfile, harness, install, ledger, planner, presence, takes


@pytest.fixture
def loadout(loadout_dir):
    kit.configure(loadout_dir)
    kit.skill(loadout_dir / "skills", "review")
    kit.manifest(loadout_dir, '[user]\nskills = ["review"]\n')
    return loadout_dir


def _rows(outcome):
    return {(r.kind, r.name): r for r in outcome.rows if r.harness == "antigravity"}


def _cli_dir():
    return harnesses.own_dir("antigravity")


def use_antigravity():
    """agy's own settings file, as its first start leaves it, so Antigravity is present."""
    path = _cli_dir() / "settings.json"
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps({"modelProvider": "gemini"}), encoding="utf-8")
    return path


def test_antigravitys_files_are_in_its_config_and_cli_dirs():
    config = paths.home() / ".gemini" / "config"
    assert harness.home("antigravity") == config
    assert harness.global_file("antigravity") == config / "AGENTS.md"
    assert harness.kind_file("antigravity", "hook") == config / "hooks.json"
    assert harness.kind_file("antigravity", "mcp") == config / "mcp_config.json"
    assert harness.kind_file("antigravity", "permissions") == _cli_dir() / "settings.json"
    assert _cli_dir() == paths.home() / ".gemini" / "antigravity-cli"
    assert set(harness.entry_files("antigravity")) == {
        config / "AGENTS.md", config / "hooks.json", config / "mcp_config.json",
        _cli_dir() / "settings.json"}
    # Every other harness keeps each kind in its settings file, as before.
    for name in takes.ROWS:
        if name != "antigravity":
            for kind in ("hook", "permissions", "mcp"):
                assert harness.kind_file(name, kind) == harness.settings_file(name)


def test_antigravity_without_its_dirs_gets_nothing(loadout):
    for outcome in (install.install(), install.status()):
        assert outcome.code == 0, outcome.text()
        assert not _rows(outcome)
    assert not (paths.home() / ".gemini").exists()
    assert not planner._antigravity_present()


@pytest.mark.parametrize("which", ["config", "cli"])
def test_either_dir_holding_a_file_of_its_own_makes_antigravity_present(loadout, which):
    if which == "cli":
        use_antigravity()
    else:
        (harness.home("antigravity") / "GEMINI.md").parent.mkdir(parents=True)
        (harness.home("antigravity") / "GEMINI.md").write_text("Mine\n", encoding="utf-8")
    assert presence.is_present("antigravity") and planner._antigravity_present()
    installed = install.install()
    assert installed.code == 0, installed.text()
    row = _rows(installed)["skill", "review"]
    target = harness.home("antigravity") / "skills" / "review"
    assert row.state == "ok" and row.target == str(target)
    assert (target / "SKILL.md").is_file()
    assert _rows(install.status())["skill", "review"].state == "ok"


def test_places_holding_only_loadouts_things_say_nothing(loadout):
    settings = use_antigravity()
    target = _global(loadout, "Be kind.\n")
    assert install.install().code == 0
    assert (harness.home("antigravity") / "skills" / "review").exists() and target.is_file()
    settings.unlink()
    assert not presence.is_present("antigravity")
    # What the ledger holds there stands while the harness is away.
    assert install.install().code == 0
    assert (harness.home("antigravity") / "skills" / "review").exists()


def test_every_kind_is_built():
    row = takes.ROWS["antigravity"]
    assert all(row.kind(kind).form for kind in ("agent", "hook", "mcp", "permissions"))


@pytest.mark.parametrize("place_at", [f"{takes.OWN_DIR}skills", "~/.gemini/skills"])
@pytest.mark.parametrize("named", [True, False])
def test_a_skill_antigravity_reads_first_makes_loadouts_partly(loadout, place_at, named):
    use_antigravity()
    first = (harness.where("antigravity", place_at) if place_at.startswith(takes.OWN_DIR)
             else paths.home() / place_at.removeprefix("~/"))
    skill_dir = first / ("other-folder" if named else "review")
    skill_dir.mkdir(parents=True)
    name_line = "name: review\n" if named else ""
    (skill_dir / "SKILL.md").write_text(f"---\n{name_line}description: Theirs.\n---\nx\n",
                                     encoding="utf-8")
    for outcome in (install.install(), install.status()):
        row = _rows(outcome)["skill", "review"]
        assert row.state == "partly", row.reason
        assert str(skill_dir / "SKILL.md") in row.reason and row.mendable
        assert outcome.code == 0
    (skill_dir / "SKILL.md").unlink()
    assert _rows(install.status())["skill", "review"].state == "ok"


@pytest.mark.parametrize("where", ["~/.agents/skills", "no-frontmatter"])
def test_a_skill_antigravity_reads_later_or_not_at_all_leaves_loadouts_ok(loadout, where):
    use_antigravity()
    if where == "no-frontmatter":
        skill_dir = _cli_dir() / "skills" / "review"
        text = "x\n"
    else:
        skill_dir = paths.home() / ".agents" / "skills" / "review"
        text = "---\nname: review\ndescription: Theirs.\n---\nx\n"
    skill_dir.mkdir(parents=True)
    (skill_dir / "SKILL.md").write_text(text, encoding="utf-8")
    assert _rows(install.install())["skill", "review"].state == "ok"


def test_antigravity_borrows_nothing_of_claudes_or_codexs():
    for kind, rules in takes.ROWS["antigravity"].borrows.items():
        for rule in rules:
            assert ".claude" not in rule.path and ".codex" not in rule.path, (kind, rule)
    assert [r.path for r in takes.ROWS["antigravity"].borrows["skill"]] == [
        "~/.gemini/skills", takes.PROJECT_SHARED_SKILLS, "~/.agents/skills"]


def _global(loadout, text):
    kit.manifest(loadout, '[global]\nmode = "managed"\n[user]\nskills = ["review"]\n')
    (loadout / "global.md").write_bytes(text.encode("utf-8"))
    return harness.global_file("antigravity")


def test_antigravity_gets_the_global_block_in_its_agents_file(loadout):
    use_antigravity()
    target = _global(loadout, "Be kind.\n")
    target.parent.mkdir(parents=True, exist_ok=True)
    target.write_text("Mine\n", encoding="utf-8")
    for outcome in (install.install(), install.status()):
        row = _rows(outcome)["global", "global"]
        assert row.state == "ok", row.reason
        assert row.target == str(target)
    text = target.read_text(encoding="utf-8")
    assert text.startswith("Mine\n") and "Be kind." in text and globalfile.END in text
    records = [r for r in ledger.read()["entries"] if r.get("harness") == "antigravity"]
    assert [r["kind"] for r in records] == ["global-block"]


@pytest.mark.parametrize("mine_bytes, state", [(0, "ok"), (23_000, "ok"), (24_100, "partly")])
def test_antigravity_reads_24000_bytes_of_the_global_file(loadout, mine_bytes, state):
    use_antigravity()
    target = _global(loadout, "Be kind.\n")
    target.parent.mkdir(parents=True, exist_ok=True)
    target.write_text("m" * mine_bytes, encoding="utf-8")
    install.install()
    row = _rows(install.status())["global", "global"]
    assert row.state == state, row.reason
    if state == "partly":
        size = len(target.read_bytes())
        assert f"{size:,} bytes" in row.reason and "24,000 bytes" in row.reason
    else:
        assert "24,000" not in row.reason


def test_antigravitys_part_of_the_global_text_joins_the_block(loadout):
    use_antigravity()
    target = _global(loadout, "Be kind.\n")
    (loadout / "global.antigravity.md").write_text("Only agy.\n", encoding="utf-8")
    assert _rows(install.install())["global", "global"].state == "ok"
    text = target.read_text(encoding="utf-8")
    assert "Be kind." in text and "Only agy." in text
    assert "Only agy." not in harness.global_file("codex").read_text(encoding="utf-8")


def test_install_twice_writes_nothing(loadout):
    use_antigravity()
    _global(loadout, "Be kind.\n")
    assert install.install().code == 0
    before = {p: p.read_bytes() for p in (paths.home() / ".gemini").rglob("*") if p.is_file()}
    data = ledger.read()
    assert install.install().code == 0
    after = {p: p.read_bytes() for p in (paths.home() / ".gemini").rglob("*") if p.is_file()}
    assert after == before and ledger.read() == data


# -- agent files ----------------------------------------------------------------------------

def _agent(loadout, frontmatter="", table=""):
    path = loadout / "agents" / "helper.md"
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(f"---\nname: helper\ndescription: An agent.\n{frontmatter}---\nYou help.\n",
                    encoding="utf-8")
    kit.manifest(loadout, f'[user]\nagents = ["helper"]\n{table}')
    return harness.home("antigravity") / "agents" / "helper.md"


def _made(target):
    from moxi_loadout import convert

    fields, body = convert.read(target)
    return fields, body


#: The names a run of agy 1.6.7 showed to fail an agent's start or to be dropped from it.
_NEVER_WRITTEN = ("call_mcp_tool", "list_resources", "read_resource", "swarm",
                  "update_steps", "ask_question")


def test_an_agent_with_no_limit_gets_every_name_shown_to_work(loadout):
    from moxi_loadout import antigravity_agents

    use_antigravity()
    target = _agent(loadout, "model: opus\ncolor: blue\n")
    for outcome in (install.install(), install.status()):
        row = _rows(outcome)["agent", "helper"]
        assert row.state == "ok", row.reason
        assert row.target == str(target)
    fields, body = _made(target)
    assert fields == {"name": "helper", "description": "An agent.",
                      "tools": list(antigravity_agents.WRITTEN),
                      "subagent": True, "mainAgent": False}
    assert body.strip() == "You help."
    assert len(antigravity_agents.WRITTEN) == 13
    assert not set(_NEVER_WRITTEN) & set(antigravity_agents.WRITTEN)


@pytest.mark.parametrize("tools, written, extra", [
    ("[Read]", ["read_file"], ["Glob", "Grep"]),
    ("[Read, Glob, Grep, Bash]", ["read_file", "run_command"], []),
    ("[Edit, Write]", ["write_file", "edit_file"], []),
    ("[WebSearch]", ["search_web"], ["WebFetch"]),
    ("[Task]", ["invoke_subagent"], []),
    ("[Agent, Read, mcp__s__t]", ["read_file", "invoke_subagent"], ["Glob", "Grep"]),
    ("Read, Bash(git status:*)", ["read_file"], ["Glob", "Grep"]),
])
def test_an_agent_with_a_limit_gets_antigravitys_names_and_reads_partly(
        loadout, tools, written, extra):
    use_antigravity()
    target = _agent(loadout, f"tools: {tools}\n")
    row = _rows(install.install())["agent", "helper"]
    assert row.state == "partly"
    assert "manage_task and send_message" in row.reason
    assert "type into a shell" in row.reason
    for name in extra:
        assert name in row.reason
    fields, _ = _made(target)
    assert fields["tools"] == written
    assert not set(fields["tools"]) & set(_NEVER_WRITTEN)
    assert _rows(install.status())["agent", "helper"].state == "partly"


def test_a_partial_deny_takes_the_whole_tool_away(loadout):
    from moxi_loadout import antigravity_agents

    use_antigravity()
    target = _agent(loadout, "disallowedTools: [Bash(git push:*), WebFetch]\n")
    row = _rows(install.install())["agent", "helper"]
    assert row.state == "partly"
    fields, _ = _made(target)
    assert fields["tools"] == [n for n in antigravity_agents.WRITTEN
                               if n not in ("run_command", "search_web")]


def test_an_agent_with_nothing_antigravity_can_give_reads_off(loadout):
    use_antigravity()
    target = _agent(loadout, "tools: [NotebookEdit, TodoWrite]\n")
    row = _rows(install.install())["agent", "helper"]
    assert row.state == "off" and "NotebookEdit" in row.reason
    assert not target.exists()


def test_an_agent_without_a_description_is_blocked(loadout):
    use_antigravity()
    path = loadout / "agents" / "helper.md"
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text("---\nname: helper\n---\nYou help.\n", encoding="utf-8")
    kit.manifest(loadout, '[user]\nagents = ["helper"]\n')
    row = _rows(install.install())["agent", "helper"]
    assert row.state == "blocked" and "description" in row.reason
    assert not (harness.home("antigravity") / "agents" / "helper.md").exists()


@pytest.mark.parametrize("table, state", [
    ('model = "flash"', "ok"), ('model = "inherit"', "ok"), ('model = "pro"', "ok"),
    ('model = "opus"', "blocked"), ('model = "gemini-pro"', "blocked"),
    ('tools = ["read_file"]', "blocked"),
])
def test_the_items_own_table_sets_the_model_alone(loadout, table, state):
    use_antigravity()
    target = _agent(loadout, "", f"[agent.helper.antigravity]\n{table}\n")
    row = _rows(install.install())["agent", "helper"]
    assert row.state == state, row.reason
    if state == "ok":
        assert _made(target)[0]["model"] == table.split('"')[1]
    else:
        assert not target.exists()


def test_take_refuses_antigravitys_agents(loadout):
    from moxi_loadout import strays

    use_antigravity()
    target = kit.agent(harness.home("antigravity") / "agents" / "review.md", "review")
    kit.manifest(loadout, "[user]\n")
    stray = next(s for s in install.status().strays if s.path == str(target))
    assert stray.harness == "antigravity"
    assert strays.not_taken(stray)


# -- permission rules and MCP servers -------------------------------------------------------

def _settings_json():
    return json.loads(harness.kind_file("antigravity", "permissions").read_text("utf-8"))


def _permissions(loadout, own=""):
    kit.manifest(loadout, f"""
[user]
permissions = ["git"]
[permissions.git]
allow = [{{shell = ["git", "status"]}}]
ask = [{{shell = ["git", "commit"]}}]
deny = [{{shell = ["git", "push"]}}]
{own}
""")


@pytest.mark.skipif(sys.platform == "win32", reason="Windows writes the regex form")
def test_rules_go_in_the_cli_settings_as_word_prefixes(loadout):
    settings = use_antigravity()
    _permissions(loadout, '[permissions.git.antigravity]\ndeny = ["read_file(/etc/shadow)"]')
    for outcome in (install.install(), install.status()):
        assert outcome.code == 0, outcome.text()
        row = _rows(outcome)["permissions", "git"]
        assert row.state == "ok", row.reason
        assert row.target == str(settings)
    data = _settings_json()
    assert data["modelProvider"] == "gemini"
    assert data["permissions"] == {"allow": ["command(git status)"],
                                   "ask": ["command(git commit)"],
                                   "deny": ["command(git push)", "read_file(/etc/shadow)"]}
    assert not any("*" in s for lst in data["permissions"].values() for s in lst)


def test_windows_rules_are_prefix_regexes_of_escaped_words():
    from moxi_loadout import antigravity_settings

    assert antigravity_settings.rule(["git", "status"], windows=True) == \
        "command(regex:git status( .*)?)"
    assert antigravity_settings.rule(["a.b", "c+"], windows=True) == \
        r"command(regex:a\.b c\+( .*)?)"


@pytest.mark.parametrize("rule", ["Bash(git status:*)", "command(git status *)",
                                  "command(git status:*)", "command( git status)",
                                  "shell(git status)", "command()"])
def test_a_rule_antigravity_would_ignore_is_blocked_and_named(loadout, rule):
    settings = use_antigravity()
    _permissions(loadout, f"[permissions.git.antigravity]\nallow = [{json.dumps(rule)}]")
    row = _rows(install.install())["permissions", "git"]
    assert row.state == "blocked" and rule in row.reason
    assert "permissions" not in json.loads(settings.read_text("utf-8"))


def test_a_settings_file_with_a_comment_is_refused_and_left(loadout):
    settings = use_antigravity()
    text = '{\n  // mine\n  "modelProvider": "gemini"\n}\n'
    settings.write_text(text, encoding="utf-8")
    _permissions(loadout)
    outcome = install.install()
    assert _rows(outcome)["permissions", "git"].state not in ("ok", "partly")
    assert settings.read_text("utf-8") == text


def test_uninstalling_rules_leaves_the_persons_settings(loadout):
    settings = use_antigravity()
    _permissions(loadout)
    assert install.install().code == 0
    kit.manifest(loadout, "[user]\n")
    assert install.install().code == 0
    assert json.loads(settings.read_text("utf-8")) == {"modelProvider": "gemini"}


def _servers(loadout, body):
    kit.manifest(loadout, f'[user]\nmcp = ["s1"]\n[mcp.s1]\nharnesses = ["antigravity"]\n'
                          f'{body}\n')
    return harness.kind_file("antigravity", "mcp")


def test_servers_go_in_the_config_dirs_mcp_file(loadout):
    use_antigravity()
    target = _servers(loadout, 'command = "/opt/s1"\nargs = ["a"]\nenv = { T = "lit" }')
    for outcome in (install.install(), install.status()):
        assert outcome.code == 0, outcome.text()
        row = _rows(outcome)["mcp", "s1"]
        assert row.state == "ok", row.reason
        assert row.target == str(target)
    assert json.loads(target.read_text("utf-8")) == {
        "mcpServers": {"s1": {"command": "/opt/s1", "args": ["a"], "env": {"T": "lit"}}}}
    _servers(loadout, 'url = "http://127.0.0.1:9/mcp"\nheaders = { X = "lit" }')
    assert install.install().code == 0
    assert json.loads(target.read_text("utf-8")) == {
        "mcpServers": {"s1": {"url": "http://127.0.0.1:9/mcp", "headers": {"X": "lit"}}}}


@pytest.mark.parametrize("body, named", [
    ('command = "/opt/s1"\nargs = ["${HOME}/x"]', "${HOME}/x"),
    ('command = "/opt/s1"\nenv = { T = "${TOKEN}" }', "${TOKEN}"),
    ('url = "http://h/${P}"', "${P}"),
    ('url = "http://h/"\nheaders = { A = "Bearer ${T}" }', "Bearer ${T}"),
    ('command = "~/bin/s1"', "~/bin/s1"),
])
def test_a_server_antigravity_would_send_as_written_is_blocked(loadout, body, named):
    use_antigravity()
    target = _servers(loadout, body)
    row = _rows(install.install())["mcp", "s1"]
    assert row.state == "blocked" and named in row.reason
    assert not target.exists()


def test_servers_wait_while_agy_would_move_its_old_file_over(loadout):
    use_antigravity()
    old = _cli_dir() / "mcp_config.json"
    old.write_text('{"mcpServers": {"old": {"command": "/x"}}}', encoding="utf-8")
    target = _servers(loadout, 'command = "/opt/s1"')
    row = _rows(install.install())["mcp", "s1"]
    assert row.state == "blocked" and "start agy once" in row.reason
    assert not target.exists()
    (harness.home("antigravity") / ".migrated").parent.mkdir(parents=True, exist_ok=True)
    (harness.home("antigravity") / ".migrated").write_text("", encoding="utf-8")
    assert _rows(install.install())["mcp", "s1"].state == "ok"
    assert "s1" in json.loads(target.read_text("utf-8"))["mcpServers"]


def test_a_server_file_with_a_comment_is_refused_and_left(loadout):
    use_antigravity()
    target = _servers(loadout, 'command = "/opt/s1"')
    target.parent.mkdir(parents=True, exist_ok=True)
    text = '{"mcpServers": {}, // mine\n}\n'
    target.write_text(text, encoding="utf-8")
    row = _rows(install.install())["mcp", "s1"]
    assert row.state not in ("ok", "partly")
    assert target.read_text("utf-8") == text


def test_rules_and_servers_twice_write_nothing(loadout):
    use_antigravity()
    kit.manifest(loadout, '[user]\npermissions = ["git"]\nmcp = ["s1"]\n'
                          '[permissions.git]\ndeny = [{shell = ["git", "push"]}]\n'
                          '[mcp.s1]\nharnesses = ["antigravity"]\ncommand = "/opt/s1"\n')
    assert install.install().code == 0
    files = [harness.kind_file("antigravity", k) for k in ("permissions", "mcp")]
    before = [f.read_bytes() for f in files]
    assert install.install().code == 0
    assert [f.read_bytes() for f in files] == before
