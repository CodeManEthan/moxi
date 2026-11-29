"""The shipped child preset and the session reference kind its report asks for."""

import re
import tomllib
from importlib import resources
from pathlib import Path
from types import SimpleNamespace

import pytest

from moxi_turns import report as turns_report

from moxi_memory import index, recall_brief, references

children = pytest.importorskip("moxi_launcher.children")
check_child, shipped = children.check_child, children.shipped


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


def test_turns_checks_the_session_kind(tmp_path):
    (tmp_path / "notes").mkdir()
    (tmp_path / "notes" / "handoff.md").write_text("kept", encoding="utf-8")
    with index.writer() as writer:
        conn = writer.connect()
        try:
            conn.execute("INSERT INTO rows (key, harness, session_id, kind, text) "
                         "VALUES ('k1', 'claude', 'sess-held', 'user', 'hello')")
        finally:
            conn.close()

    class Entry:
        def __init__(self, name, obj):
            self.name, self._obj = name, obj

        def load(self):
            return self._obj

    known = turns_report.kinds(entries=[Entry("session", references.SESSION)])
    duty = turns_report.Duty(child="subconscious", parent="parent-1", invocation="i1",
                             references=("path", "session"), nothing_found="NOTHING")
    assert turns_report.check(
        "one point [session sess-held] from `notes/handoff.md`", duty, str(tmp_path),
        known).verdict == "passed"
    missed = turns_report.check(
        "one point [session sess-gone]", duty, str(tmp_path), known)
    assert missed.reason == "session reference not found: sess-gone"
    assert turns_report.check("  NOTHING \n", duty, str(tmp_path), known).verdict == \
        "nothing-found"


def test_the_brief_example_is_not_itself_a_reference():
    text = recall_brief.recall(SimpleNamespace(prompt="ingest lock stall"),
                               search=lambda *a, **k: SimpleNamespace(hits=()),
                               places=lambda cwd, override: (None, None))
    assert re.compile(references.SESSION.pattern).search(text) is None
    assert "[session <id>]" in text


def _preset_text() -> str:
    return resources.files("moxi_memory").joinpath("presets.toml").read_text(encoding="utf-8")


def test_the_shipped_preset_is_the_subconscious_child():
    data = tomllib.loads(_preset_text())
    assert set(data) == {"child"}
    assert set(data["child"]) == {"subconscious"}
    child = data["child"]["subconscious"]
    report = child.pop("report")
    assert child == {
        "start": "fork",
        "route": "session",
        "target": ["slot"],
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
    }
    assert report == {
        "to": "parent",
        "references": ["path", "session"],
        "tries": 3,
        "nothing_found": "NOTHING",
        "deliver_nothing_found": False,
    }


def test_the_launcher_accepts_the_shipped_preset_on_claude():
    entry = SimpleNamespace(module="memory", name="memory", target="moxi_memory:presets.toml")
    by_name, conflicts = shipped([entry])
    assert conflicts == {} and set(by_name) == {"subconscious"}
    assert by_name["subconscious"].origin == "memory"
    child = check_child("subconscious", by_name["subconscious"].values, "claude",
                        available=lambda module: True, conditions=lambda name: True,
                        briefs=lambda name: name == "memory.recall")
    assert child.name == "subconscious"
    assert child.settings["target"] == ["slot"]
    assert child.settings["run_limit_s"] == 0
    assert child.settings["run_limit_calls"] == 0
    assert child.settings["rows"]["tool_limit"] == "listed"
    listed = child.settings["rows"]["tool_limit_list"]
    assert listed.count("command:moxi turns report") == 1
    assert "read" in listed and "search" in listed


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
