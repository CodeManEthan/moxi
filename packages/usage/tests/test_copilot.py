"""GitHub Copilot CLI in the token index and its reports. A Copilot session is one file
that holds every agent's lines, a helper's with its own `agentId`: the index lists it once
and reads it once for all its agents, so a helper's tokens are in the session's sums once,
however the file is read, and the reports tell its agents apart by each request's agent.
Records are sessions' own Copilot writer (`helper_run`); a priced model is a `[[model]]`
row of the test's config."""

import json
import shutil
from pathlib import Path

import pytest
from moxi_dev.testing import toml_string

from moxi_sessions import api as sessions
from moxi_usage import api, cli, index, keys, reports, store

from conftest import write_config

CopilotSession = sessions.testing.CopilotSession
ClaudeTranscript = sessions.testing.ClaudeTranscript
helper_run = sessions.testing.helper_run
claude_usage = sessions.testing.usage

SESSION = sessions.testing.copilot.SESSION
OTHER = "0190d000-0000-7000-8000-00000000c0c2"
PLAIN = "0190d000-0000-7000-8000-00000000c0c3"
MODEL = "gpt-model-x"
PRICED = (f'[[model]]\nid = "{MODEL}"\ninput = 2.0\noutput = 8.0\ncache_read = 0.5\n'
          'cache_write_5m = 2.5\nwindow = 400000\n')


class Readings:
    """Stands for the readings store: Copilot gives no limits records."""

    def add_codex(self, records, *, now, env=None, source_root=None,
                  usage_account_id=None):
        return len(list(records))

    def prune(self, *, now, env=None):
        return 0


@pytest.fixture
def root():
    return Path(sessions.root("copilot"))


def run(**kw):
    kw.setdefault("projects", None)
    kw.setdefault("workers", 1)
    result = index.pass_(readings=Readings(), **kw)
    conn = store.connect()
    try:
        assert store.check(conn) == []
    finally:
        conn.close()
    return result


def rows(sql, *args):
    conn = store.connect()
    try:
        return [dict(row) for row in conn.execute(sql, args)]
    finally:
        conn.close()


def shutdown_sums(session):
    """What the session's `session.shutdown` line sums: its requests and input tokens."""
    line = next(json.loads(text) for text in session.lines
                if '"session.shutdown"' in text)
    (metrics,) = line["data"]["accountingSnapshot"]["modelMetrics"].values()
    return metrics["requests"]["count"], metrics["usage"]["inputTokens"]


def totals(kind, **kw):
    found = api.report(kind, harness="copilot", fresh=False, tz="UTC", **kw)
    return found.total["requests"], found.total["input"]


def report(kind, **kw):
    return api.report(kind, harness="copilot", fresh=False, tz="UTC", **kw)


# --- counting -------------------------------------------------------------------------

def test_a_session_and_its_helpers_count_once_in_every_report(root, capsys):
    session, _ = helper_run(root)
    sums = shutdown_sums(session)
    assert sums == (10, 44_000)
    assert cli.main(["sessions", "--harness", "copilot", "--json"]) == 0
    (row,) = json.loads(capsys.readouterr().out)["rows"]
    assert (row["session_id"], row["requests"], row["input"]) == (SESSION, *sums)
    for kind in ("daily", "monthly", "models", "projects", "sessions"):
        assert totals(kind) == sums, kind
    (file_row,) = rows("SELECT * FROM files")
    assert (file_row["lane"], file_row["kind"], file_row["agent_id"]) == (
        "copilot", "main", None)


def test_a_second_pass_and_a_rebuild_count_the_same(root):
    session, _ = helper_run(root)
    sums = shutdown_sums(session)
    run()
    assert run().reused == 1 and totals("daily") == sums
    assert run(rebuild=True).read == 1 and totals("daily") == sums
    assert totals("sessions") == sums and len(rows("SELECT id FROM files")) == 1


