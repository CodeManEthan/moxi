"""The harness writers: hooks, permission rules and MCP servers per harness, each entry
found by its identity, written once per file, and removed only when loadout added it."""

from __future__ import annotations

import json
import os
import stat
import textwrap
from pathlib import Path
from types import SimpleNamespace

import loadout_kit as kit
import pytest
from moxi_dev.testing import console_script, toml_string

from moxi import paths as core_paths
from moxi_loadout import entries, harness, install, ledger, stores
from moxi_loadout.planner import Scope

HOOK = '''
[hook.guard-rm]
event = "PreToolUse"
matcher = "Bash"
command = "python3 {source}/hooks/guard_rm.py"
timeout = 10
'''
PERMS = '''
[permissions.git-reads]
allow = [{ shell = ["git", "status"] }]
deny = [{ shell = ["rm", "-rf"] }]
claude = { allow = ["WebFetch(domain:docs.python.org)"] }
'''

FAKE_CLAUDE = r'''
import json, os, sys
from pathlib import Path
args = sys.argv[1:]
home = os.environ.get("CLAUDE_CONFIG_DIR")
path = Path(home) / ".claude.json" if home else Path.home() / ".claude.json"
data = json.loads(path.read_text()) if path.exists() else {}
servers = data.setdefault("mcpServers", {})
if args[:2] == ["mcp", "add-json"]:
    value = json.loads(args[-1])
    value.setdefault("type", "stdio")
    servers[args[-2]] = value
elif args[:2] == ["mcp", "remove"]:
    servers.pop(args[-1], None)
path.parent.mkdir(parents=True, exist_ok=True)
path.write_text(json.dumps(data, indent=2))
'''

FAKE_CODEX = r'''
import json, os, sys, tomllib
from pathlib import Path
args = sys.argv[1:]
path = Path(os.environ["CODEX_HOME"]) / "config.toml"
data = tomllib.loads(path.read_text()) if path.exists() else {}
servers = data.setdefault("mcp_servers", {})
if args[:2] == ["mcp", "add"]:
    name, rest, server, env = args[2], args[3:], {}, {}
    while rest:
        flag = rest.pop(0)
        if flag == "--env":
            k, _, v = rest.pop(0).partition("=")
            env[k] = v
        elif flag == "--url":
            server["url"] = rest.pop(0)
        elif flag == "--":
            server["command"], server["args"] = rest[0], rest[1:]
            rest = []
    if env:
        server["env"] = env
    servers[name] = server
elif args[:2] == ["mcp", "remove"]:
    servers.pop(args[2], None)
out = []
for name, s in servers.items():
    out.append(f"[mcp_servers.{name}]")
    out += [f"{k} = {json.dumps(v)}" for k, v in s.items() if k != "env"]
    if "env" in s:
        out.append(f"[mcp_servers.{name}.env]")
        out += [f"{k} = {json.dumps(v)}" for k, v in s["env"].items()]
path.parent.mkdir(parents=True, exist_ok=True)
path.write_text("\n".join(out) + "\n")
'''


@pytest.fixture
def lo(loadout_dir, tmp_path, monkeypatch):
    kit.configure(loadout_dir)
    # These tests mean loadout to run these two, so fakes come before the stand-ins.
    bin_dir = tmp_path / "fake-mcp-bin"
    bin_dir.mkdir()
    for name, body in (("claude", FAKE_CLAUDE), ("codex", FAKE_CODEX)):
        console_script(bin_dir, name, body)
    monkeypatch.setenv("PATH", str(bin_dir) + os.pathsep + os.environ["PATH"])
    return loadout_dir


def write(loadout_dir: Path, text: str) -> None:
    kit.manifest(loadout_dir, textwrap.dedent(text))


def settings() -> Path:
    return harness.claude_home() / "settings.json"


def read(path: Path):
    return json.loads(path.read_text())


def opencode_row() -> None:
    from moxi import config

    config.add_item("moxi", "harnesses", {"name": "opencode",
                                          "skills": "~/.config/opencode/skills",
                                          "agents": "~/.config/opencode/agents"}, by="test")


def states(outcome) -> dict:
    return {(r.kind, r.name, r.harness): r.state for r in outcome.rows}


