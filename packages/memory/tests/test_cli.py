"""`moxi memory`: the search lines and the read line under them, exit codes and the
incomplete-answer lines, `ingest` and `reindex` returning at once, and `status`."""

import codecs
import contextlib
import io
import json
import os
import sys
import time

import pytest
from moxi import files
from moxi import config as core_config
from moxi_dev.testing import PROC_WAIT_S, wait_for
from moxi_sessions import api as sessions

from moxi_memory import clock, cli, index, ingest, links, old_sessions, roots, start, state
from moxi_memory import weigh as weighing

T = sessions.testing
START = 1_700_000_000.0


def config(**over):
    base = {"harnesses": ["claude", "codex", "opencode"], "index.include_subagents": False,
            "index.tail_chars": 1000, "redact.sets": ["credentials", "broad"]}
    base.update(over)
    return base


def run(mode="walk", **kw):
    kw.setdefault("config", config())
    kw.setdefault("launcher", links.Link(links.NONE))
    kw.setdefault("then", lambda args: None)
    return ingest.run(mode, **kw)


def claude(n=1, **kw):
    t = T.ClaudeTranscript(sessions.root("claude"),
                           session_id=f"0190b000-0000-7000-8000-{n:012d}", start=START, **kw)
    t._count = 1000 * n
    return t


def memory(capsys, *argv):
    code = cli.main(list(argv), prog="moxi memory")
    out, err = capsys.readouterr()
    return code, out, err


# -- search -----------------------------------------------------------------------------

def test_a_hit_line_and_the_read_line_under_the_hits(capsys, tmp_path):
    (tmp_path / "proj" / ".git").mkdir(parents=True)
    t = claude(cwd=str(tmp_path / "proj"))
    t.user("the lemur question")
    t.write()
    run()
    code, out, _ = memory(capsys, "search", "lemur")
    assert code == 0
    lines = out.splitlines()
    assert lines[0] == (f"1. claude  {t.session_id}  {clock.show(START)}  proj  user")
    assert "«lemur»" in lines[1]
    assert lines[-1] == (f"moxi sessions read {t.session_id} --around "
                         f"{time.strftime('%Y-%m-%dT%H:%M:%SZ', time.gmtime(START))}")


def test_the_read_line_names_the_harness_when_the_hit_is_not_claude_codes(capsys):
    r = T.CodexRollout(sessions.root("codex"))
    r.turn()
    r.user("a capybara in codex")
    r.write()
    run()
    code, out, _ = memory(capsys, "search", "capybara")
    assert code == 0
    read = out.splitlines()[-1]
    assert read.startswith(f"moxi sessions read {r.thread_id} --harness codex --around ")


def test_no_match_exits_0_and_says_how_many_rows(capsys):
    t = claude()
    t.user("one")
    t.assistant("two")
    t.write()
    run()
    assert memory(capsys, "search", "three") == (0, "no match in 2 rows\n", "")


def test_the_plain_text_counts_the_rows_only_on_a_miss(capsys, monkeypatch):
    from moxi_memory import search

    t = claude()
    t.user("one")
    t.assistant("two")
    t.write()
    run()
    asked = []
    real = search.search

    def spied(*args, counted=True, **kw):
        asked.append(counted)
        return real(*args, counted=counted, **kw)

    monkeypatch.setattr(search, "search", spied)
    code, out, _ = memory(capsys, "search", "one")
    assert code == 0 and "rows" not in out and asked == [False]
    asked.clear()
    assert memory(capsys, "search", "three") == (0, "no match in 2 rows\n", "")
    assert asked == [False, True]
    asked.clear()
    assert json.loads(memory(capsys, "search", "one", "--json")[1])["rows"] == 2
    assert asked == [True]


def test_a_missing_index_before_setup_names_setup(capsys):
    code, out, err = memory(capsys, "search", "anything")
    assert code == 1 and out == ""
    assert "Memory isn't set up yet" in err
    assert "moxi install memory --setup-only" in err
    code, out, _ = memory(capsys, "search", "anything", "--json")
    doc = json.loads(out)
    assert code == 1 and doc["error"] == "missing"
    assert doc["old_sessions"] == {"state": "reading", "before": None}


def test_a_missing_index_after_setup_names_ingest_and_the_cutoff(capsys):
    core_config.set_value("memory", old_sessions.KEY, value=False, by="test")
    moment = old_sessions.settle(from_setup=True)
    code, out, err = memory(capsys, "search", "anything", "--json")
    doc = json.loads(out)
    assert code == 1 and "moxi memory ingest" in err and "reindex" not in err
    assert f"Sessions from before {clock.show(moment)}" in doc["message"]
    assert doc["old_sessions"] == {"state": "off", "before": moment}


def test_a_missing_imported_index_names_the_export(capsys, tmp_path):
    core_config.set_value("memory", "import.from", str(tmp_path), by="test")
    code, _, err = memory(capsys, "search", "anything")
    assert code == 1 and "The imported index is gone" in err
    assert f"moxi memory import {tmp_path}" in err and "ingest" not in err


def test_a_missing_index_during_a_rebuild_says_the_rebuild_runs(capsys):
    with files.lock(index.rebuild_lock_path()):
        code, _, err = memory(capsys, "search", "anything")
    assert code == 1 and "A rebuild has been running" in err and "moxi memory status" in err
    assert "reindex" not in err


