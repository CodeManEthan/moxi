"""Grok's part of loadout: its folder, who gets what there, and what it reads of Claude's."""

from __future__ import annotations

import json
import os
import shutil
import subprocess
import sys
from pathlib import Path

import loadout_kit as kit
import pytest
from moxi_dev.testing import toml_string

from moxi_loadout import borrowed, cli, doctor, harness, hook_files, install, ledger, stores, teardown
from moxi_loadout.planner import Scope
from test_hook_runner import _python, call

GUARD = '[hook.guard]\nevent = "PreToolUse"\nmatcher = "Bash"\ncommand = "guard"\n'


@pytest.fixture
def loadout(loadout_dir):
    kit.configure(loadout_dir)
    kit.skill(loadout_dir / "skills", "review")
    kit.skill(loadout_dir / "skills", "deploy")
    return loadout_dir


def _rows(outcome, name: str = "grok") -> dict:
    return {(r.kind, r.name, r.scope): r for r in outcome.rows if r.harness == name}


def _config(text: str) -> None:
    path = harness.home("grok") / "config.toml"
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(text, encoding="utf-8")


def test_grok_gets_skills_in_its_home_and_in_a_project(loadout, tmp_path, monkeypatch):
    home, project = tmp_path / "grok", tmp_path / "app"
    project.mkdir()
    monkeypatch.setenv("GROK_HOME", str(home))
    kit.use_grok()
    kit.manifest(loadout, f'[user]\nskills = ["review"]\n'
                          f'[project.{toml_string(project)}]\nskills = ["deploy"]\n')
    outcome = install.install()
    assert outcome.code == 0, outcome.text()
    assert kit.placed(home / "skills" / "review", loadout / "skills" / "review")
    assert kit.placed(project / ".grok" / "skills" / "deploy", loadout / "skills" / "deploy")
    assert {r.state for r in _rows(outcome).values()} == {"ok"}


def test_without_grok_nothing_is_made_for_it(loadout):
    kit.manifest(loadout, '[user]\nskills = ["review"]\n')
    outcome = install.install()
    assert not _rows(outcome)
    assert not harness.home("grok").exists()


def test_loadouts_own_things_are_no_sign_of_grok(loadout):
    kit.manifest(loadout, '[user]\nskills = ["review", "deploy"]\n'
                          '[skill.review]\nharnesses = ["grok"]\n')
    outcome = install.install()
    assert set(_rows(outcome)) == {("skill", "review", "user")}
    assert not _rows(install.status()).get(("skill", "deploy", "user"))


def test_a_hook_of_turns_shows_grok(loadout):
    hooks = harness.home("grok") / "hooks"
    hooks.mkdir(parents=True)
    (hooks / "moxi-turns.json").write_text("{}\n", encoding="utf-8")
    kit.manifest(loadout, '[user]\nskills = ["review"]\n')
    assert _rows(install.install())["skill", "review", "user"].state == "ok"


def test_the_users_own_row_wins(loadout, tmp_path):
    from moxi import config

    elsewhere = tmp_path / "elsewhere"
    config.add_item("moxi", "harnesses", {"name": "grok", "skills": str(elsewhere)}, by="test")
    kit.use_grok()
    kit.manifest(loadout, '[user]\nskills = ["review"]\n')
    outcome = install.install()
    assert outcome.code == 0, outcome.text()
    assert kit.placed(elsewhere / "review", loadout / "skills" / "review")
    assert not (harness.home("grok") / "skills").exists()


def _guard(loadout: Path, extra: str = "") -> None:
    kit.manifest(loadout, f'[user]\nhooks = ["guard"]\n{extra}{GUARD}')


def _json(path: Path) -> dict:
    return json.loads(path.read_bytes())


def _group(path: Path, event: str = "PreToolUse") -> dict:
    group, = _json(path)["hooks"][event]
    return group


@pytest.mark.parametrize("separate", ["switch", "home", "disabled"])
def test_grok_gets_the_runner_when_it_cannot_run_claudes_group(loadout, tmp_path, monkeypatch,
                                                              separate):
    kit.use_grok()
    if separate == "switch":
        _config("[compat.claude]\nhooks = false\n")
    if separate == "home":
        monkeypatch.setenv("CLAUDE_CONFIG_DIR", str(tmp_path / "claude-elsewhere"))
    _guard(loadout, 'disabled = ["hook:guard@claude"]\n' if separate == "disabled" else "")
    outcome = install.install()
    assert outcome.code == 0, outcome.text()
    grok = _group(harness.home("grok") / hook_files.GROK_FILE)
    runner, *args = hook_files.invocation("guard")
    assert grok == {"hooks": [{"type": "command", "command": runner, "args": args,
                               "timeout": 601}]}
    assert _json(stores.hooks_path()) == {"hooks": {"guard": {
        "command": "guard", "event": "PreToolUse", "matcher": "Bash", "timeout": 600}},
        "rules": {}}
    claude = harness.settings_file("claude")
    if separate == "disabled":
        assert not claude.exists()
    else:
        assert _group(claude)["hooks"] == [{"type": "command", "command": "guard"}]


