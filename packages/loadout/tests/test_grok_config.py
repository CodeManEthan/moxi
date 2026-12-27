"""Grok's permission rules and MCP servers, which go into the person's own `config.toml`."""

from __future__ import annotations

import json
import tomllib

import loadout_kit as kit
import pytest

from moxi_loadout import entries, grok_config, harness, install, ledger, teardown

MINE = """\
# mine
[ui] # look
theme = "dark"

[mcp_servers.other]
command = "other"
"""
ITEMS = """
[permissions.git]
harnesses = ["grok"]
allow = [{ shell = ["git", "status"] }]
ask = [{ shell = ["git", "push"] }]
deny = [{ shell = ["rm", "-rf"] }]
[permissions.git.grok]
allow = ["Read(/srv/**)"]
[mcp.docs]
harnesses = ["grok"]
command = "docs-mcp"
args = ["--dir", "{source}"]
env = { KEY = "${DOCS_KEY}" }
[mcp.web]
harnesses = ["grok"]
url = "https://example.com/mcp"
headers = { Authorization = "Bearer ${WEB_KEY}" }
"""
USER = '[user]\npermissions = ["git"]\nmcp = ["docs", "web"]\n'


@pytest.fixture
def loadout(loadout_dir):
    kit.configure(loadout_dir)
    kit.manifest(loadout_dir, USER + ITEMS)
    return loadout_dir


def _path():
    return harness.home("grok") / "config.toml"


def _write(text: str) -> bytes:
    _path().parent.mkdir(parents=True, exist_ok=True)
    _path().write_bytes(text.encode())
    return _path().read_bytes()


def _data() -> dict:
    return tomllib.loads(_path().read_text(encoding="utf-8"))


def _rows(outcome) -> dict:
    out: dict = {}
    for r in outcome.rows:
        if r.harness == "grok":
            out.setdefault((r.kind, r.name), []).append(r)
    return out


def _states(outcome) -> dict:
    return {f"{kind}:{name}": {r.state for r in rows}
            for (kind, name), rows in _rows(outcome).items()}


OK = {"permissions:git": {"ok"}, "mcp:docs": {"ok"}, "mcp:web": {"ok"}}


def test_rules_and_servers_go_in_and_come_out(loadout):
    before = _write(MINE)
    outcome = install.install()
    assert outcome.code == 0, outcome.text()
    assert _states(outcome) == _states(install.status()) == OK
    data = _data()
    assert data["permission"] == {
        "allow": ["Bash(git status:*)", "Read(/srv/**)"],
        "ask": ["Bash(git push:*)"], "deny": ["Bash(rm -rf:*)"]}
    assert data["mcp_servers"]["docs"] == {
        "command": "docs-mcp", "args": ["--dir", str(loadout)], "env": {"KEY": "${DOCS_KEY}"}}
    assert data["mcp_servers"]["web"] == {
        "url": "https://example.com/mcp", "headers": {"Authorization": "Bearer ${WEB_KEY}"}}
    there = _path().read_bytes()
    assert install.install().code == 0
    assert _path().read_bytes() == there
    assert teardown.teardown(say=lambda line: None) == 0
    assert _path().read_bytes() == before


@pytest.mark.parametrize("tool", ["Edit", "Grep", "Read", "Write"])
@pytest.mark.parametrize("action", ["deny", "ask"])
def test_windows_reports_partial_file_rules_even_with_git_bash(loadout, monkeypatch, tool, action):
    _check_file_rule(loadout, monkeypatch, "win32", action, f"{tool}(secret.*)",
                     reason="Grok's file tools obey the rule, but PowerShell commands can "
                            "bypass it on Windows")


@pytest.mark.parametrize("platform", ["darwin", "linux", "win32"])
@pytest.mark.parametrize("tool", ["Edit", "Read", "Write"])
@pytest.mark.parametrize("action", ["deny", "ask"])
def test_bare_file_rules_report_partial_coverage_only_on_windows(
        loadout, monkeypatch, platform, tool, action):
    reason = ("Grok's file tools obey the rule, but PowerShell commands can "
              "bypass it on Windows") if platform == "win32" else ""
    _check_file_rule(loadout, monkeypatch, platform, action, tool, reason=reason)