def test_an_unreadable_index_exits_1(capsys):
    run()
    path = index.db_path(index.current())
    for suffix in ("-wal", "-shm"):
        if os.path.exists(f"{path}{suffix}"):
            os.remove(f"{path}{suffix}")
    path.write_bytes(b"not a database " * 200)
    code, _, err = memory(capsys, "search", "anything")
    assert code == 1 and "can't be read" in err and "moxi memory reindex" in err


def spoil_state():
    path = state.path()
    for suffix in ("-wal", "-shm"):
        if os.path.exists(f"{path}{suffix}"):
            os.remove(f"{path}{suffix}")
    path.write_bytes(b"not a database " * 200)


def test_a_state_store_that_cant_be_read_is_named_and_the_index_stays_ok(capsys):
    run()
    spoil_state()
    code, _, err = memory(capsys, "search", "anything")
    assert code == 1 and "state.db" in err and "state store can't be read" in err
    assert "index-" not in err and "moxi memory reindex" not in err
    code, out, _ = memory(capsys, "status")
    assert code == 0 and "index: generation" in out
    assert "sessions: the state store can't be read" in out and "state.db" in out
    code, out, _ = memory(capsys, "status", "--json")
    got = json.loads(out)
    assert got["index"] == "ok" and "state.db" in got["sessions_unreadable"]


def test_a_filling_index_and_a_running_rebuild_each_add_one_line(capsys):
    with index.writer() as w:
        conn = w.connect()
        index.meta_set(conn, "listed.claude", 7)
        conn.execute("INSERT INTO sources (harness, source, cursor, reuse) VALUES "
                     "('claude', 'a', '{}', NULL), ('claude', 'b', NULL, ?), "
                     "('claude', 'reset', NULL, NULL)", (json.dumps(ingest.COMPRESSED),))
        conn.close()
    with files.lock(index.rebuild_lock_path()):
        sc = state.connect()
        state.write_entry(sc, START)
        sc.close()
        code, out, _ = memory(capsys, "search", "anything")
        _, json_out, _ = memory(capsys, "search", "anything", "--json")
    doc = json.loads(json_out)
    assert doc["filling"] == {"sources_read": 2, "listed": 7}
    assert doc["old_sessions"] == {"state": "reading", "before": None}
    assert doc["rebuild_started_at"] == START
    assert code == 0
    assert out.splitlines() == [
        "no match in 0 rows",
        "Memory hasn't finished reading your past sessions (2 of 7 so far), "
        "so some may be missing.",
        f"rebuild running since {clock.show(START)}; sessions since then are not in "
        "these results",
    ]


def test_search_names_a_blocked_live_root_even_when_every_listed_source_was_read(capsys,
                                                                                tmp_path):
    with index.writer() as w, contextlib.closing(w.connect()) as conn:
        index.meta_set(conn, "listed.codex", 0)
        roots.write(conn, "claude", [roots.Root(str(tmp_path), why=roots.OFFLINE)])
    code, out, _ = memory(capsys, "search", "anything")
    assert code == 0 and f"couldn't list the folder {tmp_path}" in out
    assert "0 of 0" not in out


def test_switch_off_search_explains_a_miss_and_still_finds_earlier_hits(capsys):
    chat = claude()
    chat.user("okapi")
    chat.write()
    run()
    memory(capsys, "old-sessions", "disable")
    code, out, _ = memory(capsys, "search", "okapi", "--json")
    doc = json.loads(out)
    assert code == 0 and doc["hits"][0]["session_id"] == chat.session_id
    assert doc["notes"] == []
    moment = old_sessions.read_moment()
    assert doc["old_sessions"] == {"state": "off", "before": moment}
    code, out, _ = memory(capsys, "search", "anything")
    assert code == 0 and f"Sessions from before {clock.show(moment)}" in out
    assert old_sessions.ENABLE_LINE in out


def test_search_says_progress_restarts_when_the_finished_index_left_old_sessions_out(capsys):
    with index.writer() as w:
        conn = w.connect()
        try:
            index.meta_set(conn, "first_read", 1)
            index.meta_set(conn, "listed.claude", 5)
            old_sessions.mark(conn, START)
        finally:
            conn.close()
    code, out, _ = memory(capsys, "search", "anything", "--json")
    doc = json.loads(out)
    assert code == 0 and doc["old_sessions"] == {"state": "reading", "before": None}
    assert doc["filling"] == {"sources_read": 0, "listed": None}
    assert "Memory still needs to read the past sessions that were left out" in doc["notes"][0]


def test_search_still_finds_rows_when_the_reread_has_reset_its_cursors(capsys):
    chat = claude()
    chat.user("okapi")
    chat.write()
    run()
    with index.writer() as w, contextlib.closing(w.connect()) as conn:
        old_sessions.mark(conn, START)
        old_sessions.take_in_again(conn)
    code, out, _ = memory(capsys, "search", "okapi", "--json")
    doc = json.loads(out)
    assert code == 0 and doc["hits"][0]["session_id"] == chat.session_id
    assert doc["filling"] == {"sources_read": 0, "listed": None}
    assert "Memory hasn't finished reading your past sessions" in doc["notes"][0]