def test_a_borrowed_claude_hook_is_replaced_where_it_stands(loadout):
    _guard(loadout)
    assert install.install().code == 0
    claude = harness.settings_file("claude")
    codex = harness.settings_file("codex")
    before = claude.read_bytes()
    codex_before = codex.read_bytes()
    assert not harness.home("grok").exists()
    assert not stores.hooks_path().exists()
    other = {"matcher": "Read", "hooks": [{"type": "command", "command": "other"}]}
    settings = _json(claude)
    settings["hooks"]["PreToolUse"].insert(0, other)
    claude.write_text(json.dumps(settings), encoding="utf-8")
    hooks = kit.use_grok().parent / "hooks"
    hooks.mkdir()
    turns = hooks / "moxi-turns.json"
    turns.write_bytes(b"{}\n")
    outcome = install.install()
    assert outcome.code == 0, outcome.text()
    actual = _json(claude)["hooks"]["PreToolUse"]
    assert len(actual) == 2 and actual[0] == other
    assert actual[1]["matcher"] == "Bash"
    handler, = actual[1]["hooks"]
    grok = _group(hooks / "moxi-loadout.json")
    assert handler["command"] == grok["hooks"][0]["command"]
    assert "timeout" not in handler
    assert codex.read_bytes() == codex_before
    assert turns.read_bytes() == b"{}\n"
    if sys.platform == "win32":
        assert handler["command"] == "guard" and grok["matcher"] == "Bash"
        assert not stores.hooks_path().exists()
        assert _rows(install.status())["hook", "guard", "user"].state == "partly"
    else:
        assert handler["command"] == hook_files.shared_command("guard", hook_files.invocation("guard"))
        assert hook_files.plain_command(handler["command"]) == "guard"
        assert _rows(install.status())["hook", "guard", "user"].state == "ok"
        assert stores.hooks_path().is_file()
    assert b'"command": "guard"' in before
    files = [claude, codex, turns, hooks / "moxi-loadout.json"]
    if stores.hooks_path().exists():
        files.append(stores.hooks_path())
    existing = [(p.read_bytes(), p.stat().st_mtime_ns) for p in files]
    assert install.install().code == 0
    assert [(p.read_bytes(), p.stat().st_mtime_ns) for p in files] == existing


@pytest.mark.parametrize("changed", [False, True])
def test_grok_respects_a_claude_group_loadout_cannot_wrap(loadout, changed):
    _guard(loadout)
    claude = harness.settings_file("claude")
    if changed:
        assert install.install().code == 0
        edited = _json(claude)
        edited["hooks"]["PreToolUse"][0]["hooks"][0]["statusMessage"] = "Wait"
    else:
        claude.parent.mkdir(parents=True, exist_ok=True)
        edited = {"hooks": {"PreToolUse": [
            {"matcher": "Bash", "hooks": [{"type": "command", "command": "guard"}]},
        ]}}
    claude.write_text(json.dumps(edited), encoding="utf-8")
    before = claude.read_bytes()
    kit.use_grok()
    install.install()
    assert claude.read_bytes() == before
    status = install.status()
    assert _rows(status)["hook", "guard", "user"].state == "partly"
    if changed:
        assert not (harness.home("grok") / hook_files.GROK_FILE).exists()
    else:
        assert _group(harness.home("grok") / hook_files.GROK_FILE)["hooks"][0]["command"] == "guard"
    assert not stores.hooks_path().exists()


def test_bad_claude_settings_block_the_grok_copy(loadout):
    _guard(loadout)
    kit.use_grok()
    claude = harness.settings_file("claude")
    claude.parent.mkdir(parents=True)
    claude.write_bytes(b'{"hooks": 1}\n')
    install.install()
    row = _rows(install.status())["hook", "guard", "user"]
    assert row.state == "blocked" and "Claude's settings" in row.reason
    assert not (harness.home("grok") / hook_files.GROK_FILE).exists()
    assert claude.read_bytes() == b'{"hooks": 1}\n'


