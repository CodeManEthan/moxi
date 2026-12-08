"""The shipped child preset and the session reference kind its report asks for."""

import json
import re
import sys
import tomllib
from importlib import resources
from pathlib import Path
from types import SimpleNamespace

import moxi_turns as turns
import pytest

from moxi_memory import index, recall_brief, references

children = pytest.importorskip("moxi_launcher.children")
check_child, shipped = children.check_child, children.shipped
INDEX = pytest.mark.skipif(sys.platform == "win32",
                           reason="memory's index uses fcntl and runs on POSIX only")


def test_the_pattern_finds_a_bracketed_session_id():
    found = re.compile(references.SESSION.pattern).findall
    assert found("see [session 3f2a91c0, 2026-11-12] and [session agent_1]") == [
        "3f2a91c0", "agent_1"]
    assert found("[session 0190b000-0000-7000-8000-000000000001]") == [
        "0190b000-0000-7000-8000-000000000001"]
    assert found("[session sess.name]") == ["sess.name"]
    assert found("the session is over") == []
    assert found("[session <id>]") == []
    assert found("a path `notes/handoff.md`") == []


def test_an_index_with_no_generation_holds_no_session():
    assert references.SESSION.resolve("sess-held", "/work") is False
    assert references.SESSION.resolve("", "/work") is False


@INDEX
def test_the_index_holds_a_main_session_a_subagent_a_tail_and_a_source():
    with index.writer() as writer:
        conn = writer.connect()
        try:
            conn.execute("INSERT INTO rows (key, harness, session_id, kind, text) "
                         "VALUES ('k1', 'claude', 'sess-held', 'user', 'hello')")
            conn.execute("INSERT INTO rows (key, harness, session_id, agent_id, kind, "
                         "text) VALUES ('k2', 'claude', 'sess-main', 'agent-held', "
                         "'user', 'hi')")
            conn.execute("INSERT INTO tails (key, harness, session_id, text) "
                         "VALUES ('t1', 'claude', 'tail-held', 'tail')")
            conn.execute("INSERT INTO sources (harness, source, session_id) "
                         "VALUES ('claude', 'src-1', 'source-held')")
        finally:
            conn.close()
    for session_id in ("sess-held", "agent-held", "tail-held", "source-held", "sess-main"):
        assert references.SESSION.resolve(session_id, "/no/such") is True
    assert references.SESSION.resolve("sess-missing", "/no/such") is False


def test_an_unreadable_index_holds_nothing(monkeypatch):
    def boom(*args, **kwargs):
        raise index.IndexUnreadable("the index cannot be read")

    monkeypatch.setattr(index, "open_read", boom)
    assert references.SESSION.resolve("sess-held", "/work") is False


def test_the_session_kind_has_the_shape_turns_loads():
    # turns' report check compiles `pattern` and calls `resolve(reference, cwd)`; its own
    # tests cover the check, so memory's side is the shape alone.
    found = re.compile(references.SESSION.pattern)
    assert found.groups == 1
    assert found.findall("one point [session sess-held] from `notes/handoff.md`") == ["sess-held"]
    assert references.SESSION.resolve("sess-gone", "/no/such") is False


def test_the_brief_example_is_not_itself_a_reference():
    text = recall_brief.recall(SimpleNamespace(prompt="ingest lock stall"),
                               search=lambda *a, **k: SimpleNamespace(hits=()),
                               places=lambda cwd, override: (None, None))
    assert re.compile(references.SESSION.pattern).search(text) is None
    assert "[session <id>]" in text


@INDEX
def test_the_briefs_report_form_matches_turns_public_contract(tmp_path):
    notes = tmp_path / "notes"
    notes.mkdir()
    (notes / "handoff.md").write_text("source", encoding="utf-8")
    with index.writer() as writer:
        conn = writer.connect()
        try:
            conn.execute("INSERT INTO rows (key, harness, session_id, kind, text) "
                         "VALUES ('brief-proof', 'claude', 'sess-proof', 'user', 'fact')")
        finally:
            conn.close()
    report = ('Recalled from past sessions and notes for "the lock":\n'
              '- The lock is held in `notes/handoff.md`. [session sess-proof]')
    entries = tomllib.loads(_preset_text())["child"]["subconscious"]["tool_limit_list"]
    column = turns.tool_map("claude")
    assert column is not None and column.problems(entries) == []
    assert "Bash" in column.allowed_tools(entries)
    duty = turns.Duty(child="subconscious", parent="p", invocation="i",
                      references=("path", "session"))
    assert json.loads(duty.stamp())["references"] == ["path", "session"]
    assert re.compile(references.SESSION.pattern).findall(report) == ["sess-proof"]
    assert references.SESSION.resolve("sess-proof", str(tmp_path)) is True


def _preset_text() -> str:
    return resources.files("moxi_memory").joinpath("presets.toml").read_text(encoding="utf-8")