def test_json_carries_the_hits_the_states_and_the_read_line(capsys):
    t = claude()
    t.user("an okapi")
    t.write()
    run()
    code, out, _ = memory(capsys, "search", "okapi", "--json")
    doc = json.loads(out)
    assert code == 0 and doc["rows"] == 1 and doc["tokens"] == ["okapi"]
    assert doc["old_sessions"] == {"state": "read", "before": None}
    hit, = doc["hits"]
    assert hit["session_id"] == t.session_id and hit["kind"] == "user"
    assert hit["at"] == time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime(START))
    assert doc["top_read_command"] == hit["read_command"] and doc["filling"] is None
    assert doc["rebuild_started_at"] is None and doc["notes"] == []


LINE = "fewer than {} hits had every word; the rest have any word"


def test_a_line_shows_where_the_hits_with_any_word_begin(capsys):
    t = claude()
    t.user("zebra zebra zebra")
    t.user("a zebra and an okapi")
    t.write()
    run()
    code, out, _ = memory(capsys, "search", "zebra okapi", "--limit", "5")
    lines = out.splitlines()
    assert code == 0 and lines.count(LINE.format(5)) == 1
    at = lines.index(LINE.format(5))
    assert lines[at - 2].startswith("1. ") and "«okapi»" in lines[at - 1]
    assert lines[at + 1].startswith("2. ")


def test_no_line_when_every_word_fills_the_list_or_no_hit_has_every_word(capsys):
    t = claude()
    t.user("zebra okapi one")
    t.user("zebra okapi two")
    t.user("zebra alone")
    t.user("capybara alone")
    t.user("an ibis alone")
    t.write()
    run()
    code, out, _ = memory(capsys, "search", "zebra okapi", "--limit", "2")
    assert code == 0 and "every word" not in out and out.startswith("1. ")
    code, out, _ = memory(capsys, "search", "capybara ibis")
    assert code == 0 and "every word" not in out and out.startswith("1. ")
    assert "2. " in out


def test_json_carries_widened_and_every_word(capsys):
    t = claude()
    t.user("zebra okapi")
    t.user("zebra")
    t.write()
    run()
    doc = json.loads(memory(capsys, "search", "zebra okapi", "--json")[1])
    assert doc["widened"] is True
    assert [h["every_word"] for h in doc["hits"]] == [True, False]
    doc = json.loads(memory(capsys, "search", "zebra okapi", "--limit", "1", "--json")[1])
    assert doc["widened"] is False and [h["every_word"] for h in doc["hits"]] == [True]
    doc = json.loads(memory(capsys, "search", "okapi", "--json")[1])
    assert doc["widened"] is False and [h["every_word"] for h in doc["hits"]] == [True]


def test_bad_arguments_exit_2(capsys):
    run()
    assert memory(capsys, "search", "x", "--since", "yesterday-ish")[0] == 2
    assert memory(capsys, "search", "x", "--limit", "0")[0] == 2
    assert memory(capsys, "search", "x", "--harness", "vim")[0] == 2


def test_since_takes_an_age_iso_or_epoch_seconds():
    assert cli.parse_since("7d", now=1000_000.0) == 1000_000.0 - 7 * 86400
    assert cli.parse_since("90m", now=10_000.0) == 10_000.0 - 5400
    assert cli.parse_since("1700000000") == 1_700_000_000.0
    assert cli.parse_since("2023-11-14T22:13:20Z") == 1_700_000_000.0
    with pytest.raises(ValueError):
        cli.parse_since("soon")


def test_since_refuses_a_bare_year():
    for text in ("2026", " 2025 ", "99"):
        with pytest.raises(ValueError, match="ISO 8601"):
            cli.parse_since(text)
    assert cli.parse_since("2026-01-01") > 1_700_000_000.0


# -- weigh ------------------------------------------------------------------------------

def weighed(**fields):
    values = {"parts": [], "new": [], "common": 0,
              "common_at_least": weighing.WORD_COMMON, "uncounted": 0,
              "partial": False, "closest": (), "weighed_tokens": 0,
              "elapsed_ms": 1, "notes": ()}
    values.update(fields)
    return weighing.Weighing(**values)


def test_weigh_reads_utf8_standard_input_with_replacement(capsys, monkeypatch):
    seen = []
    monkeypatch.setattr(sys, "stdin", io.TextIOWrapper(io.BytesIO(b"caf\xc3\xa9\xff")))
    monkeypatch.setattr(weighing, "weigh",
                        lambda text, **kw: seen.append((text, kw)) or weighed())
    code, out, err = memory(capsys, "weigh", "-")
    from moxi_memory.listener import REMINDER

    assert code == 0 and out == f"{REMINDER}\n" and err == ""
    assert seen == [("caf\N{LATIN SMALL LETTER E WITH ACUTE}\N{REPLACEMENT CHARACTER}",
                     {"project": None, "session_id": None, "scratch": False,
                      "forks": False, "subagents": False})]