@pytest.mark.parametrize("platform", ["darwin", "linux", "win32"])
@pytest.mark.parametrize("action", ["deny", "ask"])
@pytest.mark.parametrize("rule", ["Glob", "Glob(secret.*)"])
def test_glob_rules_report_partial_listing_coverage(
        loadout, monkeypatch, platform, action, rule):
    _check_file_rule(loadout, monkeypatch, platform, action, rule,
                     reason="Grok applies Glob to grep. This rule leaves directory listings open.")


@pytest.mark.parametrize(("platform", "action", "rule"), [
    ("win32", "allow", "Read(secret.*)"),
    ("win32", "deny", "Grep"),
    ("win32", "ask", "Bash(git status:*)"),
    ("darwin", "deny", "Edit(secret.*)"),
    ("linux", "ask", "Grep(secret.*)"),
])
def test_rules_outside_the_windows_file_warning_still_hold(
        loadout, monkeypatch, platform, action, rule):
    _check_file_rule(loadout, monkeypatch, platform, action, rule)


def _check_file_rule(loadout, monkeypatch, platform, action, rule, *, reason=""):
    mark = entries._mark_grok_permissions
    monkeypatch.setattr(entries, "_mark_grok_permissions", lambda run: mark(run, platform=platform))
    monkeypatch.setenv("GROK_SHELL", "bash")
    kit.manifest(loadout, '[user]\npermissions = ["files"]\n'
                 '[permissions.files]\nharnesses = ["grok"]\n'
                 f'[permissions.files.grok]\n{action} = [{json.dumps(rule)}]\n')
    for outcome in (install.install(), install.status()):
        assert outcome.code == 0, outcome.text()
        [row] = _rows(outcome)["permissions", "files"]
        assert row.state == ("partly" if reason else "ok") and not row.mendable
        assert row.reason == reason
    assert _data()["permission"][action] == [rule]


def test_a_dropped_item_goes_and_the_rest_stays(loadout):
    _write(MINE)
    install.install()
    kit.manifest(loadout, '[user]\nmcp = ["docs"]\n' + ITEMS)
    install.install()
    assert set(_data()) == {"ui", "mcp_servers"}
    assert set(_data()["mcp_servers"]) == {"other", "docs"}


def test_nothing_is_written_for_someone_without_grok(loadout):
    kit.manifest(loadout, '[user]\npermissions = ["git"]\n'
                 + ITEMS.replace('harnesses = ["grok"]\n', ""))
    outcome = install.install()
    assert not _rows(outcome)
    assert not harness.home("grok").exists()


@pytest.mark.parametrize(("extra", "here"), [("", False), ("# mine\n", True),
                                             ("[ui]\nx = 1\n", True)])
def test_loadouts_own_entries_are_no_sign_of_grok(loadout, extra, here):
    install.install()
    with _path().open("a", encoding="utf-8") as fh:
        fh.write(extra)
    assert (harness.present(["grok"]) == ["grok"]) is here


def test_after_grok_rewrote_the_file_loadout_still_knows_its_entries(loadout):
    _write(MINE)
    install.install()
    data = _data()
    servers = data.pop("mcp_servers")
    lines = []   # as `grok mcp add` leaves it: no comment, a section for each table
    for name, table in data.items():
        lines += [f"[{name}]", *(f"{k} = {json.dumps(v)}" for k, v in table.items()), ""]
    for name, server in servers.items():
        lines += [f"[mcp_servers.{name}]"]
        lines += [f"{k} = {json.dumps(v)}" for k, v in server.items() if not isinstance(v, dict)]
        for key, table in server.items():
            if isinstance(table, dict):
                lines += ["", f"[mcp_servers.{name}.{key}]"]
                lines += [f"{k} = {json.dumps(v)}" for k, v in table.items()]
        lines += [""]
    there = _write("\n".join(lines))
    assert _states(install.status()) == OK
    assert install.install().code == 0
    assert _path().read_bytes() == there
    assert teardown.teardown(say=lambda line: None) == 0
    assert _data() == {"ui": {"theme": "dark"}, "mcp_servers": {"other": {"command": "other"}}}