@pytest.mark.parametrize(("table", "reason"), [
    (None, "is missing"),
    (b"{", "can't be read"),
    (b'{"hooks":[]}', "can't be read"),
    (b'{"hooks":{}}', "has no entry for guard"),
    (b'{"hooks":{"guard":[]}}', "has an invalid entry for guard"),
    (b'{"hooks":{"guard":{"event":"PreToolUse","command":"exit 0"}}}',
     "has an out-of-date entry for guard"),
])
def test_status_and_doctor_find_a_broken_hook_table(loadout, table, reason):
    kit.use_grok()
    _guard(loadout, 'disabled = ["hook:guard@codex", "hook:guard@claude"]\n')
    assert cli.main(["install"]) == 0
    path = stores.hooks_path()
    grok = harness.home("grok") / hook_files.GROK_FILE
    before = path.read_bytes(), grok.read_bytes()
    if table is None:
        path.unlink()
    else:
        path.write_bytes(table)
    outcome = install.status()
    row = _rows(outcome)["hook", "guard", "user"]
    assert outcome.code != 0 and row.state == "missing" and reason in row.reason
    hooks = next(r for r in doctor.rows() if r.name == "hooks")
    assert hooks.state == "warn" and reason in hooks.detail
    assert hooks.fix_command == "moxi loadout install"
    assert (path.read_bytes() if path.exists() else None) == table
    assert cli.main(hooks.fix_command.split()[2:]) == 0
    assert (path.read_bytes(), grok.read_bytes()) == before
    assert _rows(install.status())["hook", "guard", "user"].state != "missing"


def test_status_finds_a_missing_and_moved_runner(loadout, tmp_path, monkeypatch):
    from moxi import paths

    kit.use_grok()
    # A Grok-only copy uses the runner on Windows too.
    if sys.platform == "win32":
        _config("[compat.claude]\nhooks = false\n")
    _guard(loadout, 'disabled = ["hook:guard@codex"]\n')
    assert cli.main(["install"]) == 0
    grok = harness.home("grok") / hook_files.GROK_FILE
    claude = harness.settings_file("claude")
    before = grok.read_bytes(), claude.read_bytes(), stores.hooks_path().read_bytes()
    real_script = paths.script

    def absent(name):
        if name == hook_files.SCRIPT:
            raise FileNotFoundError(name)
        return real_script(name)

    def moved(name):
        return other if name == hook_files.SCRIPT else real_script(name)

    monkeypatch.setattr(paths, "script", absent)
    status = install.status()
    assert _rows(status)["hook", "guard", "user"].state == "missing"
    assert _rows(status, "claude")["hook", "guard", "user"].state == "ok"
    assert "runner is missing" in next(r for r in doctor.rows() if r.name == "hooks").detail
    assert cli.main(["install"]) != 0
    assert (grok.read_bytes(), claude.read_bytes(), stores.hooks_path().read_bytes()) == before

    other = tmp_path / real_script(hook_files.SCRIPT).name
    shutil.copy2(real_script(hook_files.SCRIPT), other)
    monkeypatch.setattr(paths, "script", moved)
    assert _rows(install.status())["hook", "guard", "user"].state == "stale"
    assert cli.main(["install"]) == 0
    assert str(other) in _group(grok)["hooks"][0]["command"]
    assert grok.read_bytes() != before[0]
    assert stores.hooks_path().read_bytes() == before[2]
    assert _rows(install.status())["hook", "guard", "user"].state != "stale"


def test_scoped_installs_keep_carried_hooks_in_the_table(loadout, tmp_path, monkeypatch):
    kit.use_grok()
    grok = harness.home("grok") / hook_files.GROK_FILE
    claude = harness.settings_file("claude")
    hooks = (GUARD + '\n[hook.second]\nevent = "PreToolUse"\nmatcher = "Read"\n'
             'command = "exit 2"\nharnesses = ["grok"]\n')
    _guard(loadout)
    assert cli.main(["install"]) == 0
    before = grok.read_bytes(), claude.read_bytes()
    guard = _json(stores.hooks_path())["hooks"].get("guard") if stores.hooks_path().exists() else None
    absent = tmp_path / "absent"
    absent.mkdir()
    monkeypatch.setenv("GROK_HOME", str(absent))
    kit.manifest(loadout, '[user]\nhooks = ["guard", "second"]\n'
                 + hooks.replace('command = "exit 2"', 'command = "exit 1"'))
    assert install.install(Scope(item=("hook", "second"))).code == 0
    table = _json(stores.hooks_path())["hooks"]
    assert table.get("guard") == guard and table["second"]["command"] == "exit 1"
    assert (grok.read_bytes(), claude.read_bytes()) == before
    assert not _rows(install.status()).get(("hook", "guard", "user"))