def test_weigh_passes_its_scope_flags_to_the_library(capsys, monkeypatch):
    seen = []
    monkeypatch.setattr(weighing, "weigh",
                        lambda text, **kw: seen.append((text, kw)) or weighed())
    code, _, _ = memory(capsys, "weigh", "prompt", "--project", "p", "--session",
                        "s", "--scratch", "--forks", "--subagents")
    assert code == 0
    assert seen == [("prompt", {"project": "p", "session_id": "s", "scratch": True,
                                "forks": True, "subagents": True})]


def test_weigh_json_carries_every_result_field(capsys, monkeypatch):
    found = weighed(
        parts=[weighing.Part(text="clip producer", sessions=2, last_at=START)],
        new=[weighing.NewUnit(text="flimflam", sessions=0)], common=3,
        uncounted=1, partial=True, weighed_tokens=3, elapsed_ms=17,
        closest=(weighing.Closest(session_id="s", harness="codex", around=START,
                                  read_command="moxi sessions read s --harness codex"),),
        notes=("index still filling: 1 of 2 sources read",))
    monkeypatch.setattr(weighing, "weigh", lambda text, **kw: found)
    code, out, err = memory(capsys, "weigh", "clip producer flimflam", "--json")
    doc = json.loads(out)
    assert code == 0 and err == "" and "clip producer" in doc["note"]
    assert doc["parts"] == [{"text": "clip producer", "sessions": 2,
                             "last_at": "2023-11-14T22:13:20Z"}]
    assert doc["new"] == [{"text": "flimflam", "sessions": 0}]
    assert doc["common"] == 3 and doc["common_at_least"] == 50
    assert doc["uncounted"] == 1 and doc["partial"] is True
    assert doc["closest"] == [{"session_id": "s", "harness": "codex",
                               "around": "2023-11-14T22:13:20Z",
                               "read_command": "moxi sessions read s --harness codex"}]
    assert doc["weighed_tokens"] == 3 and doc["elapsed_ms"] == 17
    assert doc["notes"] == ["index still filling: 1 of 2 sources read"]


def test_weigh_prints_the_note_then_the_incomplete_lines(capsys, monkeypatch):
    found = weighed(new=[weighing.NewUnit(text="heron", sessions=0)],
                    notes=("index still filling: 1 of 2 sources read",))
    monkeypatch.setattr(weighing, "weigh", lambda text, **kw: found)
    code, out, err = memory(capsys, "weigh", "heron")
    assert code == 0 and err == ""
    assert out.splitlines()[-2:] == [
        "  index incomplete, so no part is called new",
        "index still filling: 1 of 2 sources read",
    ]


def test_weigh_empty_standard_input_is_a_usage_error(capsys, monkeypatch):
    monkeypatch.setattr(sys, "stdin", io.TextIOWrapper(io.BytesIO(b"")))
    code, out, err = memory(capsys, "weigh")
    assert code == 2 and out == ""
    assert err == ("moxi memory weigh: give the prompt text as an argument or on "
                   "standard input\n")


def test_weigh_a_missing_index_exits_1_as_search_does(capsys):
    code, out, err = memory(capsys, "weigh", "heron", "--json")
    assert code == 1 and "moxi install memory --setup-only" in err
    assert json.loads(out)["error"] == "missing"


def test_weigh_an_unreadable_glue_file_exits_1(capsys, monkeypatch):
    def unreadable(text, **kw):
        raise OSError("glue.txt: can't be read")

    monkeypatch.setattr(weighing, "weigh", unreadable)
    code, out, err = memory(capsys, "weigh", "anything", "--json")
    assert code == 1 and "glue.txt" in err
    assert json.loads(out) == {"error": "unreadable",
                               "message": "glue.txt: can't be read"}


# -- ingest and reindex -----------------------------------------------------------------

@pytest.fixture
def slow_child(tmp_path, monkeypatch):
    done = tmp_path / "done"
    child = tmp_path / "slow_child.py"
    child.write_text("import os, sys, time\n"
                     "time.sleep(2)\n"
                     f"part = {str(done)!r} + '.part'\n"
                     "with open(part, 'w') as fh:\n"
                     "    fh.write(' '.join(sys.argv[1:]))\n"
                     f"os.replace(part, {str(done)!r})\n")
    if sys.platform == "win32":
        script = tmp_path / "slow-child.cmd"
        script.write_text(f'@"{sys.executable}" "{child}" %*\n')
    else:
        script = tmp_path / "slow-child"
        script.write_text(f'#!/bin/sh\nexec "{sys.executable}" "{child}" "$@"\n')
        script.chmod(0o755)
    import moxi.paths
    monkeypatch.setattr(moxi.paths, "script", lambda name: script)
    return done


@pytest.mark.parametrize("argv, args", [(["ingest"], "--walk --asked"),
                                        (["ingest", "--all"], "--all"),
                                        (["reindex"], "--rebuild"),
                                        (["reindex", "--relabel"], "--relabel")])
def test_ingest_and_reindex_return_before_their_child_finishes(capsys, slow_child, argv,
                                                                args):
    began = time.monotonic()
    code, out, _ = memory(capsys, *argv)
    assert code == 0 and time.monotonic() - began < 1 and not slow_child.exists()
    assert out.splitlines()[-1] == "watch it with: moxi memory status"
    wait_for(slow_child.exists, timeout=PROC_WAIT_S)
    assert slow_child.read_text() == args