def test_a_section_of_the_persons_stays_when_it_is_empty(loadout):
    before = _write("[permission]\nallow = []\n\n[mcp_servers]\n")
    install.install()
    assert "Bash(git status:*)" in _data()["permission"]["allow"]
    assert teardown.teardown(say=lambda line: None) == 0
    assert _path().read_bytes() == before


@pytest.mark.parametrize("ending", ["\n", "\r\n"], ids=["lf", "crlf"])
def test_empty_dotted_parents_survive_uninstall(loadout, ending):
    original = ["permission.rules = []", 'mcp_servers.other.command = "mine"']
    root = 'model = "mine"' + ending * 2
    ui = ending.join(["# display", "[ui]", 'theme = "dark"', ""])
    _write(ending.join([*original, root]) + ui)
    assert install.install().code == 0

    text = _path().read_bytes()
    for line in original:
        assignment = (line + ending).encode()
        assert assignment in text
        text = text.replace(assignment, b"")
    _path().write_bytes(text)

    outcome = teardown.teardown(say=lambda line: None)
    assert outcome == 0, outcome
    assert _data() == {
        "model": "mine", "ui": {"theme": "dark"}, "permission": {}, "mcp_servers": {},
    }
    remaining = _path().read_bytes()
    assert remaining.startswith(root.encode())
    assert remaining.endswith(ui.encode())
    if ending == "\r\n":
        assert remaining.count(b"\n") == remaining.count(b"\r\n")
    assert not [r for r in ledger.read()["entries"] if r["harness"] == "grok"]


def test_last_server_can_be_uninstalled_with_an_old_ledger(loadout):
    assert install.install().code == 0
    saved = ledger.read()
    for record in saved["entries"]:
        record.pop("made", None)
    ledger.write(saved)
    assert teardown.teardown(say=lambda line: None) == 0
    assert _data() == {"mcp_servers": {}, "permission": {"allow": [], "ask": [], "deny": []}}


def test_last_replaced_server_can_be_uninstalled(loadout):
    _write('[mcp_servers.docs]\ncommand = "mine"\n')
    kit.manifest(loadout, '[user]\nmcp = ["docs"]\n' + ITEMS)
    assert install.install(replace=["mcp:docs@grok"]).code == 0
    assert teardown.teardown(say=lambda line: None) == 0
    assert _data() == {"mcp_servers": {}}


def test_removing_last_server_writes_a_new_deny_in_the_same_install(loadout):
    original = '[mcp_servers.other]\ncommand = "mine"\n'
    _write(original)
    kit.manifest(loadout, '[user]\nmcp = ["docs"]\n' + ITEMS)
    assert install.install().code == 0
    current = _path().read_bytes()
    assert original.encode() in current
    _path().write_bytes(current.replace(original.encode(), b""))
    kit.manifest(loadout, '[user]\npermissions = ["git"]\n' + ITEMS)
    outcome = install.install()
    assert outcome.code == 0, outcome.text()
    assert _data()["mcp_servers"] == {}
    assert _data()["permission"]["deny"] == ["Bash(rm -rf:*)"]


def test_a_rule_the_person_had_first_stays(loadout):
    before = _write('[permission]\ndeny = ["Bash(rm -rf:*)"]\n')
    install.install()
    assert _data()["permission"]["deny"] == ["Bash(rm -rf:*)"]
    assert teardown.teardown(say=lambda line: None) == 0
    assert _path().read_bytes() == before


