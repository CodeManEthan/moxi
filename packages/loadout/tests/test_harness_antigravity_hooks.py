"""Antigravity's hooks: loadout's entries in `hooks.json` and its lines in the runner's table."""

from __future__ import annotations

import json
import os
import shlex
import subprocess
from pathlib import PureWindowsPath

import loadout_kit as kit
import pytest

from moxi import paths

from moxi_loadout import (
    antigravity_hooks,
    doctor,
    entries,
    harness,
    hook_files,
    install,
    stores,
    teardown,
    writes,
)
from moxi_loadout.planner import Scope
from test_antigravity_runner import agy_call, guard
from test_harness_antigravity import use_antigravity

NAME = antigravity_hooks.NAME


@pytest.fixture
def loadout(loadout_dir):
    kit.configure(loadout_dir)
    use_antigravity()
    return loadout_dir


def _hook(loadout, *, command="exit 2", matcher="Read", event="PreToolUse",
          harnesses=("antigravity",)):
    kit.manifest(loadout, f"""
[user]
hooks = ["guard"]
[hook.guard]
event = {json.dumps(event)}
matcher = {json.dumps(matcher)}
command = {json.dumps(command)}
""" + (f"harnesses = {json.dumps(list(harnesses))}\n" if harnesses is not None else ""))


def _file():
    return harness.kind_file("antigravity", "hook")


def _read(path):
    return json.loads(path.read_bytes())


def _row(outcome, name="guard"):
    return next(r for r in outcome.rows if r.harness == "antigravity" and r.name == name)


def _ask(command: str, payload: dict) -> subprocess.CompletedProcess:
    """The entry's command started as agy starts it, in the folder of `hooks.json`."""
    if os.name == "nt":
        return subprocess.run(command, shell=True, input=json.dumps(payload).encode(),
                              capture_output=True, timeout=60, cwd=_file().parent)
    return subprocess.run(shlex.split(command), input=json.dumps(payload).encode(),
                          capture_output=True, timeout=60, cwd=_file().parent)


def _standing_commands(event):
    groups = _read(_file())[NAME][event]
    return [handler["command"] for group in groups
            for handler in hook_files.group_handlers(group, flat=True)]


def test_a_guard_is_placed_under_loadouts_name_and_refuses_through_the_runner(loadout):
    seen = loadout / "seen.jsonl"
    _hook(loadout, command=guard(seen, code=2, stderr="no"))
    assert install.install().code == 0
    data = _read(_file())
    assert list(data) == [NAME]
    [group] = data[NAME]["PreToolUse"]
    assert group["matcher"] == "read_file"
    [handler] = group["hooks"]
    assert set(handler) == {"command", "timeout", "type"} and handler["type"] == "command"
    table = _read(stores.hooks_path())
    assert handler["timeout"] > table["antigravity"]["guard"]["timeout"]
    assert table["hooks"] == {} and "muse" not in table
    assert antigravity_hooks.file_problem(data, _file()) == ""
    row = _row(install.status())
    assert row.state == "partly" and row.target == str(_file())
    payload = agy_call("read_file", {"Path": str(loadout / "one.md")}, loadout)
    result = _ask(handler["command"], payload)
    assert result.returncode == 0, result.stderr
    answer = json.loads(result.stdout)
    assert answer["decision"] == "deny" and kit.guard_text(answer["reason"]) == "no"
    assert json.loads(seen.read_text("utf-8").splitlines()[0])["tool_name"] == "Read"


def test_two_installs_in_a_row_write_nothing(loadout):
    _hook(loadout)
    assert install.install().code == 0
    files = (_file(), stores.hooks_path())
    before = [path.read_bytes() for path in files]
    stamps = [path.stat().st_mtime_ns for path in files]
    assert install.install().code == 0
    assert [path.read_bytes() for path in files] == before
    assert [path.stat().st_mtime_ns for path in files] == stamps