def test_reindex_says_what_a_rebuild_drops_before_it_starts_the_child(capsys, monkeypatch):
    printed = []

    def spawn(args):
        printed.append(capsys.readouterr().out)
        return 4242

    monkeypatch.setattr(start, "spawn", spawn)
    code, out, _ = memory(capsys, "reindex")
    assert code == 0
    assert ("drops each session whose transcript is gone from every folder of its "
            "harness" in printed[0])
    assert "process 4242" in out


def test_reindex_over_rows_an_older_redact_stored_says_what_it_keeps(capsys, monkeypatch):
    t = claude()
    t.user("a prompt")
    t.write()
    run()
    with index.writer() as w:
        conn = w.connect()
        try:
            conn.execute("DELETE FROM meta WHERE key = ?", (index.REDACT_VERSION_KEY,))
        finally:
            conn.close()
    monkeypatch.setattr(start, "spawn", lambda args: 4242)
    code, out, _ = memory(capsys, "reindex")
    assert code == 0
    assert "stored under secrets' redact version 1" in out
    assert "drops no session, and no row of a source it can't read to its end" in out
    assert "that the source no longer gives leaves" in out
    assert "drops each session whose transcript is gone from every folder" not in out


def test_reindex_while_a_rebuild_runs_is_queued_behind_it(capsys, monkeypatch):
    spawned = []
    monkeypatch.setattr(start, "spawn", lambda args: spawned.append(args) or 4242)
    with files.lock(index.rebuild_lock_path()):
        code, out, _ = memory(capsys, "reindex", "--relabel")
    assert code == 0 and spawned == [["--relabel"]]
    assert "queued behind the rebuild that started" in out
    assert "runs when that rebuild ends" in out and "moxi memory status" in out
    assert "started" not in out.replace("rebuild that started", "")


GONE = "0190b000-0000-7000-8000-000000000003"
VERSION_WORDS = "drops no session, and no row of a source it can't read to its end"
DROP_WORDS = ("drops each session whose transcript is gone from every folder of its "
              "harness, and only when every folder of that harness answers it")


def three_sessions_stored_under_an_older_redact():
    """Three sessions read into an index that counts as stored under redact version 1, and
    the third's transcript gone since; nothing asked for yet."""
    made = []
    for n in (1, 2, 3):
        t = claude(n)
        t.user(f"prompt {n}")
        t.write()
        made.append(t)
    run()
    with index.writer() as w:
        conn = w.connect()
        try:
            conn.execute("DELETE FROM meta WHERE key = ?", (index.REDACT_VERSION_KEY,))
        finally:
            conn.close()
    os.remove(made[2].path)
    assert state.peek() == (None, None) and state.peek_removal() is None


def session_ids():
    conn = state.connect()
    try:
        return {row[0] for row in conn.execute("SELECT session_id FROM sessions")}
    finally:
        conn.close()


@pytest.mark.parametrize("argv", [["reindex"], ["reindex", "--relabel"]], ids=" ".join)
def test_two_reindex_typed_back_to_back_each_say_what_its_rebuild_drops(capsys, monkeypatch,
                                                                         argv):
    """Neither child has run when the second is typed. The first rebuild is the version
    rebuild; the second runs after it as an ordinary one and drops the gone session."""
    three_sessions_stored_under_an_older_redact()
    monkeypatch.setattr(start, "spawn", lambda args: 4242)
    code1, out1, _ = memory(capsys, *argv)
    code2, out2, _ = memory(capsys, *argv)
    assert code1 == 0 and code2 == 0
    assert VERSION_WORDS in out1 and "already" not in out1
    assert VERSION_WORDS not in out2 and "it keeps those rows" not in out2
    assert "A rebuild is asked for already." in out2
    assert DROP_WORDS in out2
    mode = "relabel" if "--relabel" in argv else "rebuild"
    first = run(mode)
    assert first.dropped == 0 and len(session_ids()) == 3
    second = run(mode)
    assert second.dropped == 1 and GONE not in session_ids() and len(session_ids()) == 2


def test_reindex_typed_while_the_first_runs_says_it_comes_after_it(capsys, monkeypatch):
    three_sessions_stored_under_an_older_redact()
    monkeypatch.setattr(start, "spawn", lambda args: 4242)
    memory(capsys, "reindex")
    sc = state.connect()
    try:
        assert state.take_request(sc).kind == "rebuild"     # the first child took it
    finally:
        sc.close()
    with files.lock(index.rebuild_lock_path()):
        code, out, _ = memory(capsys, "reindex")
    assert code == 0 and VERSION_WORDS not in out
    assert "A rebuild is going already, and this one runs after it." in out
    assert DROP_WORDS in out and "queued behind the rebuild that started" in out


def test_reindex_typed_once_the_first_is_through_says_what_a_rebuild_drops(capsys,
                                                                          monkeypatch):
    three_sessions_stored_under_an_older_redact()
    monkeypatch.setattr(start, "spawn", lambda args: 4242)
    _, out1, _ = memory(capsys, "reindex")
    assert VERSION_WORDS in out1
    assert run("rebuild").dropped == 0
    code, out, _ = memory(capsys, "reindex")
    assert code == 0 and VERSION_WORDS not in out and "already" not in out
    assert "redact version" not in out
    assert f"A rebuild {DROP_WORDS}" in out