def test_the_shipped_presets_are_the_subconscious_and_chat_recall():
    data = tomllib.loads(_preset_text())
    assert set(data) == {"child"}
    assert set(data["child"]) == {"subconscious", "chat-recall"}
    child = data["child"]["subconscious"]
    report = child.pop("report")
    assert child == {
        "start": "fork",
        "route": "session",
        "target": ["slot", "headless"],
        "trigger": "prompt-submit",
        "trigger_prompts": "own",
        "hold": "until-report",
        "hold_cap_s": 120,
        "delivery": "with-prompt",
        "lifetime": "until-report",
        "brief_from": "memory.recall",
        "tool_limit": "listed",
        "tool_limit_list": ["read", "search", "command:moxi memory search",
                            "command:moxi sessions read", "command:moxi turns report"],
        "run_limit_s": 60,
        "run_limit_calls": 8,
    }
    assert report == {
        "to": "parent",
        "references": ["path", "session"],
        "tries": 3,
        "nothing_found": "NOTHING",
        "deliver_nothing_found": False,
    }
    assert data["child"]["chat-recall"] == {
        "from": "subconscious", "start": "fresh", "context": "prompt",
        "target": ["headless"], "trigger": "none", "hold": "none",
        "report": {"to": "caller"},
    }


def test_the_launcher_accepts_the_shipped_preset_on_claude():
    entry = SimpleNamespace(module="memory", name="memory", target="moxi_memory:presets.toml")
    by_name, conflicts = shipped([entry])
    assert conflicts == {} and set(by_name) == {"subconscious", "chat-recall"}
    assert by_name["subconscious"].origin == "memory"
    child = check_child("subconscious", by_name["subconscious"].values, "claude",
                        available=lambda module: True, conditions=lambda name: True,
                        briefs=lambda name: name == "memory.recall")
    assert child.name == "subconscious"
    assert child.settings["target"] == ["slot", "headless"]
    assert child.settings["rows"]["run_limit_s"] == 60
    assert child.settings["rows"]["run_limit_calls"] == 8
    assert child.settings["rows"]["tool_limit"] == "listed"
    listed = child.settings["rows"]["tool_limit_list"]
    assert listed.count("command:moxi turns report") == 1
    assert "read" in listed and "search" in listed


def test_chat_recall_is_the_subconscious_for_a_caller_with_no_parent():
    entry = SimpleNamespace(module="memory", name="memory", target="moxi_memory:presets.toml")
    saved = children.Catalogue.of({}, [entry]).resolved("chat-recall")
    child = check_child("chat-recall", saved.values, "claude",
                        available=lambda module: True, conditions=lambda name: True,
                        parent=False, caller=True, origin=saved.origin,
                        briefs=lambda name: name == "memory.recall")
    settings = child.settings
    assert (settings["start"], settings["context"], settings["target"]) == (
        "fresh", "prompt", ["headless"])
    assert (settings["trigger"], settings["hold"]) == ("none", "none")
    assert settings["report"]["to"] == "caller"
    assert settings["report"]["references"] == ["path", "session"]
    assert settings["report"]["nothing_found"] == "NOTHING"
    assert settings["rows"]["run_limit_s"] == 60
    assert settings["rows"]["run_limit_calls"] == 8
    assert settings["rows"]["tool_limit_list"].count("command:moxi turns report") == 1


def test_chat_recall_reports_to_its_caller_only():
    entry = SimpleNamespace(module="memory", name="memory", target="moxi_memory:presets.toml")
    saved = children.Catalogue.of({}, [entry]).resolved("chat-recall")
    with pytest.raises(children.ChildRefused) as caught:
        check_child("chat-recall", saved.values, "claude", available=lambda module: True,
                    conditions=lambda name: True, parent=True, caller=False,
                    origin=saved.origin, briefs=lambda name: name == "memory.recall")
    assert caught.value.code == "child-no-caller"


def test_defaults_change_chat_recall_and_leave_every_other_launch_alone(monkeypatch,
                                                                          tmp_path):
    caller = pytest.importorskip("moxi_launcher.caller")
    presets = pytest.importorskip("moxi_launcher.presets")
    entry = SimpleNamespace(module="memory", name="memory", target="moxi_memory:presets.toml")
    monkeypatch.setattr(children, "_module_entries",
                        lambda given: list(given) if given is not None else [entry])
    file = presets.path()
    file.parent.mkdir(parents=True, exist_ok=True)
    file.write_text('[defaults.child.chat-recall]\nmodel = "haiku"\nhold_cap_s = 60\n',
                    encoding="utf-8")
    child, _harness = caller.resolve("chat-recall", parent_row=None,
                                     available=lambda module: True)
    settings = child.settings
    assert settings["rows"]["model"] == "haiku" and settings["hold_cap_s"] == 60
    assert settings["rows"]["run_limit_calls"] == 8 and settings["report"]["to"] == "caller"
    plain = presets.resolve(presets.Request(cwd=str(tmp_path)), presets=presets.read(),
                            available=lambda module: True)
    assert plain.children == ()
    assert [p.code for p in presets.check(available=lambda module: True) if p.code] == []


def test_memory_declares_the_preset_and_the_session_kind():
    pyproject = tomllib.loads(
        (Path(__file__).parents[1] / "pyproject.toml").read_text(encoding="utf-8"))
    points = pyproject["project"]["entry-points"]
    assert points["moxi.launcher.briefs"]["memory.recall"] == \
        "moxi_memory.recall_brief:recall"
    assert points["moxi.turns.reference_kinds"]["session"] == "moxi_memory.references:SESSION"
    assert points["moxi.launcher.presets"]["memory"] == "moxi_memory:presets.toml"
    source = Path(references.__file__).read_text(encoding="utf-8")
    assert "moxi_launcher" not in source