def test_hooks_and_permissions_go_to_each_harness_one_write_per_file(lo, monkeypatch):
    kit.use_pi()
    write(lo, '[user]\nhooks = ["guard-rm"]\npermissions = ["git-reads"]\n' + HOOK + PERMS)
    settings().parent.mkdir(parents=True)
    settings().write_text('{\n    "model": "opus",\n    "permissions": {"allow": ["Read"]}\n}\n')
    writes = []
    real = harness.write
    monkeypatch.setattr(harness, "write", lambda doc, *a, **k: (writes.append(doc.path),
                                                                 real(doc, *a, **k))[1])
    out = install.install()
    assert out.code == 0, out.text()
    data = read(settings())
    assert data["model"] == "opus"
    group = data["hooks"]["PreToolUse"][0]
    assert group["matcher"] == "Bash"
    assert group["hooks"][0] == {"type": "command", "timeout": 10,
                                 "command": f"python3 {lo}/hooks/guard_rm.py"}
    assert data["permissions"]["allow"] == ["Read", "Bash(git status:*)",
                                            "WebFetch(domain:docs.python.org)"]
    assert data["permissions"]["deny"] == ["Bash(rm -rf:*)"]
    assert settings().read_text().startswith('{\n    "model"')   # four spaces kept
    codex_hooks = read(harness.codex_home() / "hooks.json")
    assert codex_hooks["hooks"]["PreToolUse"][0] == group
    rules = harness.rules_file().read_text()
    assert 'prefix_rule(pattern=["git", "status"], decision="allow")' in rules
    assert 'prefix_rule(pattern=["rm", "-rf"], decision="forbidden")' in rules
    assert writes.count(settings()) == 1
    assert not any("guard-rm" in n for n in out.notes)   # its row says it
    records = ledger.read()["entries"]
    assert {r["kind"] for r in records} == {"hook", "permission", "pi-data", "rules"}
    # A second run finds everything in place and writes nothing.
    writes.clear()
    again = install.install()
    assert again.code == 0 and writes == []
    after = states(install.status())
    # Pi takes both kinds through its extension, and Codex runs a hook only once
    # it is trusted.
    assert {key: state for key, state in after.items() if state != "ok"} == {
        ("hook", "guard-rm", "pi"): "partly",
        ("permissions", "git-reads", "pi"): "partly",
        ("hook", "guard-rm", "codex"): "partly"}


def test_a_raised_timeout_is_modified_and_replace_rewrites_it(lo):
    write(lo, '[user]\nhooks = ["guard-rm"]\n' + HOOK)
    install.install()
    data = read(settings())
    data["hooks"]["PreToolUse"][0]["hooks"][0]["timeout"] = 60
    settings().write_text(json.dumps(data))
    out = install.install()
    assert out.code == 3
    assert states(out)[("hook", "guard-rm", "claude")] == "modified"
    assert read(settings())["hooks"]["PreToolUse"][0]["hooks"][0]["timeout"] == 60
    assert len(read(settings())["hooks"]["PreToolUse"]) == 1   # never a second group
    out = install.install(replace=["hook:guard-rm@claude"])
    assert out.code == 0, out.text()
    assert read(settings())["hooks"]["PreToolUse"][0]["hooks"][0]["timeout"] == 10


def test_an_edited_command_is_modified(lo):
    write(lo, '[user]\nhooks = ["guard-rm"]\n' + HOOK)
    install.install()
    data = read(settings())
    data["hooks"]["PreToolUse"][0]["hooks"][0]["command"] = "true"
    settings().write_text(json.dumps(data))
    assert states(install.status())[("hook", "guard-rm", "claude")] == "modified"


def test_a_permission_string_the_user_had_is_kept_as_theirs(lo):
    settings().parent.mkdir(parents=True)
    settings().write_text('{"permissions": {"allow": ["Bash(git status:*)"]}}')
    write(lo, '[user]\npermissions = ["git-reads"]\n[permissions.git-reads]\n'
              'allow = [{ shell = ["git", "status"] }]\n[permissions.git-reads.claude]\n'
              'allow = []\n')
    assert install.install().code == 0
    record = [r for r in ledger.read()["entries"] if r["kind"] == "permission"][0]
    assert record["prior"] is True
    write(lo, '[user]\npermissions = []\n')
    assert install.install().code == 0
    assert read(settings())["permissions"]["allow"] == ["Bash(git status:*)"]
    assert [r for r in ledger.read()["entries"] if r["kind"] == "permission"] == []


def test_one_string_from_two_items_goes_with_its_last_record(lo):
    two = ('[permissions.a]\nallow = [{ shell = ["ls"] }]\n'
           '[permissions.b]\nallow = [{ shell = ["ls"] }]\n')
    write(lo, '[user]\npermissions = ["a", "b"]\n' + two)
    assert install.install().code == 0
    assert read(settings())["permissions"]["allow"] == ["Bash(ls:*)"]
    write(lo, '[user]\npermissions = ["b"]\n' + two)
    install.install()
    assert read(settings())["permissions"]["allow"] == ["Bash(ls:*)"]
    write(lo, '[user]\npermissions = []\n' + two)
    install.install()
    assert "permissions" not in read(settings())