def test_an_unapplied_command_change_is_stale_with_the_same_grok_file(loadout):
    kit.use_grok()
    first = '[user]\nhooks = ["guard"]\n' + GUARD + 'harnesses = ["grok"]\n'
    kit.manifest(loadout, first)
    assert cli.main(["install"]) == 0
    grok = harness.home("grok") / hook_files.GROK_FILE
    installed = grok.read_bytes(), grok.stat().st_mtime_ns
    kit.manifest(loadout, first.replace('command = "guard"', 'command = "exit 2"'))
    assert _rows(install.status())["hook", "guard", "user"].state == "stale"
    assert cli.main(["install"]) == 0
    assert (grok.read_bytes(), grok.stat().st_mtime_ns) == installed
    assert _json(stores.hooks_path())["hooks"]["guard"]["command"] == "exit 2"


def test_install_retries_a_failed_table_write(loadout, monkeypatch):
    kit.use_grok()
    _guard(loadout, 'disabled = ["hook:guard@codex", "hook:guard@claude"]\n')

    def refused(*args, **kwargs):
        raise OSError("test table write failure")

    with monkeypatch.context() as patch:
        patch.setattr(hook_files, "atomic_write", refused)
        outcome = install.install()
        assert outcome.code != 0
        assert _rows(outcome)["hook", "guard", "user"].state == "missing"
        assert any("Run moxi loadout install" in line for line in outcome.text())
    grok = harness.home("grok") / hook_files.GROK_FILE
    assert not grok.exists()
    assert cli.main(["install"]) == 0
    assert grok.exists()
    assert teardown.teardown() == 0
    assert not grok.exists() and not stores.hooks_path().exists()


def _run_claude_guard(command):
    shell = ["powershell", "-NoProfile", "-Command"] if sys.platform == "win32" else ["sh", "-c"]
    env = {key: value for key, value in os.environ.items() if key != "GROK_HOOK_NAME"}
    result = subprocess.run([*shell, command], input=b'{"tool_name":"Bash"}',
                            env=env, capture_output=True, check=False)
    assert result.returncode == 2, result.stderr


def _run_shared_guard(command, payload, *, grok):
    env = {key: value for key, value in os.environ.items() if key != "GROK_HOOK_NAME"}
    if grok:
        env["GROK_HOOK_NAME"] = "guard"
    return subprocess.run(["sh", "-c", command], input=json.dumps(payload).encode(), env=env,
                          capture_output=True, timeout=15)


@pytest.mark.skipif(sys.platform == "win32", reason="only POSIX shells use the shared command")
@pytest.mark.parametrize(("event", "matcher", "personal", "shared"), [
    ("PostToolUse", "Bash", False, True),
    ("PreToolUse", "Read", False, True),
    ("PostToolUse", "Bash", True, True),
    ("PreToolUse", "Read", True, True),
    ("PreToolUse", "Read|Bash", False, False),
    ("PreToolUse", "Monitor", False, False),
    ("PreToolUse", "^Read$", False, False),
    ("PreToolUse", "", True, False),
    ("PreToolUse", "Bash|Write", True, False),
    ("Stop", "Read", False, False),
    ("UserPromptSubmit", "Read", False, False),
])
def test_shared_commands_respect_which_claude_hooks_can_run_together(
    loadout, event, matcher, personal, shared,
):
    kit.use_grok()
    first_event = event if event in ("Stop", "UserPromptSubmit") else "PreToolUse"
    command = _python("import json,sys; sys.exit(2 if json.load(sys.stdin).get('tool_name')"
                      " in ('Bash', 'Read') else 0)")
    literal = json.dumps(command)
    first = f'[hook.first]\nevent = "{first_event}"\nmatcher = "Bash"\ncommand = {literal}\n'
    second = f'[hook.second]\nevent = "{event}"\nmatcher = "{matcher}"\ncommand = {literal}\n'
    claude = harness.settings_file("claude")
    if personal:
        claude.parent.mkdir(parents=True, exist_ok=True)
        claude.write_text(json.dumps({"hooks": {event: [{
            "matcher": matcher, "hooks": [{"type": "command", "command": command, "timeout": 30}],
        }]}}), encoding="utf-8")
        kit.manifest(loadout, '[user]\nhooks = ["first"]\n' + first)
    else:
        kit.manifest(loadout, '[user]\nhooks = ["first", "second"]\n' + first + second)
    outcome = install.install()
    assert outcome.code == 0, outcome.text()
    placed = _json(harness.home("grok") / hook_files.GROK_FILE)["hooks"]
    rows = _rows(outcome)
    if not shared:
        assert "another Claude hook" in rows["hook", "first", "user"].reason
        assert all(group["hooks"][0]["command"] == command
                   for groups in placed.values() for group in groups)
        assert not stores.hooks_path().exists()
        return

    installed = _json(claude)["hooks"]
    assert set(_json(stores.hooks_path())["hooks"]) == ({"first"} if personal else {"first", "second"})
    for index, (selected_event, name, own, fields) in enumerate((
        (first_event, "Bash", "run_terminal_command", {"command": "echo checked"}),
        (event, matcher, "read_file" if matcher == "Read" else "run_terminal_command",
         {"target_file": "checked"} if matcher == "Read" else {"command": "echo checked"}),
    )):
        if personal and index:
            break
        native = {"cwd": str(loadout), "hook_event_name": selected_event, "tool_name": name}
        commands = {group["hooks"][0]["command"] for group in installed[selected_event]
                    if group.get("matcher") == name}
        shared_command, = commands
        assert any(group["hooks"][0]["command"] == shared_command for group in placed[selected_event])
        assert _run_shared_guard(shared_command, native, grok=False).returncode == 2
        reply = _run_shared_guard(shared_command, call(own, fields, loadout, event=selected_event),
                                  grok=True)
        assert reply.returncode == 0, reply.stderr
        assert (b'"deny"' if selected_event == "PreToolUse" else b'"block"') in reply.stdout