def test_a_rule_two_items_want_goes_with_the_last(loadout):
    more = '[permissions.more]\nharnesses = ["grok"]\nallow = [{ shell = ["git", "status"] }]\n'
    kit.manifest(loadout, '[user]\npermissions = ["git", "more"]\n' + ITEMS + more)
    install.install()
    assert _data()["permission"]["allow"].count("Bash(git status:*)") == 1
    kit.manifest(loadout, '[user]\npermissions = ["more"]\n' + ITEMS + more)
    install.install()
    assert _data() == {"permission": {"allow": ["Bash(git status:*)"]}}
    kit.manifest(loadout, "[user]\n" + ITEMS + more)
    install.install()
    assert _data() == {}


def test_a_server_of_the_persons_under_that_name_is_left(loadout):
    before = _write('[mcp_servers.docs]\ncommand = "mine"\n[mcp_servers.web]\nurl = "x"\n')
    kit.manifest(loadout, '[user]\nmcp = ["docs"]\n' + ITEMS)
    outcome = install.install()
    assert _states(outcome) == {"mcp:docs": {"blocked"}}
    assert _path().read_bytes() == before
    outcome = install.install(replace=["mcp:docs@grok"])
    assert _states(outcome) == {"mcp:docs": {"ok"}}, outcome.text()
    assert _data()["mcp_servers"]["docs"]["command"] == "docs-mcp"
    assert _data()["mcp_servers"]["web"] == {"url": "x"}


def test_an_edited_server_is_left(loadout):
    _write(MINE)
    install.install()
    there = _write(_path().read_text(encoding="utf-8").replace(
        'command = "docs-mcp"\n', 'command = "docs-mcp"\nenabled = false\n'))
    outcome = install.install()
    assert _states(outcome)["mcp:docs"] == {"modified"}
    assert _path().read_bytes() == there
    assert install.install(replace=["mcp:docs@grok"]).code == 0
    assert "enabled" not in _data()["mcp_servers"]["docs"]


@pytest.mark.parametrize(("text", "says"), [
    ("[ui\n", "can't be read as TOML"),
    ("permission = 1\n", "permission is not a table"),
    ('[permission]\nallow = "Bash"\n', "permission.allow is not a list"),
    ("mcp_servers = []\n", "mcp_servers is not a table"),
])
def test_a_file_loadout_cant_use_is_left(loadout, text, says):
    before = _write(text)
    outcome = install.install(replace=["mcp:docs@grok"])
    assert outcome.code != 0
    assert says in "\n".join(outcome.text())
    assert "blocked" in _states(outcome)["mcp:docs"]
    assert _path().read_bytes() == before


def test_a_failed_edit_leaves_the_file_and_the_ledger(loadout, monkeypatch):
    before = _write(MINE)
    monkeypatch.setattr("moxi_loadout.tomldoc._settled", lambda old, new: new + "[x]\n")
    outcome = install.install()
    assert "can't be edited without changing the rest of it" in "\n".join(outcome.text())
    assert _states(outcome)["mcp:docs"] == {"blocked"}
    assert outcome.code != 0
    assert _path().read_bytes() == before
    assert not [r for r in ledger.read()["entries"] if r["harness"] == "grok"]


def test_uninstall_names_a_refused_toml_edit_without_suggesting_an_immediate_retry(
        loadout, monkeypatch):
    _write(MINE)
    assert install.install().code == 0
    installed = _path().read_bytes()
    monkeypatch.setattr("moxi_loadout.tomldoc._settled", lambda old, new: new + "[x]\n")
    problem = teardown.teardown()
    assert "can't be edited without changing the rest of it" in problem
    assert "resolve the file error above before" in problem
    assert _path().read_bytes() == installed
    assert [r for r in ledger.read()["entries"] if r["harness"] == "grok"]


