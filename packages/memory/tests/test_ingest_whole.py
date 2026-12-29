"""Grok, Muse, Antigravity and Copilot sessions in the index: found (Grok's and Muse's with
their project), read whole and put there in one transaction, and left out with a sessions
too old to read them right; and which of Antigravity's tool outputs give a tail."""

import json
import os
import sqlite3
from datetime import UTC, datetime
from types import SimpleNamespace

import pytest
from moxi import modules
from moxi_sessions import api

from moxi_memory import api as memory_api
from moxi_memory import index, ingest, links, roots, rows, state, table

T = api.testing
both = pytest.mark.parametrize("harness", ["grok", "muse"])
every = pytest.mark.parametrize("harness", ["grok", "muse", "antigravity", "copilot"])


def config(**over):
    return {"harnesses": ["claude", "codex", "opencode", "pi", "grok", "muse",
                          "antigravity", "copilot"],
            "index.include_subagents": False, "index.tail_chars": 1000,
            "redact.sets": ["credentials", "broad"], **over}


def run(mode="walk", harness=None, sid=None, **over):
    return ingest.run(mode, harness, sid, config=config(**over),
                      launcher=links.Link(links.NONE), then=lambda args: None)


def test_absent_chat_store_allows_first_read_and_is_listed_after_an_upload(tmp_path, monkeypatch):
    root = api.root("chat")
    assert not root.exists()
    assert run(harnesses=["chat"]).finished_first_read
    with index.open_read() as reader:
        record, = roots.read(reader.conn, "chat")
        assert record.answered and record.held_in == "uploaded"
        assert not record.listed_whole

    monkeypatch.setattr("moxi_sessions.uploads._tell_stored", lambda result: None)
    export = T.ChatExport(tmp_path / "conversations.json")
    prompt = export.message("prompt", "human", {"type": "text", "text": "Bird count"})
    reply = export.message("reply", "assistant", {"type": "text", "text": "Counted two"},
                            parent="prompt", at="2026-01-02T03:05:05Z")
    export.conversation("birds", prompt, reply)
    assert api.upload_files([export.write()]).ok
    run(harnesses=["chat"])
    with index.open_read() as reader:
        record, = roots.read(reader.conn, "chat")
        assert record.answered and record.listed_whole
        assert reader.conn.execute("SELECT key, text FROM rows ORDER BY time").fetchall() == [
            ("chat|claude:birds|prompt|0", "Bird count"),
            ("chat|claude:birds|reply|0", "Counted two"),
        ]

    export.conversations.clear()
    export.conversation("birds", prompt,
                        updated_at="2026-01-02T03:06:05Z")
    assert api.upload_files([export.write()]).counts["updated"] == 1
    run("turn", "chat", "claude:birds", harnesses=["chat"])
    with index.open_read() as reader:
        assert reader.conn.execute("SELECT key, text FROM rows").fetchall() == [
            ("chat|claude:birds|prompt|0", "Bird count"),
        ]


class AntigravitySession:
    """A made-up Antigravity conversation: one line per step, numbered from 0."""

    def __init__(self, root, *, session_id="brain-1", start=1796086800):
        self.session_id = session_id
        self.path = os.path.join(root, "brain", session_id, ".system_generated", "logs",
                                 "transcript.jsonl")
        self.lines = []
        self.clock = start

    def step(self, kind, **fields):
        """Add one record, at the next step unless `step_index` is given."""
        self.clock += 1
        at = datetime.fromtimestamp(self.clock, UTC).strftime("%Y-%m-%dT%H:%M:%SZ")
        self.lines.append(json.dumps({"type": kind, "step_index": len(self.lines),
                                      "created_at": at, "status": "DONE", **fields}))

    def user(self, text):
        self.step("USER_INPUT", source="USER_EXPLICIT", content=(
            f"<USER_REQUEST>\n{text}\n</USER_REQUEST>\n"
            "<ADDITIONAL_METADATA>\nnoon\n</ADDITIONAL_METADATA>"))

    def respond(self, text="", *commands):
        """A response that says `text` and runs each of `commands`."""
        self.step("PLANNER_RESPONSE", source="MODEL", model="model-a", input_tokens=3,
                  output_tokens=2, content=text, tool_calls=[
                      {"name": "run_command", "args": {"command": c}} for c in commands])

    def output(self, text):
        self.step("GENERIC", source="MODEL", content=text)

    def turn(self, name, *, command="make"):
        self.user(f"{name} question")
        self.respond("", f"{command} {name}")
        self.output(f"{name} output")
        self.respond(f"{name} answer")

    def write(self):
        os.makedirs(os.path.dirname(self.path), exist_ok=True)
        with open(self.path, "w", encoding="utf-8", newline="\n") as fh:
            fh.write("".join(f"{line}\n" for line in self.lines))