@pytest.mark.skipif(sys.platform == "win32", reason="only POSIX shells use the shared command")
@pytest.mark.parametrize(("first_listed", "repair_scope"), [
    pytest.param(True, Scope(), id="whole"),
    pytest.param(True, Scope(item=("hook", "first")), id="first"),
    pytest.param(False, Scope(), id="dropped"),
])
def test_scoped_install_keeps_an_overlapping_shared_hook(loadout, first_listed, repair_scope):
    kit.use_grok()
    starts = loadout / "guard-starts"
    command = _python(
        f"import json,sys; from pathlib import Path; "
        f"print('ran', file=Path({str(starts)!r}).open('a')); "
        "sys.exit(2 if json.load(sys.stdin).get('tool_name') == 'Bash' else 0)"
    )
    first = GUARD.replace("[hook.guard]", "[hook.first]").replace('"guard"', json.dumps(command))
    second = first.replace("[hook.first]", "[hook.second]").replace('"Bash"', '"Read|Bash"')
    kit.manifest(loadout, '[user]\nhooks = ["first"]\n' + first)
    assert install.install().code == 0
    claude = harness.settings_file("claude")
    grok = harness.home("grok") / hook_files.GROK_FILE
    table = stores.hooks_path()
    before_table = table.read_bytes()
    before_groups = {path: json.dumps(_group(path)) for path in (claude, grok)}
    names = ["first", "second"] if first_listed else ["second"]
    kit.manifest(loadout, f"[user]\nhooks = {json.dumps(names)}\n"
                          + (first if first_listed else "") + second)

    outcome = install.install(Scope(item=("hook", "second")))
    assert outcome.code == 0, outcome.text()
    assert table.read_bytes() == before_table
    for path in (claude, grok):
        carried, added = _json(path)["hooks"]["PreToolUse"]
        assert json.dumps(carried) == before_groups[path]
        assert added["hooks"][0]["command"] == command
    shared = json.loads(before_groups[claude])["hooks"][0]["command"]
    native = call("Bash", {"command": "echo checked"}, loadout)
    grok_call = call("run_terminal_command", {"command": "echo checked"}, loadout)
    assert _run_shared_guard(shared, native, grok=False).returncode == 2
    assert _run_shared_guard(command, native, grok=False).returncode == 2
    reply = _run_shared_guard(shared, grok_call, grok=True)
    assert reply.returncode == 0, reply.stderr
    assert b'"deny"' in reply.stdout
    assert _run_shared_guard(command, grok_call, grok=True).returncode == 0
    assert starts.read_text(encoding="utf-8").splitlines() == ["ran"] * 4

    notes = [line for line in outcome.text() if line.startswith("note:") and "first" in line]
    note, = notes
    assert "may run twice for one call" in note
    assert "moxi loadout install" in note
    status = install.status()
    for reader in ("claude", "grok"):
        row = _rows(status, reader)["hook", "first", "user"]
        assert row.state == "stale"
        assert "may run twice for one call" in row.reason
        assert "moxi loadout install" in row.reason

    outcome = install.install(repair_scope)
    assert outcome.code == 0, outcome.text()
    assert not table.exists() or "first" not in _json(table)["hooks"]
    for path, payload in ((claude, native), (grok, grok_call)):
        commands = {group["hooks"][0]["command"]
                    for group in _json(path)["hooks"]["PreToolUse"]}
        only, = commands
        assert (only == command) is first_listed
        starts.unlink()
        _run_shared_guard(only, payload, grok=path == grok)
        assert starts.read_text(encoding="utf-8").splitlines() == ["ran"]