@pytest.mark.parametrize("matcher, written", [
    ("Bash", "run_command"),
    ("Read|Edit", "edit_file|read_file"),
    ("Write", "write_file"),
    ("Agent", "invoke_subagent"),
    ("WebFetch", "search_web"),
    ("mcp__notes__find", "call_mcp_tool"),
    ("Bash|mcp__notes__find", "call_mcp_tool|run_command"),
    ("manage_task", "manage_task"),
    ("", "*"),
    ("*", "*"),
    ("Ba.*", "*"),
])
def test_agys_matcher_names_its_own_tools_whole_or_takes_every_call(loadout, matcher, written):
    _hook(loadout, matcher=matcher)
    assert install.install().code == 0
    [group] = _read(_file())[NAME]["PreToolUse"]
    assert group["matcher"] == written


@pytest.mark.parametrize("event", ["SessionStart", "Stop"])
def test_events_without_a_matcher_get_a_flat_handler(loadout, event):
    _hook(loadout, matcher="", event=event)
    assert install.install().code == 0
    [handler] = _read(_file())[NAME][event]
    assert set(handler) == {"command", "timeout", "type"}
    assert antigravity_hooks.file_problem(_read(_file()), _file()) == ""
    assert _row(install.status()).state == "partly"


def test_a_matcher_on_session_start_is_off_and_nothing_is_placed(loadout):
    _hook(loadout, matcher="startup", event="SessionStart")
    row = _row(install.install())
    assert row.state == "off" and "names no source" in row.reason
    assert not _file().exists() and not stores.hooks_path().exists()


@pytest.mark.parametrize("event", ["UserPromptSubmit", "SessionEnd", "PreCompact"])
def test_an_event_agy_doesnt_start_is_off(loadout, event):
    _hook(loadout, matcher="", event=event)
    assert _row(install.install()).state == "off"
    assert not _file().exists()


def test_antigravity_absent_gets_no_hooks(loadout_dir):
    kit.configure(loadout_dir)
    _hook(loadout_dir, harnesses=None)
    assert install.install().code == 0
    assert not (paths.home() / ".gemini").exists()
    assert not stores.hooks_path().exists() or "antigravity" not in _read(stores.hooks_path())


@pytest.mark.parametrize("act", ["disable", "remove", "uninstall"])
@pytest.mark.parametrize("theirs", [False, True])
def test_taking_the_hook_out_keeps_the_persons_hooks_and_a_file_loadout_made_goes(
        loadout, act, theirs):
    path = _file()
    personal = {"mine": {"PreToolUse": [{"matcher": "run_command",
                                         "hooks": [{"type": "command", "command": "./a.sh"}]}],
                         "Stop": [{"type": "command", "command": "./b.sh"}]}}
    if theirs:
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(json.dumps(personal), encoding="utf-8")
    _hook(loadout)
    assert install.install().code == 0
    assert set(_read(path)) == ({"mine", NAME} if theirs else {NAME})
    if act == "uninstall":
        assert teardown.teardown() == 0
    else:
        if act == "disable":
            assert writes.disable("hook:guard@antigravity")
        else:
            assert writes.remove("hook", "guard")
        assert install.install(Scope(item=("hook", "guard"))).code == 0
    if theirs:
        assert _read(path) == personal
    else:
        assert not path.exists()
    assert not stores.hooks_path().exists()


def test_a_file_loadout_made_stays_once_the_person_adds_to_it(loadout):
    _hook(loadout)
    assert install.install().code == 0
    data = _read(_file())
    data["mine"] = {"Stop": [{"type": "command", "command": "./b.sh"}]}
    _file().write_text(json.dumps(data), encoding="utf-8")
    assert teardown.teardown() == 0
    assert _read(_file()) == {"mine": data["mine"]}