def test_disabled_and_dropped_items_remove_only_theirs(lo):
    write(lo, '[user]\nhooks = ["guard-rm"]\npermissions = ["git-reads"]\n' + HOOK + PERMS)
    install.install()
    write(lo, '[user]\nhooks = ["guard-rm"]\npermissions = ["git-reads"]\n'
              'disabled = ["hook:guard-rm@codex"]\n' + HOOK + PERMS)
    out = install.install()
    assert out.code == 0, out.text()
    assert states(out)[("hook", "guard-rm", "codex")] == "off"
    assert "hooks" not in read(harness.codex_home() / "hooks.json")
    assert read(settings())["hooks"]["PreToolUse"]
    write(lo, '[user]\nhooks = ["guard-rm"]\n' + HOOK + PERMS)
    install.install()
    assert "permissions" not in read(settings())
    assert not harness.rules_file().exists()
    assert read(settings())["hooks"]["PreToolUse"]


def test_a_lost_ledger_recovers_every_equal_entry(lo):
    write(lo, '[user]\nhooks = ["guard-rm"]\n' + HOOK)
    install.install()
    stores.ledger_path().unlink()
    out = install.install()
    assert out.code == 0
    assert len(read(settings())["hooks"]["PreToolUse"]) == 1


def test_json_with_comments_is_refused_and_its_entries_stand(lo):
    settings().parent.mkdir(parents=True)
    settings().write_text('{\n  // mine\n  "model": "opus"\n}\n')
    before = settings().read_bytes()
    write(lo, '[user]\nhooks = ["guard-rm"]\n' + HOOK)
    out = install.install()
    assert out.code == 3
    assert settings().read_bytes() == before
    assert any("not plain JSON" in line for line in out.lines)
    assert read(harness.codex_home() / "hooks.json")["hooks"]   # the other harness goes on


def test_a_refused_json_file_names_what_loadout_does_about_it(tmp_path):
    """loadout's two lines after the core's: held whole, so a change in the core's
    wording can't drop what loadout says it does."""
    path = tmp_path / "settings.json"
    path.write_text("{ // c }")
    try:
        json.loads("{ // c }")
    except ValueError as exc:
        why = str(exc)
    with pytest.raises(harness.Refused) as refused:
        harness.Doc(path, "json")
    assert str(refused.value) == (f"{path} is not plain JSON ({why}); loadout leaves it, "
                                  "so its entries for this harness are not written")
    path.write_text("[]")
    with pytest.raises(harness.Refused) as refused:
        harness.Doc(path, "json")
    assert str(refused.value) == f"{path} is not a JSON object; loadout leaves it"


def test_a_file_changed_while_planning_is_not_written(lo, monkeypatch):
    write(lo, '[user]\nhooks = ["guard-rm"]\n' + HOOK)
    settings().parent.mkdir(parents=True)
    settings().write_text("{}")
    real = entries._edit

    def edit(doc, a):
        if doc.path == settings():
            settings().write_text('{"theirs": 1}')
        real(doc, a)

    monkeypatch.setattr(entries, "_edit", edit)
    out = install.install()
    assert out.code == 1
    assert read(settings()) == {"theirs": 1}
    assert any("changed while planning" in line for line in out.lines)
    assert not [r for r in ledger.read()["entries"] if r["harness"] == "claude"]


def test_codex_rules_file_edited_by_hand_is_modified(lo):
    write(lo, '[user]\npermissions = ["git-reads"]\n' + PERMS)
    install.install()
    harness.rules_file().write_text(harness.rules_file().read_text() + "# mine\n")
    out = install.install()
    assert out.code == 3
    assert states(out)[("permissions", "*", "codex")] == "modified"


def test_codex_rules_file_saved_with_crlf_line_endings_is_not_edited(lo):
    """Windows editors and git's autocrlf save LF as CRLF; the text is the same."""
    write(lo, '[user]\npermissions = ["git-reads"]\n' + PERMS)
    install.install()
    path = harness.rules_file()
    path.write_bytes(path.read_bytes().replace(b"\n", b"\r\n"))
    out = install.install()
    assert out.code == 0, out.text()
    assert states(out)[("permissions", "*", "codex")] == "ok"
    write(lo, '[user]\npermissions = []\n' + PERMS)
    assert install.install().code == 0
    assert not path.exists()