def test_a_rebuild_that_died_leaves_no_trace_that_a_later_reindex_waits_on(capsys,
                                                                          monkeypatch):
    """Its entry, its pid long gone, and its unfinished note stay; its lock went with it."""
    three_sessions_stored_under_an_older_redact()
    sc = state.connect()
    try:
        state.write_entry(sc, 5.0, pid=2 ** 22 + 7)
        state.write_unfinished(sc, 5.0)
    finally:
        sc.close()
    monkeypatch.setattr(start, "spawn", lambda args: 4242)
    for _ in range(2):
        code, out, _ = memory(capsys, "reindex")
        assert code == 0 and VERSION_WORDS in out and "already" not in out
        assert "queued behind" not in out
        assert run("rebuild").dropped == 0      # what it said held: the version rebuild
        with index.writer() as w:
            conn = w.connect()
            try:
                conn.execute("DELETE FROM meta WHERE key = ?", (index.REDACT_VERSION_KEY,))
            finally:
                conn.close()


@pytest.mark.parametrize("argv, args", [
    (["reindex"], ["--rebuild"]), (["reindex", "--relabel"], ["--relabel"]),
    (["ingest", "--all"], ["--all"]), (["ingest"], ["--walk", "--asked"])])
def test_a_request_never_says_started_and_touches_no_writer_lock(capsys, monkeypatch, argv,
                                                                 args):
    spawned, taken = [], []
    monkeypatch.setattr(start, "spawn", lambda a: spawned.append(a) or 4242)
    real = files.lock
    monkeypatch.setattr(files, "lock",
                        lambda path, **kw: taken.append(path) or real(path, **kw))
    code, out, _ = memory(capsys, *argv)
    assert code == 0 and spawned == [args] and taken == []
    assert "process 4242" in out and "started" not in out
    assert ("it runs now, or, if an ingest holds memory's writer lock, as soon as that "
            "ingest ends; `moxi memory status` shows which") in out


# -- status -----------------------------------------------------------------------------

def test_status_shows_a_waiting_request(capsys):
    run()
    conn = state.connect()
    try:
        state.ask(conn, "rebuild", START)
    finally:
        conn.close()
    code, out, _ = memory(capsys, "status")
    assert code == 0 and f"request waiting: rebuild, asked {clock.show(START)}" in out
    code, out, _ = memory(capsys, "status", "--json")
    assert json.loads(out)["waiting"] == {"kind": "rebuild", "asked_at": START}
    run("waiting")
    code, out, _ = memory(capsys, "status")
    assert "request waiting: none" in out


def test_status_shows_every_field(capsys):
    t = claude()
    t.user("q")
    call = t.request().tool_use("Bash", {"command": "ls"})
    t.tool_result(call, "out")
    t.assistant("a")
    t.write()
    r = T.CodexRollout(sessions.root("codex"))
    r.turn()
    r.user("codex q")
    r.write()
    run(config=config(harnesses=["claude", "codex"]))
    run("rebuild", config=config(harnesses=["claude", "codex"]))
    later = claude(2)
    later.user("not walked yet")
    later.write()
    code, out, _ = memory(capsys, "status", "--json")
    doc = json.loads(out)
    assert code == 0 and doc["index"] == "ok"
    assert doc["rows"]["1"] == {"claude": 3, "codex": 1}
    assert doc["rows"]["2"] == {"claude": 1} and doc["rows"]["subagents"] == {}
    assert doc["sources_read"] == 2 and doc["sources_not_read"] == 0
    assert doc["first_read"] is True and doc["filling"] is None
    assert doc["old_sessions"] == {"state": "read", "before": None, "kept": 0}
    assert doc["rebuild_started_at"] is None and doc["tokenizer"] == index.TOKENIZER
    assert doc["dropped"] == 0 and doc["rebuilt"] is not None
    assert doc["waiting"] is None
    assert doc["last_ingest"] is not None
    assert doc["backlog"]["claude"] == 1
    assert doc["sessions"]["total"] == 2 and doc["sessions"]["by_kind"] == {"none": 2}
    assert doc["sessions"]["without_identity"] == 2
    code, out, _ = memory(capsys, "status")
    assert code == 0
    for start_ in ("index: generation", "rows: tier 1 claude 3, codex 1", "sources: 2 read",
                   "last ingest: ", "backlog: ", "old sessions: read",
                   "rebuild: none running", "last rebuild: started ",
                   "sessions: 2 (by launch kind: none 2); 0 with an identity"):
        assert any(line.startswith(start_) for line in out.splitlines()), start_