def test_a_file_written_in_pieces_counts_each_helper_once(root, tmp_path):
    whole, made = helper_run(tmp_path / "whole")
    kid, grand = made["agents"]["kid"], made["agents"]["grand"]

    def owner(text):
        return json.loads(text).get("agentId")

    # pieces that end between two lines of the helper, two of its helper, and at the end
    ends = [n for n in range(1, len(whole.lines))
            if owner(whole.lines[n - 1]) == owner(whole.lines[n]) == kid][1:2]
    ends += [n for n in range(1, len(whole.lines))
             if owner(whole.lines[n - 1]) == owner(whole.lines[n]) == grand][2:3]
    ends.append(len(whole.lines))
    piece = CopilotSession(root)
    written = 0
    for end in ends:
        for text in whole.lines[written:end]:
            piece.add_raw(text)
        piece.flush()
        written = end
        result = run()
        assert result.read == 1 and result.lanes["copilot"]["state"] == "online"
    assert totals("daily") == totals("sessions") == shutdown_sums(whole)
    (row,) = report("session", session=SESSION).rows[:1]
    assert row["agent"] == "main" and row["input"] == 12_000


def test_a_copied_session_counts_each_usage_id_once(root):
    session, _ = helper_run(root)
    shutil.copytree(session.path.parent, root / OTHER)
    run()
    assert len(rows("SELECT id FROM files")) == 2
    assert totals("daily") == totals("models") == shutdown_sums(session)
    assert sum(r["requests"] for r in report("sessions").rows) == 10


def no_usage_id(session):
    """The session's last usage line, as the kit wrote it, with no `usageId`."""
    line = json.loads(session.lines[-1])
    del line["data"]["usage"]["accounting"]["usageId"]
    session.lines[-1] = json.dumps(line, separators=(",", ":"))


def test_two_files_with_a_helper_of_the_same_id_and_no_usage_ids_both_count(root):
    """Each file's helper is `agent-...` at the same counter, and its usage line with no
    `usageId` is at the same line, so both ids are `<agent>:line:<n>`: a place in one file,
    qualified by lane and path, never one request of two files."""
    ids = set()
    for session_id in (SESSION, OTHER):
        session = CopilotSession(root, session_id=session_id)
        session.start()
        session.user("go")
        call = session.tool_call("task", {"description": "kid", "prompt": "do kid"})
        agent = session.subagent(call, "kid")
        session.usage(agent=agent, input_tokens=3000)
        no_usage_id(session)
        session.write()
        ids.add((agent, len(session.lines)))
    assert len(ids) == 1
    run()
    assert totals("daily") == (2, 6000)
    assert sorted(r["requests"] for r in report("sessions").rows) == [1, 1]


def test_a_copilot_line_id_is_file_local_and_no_other_harness_key_changes():
    lane = {"lane": "copilot", "path": "/s/events.jsonl"}
    for request_id in ("line:7", "agent-0013:line:7"):
        assert keys.is_file_local(request_id, harness="copilot")
        assert keys.namespaced("copilot", request_id, **lane) == (
            f"copilot:{request_id}\0copilot\0/s/events.jsonl")
    assert keys.namespaced("copilot", "use-0014", **lane) == "copilot:use-0014"
    assert not keys.is_file_local("agent-0013:line:x", harness="copilot")
    # every other harness's keys are as they were
    assert not keys.is_file_local("agent-0013:line:7")
    for harness in ("claude", "codex", "grok", "pi"):
        assert keys.namespaced(harness, "agent-0013:line:7", **lane) == (
            f"{harness}:agent-0013:line:7")


def test_archive_rows_from_before_the_copilot_lane_keep_their_claims(tmp_path,
                                                                    monkeypatch):
    """Archives ranked one lower, before the Copilot lane, move to `ARCHIVE_RANK` on: the
    same session in two archives keeps the claim it had."""
    one, two = tmp_path / "b-one", tmp_path / "a-two"
    for archive in (one, two):
        t = ClaudeTranscript(archive / "projects", session_id=PLAIN)
        t.user("go")
        t.assistant("one", usage=claude_usage(output=11))
        t.write()
    write_config(f'[[claude.archive_roots]]\npath = {toml_string(one)}\nid = "one"\n'
                 f'[[claude.archive_roots]]\npath = {toml_string(two)}\nid = "two"\n')
    with monkeypatch.context() as old:
        old.setattr(index, "ARCHIVE_RANK", index.ARCHIVE_RANK - 1)
        run()
    before = rows("SELECT f.lane, r.key FROM requests r JOIN files f ON f.id = r.file_id"
                  " WHERE r.won = 1")
    assert {r["lane"] for r in before} == {"archive:one"}
    run()
    assert {r["lane"]: r["rank"] for r in rows("SELECT lane, rank FROM files")} == {
        "archive:one": index.ARCHIVE_RANK, "archive:two": index.ARCHIVE_RANK + 1}
    assert rows("SELECT f.lane, r.key FROM requests r JOIN files f ON f.id = r.file_id"
                " WHERE r.won = 1") == before