@pytest.mark.parametrize("given", ["permissions:git-reads@codex", "permissions:git-reads@*"])
def test_replace_by_any_permissions_id_takes_the_edited_rules_file_back(lo, given):
    write(lo, '[user]\npermissions = ["git-reads"]\n' + PERMS)
    install.install()
    wrote = harness.rules_file().read_text()
    harness.rules_file().write_text(wrote + "# mine\n")
    row = [r for r in install.status().rows if r.name == "*"][0]
    assert "--replace permissions:git-reads@codex" in row.reason
    out = install.install(replace=[given])
    assert out.code == 0, out.text()
    assert harness.rules_file().read_text() == wrote
    # Once no item writes rules, an edited file is removed by the same form.
    harness.rules_file().write_text(wrote + "# mine\n")
    write(lo, '[user]\npermissions = []\n' + PERMS)
    row = [r for r in install.status().rows if r.name == "*"][0]
    assert row.state == "modified" and "--replace permissions:" in row.reason
    assert install.install(replace=[given]).code == 0
    assert not harness.rules_file().exists()


def test_mcp_through_the_clis_read_back(lo):
    write(lo, '[user]\nmcp = ["docs"]\n[mcp.docs]\ncommand = "uvx"\n'
              'args = ["docs-mcp", "--root", "{source}/docs"]\nenv = { TOKEN = "t" }\n')
    out = install.install()
    assert out.code == 0, out.text()
    claude = read(harness.claude_json())["mcpServers"]["docs"]
    assert claude["args"] == ["docs-mcp", "--root", f"{lo}/docs"]
    import tomllib

    codex = tomllib.loads((harness.codex_home() / "config.toml").read_text())
    assert codex["mcp_servers"]["docs"]["env"] == {"TOKEN": "t"}
    # The value the CLI normalised (a `type` added) reads ok.
    assert set(r.state for r in install.status().rows) == {"ok"}
    rec = [r for r in ledger.read()["entries"] if r["harness"] == "claude"][0]
    assert rec["written"]["type"] == "stdio" and "type" in rec["sent"]
    write(lo, '[user]\nmcp = []\n')
    assert install.install().code == 0
    assert read(harness.claude_json())["mcpServers"] == {}


def test_a_missing_cli_refuses_that_harness_mcp(lo, monkeypatch):
    import shutil

    real = shutil.which
    monkeypatch.setattr(shutil, "which", lambda n: None if n == "codex" else real(n))
    write(lo, '[user]\nmcp = ["docs"]\n[mcp.docs]\ncommand = "uvx"\n')
    out = install.install()
    assert out.code == 3
    assert states(out)[("mcp", "docs", "codex")] == "blocked"
    assert states(out)[("mcp", "docs", "claude")] == "ok"


def test_opencode_permissions_and_mcp_go_in_opencode_json(lo):
    opencode_row()
    write(lo, '[user]\npermissions = ["git-reads"]\nmcp = ["docs"]\nhooks = ["guard-rm"]\n'
              + HOOK + PERMS + '[permissions.git-reads.opencode]\nedit = "ask"\n'
              '[mcp.docs]\nurl = "https://example.invalid/mcp"\n'
              'harnesses = ["opencode"]\n')
    out = install.install()
    assert out.code == 0, out.text()
    data = read(harness.settings_file("opencode"))
    assert data["permission"] == {"bash": {"git status *": "allow", "rm -rf *": "deny"},
                                  "edit": "ask"}
    assert data["mcp"]["docs"] == {"type": "remote", "url": "https://example.invalid/mcp"}
    hook = next(r for r in out.rows if (r.kind, r.harness) == ("hook", "opencode"))
    assert (hook.state, hook.reason) == ("off", "OpenCode takes no hooks; it extends by plugins")
    assert not any("guard-rm" in n and "opencode" in n for n in out.notes)
    data["permission"]["edit"] = "allow"
    harness.settings_file("opencode").write_text(json.dumps(data))
    assert states(install.status())[("permissions", "git-reads", "opencode")] == "modified"


