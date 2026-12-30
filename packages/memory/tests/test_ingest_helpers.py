"""Helpers in the index: a Copilot session's helpers, whose lines are in the session's one
file, each read and filed on its own under the session's id; and a Grok helper, a session
of its own in Grok's folders, filed under its parent by every read, its rows from an
index that held it otherwise put right by the walk."""

import dataclasses
import json
import os
import shutil

import pytest
from moxi_sessions import api

from moxi_memory import index, ingest, links, snapshot_index, state, table

T = api.testing
PARENT = "01a2a776-87bc-7553-be4e-e39f96807a03"
CHILD = "01a2a776-8c6e-7a11-937c-14210ddc86b4"
OTHER = "01a2a776-9123-7232-9b0c-93434913ae71"
GROUP = "%2Fwork%2Fproject"


def config(**over):
    return {"harnesses": ["claude", "grok", "copilot"], "index.include_subagents": True,
            "index.tail_chars": 1000, "redact.sets": ["credentials", "broad"], **over}


def run(mode="walk", harness=None, sid=None, **over):
    return ingest.run(mode, harness, sid, config=config(**over),
                      launcher=links.Link(links.NONE), then=lambda args: None)


def held():
    """Everything the index holds, for a whole comparison."""
    with index.open_read() as r:
        return {name: r.conn.execute(f"SELECT * FROM {name} ORDER BY 1, 2, 3").fetchall()
                for name in ("rows", "tails", "sources", "secret_calls")}


def filed(harness):
    """Each row of `harness` as (key, session, agent, kind, text), and its sources by key."""
    with index.open_read() as r:
        got = r.conn.execute("SELECT key, session_id, agent_id, kind, text FROM rows "
                             "WHERE harness = ? ORDER BY key", (harness,)).fetchall()
        srcs = dict(r.conn.execute("SELECT source, session_id FROM sources "
                                   "WHERE harness = ?", (harness,)).fetchall())
    return got, srcs


def tails_of(harness, skey):
    first, past = ingest.key_range(harness, skey)
    with index.open_read() as r:
        return r.conn.execute("SELECT session_id FROM tails WHERE key >= ? AND key < ?",
                              (first, past)).fetchall()


def session_row(harness, session_id):
    return table.row(state.connect(), harness, session_id)


def later(path):
    """Move a file's time on, so a walk lists it whatever the clock's grain."""
    st = os.stat(path)
    os.utime(path, ns=(st.st_atime_ns, st.st_mtime_ns + 2_000_000_000))


def back(path):
    """Set a file's time well before any walk."""
    os.utime(path, (T.grok.START, T.grok.START))


# -- Copilot -------------------------------------------------------------------------------

def copilot_run():
    made, info = T.helper_run(api.root("copilot"))
    return made, info["agents"]["kid"], info["agents"]["grand"]


def by_agent(rows_):
    out = {}
    for _, _, agent, kind, text in rows_:
        out.setdefault(agent, []).append((kind, text))
    return out


@pytest.mark.parametrize("mode", ["walk", "rebuild", "all", "turn", "gone"])
def test_every_read_files_each_copilot_agent_under_the_session_on_its_own(mode):
    made, kid, grand = copilot_run()
    path = str(made.path)
    run(mode, "copilot", made.session_id)
    got, srcs = filed("copilot")
    assert srcs == {path: made.session_id, f"{path}#{kid}": made.session_id,
                    f"{path}#{grand}": made.session_id}
    assert {session for _, session, *_ in got} == {made.session_id}
    agents = by_agent(got)
    assert set(agents) == {None, kid, grand}
    assert ("user", "Start the helpers.") in agents[None]
    assert ("assistant", "started") in agents[None]
    assert ("assistant", "kid done") in agents[kid]
    assert ("assistant", "grand done") in agents[grand]
    texts = [text for *_, text in got]
    assert len(texts) == len(set(texts))            # each text once
    assert not {"do kid", "do grand"} & set(texts)   # the prompts Copilot wrote
    for key, _, agent, *_ in got:                   # each agent's rows under its own key
        assert key.startswith(f"copilot|{path}{'' if agent is None else '#' + agent}@")
    assert tails_of("copilot", f"{path}#{kid}") == []
    assert session_row("copilot", made.session_id) is not None
    assert session_row("copilot", kid) is None and session_row("copilot", grand) is None


@pytest.mark.parametrize("mode", ["walk", "rebuild", "turn"])
def test_with_subagents_off_a_copilot_session_gives_its_main_agents_rows_alone(mode):
    made, kid, grand = copilot_run()
    run(mode, "copilot", made.session_id, **{"index.include_subagents": False})
    got, srcs = filed("copilot")
    assert srcs == {str(made.path): made.session_id}
    assert set(by_agent(got)) == {None}
    assert ("assistant", "started") in by_agent(got)[None]