def session(harness, **kw):
    """A made-up session of `harness` with one way to add to it: `turn` writes a prompt, a
    call with its result, and an answer."""
    if harness == "antigravity":
        return AntigravitySession(api.root(harness), **kw)
    if harness == "copilot":
        return copilot_session(**kw)
    made = (T.GrokSession if harness == "grok" else T.MuseSession)(api.root(harness), **kw)
    named = "turn_id" if harness == "grok" else "run_id"
    if harness == "muse":
        made.head()

    def turn(name, *, command="make"):
        turn_id = {named: f"turn-{name}"}
        made.user(f"{name} question")
        if harness == "muse":
            made.started(f"turn-{name}")
        call = made.tool_call("Bash", {"command": f"{command} {name}"}, **turn_id)
        made.tool_result(call, f"{name} output", **turn_id)
        made.assistant(f"{name} answer", **turn_id)

    made.turn = turn
    return made


def copilot_session(**kw):
    """A Copilot session with `turn` as `session` gives it: each turn the main agent's."""
    made = T.CopilotSession(api.root("copilot"), **kw)

    def turn(name, *, command="make"):
        made.user(f"{name} question")
        call = made.tool_call("bash", {"command": f"{command} {name}"})
        made.tool_result(call, f"{name} output")
        made.assistant(f"{name} answer")
        made.turn_end()

    made.turn = turn
    return made


def later(made):
    """Move the file's time on, so a walk lists it whatever the clock's grain."""
    st = os.stat(made.path)
    os.utime(made.path, ns=(st.st_atime_ns, st.st_mtime_ns + 2_000_000_000))


def held():
    """Everything the index holds, for a whole comparison."""
    with index.open_read() as r:
        return {name: r.conn.execute(f"SELECT * FROM {name} ORDER BY 1, 2, 3").fetchall()
                for name in ("rows", "tails", "sources", "secret_calls")}


def found(words, **kw):
    return {h.session_id for h in memory_api.search(words, **kw).hits}


def lock_is_free():
    with index.writer():
        return True


# -- found ---------------------------------------------------------------------------------

@both
def test_a_session_is_found_with_its_answer_its_project_and_its_result(harness, tmp_path):
    project = tmp_path / "gadgets"
    (project / ".git").mkdir(parents=True)
    made = session(harness, cwd=str(project))
    made.turn("zebra")
    made.write()
    assert run().sources == 1
    hits = memory_api.search("zebra answer", project="gadgets", harness=harness).hits
    assert hits and {(h.harness, h.session_id) for h in hits} == {(harness, made.session_id)}
    with index.open_read() as r:
        assert set(r.conn.execute("SELECT kind, writer, agent_id FROM rows")) >= {
            ("user", "unknown", None), ("assistant", "model", None), ("tool", "model", None)}
    assert found("output") == set()
    assert found("output", results=True) == {made.session_id}
    assert table.row(state.connect(), harness, made.session_id).cwd == str(project)


def test_an_antigravity_session_is_found_and_has_no_project():
    made = session("antigravity")
    made.user("zebra question")
    made.respond("zebra answer", "make zebra")
    made.output("zebra output")
    made.write()
    assert run().sources == 1
    hits = memory_api.search("zebra answer", harness="antigravity").hits
    assert {h.session_id for h in hits} == {made.session_id}
    with index.open_read() as r:
        assert set(r.conn.execute("SELECT kind, writer, agent_id, label, text FROM rows")) == {
            ("user", "unknown", None, None, "zebra question"),
            ("assistant", "model", None, None, "zebra answer"),
            ("tool", "model", None, None,
             'run_command(make zebra)\n{"command": "make zebra"}')}
    assert found("output") == set()
    assert found("output", results=True) == {made.session_id}
    assert found("zebra", project="gadgets") == set()
    assert table.row(state.connect(), "antigravity", made.session_id).cwd is None