def test_another_value_under_the_key_is_blocked_then_taken_over(lo):
    opencode_row()
    path = harness.settings_file("opencode")
    path.parent.mkdir(parents=True)
    path.write_text('{"mcp": {"docs": {"type": "local", "command": ["mine"]}}}')
    write(lo, '[user]\nmcp = ["docs"]\n[mcp.docs]\nurl = "https://example.invalid/m"\n'
              'harnesses = ["opencode"]\n')
    out = install.install()
    assert out.code == 3 and states(out)[("mcp", "docs", "opencode")] == "blocked"
    [row] = [r for r in install.status().rows if (r.kind, r.harness) == ("mcp", "opencode")]
    assert row.replaceable and row.as_json()["replaceable"] is True
    out = install.install(replace=["mcp:docs@opencode"])
    assert out.code == 0
    assert read(path)["mcp"]["docs"]["url"] == "https://example.invalid/m"
    backups = list((stores.backups_dir() / "opencode").iterdir())
    assert backups
    if os.name == "posix":  # Windows keeps no mode bits
        assert stat.S_IMODE(backups[0].stat().st_mode) == 0o600
    assert b"mine" in backups[0].read_bytes()


def test_backups_are_pruned_to_keep(lo):
    from moxi import config

    config.set_value("loadout", "backups.keep", "2", by="test")
    for n in range(4):
        cmd = f"echo {n}"
        write(lo, f'[user]\nhooks = ["h"]\n[hook.h]\nevent = "Stop"\ncommand = "{cmd}"\n'
                  'harnesses = ["claude"]\n')
        install.install()
    assert len(list((stores.backups_dir() / "claude").iterdir())) == 2


def test_scoped_runs_apply_only_their_entries(lo, tmp_path):
    root = tmp_path / "app"
    root.mkdir()
    write(lo, f'[user]\nhooks = ["guard-rm"]\npermissions = ["git-reads"]\n'
              f'[project.{toml_string(root)}]\n' + HOOK + PERMS)
    assert install.install(Scope(projects=(str(root),))).code == 0
    assert not settings().exists()
    assert install.install(Scope(item=("hook", "guard-rm"))).code == 0
    assert "permissions" not in read(settings())
    assert install.install(Scope(user=True)).code == 0
    assert read(settings())["permissions"]


def test_no_lock_file_lands_in_a_harness_home(lo):
    write(lo, '[user]\nhooks = ["guard-rm"]\nmcp = ["docs"]\n' + HOOK +
              '[mcp.docs]\ncommand = "uvx"\n')
    install.install()
    for home in (harness.claude_home(), harness.codex_home()):
        assert not [p for p in home.rglob("*.lock")]


def test_a_tilde_in_claude_config_dir_puts_settings_and_mcp_file_under_the_home(
        lo, monkeypatch, tmp_path):
    home = Path(os.environ["HOME"])
    work = tmp_path / "work"
    work.mkdir()
    monkeypatch.chdir(work)   # where a `~` taken literally would land
    given = {"HOME": "/given/home", "USERPROFILE": "/given/home", "CLAUDE_CONFIG_DIR": "~/cc"}
    assert harness.claude_home(given) / "settings.json" == Path("/given/home/cc/settings.json")
    assert harness.claude_json(given) == Path("/given/home/cc/.claude.json")
    monkeypatch.setenv("CLAUDE_CONFIG_DIR", "~/cc")
    assert harness.settings_file("claude") == home / "cc" / "settings.json"
    assert harness.claude_json() == home / "cc" / ".claude.json"
    write(lo, '[user]\nhooks = ["guard-rm"]\n' + HOOK)
    out = install.install()
    assert out.code == 0, out.text()
    assert read(home / "cc" / "settings.json")["hooks"]["PreToolUse"]
    assert list(work.iterdir()) == []


SHAPES = {
    # OpenCode's published config takes a whole permission as one action, and a tool's
    # permission as one action in place of an object of patterns.
    "opencode-permission-one-action": ("opencode", '{"permission": "ask"}'),
    "opencode-bash-one-action": ("opencode", '{"permission": {"bash": "ask"}}'),
    # Claude's hooks hold a list of groups per event, never an object.
    "claude-hook-event-object": ("claude", '{"hooks": {"PreToolUse": {}}}'),
}


@pytest.mark.parametrize("shape", SHAPES)
def test_a_file_shaped_otherwise_is_refused_for_its_harness_alone(lo, shape):
    opencode_row()
    harness_name, text = SHAPES[shape]
    path = harness.settings_file(harness_name)
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(text)
    before = path.read_bytes()
    kit.skill(lo / "skills", "review")
    write(lo, '[user]\nskills = ["review"]\nhooks = ["guard-rm"]\n'
              'permissions = ["git-reads"]\n' + HOOK + PERMS)
    out = install.install()
    assert out.code == 3, out.text()
    assert path.read_bytes() == before
    said = [line for line in out.lines if str(path) in line]
    assert len(said) == 1 and "loadout leaves it" in said[0]
    assert {r.state for r in out.rows if r.harness == harness_name
            and r.kind in ("hook", "permissions") and r.state != "off"} == {"blocked"}
    # Every other harness's entries are written and recorded, and the skill is placed.
    recorded = {(r["harness"], r["kind"]) for r in ledger.read()["entries"]}
    other = "codex" if harness_name == "claude" else "claude"
    assert (other, "hook") in recorded
    assert not any(h == harness_name for h, _ in recorded)
    assert (kit.claude() / "review").exists()
    # Once the file reads as loadout expects, the next install writes it.
    path.write_text("{}")
    assert install.install().code == 0


