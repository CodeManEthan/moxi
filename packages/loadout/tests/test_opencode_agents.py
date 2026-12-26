"""An agent's limits in OpenCode: denies in its file, and what the row says of the rest."""

from __future__ import annotations

import json
from pathlib import Path

import loadout_kit as kit
import pytest
import yaml

from moxi import config, paths
from moxi_loadout import convert, harness, install, limits, opencode_agents
from moxi_loadout.opencode_agents import Added
from moxi_loadout.planner import Scope

#: Every key denied for an agent that may only read.
READER = ["glob", "grep", "bash", "edit", "task", "webfetch", "websearch", "todowrite",
          "skill", "question", "plan_exit", "lsp", "execute"]
#: A place where a project's files were read and nothing was added.
SEEN = Added(saw_project=True)


def made(there: Added = SEEN, extra: dict | None = None, **fields):
    """The file of an agent with `fields`, as `(its permission, what is made)`."""
    out = convert.opencode("helper", {"description": "Helps.", **fields}, "Hi.\n", extra,
                           there)
    head = out.text[4:].partition("\n---\n")[0]
    return yaml.safe_load(head).get("permission"), out


# -- the denies ----------------------------------------------------------------------------

def test_an_agent_without_limits_gets_no_permission():
    permission, out = made(Added(servers=("probe",), plugins=("p.js",)), model="opus")
    assert permission is None
    assert (out.notes, out.partly, out.off) == (["dropped model"], "", "")


def test_each_tool_the_list_lacks_is_denied_by_its_name():
    permission, out = made(tools="Read")
    assert permission == dict.fromkeys(READER, "deny")
    assert list(permission) == READER and out.partly == ""


def test_a_denied_tool_is_denied_and_nothing_else():
    assert made(disallowedTools="Bash, WebFetch")[0] == {"bash": "deny", "webfetch": "deny"}


def test_one_permission_covers_edit_and_write():
    permission, out = made(tools="Read, Write")
    assert permission["edit"] == "deny" and out.partly == ""
    assert "Write goes too, since OpenCode has one permission for Edit and Write" in out.notes


def test_a_part_of_a_tool_is_dropped_when_allowed_and_denies_it_whole_when_denied():
    permission, out = made(tools="Read, Bash(git:*), Bsh")
    assert permission["bash"] == "deny"
    assert out.notes == ["left out Bash(git:*)", "left out Bsh"]
    permission, out = made(disallowedTools="Bash(git:*)")
    assert permission == {"bash": "deny"}
    assert out.notes == ["Bash(git:*) takes all of Bash away"]


def test_every_server_is_denied_by_opencodes_name_for_it():
    there = Added(servers=("probe", "my.srv one"), saw_project=True)
    permission, out = made(there, tools="Read")
    assert list(permission) == [*READER, "probe_*", "my_srv_one_*"] and out.partly == ""
    assert made(there, disallowedTools="mcp__*")[0] == {"probe_*": "deny",
                                                       "my_srv_one_*": "deny"}


def test_a_server_the_list_names_is_kept():
    there = Added(servers=("probe", "other"), saw_project=True)
    for name in ("mcp__probe", "mcp__probe__*"):
        permission, out = made(there, tools=f"Read, {name}")
        assert "other_*" in permission and "probe_*" not in permission
        assert out.notes == [] and out.partly == ""
    permission, out = made(there, tools="Read, mcp__probe__look")
    assert "probe_*" in permission and out.notes == ["left out mcp__probe__look"]
    assert not {"probe_*", "other_*"} & set(made(there, tools="Read, mcp__*")[0])


def test_one_denied_mcp_tool_is_denied_wherever_its_server_is():
    permission, out = made(Added(), disallowedTools="mcp__probe__look, mcp__other")
    assert permission == dict.fromkeys(
        ["probe_look", "probe_look__*", "probe__look_*", "other_*"], "deny")
    assert out.partly == ""