# --- the reports tell the agents apart --------------------------------------------------

def test_the_session_report_has_each_agent_and_the_helpers_cost(root):
    write_config(PRICED)
    _, made = helper_run(root)
    kid, grand = made["agents"]["kid"], made["agents"]["grand"]
    run()
    found = report("session", session=SESSION)
    assert [(r["agent"], r["kind"], r["title"], r["requests"], r["input"])
            for r in found.rows] == [("main", "main", None, 3, 12_000),
                                     (kid, "subagent", None, 4, 20_000),
                                     (grand, "subagent", None, 3, 12_000)]
    (row,) = report("sessions").rows
    helpers = sum(r["cost"] for r in found.rows if r["agent"] != "main")
    assert helpers > 0 and row["subagent_cost"] == pytest.approx(helpers)
    assert row["cost"] == pytest.approx(found.total["cost"])
    assert row["turns"] == 1
    by_agent = report("terms", session=SESSION, by="agent").rows
    assert [(r["agent"], r["kind"], r["input"]) for r in by_agent] == [
        ("main", "main", 12_000), (kid, "subagent", 20_000), (grand, "subagent", 12_000)]


def test_a_sessions_turns_are_its_main_agents(root):
    """A prompt the main agent answers with no model call, while a helper goes on, opens
    an interaction the helper's next requests carry: the session's turns are the main
    agent's alone."""
    session, made = helper_run(root)
    session.user("Never mind.")
    session.abort()
    session.model_call(agent=made["agents"]["kid"], input_tokens=10_000)
    session.flush()
    run()
    turns = {r["turn_id"] for r in rows("SELECT turn_id FROM requests")}
    assert len(turns) == 2
    (row,) = report("sessions").rows
    assert (row["requests"], row["turns"]) == (11, 1)


def test_requests_and_reader_calls_read_each_agents_rows_alone(root):
    _, made = helper_run(root)
    kid, grand = made["agents"]["kid"], made["agents"]["grand"]
    run()
    for agent, sizes in (("main", [2000, 4000, 6000]), (kid, [2000, 4000, 6000, 8000]),
                         (grand, [2000, 4000, 6000])):
        got = report("requests", session=SESSION, agent=agent)
        assert [r["context"] for r in got.rows] == sizes, agent
        assert [c.context for c in reports.reader_calls("copilot", SESSION,
                                                        agent=agent)] == sizes
    assert report("requests", session=SESSION, agent="agent-none").rows == []
    assert reports.reader_calls("copilot", SESSION, agent="agent-none") is None


def plain(root, session_id):
    """A session of the main agent's calls alone, as `helper_run`'s main agent makes them."""
    session = CopilotSession(root, session_id=session_id)
    session.start()
    session.model_change()
    session.user("Start the helpers.")
    for size in (2000, 4000):
        call = session.model_call(input_tokens=size, tool=("bash", {"command": "echo"}))
        session.tool_result(call, "ok")
        session.turn_end()
    session.model_call(input_tokens=6000, text="started")
    session.write()
    return session


def test_the_restart_point_is_the_main_agents_as_without_helpers(root):
    helper_run(root)
    plain(root, PLAIN)
    run()
    points = reports.session_points([("copilot", SESSION), ("copilot", PLAIN)])
    assert points[("copilot", SESSION)].as_dict()["calls"] == 3
    assert points[("copilot", SESSION)].as_dict() == points[("copilot", PLAIN)].as_dict()