@pytest.mark.parametrize("theirs, named", [
    ({"mine": {"PreToolUse": [{"matcher": 3, "hooks": []}]}}, "matcher that isn't text"),
    ({"mine": {"SessionStart": [{"hooks": [{"type": "command", "command": "x"}]}]}},
     "matcher group"),
    ({"mine": {"Stop": [{"type": "command", "command": "x", "timeout": "5"}]}},
     "timeout isn't a number"),
    ({"mine": {"PreToolUse": {"matcher": "x"}}}, "isn't a list"),
    ({"mine": []}, "isn't an object"),
    ({"mine": {"enabled": "no"}}, "isn't true or false"),
])
def test_a_persons_hook_agy_would_drop_turns_loadouts_rows_partly(loadout, theirs, named):
    _hook(loadout)
    assert install.install().code == 0
    data = _read(_file())
    data.update(theirs)
    _file().write_text(json.dumps(data), encoding="utf-8")
    for outcome in (install.status(), install.install()):
        row = _row(outcome)
        assert row.state == "partly" and row.mendable
        assert row.reason.startswith("Antigravity runs no hook in") and named in row.reason
        assert "'mine'" in row.reason
    assert _read(_file())["mine"] == theirs["mine"]


def test_enabled_false_under_loadouts_name_turns_its_rows_partly(loadout):
    _hook(loadout)
    assert install.install().code == 0
    data = _read(_file())
    data[NAME]["enabled"] = False
    _file().write_text(json.dumps(data), encoding="utf-8")
    row = _row(install.status())
    assert row.state == "partly" and row.mendable and "enabled false" in row.reason


def test_a_persons_entry_with_the_same_command_stays_and_the_row_says_so(loadout):
    _hook(loadout)
    assert install.install().code == 0
    data = _read(_file())
    [command] = _standing_commands("PreToolUse")
    data["mine"] = {"PreToolUse": [{"matcher": "read_file",
                                    "hooks": [{"type": "command", "command": command}]}]}
    _file().write_text(json.dumps(data), encoding="utf-8")
    row = _row(install.install())
    assert "runs this hook twice" in row.reason
    assert _read(_file())["mine"] == data["mine"]


def test_a_comment_in_hooks_json_is_refused_and_left(loadout):
    _file().parent.mkdir(parents=True, exist_ok=True)
    before = b'{"mine": {} /* note */}\n'
    _file().write_bytes(before)
    _hook(loadout)
    assert _row(install.install()).state == "blocked"
    assert _file().read_bytes() == before
    assert not stores.hooks_path().exists()


def test_a_missing_runner_or_table_reads_missing(loadout, monkeypatch):
    _hook(loadout)
    assert install.install().code == 0
    stores.hooks_path().unlink()
    row = _row(install.status())
    assert row.state == "missing" and "hook table is missing" in row.reason
    assert "hook table is missing" in next(r for r in doctor.rows() if r.name == "hooks").detail
    assert install.install().code == 0
    before = _file().read_bytes()

    def no_script(name):
        raise FileNotFoundError(name)

    with monkeypatch.context() as patch:
        patch.setattr(paths, "script", no_script)
        assert _row(install.status()).reason == hook_files.RUNNER_MISSING
        install.install()
    assert _file().read_bytes() == before
    assert "guard" in _read(stores.hooks_path())["antigravity"]


def test_the_windows_command_is_muses_form_through_the_same_function(monkeypatch):
    monkeypatch.setattr(hook_files, "_encoded_table", lambda: "VEFC")
    runner = PureWindowsPath(r"C:\Program Files\moxi\moxi-loadout-hook.exe")
    command = hook_files.runner_command(runner, "antigravity", "guard", windows=True)
    assert command == r"cd /d C:\Program^ Files\moxi&&.\moxi-loadout-hook.exe antigravity VEFC guard"
    assert hook_files.command_names([command], "antigravity") == {"guard"}
    assert hook_files.command_names([command], "muse") == set()
    with pytest.raises(ValueError, match="Antigravity needs"):
        hook_files.runner_command(PureWindowsPath(r"\\host\share\moxi-loadout-hook.exe"),
                                  "antigravity", "guard", windows=True)