TWO = ('[permissions.a]\nallow = [{ shell = ["git", "status"] }]\nharnesses = ["claude"]\n'
       '[permissions.b]\nallow = [{ shell = ["git", "status"] }]\nharnesses = ["claude"]\n')
SHARED = "Bash(git status:*)"


def allowed() -> list:
    return read(settings()).get("permissions", {}).get("allow", [])


def recorded_items() -> set:
    return {r["item"] for r in ledger.read()["entries"] if r["kind"] == "permission"}


def test_a_shared_entry_added_alone_is_recorded_and_outlives_its_first_item(lo):
    write(lo, '[user]\npermissions = ["a"]\n' + TWO)
    assert install.install().code == 0
    # Adding b runs b's scope alone: b's entry is a's, already there, and b keeps a record.
    write(lo, '[user]\npermissions = ["a", "b"]\n' + TWO)
    assert install.install(Scope(item=("permissions", "b"))).code == 0
    assert recorded_items() == {"permissions:a", "permissions:b"}
    # Removing a runs a's scope alone, and b still wants the entry.
    write(lo, '[user]\npermissions = ["b"]\n' + TWO)
    assert install.install(Scope(item=("permissions", "a"))).code == 0
    assert allowed() == [SHARED]
    assert install.status().code == 0
    write(lo, '[user]\npermissions = []\n' + TWO)
    assert install.install().code == 0
    assert "permissions" not in read(settings())


def test_a_shared_entry_whose_leader_is_pending_is_written_by_its_own_scope(lo):
    write(lo, '[user]\npermissions = ["a"]\n' + TWO)
    install.install()
    settings().write_text("{}")   # a's entry is gone: a would add it again
    write(lo, '[user]\npermissions = ["a", "b"]\n' + TWO)
    assert install.install(Scope(item=("permissions", "b"))).code == 0
    assert allowed() == [SHARED]
    assert "permissions:b" in recorded_items()
    assert install.status().code == 0


@pytest.mark.parametrize("how", ["remove", "disable"])
def test_a_scoped_run_never_takes_an_entry_another_listed_item_wants(lo, how):
    write(lo, '[user]\npermissions = ["a"]\n' + TWO)
    install.install()
    # b is listed by hand and has never run; a goes, by its own scope.
    gone = 'disabled = ["permissions:a@claude"]\n' if how == "disable" else ""
    listed = '"a", "b"' if how == "disable" else '"b"'
    write(lo, f'[user]\npermissions = [{listed}]\n{gone}' + TWO)
    assert install.install(Scope(item=("permissions", "a"))).code == 0
    assert allowed() == [SHARED]
    assert install.status().code == 0
    # A whole run hands the entry to b, which then takes it out with its last record.
    assert install.install().code == 0
    assert recorded_items() == {"permissions:b"}
    write(lo, f'[user]\npermissions = []\n' + TWO)
    assert install.install().code == 0
    assert "permissions" not in read(settings())


def test_a_gone_hook_is_not_taken_for_an_edit_of_another_items_group(lo):
    hooks = ('[hook.a]\nevent = "PreToolUse"\nmatcher = "Bash"\ncommand = "echo a"\n'
             'harnesses = ["claude"]\n'
             '[hook.b]\nevent = "PreToolUse"\nmatcher = "Bash"\ncommand = "echo b"\n'
             'harnesses = ["claude"]\n')
    write(lo, '[user]\nhooks = ["a", "b"]\n' + hooks)
    assert install.install().code == 0

    def drop_a():
        data = read(settings())
        data["hooks"]["PreToolUse"] = [g for g in data["hooks"]["PreToolUse"]
                                       if g["hooks"][0]["command"] != "echo a"]
        settings().write_text(json.dumps(data))

    drop_a()
    assert states(install.status())[("hook", "a", "claude")] == "missing"
    assert install.install().code == 0
    assert len(read(settings())["hooks"]["PreToolUse"]) == 2
    drop_a()
    write(lo, '[user]\nhooks = ["b"]\n' + hooks)
    assert install.install().code == 0
    assert [r["item"] for r in ledger.read()["entries"]] == ["hook:b"]