@pytest.mark.parametrize("bad", [
    'deny = ["Skill(foo)"]', 'ask = ["Bash(ls"]', 'deny = "Bash(rm:*)"',
    'deny = ["NotebookEdit"]', "deny = [1]", 'rules = [{ action = "deny", tool = "foo" }]',
    'rules = [{ action = "deny", tool = ["read"] }]',
    'rules = [{ action = "ask", tool = { name = "read" } }]',
    'rules = [{ action = "deny", tool = 1 }]',
])
def test_an_entry_of_the_persons_that_switches_the_allows_off_is_named(loadout, bad):
    kit.manifest(loadout, USER + ITEMS.replace('ask = [{ shell = ["git", "push"] }]\n', "")
                 .replace('deny = [{ shell = ["rm", "-rf"] }]\n', ""))
    _write(f"[permission]\n{bad}\n")
    for outcome in (install.install(), install.status()):
        rows = _rows(outcome)["permissions", "git"]
        assert {r.state for r in rows} == {"partly"}
        assert all("no allow there works" in r.reason and r.mendable for r in rows)
    _write(_path().read_text(encoding="utf-8").replace(bad, ""))
    assert _states(install.status())["permissions:git"] == {"ok"}


def test_a_deny_holds_beside_such_an_entry(loadout):
    _write('[permission]\nask = ["Skill(foo)"]\n')
    rows = _rows(install.install())["permissions", "git"]
    assert sorted(r.state for r in rows) == ["ok", "ok", "partly", "partly"]


@pytest.mark.parametrize("action", ["allow", "ask", "deny"])
@pytest.mark.parametrize("fields", [{}, {"tool": "read"}])
def test_a_structured_rule_does_not_spoil_allows(action, fields):
    assert grok_config.spoiler({"rules": [{"action": action, **fields}]}) == ""


def test_rules_must_contain_tables():
    assert grok_config.spoiler({"rules": ["deny"]}) == "entry 1 of rules"


def test_an_items_own_rule_that_grok_doesnt_know_is_never_written(loadout):
    before = _write(MINE)
    kit.manifest(loadout, USER + ITEMS.replace("Read(/srv/**)", "Skill(foo)"))
    outcome = install.install()
    [row] = _rows(outcome)["permissions", "git"]
    assert row.state == "blocked"
    assert "'Skill(foo)'" in row.reason
    assert "permission" not in _data()
    assert before.decode() in _path().read_text(encoding="utf-8")


@pytest.mark.parametrize("rule", [
    "Bash", "Bash(ls:*)", "Bash(echo (a))", "Read(/x/**)", "WebFetch(domain:a.b)", "WebSearch",
    "Glob(src/**)", "MCPTool", "mcp__*", "mcp__a", "mcp__a__b", "mcp__a-b__*", "Agent", "Task", "*",
])
def test_the_rules_grok_knows(rule):
    assert grok_config.knows(rule)


@pytest.mark.parametrize("rule", [
    "", "Bash(", "Bash()", "Bash(ls:*)x", "bash(ls)", "read", "ls -la", "Skill", "Skill(foo)",
    "Monitor", "Agent(x)", "Task(x)", "PowerShell(ls:*)", "NotebookEdit", "MultiEdit(/x)", "LS",
    "mcp__", "mcp__a__b(x)", "run_terminal_command(ls)", " Bash", "Read\n",
])
def test_the_rules_grok_doesnt_know(rule):
    assert not grok_config.knows(rule)


@pytest.mark.parametrize(("name", "taken"), [
    ("docs", True), ("a-b", True), ("x-", True), ("_a", True), ("A", True),
    ("a.b", False), ("a__b", False), ("a_", False), ("1a", False), ("-x", False), ("a b", False),
])
def test_the_names_a_server_may_have(name, taken):
    assert (grok_config.server_name_problem(name) == "") is taken


def test_a_server_grok_would_give_no_tools_of_is_blocked(loadout):
    kit.manifest(loadout, '[user]\nmcp = ["7z"]\n[mcp.7z]\nharnesses = ["grok"]\ncommand = "z"\n')
    [row] = _rows(install.install())["mcp", "7z"]
    assert row.state == "blocked"
    assert "'7z'" in row.reason
    assert not _path().exists()