@pytest.mark.parametrize("entry, taken, kept", [
    ("mcp__reports__v2__*", ["reports__v2_run", "reports_v2__run"], ["reports_run"]),
    ("mcp__reports__v2__run", ["reports__v2_run", "reports_v2__run"], ["reports__v2_other"]),
    ("mcp__reports__v2", ["reports__v2_run", "reports_v2"], ["reports_v3"]),
    ("mcp__reports", ["reports_run", "reports__v2_run"], ["reports2_run"]),
    ("mcp__reports__*", ["reports_run", "reports__v2_run"], ["reports2_run"]),
    ("mcp__a__get_*", ["a_get_x", "a__get_b_x"], ["a_put_x"]),
    ("mcp__my-srv__do-it", ["my-srv_do-it"], ["my_srv_do_it"]),
])
def test_a_denied_entry_takes_every_tool_it_can_name_in_claude(entry, taken, kept):
    from moxi_loadout import opencode_rules

    keys = made(disallowedTools=entry)[0]
    for name in taken:
        assert any(opencode_rules.covers(key, name) for key in keys), (keys, name)
    for name in kept:
        assert not any(opencode_rules.overlap(key, name) for key in keys), (keys, name)


def test_a_server_with_two_underscores_is_opened_by_no_list():
    there = Added(servers=("reports", "reports__v2"), saw_project=True)
    assert {"reports_*", "reports__v2_*"} <= set(made(there, tools="mcp__reports__v2__*, Read")[0])
    permission = made(there, tools="mcp__reports, Read")[0]
    assert "reports__v2_*" in permission and "reports_*" not in permission


def test_powershell_is_the_shell():
    permission, out = made(disallowedTools="PowerShell")
    assert permission == {"bash": "deny"} and out.partly == ""
    assert out.notes == ["Bash goes too, since OpenCode has one shell for Bash and PowerShell"]
    assert made(disallowedTools="Bash, PowerShell")[1].notes == []
    assert "bash" not in made(tools="Read, PowerShell")[0]


def test_a_persons_own_tools_are_denied_by_their_files_name():
    there = Added(tools=("mine", "read"), saw_project=True)
    permission, _ = made(there, tools="Read")
    assert list(permission) == [*READER, "mine", "mine_*", "read_*"]
    assert made(there, disallowedTools="Bash")[0] == {"bash": "deny"}


# -- what doesn't hold ---------------------------------------------------------------------

@pytest.mark.parametrize("fields, named", [
    ({"disallowedTools": "NotebookEdit, Bsh"}, "takes NotebookEdit and Bsh away"),
    ({"isolation": "worktree"}, "isolation: worktree doesn't hold in opencode"),
    ({"permissionMode": "plan", "hooks": {"Stop": [{}]}},
     "permissionMode: plan and hooks don't hold in opencode"),
])
def test_what_opencode_cant_hold_is_named(fields, named):
    _, out = made(**fields)
    assert named in out.partly and not out.mendable and out.notes == []


def test_a_projects_servers_cant_be_seen_for_an_agent_of_every_project():
    _, out = made(Added(), tools="Read")
    assert out.mendable and "which MCP servers a project adds" in out.partly
    assert '"*_*" = "deny" in [agent.helper.opencode.permission]' in out.partly
    assert "outside the project's folder" in out.partly
    permission, out = made(Added(), {"permission": {"*_*": "deny"}}, tools="Read")
    assert list(permission)[-1] == "*_*" and out.partly == ""
    assert made(Added(), disallowedTools="Bash")[1].partly == ""


def test_a_plugin_may_add_tools_and_is_named():
    _, out = made(Added(plugins=("theirs.js",), saw_project=True), tools="Read")
    assert "theirs.js" in out.partly and not out.mendable
    assert made(Added(plugins=("theirs.js",)), disallowedTools="Bash")[1].partly == ""


def test_a_config_that_cant_be_read_is_named():
    _, out = made(Added(unread=("/x/opencode.json",), saw_project=True), tools="Read")
    assert "/x/opencode.json can't be read" in out.partly and out.mendable


def test_an_agent_with_nothing_left_of_its_list_is_off():
    _, out = made(tools="Bash(git:*), Bsh")
    assert "(Bash(git:*), Bsh)" in out.off
    assert made(tools="mcp__probe")[1].off == ""
    assert made(extra={"permission": {"bash": "allow"}}, tools="Bash(git:*)")[1].off == ""
    assert made(tools="")[1].off == ""   # it asked for none, and has none


# -- the item's own keys -------------------------------------------------------------------

def test_the_items_keys_are_laid_over_the_denies_key_by_key():
    permission, out = made(extra={"permission": {"bash": "allow", "read": "ask"}},
                           tools="Read, Grep")
    assert permission["bash"] == "allow" and permission["edit"] == "deny"
    assert list(permission)[-2:] == ["bash", "read"]
    assert out.partly == ""   # a limit of the source's lifted by name is the person's choice