def test_status_counts_a_harness_with_no_root_as_nothing_behind(capsys):
    t = claude()
    t.user("q")
    t.write()
    run()                              # the Codex and OpenCode roots are not there
    code, out, _ = memory(capsys, "status", "--json")
    assert json.loads(out)["backlog"] == {"claude": 0, "codex": 0, "opencode": 0, "pi": 0,
                                          "grok": 0, "muse": 0, "antigravity": 0,
                                          "chat": 0, "copilot": 0}
    code, out, _ = memory(capsys, "status")
    assert "root not listable" not in out
    # with no store here, `--json` alone names Grok, Muse, Antigravity and Copilot
    assert "pi 0" in out
    assert not any(name in out.lower() for name in ("grok", "muse", "antigravity", "copilot"))
    os.makedirs(sessions.root("grok"))
    run(config=config(harnesses=["claude", "grok"]))
    code, out, _ = memory(capsys, "status")
    assert code == 0 and "grok 0" in out and "muse" not in out.lower()


def test_status_with_no_index_exits_1_and_says_what_to_run(capsys):
    code, out, _ = memory(capsys, "status")
    assert code == 1 and out.startswith("index: none")
    assert "moxi install memory --setup-only" in out
    code, out, _ = memory(capsys, "status", "--json")
    doc = json.loads(out)
    assert code == 1 and doc["index"] == "missing"
    assert doc["old_sessions"] == {"state": "reading", "before": None, "kept": 0}
    with contextlib.closing(state.connect()) as conn:
        state.write_moment(conn, START)
    assert "Run moxi memory ingest." in memory(capsys, "status")[1]


def test_status_preserves_the_completed_newer_read_as_old_sessions_reopen(capsys):
    with index.writer() as w, contextlib.closing(w.connect()) as conn:
        index.meta_set(conn, "first_read", 1)
        old_sessions.mark(conn, START)
    code, out, _ = memory(capsys, "status")
    assert code == 0
    assert "old sessions: still to read the sessions left out earlier" in out
    assert "first full read:" not in out
    _, out, _ = memory(capsys, "status", "--json")
    doc = json.loads(out)
    assert doc["first_read"] is True and doc["filling"] is None
    assert doc["old_sessions"] == {"state": "reading", "before": None, "kept": 0}


# -- auto-memory --------------------------------------------------------------------------

@pytest.fixture
def claude_settings():
    """Claude Code's user settings file in the test's own home; nothing is there yet."""
    return os.path.join(os.environ["CLAUDE_CONFIG_DIR"], "settings.json")


def write_claude_settings(path, data, mode=0o644):
    os.makedirs(os.path.dirname(path), exist_ok=True)
    with open(path, "w") as fh:
        fh.write(data if isinstance(data, str) else json.dumps(data))
    os.chmod(path, mode)


def test_auto_memory_disable_and_enable_set_the_one_key(capsys, claude_settings):
    import stat

    data = {"theme": "dark", "nested": {"a": [1, 2.5, None]}, "autoMemoryEnabled": True,
            "zeta": "z"}
    write_claude_settings(claude_settings, data, mode=0o640)
    code, out, err = memory(capsys, "auto-memory", "disable")
    assert code == 0 and not err
    assert out == ("Claude Code's auto memory is off: autoMemoryEnabled is false in "
                   f"{os.path.realpath(claude_settings)}.\n")
    assert json.load(open(claude_settings)) == dict(data, autoMemoryEnabled=False)
    code, out, err = memory(capsys, "auto-memory", "enable")
    assert code == 0 and not err
    assert out == ("Claude Code's auto memory is on: autoMemoryEnabled is true in "
                   f"{os.path.realpath(claude_settings)}.\n")
    assert json.load(open(claude_settings)) == data
    if sys.platform != "win32":  # Windows keeps no POSIX mode bits
        assert stat.S_IMODE(os.stat(claude_settings).st_mode) == 0o640


def test_auto_memory_verbs_keep_a_utf8_bom(capsys, claude_settings):
    os.makedirs(os.path.dirname(claude_settings), exist_ok=True)
    with open(claude_settings, "wb") as fh:
        fh.write(codecs.BOM_UTF8 + b'{"theme":"dark"}')

    for verb, on in (("disable", False), ("enable", True)):
        code, out, err = memory(capsys, "auto-memory", verb)
        assert code == 0 and not err
        assert f"autoMemoryEnabled is {str(on).lower()} in " in out
        with open(claude_settings, "rb") as fh:
            written = fh.read()
        assert written.startswith(codecs.BOM_UTF8)
        assert json.loads(written.decode("utf-8-sig")) == {
            "theme": "dark", "autoMemoryEnabled": on,
        }


@pytest.mark.usefixtures("needs_symlinks")
def test_auto_memory_writes_the_target_of_a_link(capsys, claude_settings, tmp_path):
    target = tmp_path / "dotfiles" / "claude-settings.json"
    write_claude_settings(str(target), {"theme": "dark"})
    os.makedirs(os.path.dirname(claude_settings), exist_ok=True)
    os.symlink(target, claude_settings)
    for verb, value in (("disable", False), ("enable", True)):
        assert memory(capsys, "auto-memory", verb)[0] == 0
        assert os.path.islink(claude_settings)
        assert json.load(open(target)) == {"theme": "dark", "autoMemoryEnabled": value}