def test_a_change_replaces_each_copilot_agents_rows_and_leaves_the_others():
    made, kid, grand = copilot_run()
    run()
    rows_before, _ = filed("copilot")
    made.assistant("kid again", agent=kid)
    made.flush()
    later(made.path)
    run()
    got, _ = filed("copilot")
    assert ("assistant", "kid again") in by_agent(got)[kid]
    assert [r for r in got if r[2] != kid] == [r for r in rows_before if r[2] != kid]
    kid_rows = [r for r in got if r[2] == kid]
    made.assistant("main again")
    made.flush()
    later(made.path)
    run()
    got, _ = filed("copilot")
    assert ("assistant", "main again") in by_agent(got)[None]
    assert [r for r in got if r[2] == kid] == kid_rows


def test_a_helper_gone_from_the_copilot_file_leaves_the_index():
    made, kid, grand = copilot_run()
    run()
    made.lines[:] = [line for line in made.lines
                     if json.loads(line).get("agentId") != grand]
    made.write()
    later(made.path)
    run()
    got, srcs = filed("copilot")
    assert set(by_agent(got)) == {None, kid}
    assert f"{made.path}#{grand}" not in srcs and f"{made.path}#{kid}" in srcs


def failing_for(monkeypatch, agent):
    """Make every read of the Copilot agent `agent` fail."""
    real = api.records_since

    def broken(item, cursor=None, **kw):
        src = getattr(item, "source", item)
        if src.harness == "copilot" and src.agent_id == agent:
            raise api.Unreadable("the disk went away")
        return real(item, cursor, **kw)

    monkeypatch.setattr(api, "records_since", broken)


@pytest.mark.parametrize("mode", ["walk", "turn"])
def test_a_copilot_helper_whose_read_failed_is_there_after_the_next_walk(mode, monkeypatch):
    made, kid, grand = copilot_run()
    with monkeypatch.context() as patch:
        failing_for(patch, kid)
        run(mode, "copilot", made.session_id)
    got, srcs = filed("copilot")
    assert set(by_agent(got)) == {None, grand}      # the main agent's rows are there
    with index.open_read() as r:
        assert r.conn.execute("SELECT reuse FROM sources WHERE source = ?",
                              (str(made.path),)).fetchone() == (None,)
    main_rows = [r for r in got if r[2] is None]
    run()                                           # the file is unchanged
    got, srcs = filed("copilot")
    assert set(by_agent(got)) == {None, kid, grand}
    assert [r for r in got if r[2] is None] == main_rows
    assert run().sources == 0                       # now stored with its reuse value


def test_a_child_killed_between_two_copilot_agents_leaves_the_file_to_be_read_again(
        monkeypatch):
    made, kid, grand = copilot_run()
    run()
    made.assistant("grand again", agent=grand)
    made.assistant("kid again", agent=kid)
    made.flush()
    later(made.path)
    real = api.records_since

    def killed(item, cursor=None, **kw):
        if getattr(item, "source", item).agent_id == kid:
            raise KeyboardInterrupt
        return real(item, cursor, **kw)

    with monkeypatch.context() as patch:
        patch.setattr(api, "records_since", killed)
        with pytest.raises(KeyboardInterrupt):
            run()
    assert ("assistant", "kid again") not in by_agent(filed("copilot")[0])[kid]
    run()
    agents = by_agent(filed("copilot")[0])
    assert ("assistant", "kid again") in agents[kid]
    assert ("assistant", "grand again") in agents[grand]


def offline(monkeypatch, harness):
    """Make every folder of `harness` fail to list."""
    real = api.corpus

    def corpus(name, **kw):
        listings = real(name, **kw)
        if name != harness:
            return listings
        return tuple(dataclasses.replace(each, ok=False, reason="offline", entries=())
                     for each in listings)

    monkeypatch.setattr(api, "corpus", corpus)


def waiting():
    return [(w.source, w.lookup) for w in state.read_waiting(state.connect())]


def test_a_waiting_copilot_helper_is_read_once_its_root_answers(monkeypatch):
    made, kid, grand = copilot_run()
    with monkeypatch.context() as patch:
        failing_for(patch, kid)
        run()
    assert waiting() == [(f"{made.path}#{kid}", made.session_id)]
    with monkeypatch.context() as patch:
        offline(patch, "copilot")
        run()
    assert waiting() == [(f"{made.path}#{kid}", made.session_id)]
    assert kid not in by_agent(filed("copilot")[0])
    run()
    assert waiting() == []
    assert kid in by_agent(filed("copilot")[0])