def test_an_items_table_over_a_deny_opens_only_what_it_names():
    table = {"git *": "allow"}
    permission, out = made(extra={"permission": {"bash": table}}, disallowedTools="Bash")
    assert permission == {"bash": {"*": "deny", "git *": "allow"}} and out.partly == ""
    own = {"*": "ask", "git *": "allow"}
    assert made(extra={"permission": {"bash": own}}, disallowedTools="Bash")[0] == {"bash": own}
    assert made(extra={"permission": {"bash": table}})[0] == {"bash": table}


def test_an_items_pattern_that_lifts_a_deny_is_named():
    _, out = made(extra={"permission": {"*": "allow"}}, disallowedTools="Bash, Edit")
    assert '"*": "allow" among its opencode keys gives it Bash, Edit' in out.partly
    assert out.mendable
    again = {"permission": {"*": "allow", "bash": "deny"}}
    assert made(extra=again, disallowedTools="Bash")[1].partly == ""
    there = Added(servers=("probe",), saw_project=True)
    assert "probe_*" in made(there, {"permission": "allow"}, disallowedTools="mcp__*")[1].partly


def test_the_older_tools_table_counts_as_opencode_reads_it():
    permission, out = made(extra={"tools": {"bash": True, "write": False}, "steps": 3},
                           disallowedTools="Bash, WebFetch")
    assert permission == {"webfetch": "deny", "bash": "allow", "edit": "deny"}
    assert "tools:" not in out.text and "steps: 3" in out.text


@pytest.mark.parametrize("standing, own, holds", [
    ({"bash": {"curl *": "deny"}}, {"bash": "allow"}, False),
    ({"bash": {"curl *": "ask"}}, {"*": "allow"}, False),
    ({"webfetch": "deny"}, {"web*": "ask"}, False),
    ({"*": "ask"}, {"bash": "allow"}, True),
    ({"bash": {"curl *": "deny"}}, {"bash": {"git *": "allow"}}, True),
    ({"bash": {"curl *": "deny"}}, {"bash": {"*": "allow", "curl *": "deny"}}, True),
    ({"bash": {"curl *": "deny"}}, {"edit": "allow"}, True),
    ({"bash": {"curl *": "deny", "*": "allow"}}, {"bash": "allow"}, True),
])
def test_an_items_key_that_lifts_a_standing_limit_is_named_with_it(standing, own, holds):
    _, out = made(Added(permission=standing, saw_project=True), {"permission": own})
    assert (out.partly == "") is holds
    if not holds:
        assert "stands in OpenCode's config" in out.partly and out.mendable


CANT_SEE = "which MCP servers a project adds"
PLUGIN = Added(servers=("probe",), plugins=("theirs.js",), saw_project=True)
UNREAD = Added(servers=("probe",), unread=("/x/opencode.json",), saw_project=True)


@pytest.mark.parametrize("there, own, said", [
    (Added(servers=("probe",)), {"*_*": "deny", "probe_*": "allow"}, ""),
    (Added(servers=("probe",)), {"*": "deny", "read": "allow", "probe_*": "allow"}, ""),
    (Added(servers=("probe",)), {"probe_*": "allow"}, CANT_SEE),
    (Added(servers=("probe",)), {"*_*": "deny", "p*": "allow"}, '"p*": "allow" among'),
    (Added(servers=("probe",)), {"*_*": "deny", "*_look": "ask"}, '"*_look": "ask" among'),
    (Added(servers=("probe",)), {"*_*": {"x": "deny"}}, CANT_SEE),
    (PLUGIN, {"*": "deny", "read": "allow"}, ""),
    (PLUGIN, {"*": "deny", "probe_*": "allow"}, ""),
    (PLUGIN, {"read": "allow", "*": "deny"}, ""),
    (PLUGIN, {"*_*": "deny"}, "theirs.js may add tools"),
    (PLUGIN, {"*": "deny", "m*": "allow"}, "theirs.js may add tools"),
    (UNREAD, {"*": "deny"}, ""),
    (UNREAD, {"*_*": "deny"}, "can't tell what it adds"),
    (UNREAD, {"*": "deny", "read": "allow"}, 'can\'t tell whether "read": "allow" among'),
])
def test_what_nobody_sees_is_said_only_where_the_items_keys_leave_it_open(there, own, said):
    _, out = made(there, {"permission": own}, tools="Read, mcp__probe")
    assert said in out.partly and (out.partly == "") is (said == "")