@pytest.mark.parametrize(("change", "cut"), [
    ("first", "table"), ("first", "file"),
    ("matcher", "table"), ("matcher", "file"), ("matcher", "prune"),
    ("event", "table"), ("event", "file"), ("event", "prune"),
])
def test_agy_keeps_a_guard_at_each_interrupted_write(loadout, monkeypatch, change, cut):
    seen = loadout / "seen.jsonl"
    command = guard(seen, code=2, stderr="no")
    table = stores.hooks_path()
    if change != "first":
        _hook(loadout, command=command)
        assert install.install().code == 0
    event = "PostToolUse" if change == "event" else "PreToolUse"
    matcher = "Edit" if change == "matcher" else "Read"
    _hook(loadout, command=command, matcher=matcher, event=event)
    write_table, write_file = hook_files.atomic_write, harness.write
    table_steps = iter(("table", "prune"))

    def cut_table(*args, **kwargs):
        write_table(*args, **kwargs)
        if next(table_steps) == cut:
            raise KeyboardInterrupt

    def cut_file(doc, harness_name, *args, **kwargs):
        result = write_file(doc, harness_name, *args, **kwargs)
        if harness_name == "antigravity" and cut == "file":
            raise KeyboardInterrupt
        return result

    with monkeypatch.context() as patch:
        patch.setattr(hook_files, "atomic_write", cut_table)
        patch.setattr(harness, "write", cut_file)
        with pytest.raises(KeyboardInterrupt):
            install.install()
    if change != "first" or cut != "table":
        hooks = _read(_file())[NAME]
        [standing] = list(hooks)
        [group] = hooks[standing]
        tool = "edit_file" if group["matcher"] == "edit_file" else "read_file"
        args = {"Path": str(loadout / "one.md")}
        if tool == "edit_file":
            args.update(Target="a", Replacement="b")
        extra = {"result": "done"} if standing == "PostToolUse" else {}
        payload = agy_call(tool, args, loadout, event=standing, **extra)
        [handler] = group["hooks"]
        result = _ask(handler["command"], payload)
        assert result.returncode == 0, result.stderr
        answer = json.loads(result.stdout)
        text = answer["reason"] if standing == "PreToolUse" else answer["overwriteResult"]
        assert "no" in kit.guard_text(text)
        assert len(seen.read_text(encoding="utf-8").splitlines()) == 1
    assert install.install().code == 0
    hooks = _read(_file())[NAME]
    assert list(hooks) == [event] and len(hooks[event]) == 1
    assert "previous" not in _read(table)["antigravity"]["guard"]
    assert teardown.teardown() == 0
    assert not _file().exists()


@pytest.mark.parametrize("others", [(), ("grok",), ("muse",), ("grok", "muse")])
@pytest.mark.parametrize("target_first", [True, False])
def test_a_run_for_one_tool_changes_only_its_own_lines(loadout, monkeypatch, others,
                                                         target_first):
    if "grok" in others:
        kit.use_grok()
    names = ("antigravity", *others) if target_first else (*others, "antigravity")
    _hook(loadout, harnesses=names)
    assert install.install().code == 0
    table = stores.hooks_path()
    before = _read(table)
    files = {name: harness.kind_file(name, "hook") for name in others}
    files["grok"] = harness.home("grok") / hook_files.GROK_FILE
    texts = {name: files[name].read_bytes() for name in others}
    for target in names:
        _hook(loadout, command=f"exit 0 # {target}", harnesses=names)
        todo = entries._todo

        def selected(run, scope, target=target):
            actions, followers = todo(run, scope)
            return [a for a in actions if a.entry and a.entry.harness == target], followers

        with monkeypatch.context() as patch:
            patch.setattr(entries, "_todo", selected)
            install.install(Scope(item=("hook", "guard")))
        actual = _read(table)
        mine = hook_files.RUNNER_SECTIONS[target]
        assert actual[mine]["guard"]["command"] == f"exit 0 # {target}"
        for other in names:
            section = hook_files.RUNNER_SECTIONS[other]
            if other != target:
                assert actual[section] == before[section]
                if other in texts:
                    assert files[other].read_bytes() == texts[other]
        before = actual
        if target in others:
            texts[target] = files[target].read_bytes()
    assert install.install().code == 0
    assert install.install().code == 0