def test_a_waiting_copilot_helper_stops_waiting_when_subagents_go_off(monkeypatch):
    made, kid, grand = copilot_run()
    with monkeypatch.context() as patch:
        failing_for(patch, kid)
        run()
    assert waiting() == [(f"{made.path}#{kid}", made.session_id)]
    with monkeypatch.context() as patch:
        offline(patch, "copilot")
        run(**{"index.include_subagents": False})
    assert waiting() == []


# -- the key -------------------------------------------------------------------------------

WIN = r"C:\Users\you\.copilot\session-state\s-1\events.jsonl"
WIN_HASH = r"C:\Users\you\a#b\session-state\s-1\events.jsonl"
COWORK = "/home/you/cowork/local_1/audit.jsonl"
WIN_COWORK = r"C:\Users\you\a#b\local_1\audit.jsonl"
POSIX = "/home/you/.copilot/session-state/s-1/events.jsonl"
POSIX_HASH = "/home/you/a#b/session-state/s-1/events.jsonl"
OPENCODE = "/home/you/.local/share/opencode/opencode.db"


@pytest.mark.parametrize(("harness", "skey", "parts"), [
    ("copilot", POSIX, (POSIX, None)),
    ("copilot", f"{POSIX}#agent-0003", (POSIX, "agent-0003")),
    ("copilot", POSIX_HASH, (POSIX_HASH, None)),
    ("copilot", f"{POSIX_HASH}#agent-0003", (POSIX_HASH, "agent-0003")),
    ("copilot", "/home/you/events.jsonl#x/s-1/events.jsonl",
     ("/home/you/events.jsonl#x/s-1/events.jsonl", None)),
    ("copilot", WIN, (WIN, None)),
    ("copilot", f"{WIN}#agent-0003", (WIN, "agent-0003")),
    ("copilot", WIN_HASH, (WIN_HASH, None)),
    ("copilot", f"{WIN_HASH}#agent-0003", (WIN_HASH, "agent-0003")),
    ("copilot", f"{COWORK}#call-1", (f"{COWORK}#call-1", None)),
    ("claude", COWORK, (COWORK, None)),
    ("claude", f"{COWORK}#call-1", (COWORK, "call-1")),
    ("claude", WIN_COWORK, (WIN_COWORK, None)),
    ("claude", f"{WIN_COWORK}#call-1", (WIN_COWORK, "call-1")),
    ("claude", f"{POSIX}#agent-0003", (f"{POSIX}#agent-0003", None)),
    ("opencode", f"{OPENCODE}#ses_1", (f"{OPENCODE}#ses_1", None)),
    ("opencode", r"C:\Users\you\opencode.db#ses_1", (r"C:\Users\you\opencode.db#ses_1", None)),
])
def test_a_source_key_is_taken_apart_after_its_files_own_name_alone(harness, skey, parts):
    assert ingest.split_key(harness, skey) == parts
    assert snapshot_index._source_file(harness, skey) == parts


# -- Grok ----------------------------------------------------------------------------------

def tie(parent_dir, child, **meta):
    helper_dir = parent_dir / "subagents" / child
    helper_dir.mkdir(parents=True)
    (helper_dir / "meta.json").write_text(json.dumps(
        {"subagent_id": child, "parent_session_id": parent_dir.name,
         "child_session_id": child, "subagent_type": "general-purpose",
         "description": "a helper", **meta}))


def grok(session_id, word):
    made = T.GrokSession(api.root("grok"), session_id=session_id, group=GROUP)
    made.user(f"{word} question")
    call = made.tool_call("Bash", {"command": f"make {word}"}, turn_id=f"t-{word}")
    made.tool_result(call, f"{word} output", turn_id=f"t-{word}")
    made.assistant(f"{word} answer", turn_id=f"t-{word}")
    made.write()
    return made


def grok_pair(*, tied=True):
    parent, child = grok(PARENT, "walrus"), grok(CHILD, "zebra")
    if tied:
        tie(parent.path.parent, CHILD)
    return parent, child


def grok_rows():
    return [(session, agent, kind, text) for _, session, agent, kind, text
            in filed("grok")[0]]


def child_rows():
    return [r for r in grok_rows() if "zebra" in r[3]]


def assert_under_parent(child):
    """The helper's rows are under its parent with its own id as the agent, each text
    once; it has no tail and no row in the session table."""
    mine = child_rows()
    assert mine and {(s, a) for s, a, *_ in mine} == {(PARENT, CHILD)}
    texts = [text for *_, text in grok_rows()]
    assert len(texts) == len(set(texts))
    assert filed("grok")[1][str(child.path)] == PARENT
    assert tails_of("grok", str(child.path)) == []
    assert session_row("grok", CHILD) is None