def test_a_tool_the_items_keys_close_is_not_said_to_be_left():
    source = {"disallowedTools": "NotebookEdit, SendMessage"}
    assert "NotebookEdit and SendMessage away" in made(**source)[1].partly
    own = {"permission": {"edit": "deny", "task": "deny"}}
    assert made(extra=own, **source)[1].partly == ""
    own = {"permission": {"edit": {"*": "deny", "*.md": "allow"}, "task": "deny"}}
    assert "takes NotebookEdit away" in made(extra=own, **source)[1].partly


# -- what is read --------------------------------------------------------------------------

def write(path: Path, value) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(value if isinstance(value, str) else json.dumps(value))


def test_what_a_person_added_is_read_where_opencode_reads_it(monkeypatch, tmp_path):
    home = harness.opencode_xdg_home()
    write(home / "opencode.json", {"mcp": {"a": {}}, "plugin": ["pkg", ["other", {}]],
                                   "permission": {"bash": {"x *": "deny"}}})
    write(home / "opencode.jsonc", '{// a comment\n "mcp": {"b": {}},'
                                   '"permission": {"bash": {"y *": "ask"}}, }')
    write(paths.home() / ".opencode" / "opencode.json", {"mcp": {"c": {}}})
    write(home / "tools" / "mine.js", "")
    write(home / "tool" / "two.ts", "")
    write(home / "tools" / "notes.md", "")
    write(home / "plugins" / opencode_agents.TURNS_PLUGIN, "")
    write(home / "plugins" / "theirs.ts", "")
    write(tmp_path / "more.json", {"mcp": {"d": {}}})
    monkeypatch.setenv(opencode_agents.CONFIG_FILE_ENV, str(tmp_path / "more.json"))
    found = opencode_agents.added()
    assert set(found.servers) == {"a", "b", "c", "d"} and set(found.tools) == {"mine", "two"}
    assert found.plugins == ("pkg", "other", "theirs.ts")
    assert found.permission == {"bash": {"x *": "deny", "y *": "ask"}}
    assert not found.unread and not found.saw_project


def test_a_projects_own_files_are_read_up_to_its_work_tree(tmp_path):
    top = tmp_path / "repo"
    root = top / "app"
    (top / ".git").mkdir(parents=True)
    write(tmp_path / "opencode.json", {"mcp": {"outside": {}}})
    write(top / "opencode.json", {"mcp": {"top": {}}})
    write(root / ".opencode" / "opencode.jsonc", {"mcp": {"own": {}}})
    write(root / ".opencode" / "tools" / "mine.ts", "")
    found = opencode_agents.added(root)
    assert set(found.servers) == {"top", "own"} and found.tools == ("mine",)
    assert found.saw_project


def test_a_config_that_isnt_one_is_unread_and_a_planned_one_is_read_as_planned():
    path = harness.settings_file("opencode")
    write(path, "{")
    assert opencode_agents.added().unread == (str(path),)
    found = opencode_agents.added(planned={str(path): b'{"mcp": {"new": {}}}'})
    assert found.servers == ("new",) and not found.unread


# -- the rows ------------------------------------------------------------------------------

@pytest.fixture
def lo(loadout_dir):
    kit.configure(loadout_dir)
    config.add_item("moxi", "harnesses", {"name": "opencode",
                                          "skills": "~/.config/opencode/skills",
                                          "agents": "~/.config/opencode/agents"}, by="test")
    return loadout_dir


CLOSED = '[agent.helper.opencode.permission]\n"*_*" = "deny"\n'
SERVER = '[mcp.probe]\ncommand = "probe"\nharnesses = ["opencode"]\n'


def rows(outcome) -> dict[str, tuple[str, str]]:
    return {r.kind: (r.state, r.reason) for r in outcome.rows if r.harness == "opencode"
            and r.kind in ("agent", "mcp")}


def file_of(name: str = "helper") -> Path:
    return harness.opencode_xdg_home() / "agents" / f"{name}.md"


def test_the_row_is_partly_after_the_install_and_at_every_status(lo):
    kit.agent(lo / "agents" / "helper.md", "helper", "tools: Read\n")
    kit.manifest(lo, '[user]\nagents = ["helper"]\n')
    for run in (install.install, install.status, install.install):
        done = run()
        assert done.code == 0, done.text()
        state, reason = rows(done)["agent"]
        assert state == "partly" and "MCP servers a project adds" in reason
        assert "refuses its file tools outside the project's folder" in reason
        assert reason.endswith("a project's own plugin, or a tool file of its own with a name "
                               "of one word, can still give it more")
        assert [r.mendable for r in done.rows if r.harness == "opencode"] == [True]
    kit.manifest(lo, '[user]\nagents = ["helper"]\n' + CLOSED)
    assert rows(install.status())["agent"][0] == "stale"
    install.install()
    assert rows(install.status())["agent"] == ("ok", "")