@pytest.mark.skipif(sys.platform == "win32", reason="only POSIX shells use the shared command")
@pytest.mark.parametrize(("change", "cut"), [
    (change, cut)
    for change in ("event", "first", "matcher")
    for cut in (("prepare", "claude", "grok") if change == "first"
                else ("prepare", "claude", "grok", "prune"))
])
def test_shared_hook_table_covers_every_interrupted_write(loadout, monkeypatch, change, cut):
    guard = _python("import json,sys; sys.exit(2 if json.load(sys.stdin).get('tool_name')"
                    " in ('Bash', 'Read') else 0)")
    old = GUARD.replace('command = "guard"', f"command = {json.dumps(guard)}")
    header = '[user]\nhooks = ["guard"]\n'
    kit.manifest(loadout, header + old)
    if change != "first":
        kit.use_grok()
    assert install.install().code == 0
    kit.use_grok()
    new = old.replace('"PreToolUse"', '"PostToolUse"') if change == "event" else (
        old.replace('matcher = "Bash"', 'matcher = "Read"\ntimeout = 30')
        if change == "matcher" else old
    )
    kit.manifest(loadout, header + new)
    write_table, write_file = hook_files.atomic_write, harness.write
    table_steps = iter(("prepare", "prune"))

    def cut_table(*args, **kwargs):
        write_table(*args, **kwargs)
        if next(table_steps) == cut:
            raise KeyboardInterrupt

    def cut_file(doc, harness_name, *args, **kwargs):
        result = write_file(doc, harness_name, *args, **kwargs)
        if harness_name == cut:
            raise KeyboardInterrupt
        return result

    with monkeypatch.context() as patch:
        patch.setattr(hook_files, "atomic_write", cut_table)
        patch.setattr(harness, "write", cut_file)
        with pytest.raises(KeyboardInterrupt):
            install.install()
    claude = harness.settings_file("claude")
    grok_file = harness.home("grok") / hook_files.GROK_FILE
    for source in (claude, grok_file):
        if not source.exists():
            continue
        event, = _json(source)["hooks"]
        group = _group(source, event)
        handler, = group["hooks"]
        command = handler["command"]
        name = "Read" if handler.get("timeout") in (30, 31) else "Bash"
        own = "read_file" if name == "Read" else "run_terminal_command"
        native = {"cwd": str(loadout), "hook_event_name": event, "tool_name": name}
        assert _run_shared_guard(command, native, grok=True).returncode == 2
        if command != hook_files.plain_command(command):
            result = _run_shared_guard(command, call(own, {}, loadout, event=event), grok=True)
            assert result.returncode == 0, result.stderr
            assert (b'"deny"' if event == "PreToolUse" else b'"block"') in result.stdout
    if change != "first" and cut != "prune":
        shared = _group(grok_file, next(iter(_json(grok_file)["hooks"])))["hooks"][0]["command"]
        old_call = call("run_terminal_command", {}, loadout)
        assert b'"deny"' in _run_shared_guard(shared, old_call, grok=True).stdout
    retry = install.install()
    assert retry.code == 0, retry.text()
    assert "previous" not in _json(stores.hooks_path())["hooks"]["guard"]


def test_permission_request_row_does_not_say_grok_runs_it(loadout):
    kit.use_grok()
    kit.manifest(loadout, '[user]\nhooks = ["guard"]\n' + GUARD.replace("PreToolUse", "PermissionRequest"))
    assert install.install().code == 0
    row = _rows(install.status())["hook", "guard", "user"]
    assert row.state == "off"
    assert row.reason == "grok starts no hook on PermissionRequest"


@pytest.mark.skipif(sys.platform == "win32", reason="only POSIX shells use the shared command")
def test_a_hook_installed_before_the_ledger_keeps_its_table_row(loadout, monkeypatch):
    kit.use_grok()
    kit.manifest(loadout, '[user]\nhooks = ["guard"]\n'
                 + GUARD.replace('command = "guard"', 'command = "exit 2"'))
    write_file = harness.write

    def interrupted(doc, harness_name, *args, **kwargs):
        result = write_file(doc, harness_name, *args, **kwargs)
        if harness_name == "claude":
            raise KeyboardInterrupt
        return result

    with monkeypatch.context() as patch:
        patch.setattr(harness, "write", interrupted)
        with pytest.raises(KeyboardInterrupt):
            install.install()
    kit.manifest(loadout, '[user]\nhooks = []\n')
    assert install.install().code == 0
    command = _group(harness.settings_file("claude"))["hooks"][0]["command"]
    payload = {"hook_event_name": "PreToolUse", "cwd": str(loadout), "tool_name": "Bash"}
    assert _run_shared_guard(command, payload, grok=True).returncode == 2