def test_a_secret_in_an_antigravity_message_call_or_output_is_redacted():
    secret = "ghp_" + "aB3dE5fG7hJ9kL1mN3pQ5rS7tU9vW1xY3z5A"
    made = session("antigravity")
    made.user(f"zebra {secret}")
    made.respond(f"walrus {secret}", f"curl -H {secret}")
    made.output(f"gnu {secret}")
    made.write()
    run()
    stored = held()
    assert len(stored["rows"]) == 3 and len(stored["tails"]) == 1
    assert "ghp_" not in repr(stored) and "REDACTED" in repr(stored["tails"])


def test_an_index_from_before_gains_the_sessions_on_an_ordinary_walk():
    claude = T.ClaudeTranscript(api.root("claude"))
    claude.user("zebra in claude")
    claude.write()
    for harness in ("grok", "muse", "antigravity"):
        made = session(harness)
        made.turn("zebra")
        made.write()
    four = ["claude", "codex", "opencode", "pi"]
    run(harnesses=four)
    assert {h.harness for h in memory_api.search("zebra").hits} == {"claude"}
    with index.open_read() as r:
        generation = r.generation
    assert run().sources == 3
    assert {h.harness for h in memory_api.search("zebra").hits} == {
        "claude", "grok", "muse", "antigravity"}
    with index.open_read() as r:
        assert r.generation == generation


# -- which of Antigravity's outputs give a tail --------------------------------------------

KEY = "cat ~/.ssh/id_rsa"


def say(*commands):
    return lambda made: made.respond("", *commands)


def out(text, **at):
    return lambda made: made.step("GENERIC", content=text, **at)


def say_at(step, *commands):
    return lambda made: made.step("PLANNER_RESPONSE", step_index=step, tool_calls=[
        {"name": "run_command", "args": {"command": c}} for c in commands])


def note(made):
    made.step("SYSTEM_MESSAGE", content="noted")


def cut_line(made):
    made.lines.append('{"type": "PLANNER_RESP')


#: The lines of a conversation after its prompt (step 0), and the outputs that give a tail.
TAILS = {
    "each output has its call": ([say("ls", "make"), out("a"), out("b")], {"a", "b"}),
    "no call names the output": ([say(), out("a"), say("ls"), out("b"), out("c")], {"b"}),
    "the output has no step": ([say("ls"), out("a", step_index=None)], set()),
    "a secret call alone": ([say(KEY), out("a"), say("ls"), out("b")], {"b"}),
    "a secret call first": ([say(KEY, "ls", "make"), out("a"), out("b"), out("c"),
                             say("ls"), out("d")], {"d"}),
    "a secret call last": ([say("ls", "make", KEY), out("a"), out("b"), out("c"),
                            say("ls"), out("d")], {"d"}),
    "a call with no output before a secret one": ([say("ls", KEY), out("a")], set()),
    "a secret call whose output comes first": (
        [out("a", step_index=3), out("b", step_index=2), say_at(1, "ls", KEY)], set()),
    "two responses gave the id, one with a secret call": (
        [say_at(1, KEY, "ls"), say_at(2, "make"), out("a", step_index=3)], set()),
    "two calls with one id, one secret": (
        [say_at(1, "ls", "make"), say_at(2, KEY), out("a", step_index=3)], set()),
    "a note before the secret call's output": (
        [say("ls", "make", "date"), say(KEY), note, out("a")], set()),
    "a secret call's response with no step": (
        [say("ls", "make"), say_at(None, KEY), out("a")], set()),
    "an output at its response's own step": (
        [say("ls"), say(KEY), out("a", step_index=2)], set()),
    "a response that can't be read": ([say("ls", "make"), cut_line, out("a")], set()),
    "a nearest response with no call": ([say("ls", "make"), say(), out("a")], set()),
    "an output before its call": ([out("a", step_index=3), say_at(2, "ls")], set()),
    "a response whose tokens can't be read": (
        [say_at(1, "ls", "make"), out("a"), note, out("b", step_index=3)], {"a", "b"}),
}


@pytest.mark.parametrize("batches", ["one batch", "a batch a line"])
@pytest.mark.parametrize("name", TAILS)
def test_an_output_gives_a_tail_only_when_it_cant_be_a_secret_files(name, batches,
                                                                    monkeypatch):
    steps, kept = TAILS[name]
    made = session("antigravity")
    made.user("go")
    for step in steps:
        step(made)
    made.write()
    if batches == "a batch a line":
        monkeypatch.setattr(ingest, "MAX_BYTES", 1)
    run()
    with index.open_read() as r:
        assert {text for (text,) in r.conn.execute("SELECT text FROM tails")} == kept
        calls = [text for (text,) in r.conn.execute("SELECT text FROM rows "
                                                    "WHERE kind = 'tool'")]
    assert ("run_command(~/.ssh/id_rsa)" in calls) is any("id_rsa" in x for x in made.lines)
    assert not any("cat " in text for text in calls)


