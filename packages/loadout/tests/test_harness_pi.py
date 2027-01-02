"""Pi's loadout files, skills and MCP name boundary."""

from __future__ import annotations

import json
import os
from pathlib import Path

import loadout_kit as kit
from moxi import modules
from moxi_dev.testing import toml_string

from moxi_loadout import harness, install


def _configure(loadout_dir: Path) -> Path:
    kit.configure(loadout_dir)
    kit.skill(loadout_dir / "skills", "review")
    kit.skill(loadout_dir / "skills", "deploy")
    kit.agent(loadout_dir / "agents" / "helper.md", "helper")
    return loadout_dir


def _states(outcome) -> dict[tuple[str, str, str, str | None], str]:
    return {(row.kind, row.name, row.harness, row.scope): row.state
            for row in outcome.rows}


def test_pi_takes_the_global_file_and_user_and_project_skills(
        loadout_dir, tmp_path, monkeypatch):
    loadout_dir = _configure(loadout_dir)
    agent_dir = tmp_path / "pi-agent"
    project = tmp_path / "app"
    project.mkdir()
    monkeypatch.setenv("PI_CODING_AGENT_DIR", str(agent_dir))
    kit.use_pi()
    (loadout_dir / "global.md").write_text("Keep it short.\n", encoding="utf-8")
    kit.manifest(
        loadout_dir,
        f'''[global]
mode = "managed"
[user]
skills = ["review"]
agents = ["helper"]
[project.{toml_string(project)}]
skills = ["deploy"]
agents = ["helper"]
''',
    )

    outcome = install.install()

    assert outcome.code == 0, outcome.text()
    assert "Keep it short." in (agent_dir / "AGENTS.md").read_text(encoding="utf-8")
    assert kit.placed(agent_dir / "skills" / "review",
                      loadout_dir / "skills" / "review")
    assert kit.placed(project / ".pi" / "skills" / "deploy",
                      loadout_dir / "skills" / "deploy")
    states = _states(outcome)
    assert states[("agent", "helper", "pi", "user")] == "off"
    assert states[("agent", "helper", "pi", str(project))] == "off"


def test_pi_writes_only_unregistered_mcp_servers(
        loadout_dir, tmp_path, monkeypatch, site):
    loadout_dir = _configure(loadout_dir)
    agent_dir = tmp_path / "pi-agent"
    monkeypatch.setenv("PI_CODING_AGENT_DIR", str(agent_dir))
    site.module(
        "turns",
        API="'moxi_turns.api'",
        files={
            "api.py": '''
def mcp_server_names(harness, *, cwd, env):
    assert harness == "pi"
    assert cwd
    assert env is not None
    return {"mymod-tools": "mymod", "mymod": "mymod", "comms": "comms"}
''',
        },
    )
    kit.manifest(
        loadout_dir,
        '''[user]
hooks = ["guard"]
permissions = ["reads"]
mcp = ["docs", "mymod-tools", "mymod", "comms"]
[hook.guard]
event = "PreToolUse"
command = "guard"
harnesses = ["pi"]
[permissions.reads]
allow = [{ shell = ["git", "status"] }]
harnesses = ["pi"]
[mcp.docs]
command = "docs-mcp"
harnesses = ["pi"]
[mcp.mymod-tools]
command = "mymod-tools-mcp"
harnesses = ["pi"]
[mcp.mymod]
command = "mymod-mcp"
harnesses = ["pi"]
[mcp.comms]
command = "comms-mcp"
harnesses = ["pi"]
''',
    )

    outcome = install.install()

    assert outcome.code == 3
    assert json.loads((agent_dir / "mcp.json").read_text(encoding="utf-8")) == {
        "mcpServers": {
            "docs": {"args": [], "command": "docs-mcp", "env": {}},
        },
    }
    states = _states(outcome)
    for name in ("mymod-tools", "mymod", "comms"):
        assert states[("mcp", name, "pi", "user")] == "blocked"
    assert {(r.name, r.state) for r in outcome.rows if r.name in ("guard", "reads")} == {
        ("guard", "partly"), ("reads", "blocked")}
    assert any("No live run has shown" in r.reason for r in outcome.rows
               if r.name == "guard")
    assert any("turns" in r.reason for r in outcome.rows if r.name == "reads")
    assert not any("guard" in note or "reads" in note for note in outcome.notes)


def test_pi_writes_the_same_mcp_name_without_turns(
        loadout_dir, tmp_path, monkeypatch, site):
    loadout_dir = _configure(loadout_dir)
    agent_dir = tmp_path / "pi-agent"
    monkeypatch.setenv("PI_CODING_AGENT_DIR", str(agent_dir))
    kit.manifest(loadout_dir, '''[user]
mcp = ["comms"]
[mcp.comms]
url = "https://example.invalid/mcp"
harnesses = ["pi"]
''')

    outcome = install.install()

    assert outcome.code == 0, outcome.text()
    assert json.loads((agent_dir / "mcp.json").read_text(encoding="utf-8")) == {
        "mcpServers": {"comms": {"url": "https://example.invalid/mcp"}},
    }


