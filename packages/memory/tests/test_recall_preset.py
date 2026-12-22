"""The shipped chat-recall preset, retired marker and report reference kind."""

import json
import re
import tomllib
from importlib import resources
from pathlib import Path
from types import SimpleNamespace

import moxi_turns as turns
import pytest

from moxi_memory import index, recall_brief, references

children = pytest.importorskip("moxi_launcher.children")
check_child, shipped = children.check_child, children.shipped


@pytest.fixture(autouse=True)
def claude_has_a_shell(monkeypatch):
    """On Windows Claude Code has a shell only where a bash is found, and the preset's
    commands need one: these rows don't depend on the machine having it."""
    monkeypatch.setenv("CLAUDE_CODE_GIT_BASH_PATH", "bash")


CHAT_RECALL_BEFORE_RETIREMENT = {
    "start": "fresh",
    "route": "session",
    "context": "prompt",
    "target": ["headless"],
    "trigger": "none",
    "trigger_prompts": "own",
    "hold": "none",
    "hold_cap_s": 120,
    "delivery": "with-prompt",
    "lifetime": "until-report",
    "brief_from": "memory.recall",
    "tool_limit": "listed",
    "tool_limit_list": [
        "read",
        "search",
        "command:moxi memory search",
        "command:moxi sessions read",
        "command:moxi turns report",
    ],
    "run_limit_s": 60,
    "run_limit_calls": 8,
    "report": {
        "to": "caller",
        "references": ["path", "session"],
        "tries": 3,
        "nothing_found": "NOTHING",
        "deliver_nothing_found": False,
    },
}


def test_the_pattern_finds_a_bracketed_session_id():
    found = re.compile(references.SESSION.pattern).findall
    assert found("see [session 3f2a91c0, 2026-11-12] and [session agent_1]") == [
        "3f2a91c0",
        "agent_1",
    ]
    assert found("[session 0190b000-0000-7000-8000-000000000001]") == [
        "0190b000-0000-7000-8000-000000000001"
    ]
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
            conn.execute(
                "INSERT INTO rows (key, harness, session_id, kind, text) "
                "VALUES ('k1', 'claude', 'sess-held', 'user', 'hello')"
            )
            conn.execute(
                "INSERT INTO rows (key, harness, session_id, agent_id, kind, "
                "text) VALUES ('k2', 'claude', 'sess-main', 'agent-held', "
                "'user', 'hi')"
            )
            conn.execute(
                "INSERT INTO tails (key, harness, session_id, text) "
                "VALUES ('t1', 'claude', 'tail-held', 'tail')"
            )
            conn.execute(
                "INSERT INTO sources (harness, source, session_id) "
                "VALUES ('claude', 'src-1', 'source-held')"
            )
        finally:
            conn.close()
    for session_id in (
        "sess-held",
        "agent-held",
        "tail-held",
        "source-held",
        "sess-main",
    ):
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
    assert found.findall("one point [session sess-held] from `notes/handoff.md`") == [
        "sess-held"
    ]
    assert references.SESSION.resolve("sess-gone", "/no/such") is False


def test_the_brief_example_is_not_itself_a_reference():
    text = recall_brief.recall(
        SimpleNamespace(prompt="ingest lock stall"),
        search=lambda *a, **k: SimpleNamespace(hits=()),
        places=lambda cwd, override: (None, None),
    )
    assert re.compile(references.SESSION.pattern).search(text) is None
    assert "[session <id>]" in text


def test_the_briefs_report_form_matches_turns_public_contract(tmp_path):
    notes = tmp_path / "notes"
    notes.mkdir()
    (notes / "handoff.md").write_text("source", encoding="utf-8")
    with index.writer() as writer:
        conn = writer.connect()
        try:
            conn.execute(
                "INSERT INTO rows (key, harness, session_id, kind, text) "
                "VALUES ('brief-proof', 'claude', 'sess-proof', 'user', 'fact')"
            )
        finally:
            conn.close()
    report = (
        'Recalled from past sessions and notes for "the lock":\n'
        "- The lock is held in `notes/handoff.md`. [session sess-proof]"
    )
    entries = tomllib.loads(_preset_text())["child"]["chat-recall"]["tool_limit_list"]
    column = turns.tool_map("claude")
    assert column is not None and column.problems(entries) == []
    assert "Bash" in column.allowed_tools(entries)
    duty = turns.Duty(
        child="chat-recall", parent="p", invocation="i", references=("path", "session")
    )
    assert json.loads(duty.stamp())["references"] == ["path", "session"]
    assert re.compile(references.SESSION.pattern).findall(report) == ["sess-proof"]
    assert references.SESSION.resolve("sess-proof", str(tmp_path)) is True


def _preset_text() -> str:
    return (
        resources.files("moxi_memory")
        .joinpath("presets.toml")
        .read_text(encoding="utf-8")
    )


def test_the_shipped_tables_are_a_retired_marker_and_chat_recall():
    data = tomllib.loads(_preset_text())
    assert set(data) == {"child"}
    assert set(data["child"]) == {"subconscious", "chat-recall"}
    marker = data["child"]["subconscious"]
    assert set(marker) == {"retired"}
    assert "no longer ships" in marker["retired"]
    assert "child preset of your own" in marker["retired"]
    assert data["child"]["chat-recall"] == CHAT_RECALL_BEFORE_RETIREMENT