def test_disable_remove_and_uninstall_keep_the_remaining_claude_guard(loadout):
    kit.use_grok()
    kit.manifest(loadout, '[user]\nhooks = ["guard"]\n'
                 + GUARD.replace('command = "guard"', 'command = "exit 2"'))
    claude = harness.settings_file("claude")
    claude.parent.mkdir(parents=True, exist_ok=True)
    own = {"matcher": "Grep", "hooks": [{"type": "command", "command": "exit 2"}]}
    claude.write_text(json.dumps({"hooks": {"PreToolUse": [own]}}), encoding="utf-8")
    grok = harness.home("grok") / hook_files.GROK_FILE
    assert cli.main(["install"]) == 0
    shared = claude.read_bytes(), grok.read_bytes()
    def groups():
        return _json(claude)["hooks"]["PreToolUse"]

    managed = groups()[1]["hooks"][0]["command"]
    assert _group(grok)["hooks"][0]["command"] == managed
    _run_claude_guard(managed)

    assert cli.main(["disable", "hook:guard@grok"]) == 0
    row = _rows(install.status())["hook", "guard", "user"]
    assert row.state == "off"
    assert "still reads the command from Claude" in row.reason
    assert "hooks = false under [compat.claude]" in row.reason
    assert groups() == [own, {"matcher": "Bash", "hooks": [
        {"type": "command", "command": "exit 2"}]}]
    assert not grok.exists() and not stores.hooks_path().exists()
    _run_claude_guard(groups()[1]["hooks"][0]["command"])

    assert cli.main(["enable", "hook:guard@grok"]) == 0
    assert (claude.read_bytes(), grok.read_bytes()) == shared
    _run_claude_guard(groups()[1]["hooks"][0]["command"])
    assert cli.main(["remove", "hook", "guard"]) == 0
    remaining = claude.read_bytes()
    assert groups() == [own] and not grok.exists() and not stores.hooks_path().exists()
    _run_claude_guard(groups()[0]["hooks"][0]["command"])

    assert cli.main(["add", "hook", "guard"]) == 0
    assert (claude.read_bytes(), grok.read_bytes()) == shared
    assert teardown.teardown() == 0
    assert claude.read_bytes() == remaining and not grok.exists()
    assert not stores.hooks_path().exists()
    _run_claude_guard(groups()[0]["hooks"][0]["command"])


@pytest.mark.parametrize("failure", ["claude", "grok", "ledger"])
def test_retrying_an_interrupted_disable_keeps_claudes_guard(loadout, monkeypatch, failure):
    kit.use_grok()
    kit.manifest(loadout, '[user]\nhooks = ["guard"]\n'
                 + GUARD.replace('command = "guard"', 'command = "exit 2"'))
    assert cli.main(["install"]) == 0
    claude = harness.settings_file("claude")
    grok = harness.home("grok") / hook_files.GROK_FILE
    before = claude.read_bytes(), grok.read_bytes()
    write_file, write_ledger = harness.write, ledger.write

    def refused(doc, name, *args, **kwargs):
        if name == failure:
            raise OSError("test write failure")
        return write_file(doc, name, *args, **kwargs)

    def interrupted(_data):
        raise KeyboardInterrupt

    with monkeypatch.context() as patch:
        if failure == "ledger":
            patch.setattr(ledger, "write", interrupted)
            with pytest.raises(KeyboardInterrupt):
                cli.main(["disable", "hook:guard@grok"])
        else:
            patch.setattr(harness, "write", refused)
            if failure == "grok" or sys.platform != "win32":
                assert cli.main(["disable", "hook:guard@grok"]) != 0
            else:
                assert cli.main(["disable", "hook:guard@grok"]) == 0
    _run_claude_guard(_group(claude)["hooks"][0]["command"])
    if failure == "claude":
        assert claude.read_bytes() == before[0]
    if failure == "grok":
        assert grok.read_bytes() == before[1]
    assert cli.main(["disable", "hook:guard@grok"]) == 0
    assert not grok.exists() and not stores.hooks_path().exists()
    assert _group(claude)["hooks"][0]["command"] == "exit 2"
    _run_claude_guard(_group(claude)["hooks"][0]["command"])
    assert teardown.teardown() == 0
    assert not _json(claude).get("hooks")