def test_pi_removes_its_entry_when_the_mcp_name_becomes_registered(
        loadout_dir, tmp_path, monkeypatch, site):
    loadout_dir = _configure(loadout_dir)
    agent_dir = tmp_path / "pi-agent"
    mcp_file = agent_dir / "mcp.json"
    monkeypatch.setenv("PI_CODING_AGENT_DIR", str(agent_dir))
    kit.manifest(loadout_dir, '''[user]
mcp = ["comms"]
[mcp.comms]
url = "https://example.invalid/mcp"
harnesses = ["pi"]
''')
    assert install.install().code == 0
    data = json.loads(mcp_file.read_text(encoding="utf-8"))
    data["mcpServers"]["mine"] = {"url": "https://mine.example.invalid/mcp"}
    mcp_file.write_text(json.dumps(data), encoding="utf-8")
    site.module(
        "turns",
        API="'moxi_turns.api'",
        files={
            "api.py": '''
def mcp_server_names(harness, *, cwd, env):
    return {"comms": "comms"}
''',
        },
    )
    modules.reset()

    outcome = install.install()

    assert outcome.code == 3
    assert json.loads(mcp_file.read_text(encoding="utf-8")) == {
        "mcpServers": {"mine": {"url": "https://mine.example.invalid/mcp"}},
    }
    assert _states(outcome)[("mcp", "comms", "pi", "user")] == "blocked"


def test_pi_hooks_and_rules_stand_through_the_extension(
        loadout_dir, tmp_path, monkeypatch):
    loadout_dir = _configure(loadout_dir)
    agent_dir = tmp_path / "pi-agent"
    monkeypatch.setenv("PI_CODING_AGENT_DIR", str(agent_dir))
    kit.use_pi()
    kit.manifest(loadout_dir, '''[user]
hooks = ["guard"]
permissions = ["reads"]
[hook.guard]
event = "PreToolUse"
matcher = "Bash"
command = "guard"
harnesses = ["pi"]
[permissions.reads]
deny = [{ shell = ["curl"] }]
ask = [{ shell = ["git", "push"] }]
harnesses = ["pi"]
''')
    outcome = install.install()
    assert outcome.code == 0, outcome.text()
    ext = agent_dir / "extensions" / "moxi-loadout"
    assert (ext / "index.ts").is_file()
    data = json.loads((ext / "moxi-loadout.json").read_text(encoding="utf-8"))
    assert data["hooks"]["guard"]["descriptors"][0]["pi_event"] == "tool_call"
    assert data["hooks"]["guard"]["descriptors"][0]["tools"] == ["bash", "powershell"]
    assert data["rules"]["reads"]["runner"].endswith("moxi-loadout-hook")
    from moxi_loadout import stores

    table = json.loads(stores.hooks_path().read_text(encoding="utf-8"))
    assert table["pi"]["guard"]["event"] == "PreToolUse"
    assert table["rules"] == {"reads": {"ask": [["git", "push"]], "deny": [["curl"]]}}
    states = _states(outcome)
    assert states[("hook", "guard", "pi", "user")] == "partly"
    assert states[("permissions", "reads", "pi", "user")] == "partly"
    # A second install writes nothing and keeps both rows.
    again = install.install()
    assert again.code == 0, again.text()
    assert _states(again)[("hook", "guard", "pi", "user")] == "partly"
    # Taking the items out takes the extension and its folder with them.
    kit.manifest(loadout_dir, "[user]\n")
    removed = install.install()
    assert removed.code == 0, removed.text()
    assert not ext.exists()
    assert (agent_dir / "extensions").is_dir()


def test_pi_rules_without_turns_read_blocked(loadout_dir, tmp_path, monkeypatch):
    loadout_dir = _configure(loadout_dir)
    agent_dir = tmp_path / "pi-agent"
    monkeypatch.setenv("PI_CODING_AGENT_DIR", str(agent_dir))
    kit.use_pi()
    kit.manifest(loadout_dir, '''[user]
permissions = ["reads"]
[permissions.reads]
deny = [{ shell = ["curl"] }]
harnesses = ["pi"]
''')
    from moxi_loadout import shell_rules

    monkeypatch.setattr(shell_rules, "reader", lambda: None)
    outcome = install.install()
    states = _states(outcome)
    assert states[("permissions", "reads", "pi", "user")] == "blocked"
    row = next(r for r in outcome.rows if r.name == "reads" and r.harness == "pi")
    assert "turns" in row.reason


def test_pi_agent_dir_uses_the_cores_file_url_reader(
        loadout_dir, tmp_path, monkeypatch):
    loadout_dir = _configure(loadout_dir)
    agent_dir = tmp_path / "pi agent"
    monkeypatch.setenv("PI_CODING_AGENT_DIR", agent_dir.as_uri())
    kit.use_pi()
    kit.manifest(loadout_dir, '[user]\nskills = ["review"]\n')

    outcome = install.install()

    assert outcome.code == 0, outcome.text()
    assert harness.pi_home() == agent_dir
    assert kit.placed(agent_dir / "skills" / "review",
                      loadout_dir / "skills" / "review")