@pytest.mark.parametrize(("mode", "sid"), [("walk", None), ("rebuild", None),
                                           ("turn", PARENT), ("turn", CHILD)])
def test_every_read_files_a_grok_helper_under_its_parent(mode, sid):
    parent, child = grok_pair()
    run(mode, "grok", sid)
    assert_under_parent(child)
    if sid != CHILD:
        assert {(s, a) for s, a, _, t in grok_rows() if "walrus" in t} == {(PARENT, None)}
        assert session_row("grok", PARENT) is not None


def test_a_read_of_a_grok_helpers_own_id_reads_nothing_with_subagents_off():
    run()
    grok_pair()
    run("turn", "grok", CHILD, **{"index.include_subagents": False})
    assert held()["rows"] == [] and session_row("grok", CHILD) is None


def as_its_own_agent(self, src, own):
    """How an earlier walk filed a Grok helper: under its own id, as its own agent."""
    return ingest.Role(own, src.agent_id)


@pytest.mark.parametrize("setting", [True, False])
@pytest.mark.parametrize("how", ["walk", "rebuild"])
@pytest.mark.parametrize("before", ["a session of its own", "its own agent"])
def test_a_grok_helpers_rows_from_before_are_put_right(before, how, setting, monkeypatch):
    if before == "a session of its own":
        parent, child = grok_pair(tied=False)
        back(parent.path)
        back(child.path)
        run()
        assert session_row("grok", CHILD) is not None
        assert tails_of("grok", str(child.path)) == [(CHILD,)]
        assert {(s, a) for s, a, *_ in child_rows()} == {(CHILD, None)}
        tie(parent.path.parent, CHILD)
    else:
        parent, child = grok_pair()
        back(parent.path)
        back(child.path)
        with monkeypatch.context() as patch:
            patch.setattr(ingest.Ingest, "grok_role", as_its_own_agent, raising=False)
            run()
        assert {(s, a) for s, a, *_ in child_rows()} == {(CHILD, CHILD)}
    with index.open_read() as r:
        reuse = r.conn.execute("SELECT reuse FROM sources WHERE source = ?",
                               (str(child.path),)).fetchone()[0]
    assert json.loads(reuse)[:2] == [os.stat(child.path).st_size,
                                    os.stat(child.path).st_mtime_ns]
    parent_rows = [r for r in grok_rows() if r[0] == PARENT]
    run(how, **{"index.include_subagents": setting})
    if setting:
        assert_under_parent(child)
    else:
        assert child_rows() == [] and session_row("grok", CHILD) is None
        assert str(child.path) not in filed("grok")[1]
        assert tails_of("grok", str(child.path)) == []
    assert [r for r in grok_rows() if r[0] == PARENT and r[1] is None] == parent_rows
    now = held()
    report = run(**{"index.include_subagents": setting})
    assert (report.rows, report.tails, report.sources) == (0, 0, 0)
    assert held() == now


def test_a_grok_helper_under_its_parent_stays_when_subagents_go_off():
    parent, child = grok_pair()
    run()
    before = child_rows()
    later(child.path)
    run(**{"index.include_subagents": False})
    assert child_rows() == before
    assert {(s, a) for s, a, *_ in before} == {(PARENT, CHILD)}


def test_a_grok_helper_stays_under_its_parent_when_the_parents_files_are_gone():
    parent, child = grok_pair()
    run()
    assert_under_parent(child)
    shutil.rmtree(parent.path.parent)
    run()
    assert_under_parent(child)
    child.user("ocelot question")
    child.assistant("ocelot answer", turn_id="t-ocelot")
    child.flush()
    later(child.path)
    run()
    assert_under_parent(child)
    assert ("assistant", "ocelot answer") in [(k, t) for s, a, k, t in grok_rows()]
    run("all")
    assert_under_parent(child)
    run("rebuild")
    assert_under_parent(child)


def test_a_grok_session_with_no_tie_or_one_that_cant_be_read_stays_a_session():
    alone = grok(PARENT, "walrus")
    untied = grok(CHILD, "zebra")
    other = grok(OTHER, "ocelot")
    broken = other.path.parent / "subagents" / CHILD
    broken.mkdir(parents=True)
    (broken / "meta.json").write_text("{not json")
    for mode in ("walk", "rebuild", "all"):
        run(mode)
        assert {(s, a) for s, a, *_ in grok_rows()} == {(PARENT, None), (CHILD, None),
                                                         (OTHER, None)}
        for each in (alone, untied, other):
            assert session_row("grok", each.session_id) is not None
            assert filed("grok")[1][str(each.path)] == each.session_id
