"""Pi sessions in the index: walked and turn-read into rows under `pi`, a fork indexed as
its own main session with the turns it copied from its parent left out, the search and
its harness filter, config `harnesses` leaving Pi out, and the search tool's schema."""

import sys

import pytest
from moxi_sessions import api

from moxi_memory import api as memory_api
from moxi_memory import connector, index, ingest, links, state, table

pytestmark = pytest.mark.skipif(sys.platform == "win32",
                                reason="Windows: memory's index locks with fcntl, so memory doesn't run there")

T = api.testing
PARENT = "0190d000-0000-7000-8000-00000000a001"
FORK = "0190d000-0000-7000-8000-00000000a002"
NO_LAUNCHER = links.Link(links.NONE)


class Config(dict):
    pass


def config(**over):
    base = {"harnesses": ["claude", "codex", "opencode", "pi"],
            "index.include_subagents": False, "index.tail_chars": 1000,
            "redact.sets": ["credentials", "broad"]}
    base.update(over)
    return Config(base)


def run(mode="walk", harness=None, sid=None, **kw):
    kw.setdefault("config", config())
    kw.setdefault("launcher", NO_LAUNCHER)
    kw.setdefault("then", lambda args: None)
    return ingest.run(mode, harness, sid, **kw)


def pi(sid=PARENT, **kw):
    return T.PiSession(api.root("pi"), session_id=sid, **kw)


def index_rows():
    with index.open_read() as r:
        return r.conn.execute("SELECT key, harness, session_id, agent_id, text FROM rows "
                              "ORDER BY key").fetchall()


def texts():
    return sorted(r[-1] for r in index_rows())


def test_a_walk_indexes_a_pi_session_under_pi_with_its_working_folder(tmp_path):
    project = tmp_path / "proj"
    s = pi(cwd=str(project))
    s.user("how do the pi widgets render")
    s.assistant("", tool_calls=[{"id": "call-1", "name": "read",
                                 "arguments": {"path": "widget.py"}}])
    s.tool_result("call-1", "def render(): pass")
    s.assistant("the pi widgets render lazily")
    s.write()

    report = run()
    assert not report.busy and report.sources == 1
    got = index_rows()
    mine = [r for r in got if r[-1] in ("how do the pi widgets render",
                                        "the pi widgets render lazily")]
    assert len(mine) == 2
    assert all(r[1] == "pi" and r[2] == PARENT and r[3] is None for r in got)
    row = table.row(state.connect(), "pi", PARENT)
    assert row is not None and row.cwd == str(project)


def test_a_turn_read_takes_what_the_session_added_since_its_cursor():
    s = pi()
    s.user("first pi prompt")
    s.assistant("first pi answer")
    s.write()
    run("turn", "pi", PARENT)
    assert texts() == ["first pi answer", "first pi prompt"]
    s.user("second pi prompt")
    s.assistant("second pi answer")
    s.write()
    report = run("turn", "pi", PARENT)
    assert report.sources == 1
    assert texts() == ["first pi answer", "first pi prompt", "second pi answer",
                       "second pi prompt"]


def test_a_fork_is_its_own_main_session_and_its_copied_turns_give_no_rows():
    parent = pi()
    parent.user("the parent's question about gears")
    parent.assistant("the parent's answer about gears")
    parent.write()
    child = T.fork(parent, session_id=FORK, at=parent.clock + 10)
    child.user("the fork's own question about cogs")
    child.assistant("the fork's own answer about cogs")
    child.write()

    report = run()
    assert report.sources == 2
    got = index_rows()
    by_text = {}
    for r in got:
        by_text.setdefault(r[-1], []).append(r)
    for text in ("the parent's question about gears", "the parent's answer about gears"):
        assert [(r[2], r[3]) for r in by_text[text]] == [(PARENT, None)]
    for text in ("the fork's own question about cogs", "the fork's own answer about cogs"):
        assert [(r[2], r[3]) for r in by_text[text]] == [(FORK, None)]
    sc = state.connect()
    assert table.row(sc, "pi", FORK) is not None and table.row(sc, "pi", PARENT) is not None

    # A turn read of the fork, from its start, leaves the copy out as the walk did.
    run("turn", "pi", FORK)
    assert sorted(r[-1] for r in index_rows()) == sorted(r[-1] for r in got)


def test_search_finds_a_pi_hit_and_filters_by_harness():
    s = pi()
    s.user("where do the zebras graze")
    s.write()
    t = T.ClaudeTranscript(api.root("claude"))
    t.user("zebras in the claude session")
    t.write()
    run()
    both = memory_api.search("zebras")
    assert {h.harness for h in both.hits} == {"pi", "claude"}
    only = memory_api.search("zebras", harness="pi")
    assert [(h.harness, h.session_id) for h in only.hits] == [("pi", PARENT)]


def test_config_harnesses_without_pi_reads_no_pi_session():
    s = pi()
    s.user("a pi prompt nobody indexes")
    s.write()
    run(config=config(harnesses=["claude", "codex", "opencode"]))
    assert texts() == []
    run("turn", "pi", PARENT, config=config(harnesses=["claude"]))
    assert texts() == []


def test_the_search_tool_takes_pi_as_its_harness():
    tool = connector.PROVIDER.tools[0]
    assert "pi" in tool.input_schema["properties"]["harness"]["enum"]
    assert "Pi" in tool.description