def test_the_launcher_hides_and_refuses_the_retired_marker():
    entry = SimpleNamespace(
        module="memory", name="memory", target="moxi_memory:presets.toml"
    )
    by_name, conflicts = shipped([entry])
    assert conflicts == {} and set(by_name) == {"chat-recall"}
    catalogue = children.Catalogue.of({}, [entry])
    assert catalogue.names() == ["chat-recall"]
    with pytest.raises(children.ChildRefused) as caught:
        catalogue.saved("subconscious")
    assert caught.value.code == "retired-child"
    assert "retired by memory" in caught.value.problem
    assert "child preset of your own" in caught.value.hint


def test_from_the_retired_subconscious_names_the_copy_fix():
    entry = SimpleNamespace(
        module="memory", name="memory", target="moxi_memory:presets.toml"
    )
    catalogue = children.Catalogue.of({"mine": {"from": "subconscious"}}, [entry])
    with pytest.raises(children.ChildRefused) as caught:
        catalogue.resolved("mine")
    assert caught.value.code == "retired-child"
    assert "copy the keys child.mine took from child.subconscious" in caught.value.hint
    assert "then remove from" in caught.value.hint


def test_chat_recall_preserves_its_settings_and_launches_for_a_caller():
    entry = SimpleNamespace(
        module="memory", name="memory", target="moxi_memory:presets.toml"
    )
    saved = children.Catalogue.of({}, [entry]).resolved("chat-recall")
    assert dict(saved.values) == CHAT_RECALL_BEFORE_RETIREMENT
    child = check_child(
        "chat-recall",
        saved.values,
        "claude",
        available=lambda module: True,
        conditions=lambda name: True,
        parent=False,
        caller=True,
        origin=saved.origin,
        briefs=lambda name: name == "memory.recall",
    )
    settings = child.settings
    assert (settings["start"], settings["context"], settings["target"]) == (
        "fresh",
        "prompt",
        ["headless"],
    )
    assert (settings["trigger"], settings["hold"]) == ("none", "none")
    assert settings["report"]["to"] == "caller"
    assert settings["report"]["references"] == ["path", "session"]
    assert settings["report"]["nothing_found"] == "NOTHING"
    assert settings["rows"]["run_limit_s"] == 60
    assert settings["rows"]["run_limit_calls"] == 8
    assert settings["rows"]["tool_limit_list"].count("command:moxi turns report") == 1


def test_chat_recall_reports_to_its_caller_only():
    entry = SimpleNamespace(
        module="memory", name="memory", target="moxi_memory:presets.toml"
    )
    saved = children.Catalogue.of({}, [entry]).resolved("chat-recall")
    with pytest.raises(children.ChildRefused) as caught:
        check_child(
            "chat-recall",
            saved.values,
            "claude",
            available=lambda module: True,
            conditions=lambda name: True,
            parent=True,
            caller=False,
            origin=saved.origin,
            briefs=lambda name: name == "memory.recall",
        )
    assert caught.value.code == "child-no-caller"


def test_presets_check_passes_and_defaults_change_only_chat_recall(
    monkeypatch, tmp_path
):
    caller = pytest.importorskip("moxi_launcher.caller")
    presets = pytest.importorskip("moxi_launcher.presets")
    entry = SimpleNamespace(
        module="memory", name="memory", target="moxi_memory:presets.toml"
    )
    monkeypatch.setattr(
        children,
        "_module_entries",
        lambda given: list(given) if given is not None else [entry],
    )
    file = presets.path()
    file.parent.mkdir(parents=True, exist_ok=True)
    file.write_text(
        '[defaults.child.chat-recall]\nmodel = "haiku"\nhold_cap_s = 60\n',
        encoding="utf-8",
    )
    child, _harness = caller.resolve(
        "chat-recall", parent_row=None, available=lambda module: True
    )
    settings = child.settings
    assert settings["rows"]["model"] == "haiku" and settings["hold_cap_s"] == 60
    assert (
        settings["rows"]["run_limit_calls"] == 8
        and settings["report"]["to"] == "caller"
    )
    plain = presets.resolve(
        presets.Request(cwd=str(tmp_path)),
        presets=presets.read(),
        available=lambda module: True,
    )
    assert plain.children == ()
    assert [
        p.code for p in presets.check(available=lambda module: True) if p.code
    ] == []


def test_memory_declares_the_preset_and_the_session_kind():
    pyproject = tomllib.loads(
        (Path(__file__).parents[1] / "pyproject.toml").read_text(encoding="utf-8")
    )
    points = pyproject["project"]["entry-points"]
    assert (
        points["moxi.launcher.briefs"]["memory.recall"]
        == "moxi_memory.recall_brief:recall"
    )
    assert (
        points["moxi.turns.reference_kinds"]["session"]
        == "moxi_memory.references:SESSION"
    )
    assert points["moxi.launcher.presets"]["memory"] == "moxi_memory:presets.toml"
    source = Path(references.__file__).read_text(encoding="utf-8")
    assert "moxi_launcher" not in source