# -- a hook's trust in Codex ---------------------------------------------------------------

def hook_rows(outcome) -> dict:
    return {r.name: (r.state, r.reason, r.mendable) for r in outcome.rows
            if (r.kind, r.harness) == ("hook", "codex")}


def trust(*places: tuple[str, int]) -> None:
    """Trust Codex's hooks at `places`, each an event and a group's number, as they stand."""
    codex_user = pytest.importorskip("moxi_turns.codex_user")

    path = codex_user.codex_dir() / "hooks.json"
    held = json.loads(path.read_text(encoding="utf-8"))["hooks"]
    (path.parent / "config.toml").write_text("".join(
        f"[hooks.state.{toml_string(codex_user.trust_key(path, n, event=event))}]\n"
        f'trusted_hash = "{codex_user.hook_hash(event, held[event][n])}"\n'
        for event, n in places), encoding="utf-8")


def mcp_hook(name: str, command: str = "true") -> str:
    return (f'[hook.{name}]\nevent = "PreToolUse"\nmatcher = "mcp__probe__.*"\n'
            f'command = "{command}"\n')


def test_a_matcher_the_person_can_write_for_codex_too_is_theirs_to_mend(lo):
    pytest.importorskip("moxi_turns")
    def hook(name: str, matcher: str) -> str:
        return (f'[hook.{name}]\nevent = "PreToolUse"\nmatcher = "{matcher}"\n'
                'command = "true"\n')

    write(lo, '[user]\nhooks = ["none", "some"]\n' + hook("none", "mcp__a-b__.*")
          + hook("some", "mcp__c__x, mcp__d__y|mcp__e__z"))
    install.install()
    state, reason, mendable = hook_rows(install.status())["none"]
    assert (state, mendable) == ("off", True) and "mcp__a[-_]b__.*" in reason
    trust(("PreToolUse", 0))
    state, reason, mendable = hook_rows(install.status())["some"]
    assert (state, mendable) == ("partly", True) and reason.startswith(
        "mcp__c__x and mcp__d__y calls don't reach it")


def test_a_codex_hook_is_ok_only_once_trusted_and_whole(lo):
    pytest.importorskip("moxi_turns")
    write(lo, '[user]\nhooks = ["a", "guard-rm", "note", "read"]\n' + mcp_hook("a") + HOOK
          + '[hook.note]\nevent = "Notification"\ncommand = "true"\n'
            '[hook.read]\nevent = "PreToolUse"\nmatcher = "Read"\ncommand = "true"\n')
    done = hook_rows(install.install())
    state, reason, mendable = done["a"]
    assert (state, mendable) == ("partly", True)
    assert reason == ("codex skips it until you trust it: start codex in a terminal, type "
                      "/hooks and trust it there")
    state, reason, mendable = done["guard-rm"]
    assert (state, mendable) == ("partly", True)
    assert reason.endswith("; text typed into a shell that is already running doesn't reach it")
    assert done["note"][:2] == ("off", "codex starts no hook on Notification")
    assert done["read"][0] == "off"
    held = json.loads((harness.home("codex") / "hooks.json").read_text())["hooks"]
    assert list(held) == ["PreToolUse"] and len(held["PreToolUse"]) == 2
    trust(("PreToolUse", 0), ("PreToolUse", 1))
    after = install.status()
    assert after.code == 0 and hook_rows(after)["a"] == ("ok", "", False)
    assert hook_rows(after)["guard-rm"] == (
        "partly", "text typed into a shell that is already running doesn't reach it", False)


def test_a_hook_that_changes_or_moves_up_is_no_longer_trusted(lo):
    pytest.importorskip("moxi_turns")
    write(lo, '[user]\nhooks = ["a", "b"]\n' + mcp_hook("a") + mcp_hook("b", "false"))
    install.install()
    trust(("PreToolUse", 0), ("PreToolUse", 1))
    assert {s for s, *_ in hook_rows(install.status()).values()} == {"ok"}
    config = harness.home("codex") / "config.toml"
    before = config.read_bytes()
    write(lo, '[user]\nhooks = ["b"]\n' + mcp_hook("b", "false"))
    done = hook_rows(install.install())   # b takes a's place
    assert done["b"][0] == "partly" and "what you trusted at its place" in done["b"][1]
    assert config.read_bytes() == before   # loadout writes no trust
    trust(("PreToolUse", 0))
    config.write_text(config.read_text() + "enabled = false\n")
    assert "it is switched off in codex" in hook_rows(install.status())["b"][1]
    trust(("PreToolUse", 0))
    config.write_text(config.read_text() + "[features]\nhooks = false\n")
    assert "every hook is off in codex" in hook_rows(install.status())["b"][1]
    config.write_text("not toml")
    state, reason, mendable = hook_rows(install.status())["b"]
    assert (state, mendable) == ("partly", False)   # no act of theirs in codex would clear it
    assert reason.startswith("codex skips it until you trust it (start codex in a terminal, ")
    assert "loadout can't tell whether you have (" in reason