@both
def test_another_harnesss_outputs_go_by_their_own_calls_id_alone(harness):
    made = session(harness)
    named = {"turn_id" if harness == "grok" else "run_id": "turn-1"}
    made.user("go")
    if harness == "muse":
        made.started("turn-1")
    secret = made.tool_call("Bash", {"command": KEY}, **named)
    plain = made.tool_call("Bash", {"command": "ls"}, **named)
    made.tool_result(secret, "a", **named)
    made.tool_result(plain, "b", **named)
    made.tool_result("call-nobody-made", "c", **named)
    made.assistant("done", **named)
    made.write()
    run()
    with index.open_read() as r:
        assert {text for (text,) in r.conn.execute("SELECT text FROM tails")} == {"b", "c"}


def test_the_kinds_read_to_place_outputs_give_no_row_and_move_no_key():
    made = session("antigravity")
    made.turn("zebra")
    made.write()
    [entry] = list(api.sources("antigravity"))
    policy = rows.Policy(("credentials",), 1000, None)

    def converted(kinds):
        read = api.records_since(entry.source, None, kinds=kinds).records
        return rows.convert(read, source_key="s", main_id="brain-1", agent_id=None,
                            label=None, policy=policy, writer=api.writer)

    assert rows.kinds_read("grok") == rows.KINDS
    more = rows.kinds_read("antigravity")
    assert set(more) == {*rows.KINDS, "request", "malformed"}
    assert converted(more) == converted(rows.KINDS)
    assert len(converted(more).tails) == 1


# -- a file written again ------------------------------------------------------------------

@every
@pytest.mark.parametrize("grown", [False, True])
def test_the_turns_a_cut_file_lost_are_found_in_neither_tier(harness, grown):
    made = session(harness)
    made.turn("kept")
    keep = len(made.lines)
    made.turn("zebra", command="cat ~/.ssh/id_rsa")
    made.write()
    run()
    assert found("zebra") and held()["secret_calls"]
    size = os.path.getsize(made.path)
    del made.lines[keep:]
    if grown:
        for n in range(8):
            made.turn(f"walrus{n}")
    made.write()
    assert (os.path.getsize(made.path) > size) is grown
    later(made)
    run()
    assert found("zebra") == found("zebra", results=True) == set()
    assert found("kept") and found("kept", results=True)
    assert held()["secret_calls"] == []
    assert bool(found("walrus3", results=True)) is grown


def test_a_source_whose_path_differs_only_by_a_wildcard_character_loses_nothing():
    ids = [f"0190d000-0000-7000-8000-00000000a1{n:02}" for n in range(3)]
    made = [session("grok", session_id=sid, group=group)
            for sid, group in zip(ids, ("%2Fwork%2Fa_b", "%2Fwork%2FaXb", "x2Fworkx2Fa_b"))]
    for n, each in enumerate(made):
        each.turn(f"zebra{n}")
        each.write()
    run()
    del made[0].lines[1:]
    made[0].write()
    later(made[0])
    run()
    assert found("zebra0") == set()
    assert found("zebra1") == {ids[1]} and found("zebra2", results=True) == {ids[2]}


@every
def test_a_line_written_again_with_another_time_takes_it(harness):
    made = session(harness)
    made.turn("zebra")
    made.write()
    run()
    before = held()
    again = session(harness, start=made.clock + 5000)
    again.turn("zebra")
    again.write()
    later(again)
    run()
    after = held()
    with index.open_read() as r:
        times = [t for (t,) in r.conn.execute("SELECT time FROM rows UNION ALL "
                                              "SELECT time FROM tails")]
    assert len(after["rows"]) == len(before["rows"])
    assert min(times) >= made.clock + 5000


# -- a read that doesn't finish ------------------------------------------------------------

@every
@pytest.mark.parametrize("how", ["fails", "is killed", "is killed as it writes", "is stuck",
                                 "is written again"])