def test_a_helpers_compaction_shows_on_no_agent_and_the_main_agents_does(root):
    session, made = helper_run(root)
    kid = made["agents"]["kid"]
    session.compaction(pre_tokens=9000, agent=kid)
    session.flush()
    run()
    assert rows("SELECT * FROM marks") == []
    for agent in ("main", kid, made["agents"]["grand"]):
        assert report("requests", session=SESSION, agent=agent).total["marks"] == []
    # two of the main agent's with only a helper's request between them are one
    session.compaction(pre_tokens=7000)
    session.model_call(agent=kid, input_tokens=10_000)
    session.compaction(pre_tokens=7500)
    session.flush()
    run()
    marks = report("requests", session=SESSION).total["marks"]
    assert [(m["after"], m["pre_tokens"]) for m in marks] == [(3, 7000)]
    helper = report("requests", session=SESSION, agent=kid).total
    assert helper["marks"] == [] and helper["marks_known"]
    conn = store.connect()
    try:
        with conn:
            conn.execute("UPDATE files SET marks_read = 0")
    finally:
        conn.close()
    # the helper's rows are its session's file's, whose marks are still to be read
    assert not report("requests", session=SESSION, agent=kid).total["marks_known"]


def test_the_context_and_a_cold_resume_are_the_main_agents_when_a_helper_is_newest(root):
    write_config(PRICED)
    session, made = helper_run(root)
    session.usage(agent=made["agents"]["kid"], input_tokens=90_000, cache_write=80_000)
    session.flush()
    plain(root, PLAIN)
    run()
    conn = store.connect()
    try:
        newest = conn.execute("SELECT r.agent_id FROM requests r JOIN files f"
                              " ON f.id = r.file_id WHERE f.session_id = ?"
                              " ORDER BY r.ts DESC LIMIT 1", (SESSION,)).fetchone()[0]
        assert newest == made["agents"]["kid"]
        got = reports.session_context(conn, "copilot", SESSION, resume=True)
        alone = reports.session_context(conn, "copilot", PLAIN, resume=True)
    finally:
        conn.close()
    assert got["tokens"] == alone["tokens"] == 6000
    assert got["window"] == 400_000
    assert got["resume"] == alone["resume"] and got["resume"].dollars is not None
    assert reports.session_resume(SESSION, harness="copilot") == alone["resume"]


def test_a_claude_sessions_subagent_and_agent_lines_read_as_before(tmp_path):
    """Claude's rows keep their file's agent: a subagent file's are the subagent's, and a
    main file's line that carries an `agentId` stays the main agent's."""
    t = ClaudeTranscript(Path(sessions.root("claude")), session_id=PLAIN)
    t.user("go")
    t.assistant("one", usage=claude_usage(input_tokens=100, cache_read=0),
                request_id="req_main_1")
    t.request(usage_block=claude_usage(input_tokens=200, cache_read=0),
              request_id="req_main_2").text("marked", agentId="a0190b00000000aa")
    sub = t.subagent("a0190b0000000001")
    sub.user("help")
    sub.assistant("sub", usage=claude_usage(input_tokens=300, cache_read=0),
                  request_id="req_sub_1")
    t.write()
    run()
    found = api.report("session", session=PLAIN, harness="claude", fresh=False, tz="UTC")
    assert [(r["agent"], r["kind"], r["requests"], r["input"]) for r in found.rows] == [
        ("main", "main", 2, 300), ("a0190b0000000001", "subagent", 1, 300)]
    (row,) = api.report("sessions", harness="claude", fresh=False, tz="UTC").rows
    assert (row["requests"], row["input"], row["turns"]) == (3, 600, 1)
    got = api.report("requests", session=PLAIN, harness="claude", fresh=False, tz="UTC")
    assert [r["context"] for r in got.rows] == [100, 200]
    assert [c.context for c in reports.reader_calls("claude", PLAIN)] == [100, 200]
    conn = store.connect()
    try:
        assert reports.session_context(conn, "claude", PLAIN)["tokens"] == 200
    finally:
        conn.close()


# --- the context ------------------------------------------------------------------------

def test_the_context_of_the_main_agent_and_of_each_helper(root, capsys):
    _, made = helper_run(root)
    found = {}
    for agent in (None, made["agents"]["kid"], made["agents"]["grand"]):
        argv = ["context", SESSION, "--harness", "copilot", "--json"]
        assert cli.main(argv + (["--agent", agent] if agent else [])) == 0
        found[agent] = json.loads(capsys.readouterr().out)["tokens"]
    assert found == {None: 6000, made["agents"]["kid"]: 8000, made["agents"]["grand"]: 6000}