def with_own_hooks(*commands: str) -> Path:
    """Codex's `hooks.json`, with hooks of the person's own below loadout's."""
    path = harness.home("codex") / "hooks.json"
    held = json.loads(path.read_text(encoding="utf-8"))
    held["hooks"]["PreToolUse"] += [{"hooks": [{"type": "command", "command": command}]}
                                    for command in commands]
    path.write_text(json.dumps(held), encoding="utf-8")
    return path


def moved(outcome) -> list[str]:
    return [line for line in outcome.lines if "moved up" in line]


def test_taking_a_hook_out_says_how_many_others_lose_their_trust(lo):
    pytest.importorskip("moxi_turns")
    write(lo, '[user]\nhooks = ["a", "b"]\n' + mcp_hook("a") + mcp_hook("b", "false"))
    assert moved(install.install()) == []
    path = with_own_hooks("one", "two", "three")
    trust(*(("PreToolUse", n) for n in range(4)))   # not the last one, which nobody trusted
    assert moved(install.install()) == []
    write(lo, '[user]\nhooks = ["b"]\n' + mcp_hook("b", "false"))
    assert moved(install.install(dry_run=True)) == []
    assert moved(install.install()) == [
        f"2 hooks in {path} that aren't loadout's moved up as loadout's went, and codex keeps "
        "trust by a hook's place: it skips them until you trust them there again (start codex "
        "in a terminal, type /hooks)"]
    assert moved(install.install()) == []


def test_a_hook_taken_out_below_the_others_moves_none(lo):
    pytest.importorskip("moxi_turns")
    path = harness.home("codex") / "hooks.json"
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text('{"hooks": {"PreToolUse": []}}')
    with_own_hooks("one")
    write(lo, '[user]\nhooks = ["a"]\n' + mcp_hook("a"))
    install.install()
    trust(("PreToolUse", 0), ("PreToolUse", 1))
    write(lo, "[user]\n")
    assert moved(install.install()) == []
    assert len(json.loads(path.read_text())["hooks"]["PreToolUse"]) == 1


def test_without_turns_a_hook_taken_out_says_what_may_have_lost_its_trust(lo, monkeypatch):
    from moxi import modules

    write(lo, '[user]\nhooks = ["a"]\n' + mcp_hook("a"))
    install.install()
    with_own_hooks("one")
    load = modules.load
    monkeypatch.setattr(modules, "load", lambda name, *a, **k: SimpleNamespace(
        ok=False, api=None) if name == "turns" else load(name, *a, **k))
    write(lo, "[user]\n")
    line, = moved(install.install())
    assert line.startswith("1 hook in ") and "that isn't loadout's moved up" in line
    assert "it skips it, if you had trusted it, until you trust it there again" in line


@pytest.mark.parametrize("found, needs", [
    (SimpleNamespace(ok=False, api=None), "without Moxi's turns module"),
    (SimpleNamespace(ok=True, api=SimpleNamespace()),
     "without a newer version of Moxi's turns module"),
])
def test_without_turns_a_codex_hooks_trust_cant_be_told(lo, monkeypatch, found, needs):
    from moxi import modules

    write(lo, '[user]\nhooks = ["a"]\n' + mcp_hook("a"))
    load = modules.load
    monkeypatch.setattr(modules, "load", lambda name, *a, **k: found if name == "turns"
                        else load(name, *a, **k))
    state, reason, mendable = hook_rows(install.install())["a"]
    assert (state, mendable) == ("partly", False)
    assert reason == ("codex skips it until you trust it (start codex in a terminal, type /hooks "
                      f"and trust it there), and loadout can't tell whether you have {needs}")


def test_a_hook_that_reaches_nothing_any_more_goes_from_the_file(lo):
    write(lo, '[user]\nhooks = ["a"]\n' + mcp_hook("a"))
    install.install()
    write(lo, '[user]\nhooks = ["a"]\n' + mcp_hook("a").replace("mcp__probe__.*", "Read"))
    assert hook_rows(install.install())["a"][0] == "off"
    path = harness.home("codex") / "hooks.json"
    assert not path.exists() or "hooks" not in json.loads(path.read_text())