def test_a_read_that_does_not_finish_changes_nothing_and_is_done_again(harness, how,
                                                                        monkeypatch):
    made = session(harness)
    made.turn("old")
    made.write()
    run()
    before = held()
    made.lines.clear()
    if harness == "muse":
        made.head()
    made.turn("zebra")
    made.turn("walrus")
    made.write()
    later(made)
    real, calls = api.records_since, []

    def broken(item, cursor=None, **kw):
        if getattr(item, "source", item).harness != harness:
            return real(item, cursor, **kw)
        calls.append(cursor)
        assert len(calls) < 50, "the read never ends"
        batch = real(item, cursor, **{**kw, "max_bytes": 400})
        if len(calls) < 3:
            return batch
        if how == "fails":
            raise api.Unreadable("the disk went away")
        if how == "is killed":
            raise KeyboardInterrupt
        if how == "is written again":
            batch.reset = True
            return batch
        return SimpleNamespace(records=(), cursor=cursor, reset=False, complete=False)

    with monkeypatch.context() as patch:
        if how == "is killed as it writes":
            put = ingest._put_exactly

            def killed(conn, name, *rest, **how_put):
                if name == "tails":
                    raise KeyboardInterrupt
                return put(conn, name, *rest, **how_put)

            patch.setattr(ingest, "_put_exactly", killed)
        else:
            patch.setattr(api, "records_since", broken)
        if how.startswith("is killed"):
            with pytest.raises(KeyboardInterrupt):
                run()
        else:
            assert run().unreadable == 1
            assert [w.harness for w in state.read_waiting(state.connect())] == [harness]
    assert held() == before
    assert lock_is_free()
    run()
    assert found("zebra") and found("walrus") and found("old") == set()
    assert state.read_waiting(state.connect()) == []


@both
def test_a_file_that_ends_on_a_prompt_with_no_turn_is_read_to_its_end(harness):
    made = session(harness)
    made.turn("zebra")
    made.user("cancelled prompt")
    made.write()
    assert run().unreadable == 0
    assert found("zebra") and found("cancelled") == set()


# -- who asks ------------------------------------------------------------------------------

@every
def test_an_unchanged_file_is_not_opened_again(harness, monkeypatch):
    made = session(harness)
    made.turn("zebra")
    made.write()
    os.utime(made.path, (T.grok.START, T.grok.START))       # older than the walk
    run()

    def opened(*args, **kw):
        raise AssertionError("an unchanged file was read")

    for name in ("records_since", "records"):
        monkeypatch.setattr(api, name, opened)
    assert run().sources == 0
    later(made)         # its time moved, still before the last walk
    assert run().sources == 0


@every
@pytest.mark.parametrize("mode", ["turn", "gone"])
def test_a_session_read_at_its_turn_or_its_end_is_read_whole(harness, mode, monkeypatch):
    made = session(harness)
    made.turn("zebra")
    made.write()
    run()
    made.lines.clear()
    if harness == "muse":
        made.head()
    for n in range(4):
        made.turn(f"walrus{n}")
    made.write()
    later(made)
    real, cursors = api.records_since, []

    def noted(item, cursor=None, **kw):
        cursors.append(cursor)
        return real(item, cursor, **kw)

    monkeypatch.setattr(api, "records_since", noted)
    run(mode, harness, made.session_id)
    assert cursors == [None]        # at a session's end, the walk after it reads it no more
    run()
    assert cursors == [None]        # nor does a later walk: the file hasn't changed since
    assert found("zebra", results=True) == set() and found("walrus0") and found("walrus3")


# -- rebuilds ------------------------------------------------------------------------------

def test_a_version_rebuild_brings_back_no_row_of_a_source_it_read_whole(monkeypatch):
    """One session in two places, one of them gone: the row the gone file gave is kept,
    and the last turn the file still there has lost is not."""
    here, gone = session("grok"), session("grok", group="%2Felsewhere")
    here.turn("gnu")
    keep = len(here.lines)
    here.turn("zebra")
    here.write()
    gone.turn("walrus")
    run()
    with index.writer() as w:
        conn = w.connect()
        conn.execute("INSERT INTO rows (key, harness, session_id, kind, text) "
                     "VALUES (?, 'grok', ?, 'user', 'walrus kept')",
                     (f"grok|{gone.path}@line:1|0", gone.session_id))
        conn.execute("INSERT INTO sources (harness, source, session_id) "
                     "VALUES ('grok', ?, ?)", (str(gone.path), gone.session_id))
        conn.close()
    del here.lines[keep:]
    here.write()
    monkeypatch.setattr(rows, "redact_version", lambda: 10_000)
    run("rebuild")
    assert found("gnu") and found("walrus") and found("zebra", results=True) == set()