@pytest.mark.parametrize("mode", ["managed", "if-absent", "off"])
def test_a_server_the_same_run_adds_or_takes_out_is_in_the_file_at_once(lo, mode):
    kit.agent(lo / "agents" / "helper.md", "helper", "tools: Read\n")
    (lo / "global").mkdir(exist_ok=True)
    (lo / "global.md").write_text("Be brief.\n")
    head = f'[global]\nmode = "{mode}"\nfile = "global.md"\n[user]\nagents = ["helper"]\n'
    kit.manifest(lo, head + 'mcp = ["probe"]\n' + CLOSED + SERVER)
    install.install()
    assert "probe_*: deny" in file_of().read_text()
    assert rows(install.status()) == {"agent": ("ok", ""), "mcp": ("ok", "")}
    kit.manifest(lo, head + CLOSED)
    install.install()
    assert "probe_*" not in file_of().read_text()
    assert rows(install.status()) == {"agent": ("ok", "")}


def test_adding_one_server_names_the_install_that_brings_the_agents_along(lo):
    kit.agent(lo / "agents" / "helper.md", "helper", "tools: Read\n")
    kit.agent(lo / "agents" / "plain.md", "plain")
    kit.manifest(lo, '[user]\nagents = ["helper", "plain"]\n' + CLOSED + SERVER)
    install.install()
    kit.manifest(lo, '[user]\nagents = ["helper", "plain"]\nmcp = ["probe"]\n' + CLOSED + SERVER)
    alone = Scope(item=("mcp", "probe"))
    said = "agent helper: opencode's file for it names the MCP servers there and is out of date"
    line, = [line for line in install.install(alone).lines if "out of date" in line]
    assert line.startswith(said) and "run moxi loadout install" in line
    assert rows(install.status(Scope(item=("agent", "helper"))))["agent"][0] == "stale"
    install.install()
    assert not [line for line in install.install(alone).lines if "out of date" in line]


def test_a_server_the_person_adds_later_makes_the_row_stale(lo):
    kit.agent(lo / "agents" / "helper.md", "helper", "tools: Read\n")
    kit.manifest(lo, '[user]\nagents = ["helper"]\n' + CLOSED)
    install.install()
    write(harness.opencode_xdg_home() / "opencode.jsonc", {"mcp": {"late": {}}})
    assert rows(install.status())["agent"][0] == "stale"
    install.install()
    assert "late_*: deny" in file_of().read_text()
    assert rows(install.status())["agent"] == ("ok", "")


def test_a_projects_agent_is_ok_and_denies_the_projects_servers(lo, tmp_path):
    root = tmp_path / "app"
    (root / ".git").mkdir(parents=True)
    write(root / "opencode.json", {"mcp": {"theirs": {}}})
    kit.agent(lo / "agents" / "helper.md", "helper", "tools: Read\n")
    kit.manifest(lo, f'[project.{json.dumps(str(root))}]\nagents = ["helper"]\n')
    install.install()
    want = next(w for w in install.status_plan().plan.wants if w.harness == "opencode")
    assert b"theirs_*: deny" in want.generated[1] and want.partly == ""


def test_an_agent_that_gets_nothing_to_do_loses_its_older_file(lo):
    kit.agent(lo / "agents" / "helper.md", "helper")
    kit.manifest(lo, '[user]\nagents = ["helper"]\n')
    install.install()
    assert kit.placed(file_of())
    generated = install.status_plan().plan.wants
    generated = next(w.generated[0] for w in generated if w.harness == "opencode")
    kit.agent(lo / "agents" / "helper.md", "helper", "tools: Bash(git:*)\n")
    done = install.install(Scope(user=True))
    state, reason = rows(done)["agent"]
    assert state == "off" and "nothing of its tools list (Bash(git:*))" in reason
    assert not file_of().exists() and not generated.exists()
    assert rows(install.status())["agent"][0] == "off"


def test_an_agent_file_never_holds_an_allow_of_loadouts():
    for tools in ("Read", "Bash, Edit, Write", "mcp__*", "Read, mcp__probe"):
        kept = opencode_agents.keep("helper", limits.read({"tools": tools}), {},
                                    Added(servers=("probe", "b"), tools=("mine",)))
        assert set(kept.permission.values()) == {"deny"}