@pytest.mark.usefixtures("needs_symlinks")
def test_auto_memory_writes_the_target_it_read(capsys, claude_settings, tmp_path, monkeypatch):
    from moxi_memory import setup

    first = tmp_path / "first.json"
    second = tmp_path / "second.json"
    write_claude_settings(str(first), {"theme": "dark"})
    write_claude_settings(str(second), {"theme": "light"})
    before = second.read_bytes()
    os.makedirs(os.path.dirname(claude_settings), exist_ok=True)
    os.symlink(first, claude_settings)
    load = setup._load

    def retarget(path):
        data = load(path)
        if os.path.samefile(claude_settings, first):
            os.unlink(claude_settings)
            os.symlink(second, claude_settings)
        return data

    monkeypatch.setattr(setup, "_load", retarget)
    assert memory(capsys, "auto-memory", "disable")[0] == 0
    assert json.loads(first.read_bytes()) == {"theme": "dark", "autoMemoryEnabled": False}
    assert second.read_bytes() == before


@pytest.mark.parametrize("verb, text", [
    ("disable", '{"autoMemoryEnabled":false,   "theme": "dark"}'),
    ("enable", '{"autoMemoryEnabled":true,   "theme": "dark"}'),
    ("enable", '{  "theme": "dark"}')])
def test_auto_memory_leaves_a_file_that_says_so_already(capsys, claude_settings, verb, text):
    write_claude_settings(claude_settings, text)
    before = (open(claude_settings, "rb").read(), os.stat(claude_settings).st_mtime_ns)
    code, out, err = memory(capsys, "auto-memory", verb)
    assert code == 0 and not err
    assert f"is {'off' if verb == 'disable' else 'on'} already" in out
    assert "Nothing was changed" in out
    assert (open(claude_settings, "rb").read(),
            os.stat(claude_settings).st_mtime_ns) == before


def test_auto_memory_where_claude_codes_dir_exists_without_settings(
        capsys, claude_settings):
    os.makedirs(os.path.dirname(claude_settings))
    code, out, _ = memory(capsys, "auto-memory", "enable")
    assert code == 0 and "on already" in out and not os.path.lexists(claude_settings)
    code, out, _ = memory(capsys, "auto-memory", "disable")
    assert code == 0 and "auto memory is off" in out
    assert json.load(open(claude_settings)) == {"autoMemoryEnabled": False}


@pytest.mark.parametrize("verb", ["disable", "enable"])
def test_auto_memory_without_claude_code_makes_no_dir(capsys, claude_settings, verb):
    code, out, err = memory(capsys, "auto-memory", verb)
    assert code == 1 and not out
    assert f"moxi memory auto-memory {verb}: nothing was changed" in err
    assert "Claude Code isn't here" in err and claude_settings in err
    assert not os.path.lexists(os.path.dirname(claude_settings))


@pytest.mark.parametrize("verb", ["disable", "enable"])
def test_auto_memory_refuses_a_file_it_cant_parse(capsys, claude_settings, verb):
    write_claude_settings(claude_settings, '{"autoMemoryEnabled": false,')
    before = open(claude_settings, "rb").read()
    code, out, err = memory(capsys, "auto-memory", verb)
    assert code == 1 and not out
    assert "nothing was changed" in err and "can't be parsed" in err
    assert open(claude_settings, "rb").read() == before


def test_auto_memory_says_why_a_file_was_not_written(capsys, claude_settings, monkeypatch):
    write_claude_settings(claude_settings, {"theme": "dark"})
    before = open(claude_settings, "rb").read()

    def refused(*args, **kw):
        raise PermissionError(13, "Permission denied")

    monkeypatch.setattr(files, "atomic_write", refused)
    code, out, err = memory(capsys, "auto-memory", "disable")
    assert code == 1 and not out
    assert "nothing was changed" in err and "Permission denied" in err
    assert open(claude_settings, "rb").read() == before


def test_auto_memory_enable_says_that_the_variable_keeps_it_off(capsys, claude_settings,
                                                                monkeypatch):
    monkeypatch.setenv("CLAUDE_CODE_DISABLE_AUTO_MEMORY", "1")
    write_claude_settings(claude_settings, {"autoMemoryEnabled": False})
    code, out, _ = memory(capsys, "auto-memory", "enable")
    assert code == 0 and json.load(open(claude_settings)) == {"autoMemoryEnabled": True}
    assert "stays off while CLAUDE_CODE_DISABLE_AUTO_MEMORY is set" in out
    assert "autoMemoryEnabled is true in" in out and "auto memory is on" not in out
    code, out, _ = memory(capsys, "auto-memory", "enable")
    assert code == 0 and "stays off while CLAUDE_CODE_DISABLE_AUTO_MEMORY is set" in out
    assert "nothing was changed" in out
    # disable still writes its key: the variable may go tomorrow.
    code, out, _ = memory(capsys, "auto-memory", "disable")
    assert code == 0 and json.load(open(claude_settings)) == {"autoMemoryEnabled": False}


def test_auto_memory_asks_nobody_and_works_where_claude_is_no_harness_of_memorys(
        capsys, claude_settings, monkeypatch):
    core_config.set_value("memory", "harnesses", ["codex"], by="test")
    monkeypatch.setattr("builtins.input", lambda *a: pytest.fail("it asked"))
    write_claude_settings(claude_settings, {"theme": "dark"})
    assert memory(capsys, "auto-memory", "disable")[0] == 0
    assert json.load(open(claude_settings)) == {"theme": "dark", "autoMemoryEnabled": False}