# -- an older sessions ---------------------------------------------------------------------

def older(monkeypatch, newest=12):
    """Make the sessions installed offer no interface above `newest`."""
    real = modules.load
    monkeypatch.setattr(modules, "load", lambda name, *, interface=None: (
        SimpleNamespace(api=None, reason="older", state="failing")
        if name == "sessions" and interface is not None and interface > newest
        else real(name, interface=interface)))


def test_with_an_older_sessions_none_is_read_or_recorded(monkeypatch):
    for harness in ("grok", "muse", "antigravity"):
        made = session(harness)
        made.turn("zebra")
        made.write()
    with monkeypatch.context() as patch:
        older(patch)
        assert not ingest.reader_is_right("chat")
        assert run().sources == 0
        run("turn", "grok", T.grok.SESSION)
        run("turn", "antigravity", "brain-1")
        assert held() == {"rows": [], "tails": [], "sources": [], "secret_calls": []}
        with index.open_read() as r:
            assert not [k for (k,) in r.conn.execute("SELECT key FROM meta")
                        if k.endswith((".grok", ".muse", ".antigravity"))]
            assert index.meta_get(r.conn, "first_read") == "1"
    assert run().sources == 3       # the first walk with a newer one reads them


def test_a_sessions_right_for_the_other_two_alone_leaves_antigravity_out(monkeypatch):
    for harness in ("grok", "muse", "antigravity"):
        made = session(harness)
        made.turn("zebra")
        made.write()
    with monkeypatch.context() as patch:
        older(patch, newest=13)
        assert run().sources == 2
        assert {h.harness for h in memory_api.search("zebra").hits} == {"grok", "muse"}
        assert {s[0] for s in held()["sources"]} == {"grok", "muse"}
    assert run().sources == 1
    assert found("zebra", harness="antigravity") == {"brain-1"}


def test_a_rebuild_with_an_older_sessions_keeps_what_the_index_held(monkeypatch):
    made = session("grok")
    made.turn("zebra")
    made.write()
    run()
    before = held()
    older(monkeypatch)
    run("rebuild")
    assert [r[1:] for r in held()["rows"]] == [r[1:] for r in before["rows"]]
    assert held()["sources"] == before["sources"]
    assert table.row(state.connect(), "grok", made.session_id) is not None


def test_a_config_that_lists_four_harnesses_reads_only_those():
    for harness in ("grok", "muse", "antigravity"):
        made = session(harness)
        made.turn("zebra")
        made.write()
    assert run(harnesses=["claude", "codex", "opencode", "pi"]).sources == 0
    assert found("zebra") == set()


# -- a source's keys, on any system --------------------------------------------------------

@pytest.mark.parametrize("path", [
    "/home/you/.grok/sessions/%2Fwork%2Fa_b/s-1/updates.jsonl",
    r"C:\Users\you\.grok\sessions\C%3A%5Cwork%5Ca_b\s-1\updates.jsonl",
    r"\\nas\you@home\muse\2026\11\29\s-1\session.jsonl"])
def test_only_a_sources_own_rows_are_replaced(path):
    conn = sqlite3.connect(":memory:")
    conn.execute("CREATE TABLE tails (key TEXT NOT NULL UNIQUE, text TEXT)")
    others = [f"grok|{path.replace('_', 'X')}@line:1|0", f"grok|{path.replace('%', '_')}x@line:1|0",
              f"grok|{path}.bak@line:1|0", f"muse|{path}@line:1|0", f"grok|{path}@x/y@line:1|0",
              f"grok|{path.upper()}@line:1|0"]
    own = [f"grok|{path}@line:{n}|0" for n in (1, 2, 10)]
    others = [key for key in others if key not in own]      # a path with no such character
    conn.executemany("INSERT INTO tails VALUES (?, 'old')", [(k,) for k in others + own])
    wrote = ingest._put_exactly(conn, "tails", "grok", path, [
        {"key": own[0], "text": "old"}, {"key": own[1], "text": "new"},
        {"key": f"grok|{path}@line:11|0", "text": "new"}])
    assert wrote == 2
    assert dict(conn.execute("SELECT key, text FROM tails")) == {
        **dict.fromkeys(others, "old"), own[0]: "old", own[1]: "new",
        f"grok|{path}@line:11|0": "new"}
    assert ingest._put_exactly(conn, "tails", "grok", path, []) == 0
    assert {k for (k,) in conn.execute("SELECT key FROM tails")} == set(others)