@pytest.mark.skipif(sys.platform == "win32", reason="only POSIX shells use the shared command")
def test_retrying_the_shared_write_keeps_ownership_of_claudes_hook(loadout, monkeypatch):
    kit.manifest(loadout, '[user]\nhooks = ["guard"]\n'
                 + GUARD.replace('command = "guard"', 'command = "exit 2"'))
    assert cli.main(["install"]) == 0
    kit.use_grok()

    def interrupted(_data):
        raise KeyboardInterrupt

    with monkeypatch.context() as patch:
        patch.setattr(ledger, "write", interrupted)
        with pytest.raises(KeyboardInterrupt):
            cli.main(["install"])
    claude = harness.settings_file("claude")
    grok = harness.home("grok") / hook_files.GROK_FILE
    before = claude.read_bytes(), grok.read_bytes()
    _run_claude_guard(_group(claude)["hooks"][0]["command"])
    assert cli.main(["install"]) == 0
    assert (claude.read_bytes(), grok.read_bytes()) == before
    assert teardown.teardown() == 0
    assert not _json(claude).get("hooks")
    assert not grok.exists() and not stores.hooks_path().exists()


@pytest.mark.parametrize(("event", "matcher", "native", "timeout_s"), [
    ("PreToolUse", "Edit|Write", None, 600),
    ("PreToolUse", "mcp__srv__.*", None, 600),
    ("SessionStart", "startup|resume", "load|new", 600),
    ("SessionEnd", "", None, 1.5),
    ("Stop", "Bash", None, 600),
])
def test_grok_matchers_and_timeouts(loadout, event, matcher, native, timeout_s):
    kit.use_grok()
    kit.manifest(loadout, f'[user]\nhooks = ["guard"]\n[hook.guard]\nevent = "{event}"\n'
                          f'matcher = "{matcher}"\ncommand = "guard"\nharnesses = ["grok"]\n')
    assert install.install().code == 0
    group = _group(harness.home("grok") / hook_files.GROK_FILE, event)
    assert group.get("matcher") == native
    assert group["hooks"][0]["timeout"] > timeout_s
    assert _json(stores.hooks_path())["hooks"]["guard"]["timeout"] == timeout_s


@pytest.mark.skipif(sys.platform == "win32", reason="only POSIX shells use the shared command")
@pytest.mark.parametrize("shell", [name for name in ("sh", "bash", "zsh") if shutil.which(name)])
@pytest.mark.parametrize("executable", [True, False])
def test_claudes_shell_keeps_stdio_and_exit_with_the_shared_command(tmp_path, shell, executable):
    runner = tmp_path / "rún 'guard; here"
    if executable:
        runner.write_text("#!/bin/sh\nexit 37\n", encoding="utf-8")
        runner.chmod(0o755)
    command = 'read -r word; printf "%s\\n" "$word"; printf error >&2\nexit 2 # a comment'
    wrapped = hook_files.shared_command(command, [
        str(runner), "grok", str(tmp_path / "tablè ' ; file"), "guard",
    ])
    assert hook_files.plain_command(wrapped) == command
    env = {key: value for key, value in os.environ.items() if key != "GROK_HOOK_NAME"}
    for text in (command, wrapped):
        result = subprocess.run([shell, "-c", text], input="héllo\n".encode(), env=env,
                                capture_output=True, check=False)
        assert (result.returncode, result.stdout, result.stderr) == (
            2, "héllo\n".encode(), b"error")


@pytest.mark.parametrize(("config", "variable", "reads"), [
    ("", None, True),
    ("[compat.claude]\nhooks = false\n", None, False),
    ("[compat.claude]\nhooks = false\n", "1", True),
    ("[compat.claude]\nhooks = false\n", "maybe", False),
    ("", "FALSE", False),
    ("", "off", False),
    ("", "maybe", True),
    ("[claude_compat]\nimported = true\n", "1", False),
    ("not toml", None, True),
])
def test_groks_switch_for_claudes_hooks(config, variable, reads, monkeypatch):
    _config(config)
    if variable is not None:
        monkeypatch.setenv("GROK_CLAUDE_HOOKS_ENABLED", variable)
    assert bool(borrowed.read_by("grok", "hook")) is reads


def test_only_what_the_table_names_is_borrowed():
    assert borrowed.read_by("codex", "hook") is None
    assert borrowed.read_by("sample", "hook") is None
