"""The cut list: which transcript files are read as they stood at a moment, up to which
byte, and the marker sweep over them."""

from __future__ import annotations

import hashlib
import inspect
import json
import os
import uuid
from datetime import datetime, timezone
from pathlib import Path

import pytest

from conftest import write_config

from moxi_sessions import api, cutlist
from moxi_sessions.testing import ClaudeTranscript, CodexRollout
from moxi_sessions.testing.claude import START
from moxi_sessions.testing.pi import PiSession

SESSION_A = "0190b000-0000-7000-8000-0000000000a1"
SESSION_B = "0190b000-0000-7000-8000-0000000000b2"
THREAD = "0190a000-0000-7000-8000-00000000c0d1"
PI_SESSION = "0190d000-0000-7000-8000-0000000000e1"
MARKER = "the quiet harbour holds seven blue lanterns tonight"


@pytest.fixture
def roots(tmp_path, monkeypatch):
    """Each harness's live root under the test's own folders: Claude Code's projects
    root, Codex's sessions root and Pi's session folder."""
    home = tmp_path / "own-home"
    home.mkdir()
    monkeypatch.setenv("HOME", str(home))
    if os.name == "nt":
        monkeypatch.setenv("USERPROFILE", str(home))
    monkeypatch.setenv("CLAUDE_CONFIG_DIR", str(tmp_path / "claude"))
    monkeypatch.setenv("CODEX_HOME", str(tmp_path / "codex"))
    monkeypatch.setenv("PI_CODING_AGENT_SESSION_DIR", str(tmp_path / "pi"))
    monkeypatch.setenv("XDG_DATA_HOME", str(tmp_path / "data"))
    for name in ("GROK_HOME", "MUSE_SESSIONS_DIR", "PI_CODING_AGENT_DIR"):
        monkeypatch.delenv(name, raising=False)
    return {"claude": tmp_path / "claude" / "projects", "codex": tmp_path / "codex" / "sessions",
            "pi": tmp_path / "pi"}


def set_mtime(path: Path, at: float) -> None:
    ns = int(at * 1_000_000_000)
    os.utime(path, ns=(ns, ns))


def entries_of(path: Path) -> tuple[dict, list[dict]]:
    lines = [json.loads(line) for line in path.read_text(encoding="utf-8").splitlines()]
    return lines[0], lines[1:]


def claude_session(root: Path, session: str = SESSION_A, *, start: float = START,
                   texts=("one", "two", "three", "four")) -> ClaudeTranscript:
    """A transcript whose line n is dated `start + n - 1`, a user and an assistant line
    in turn."""
    t = ClaudeTranscript(root, session_id=session, start=start)
    for number, text in enumerate(texts):
        if number % 2 == 0:
            t.user(text)
        else:
            t.assistant(text)
    return t


def tail(path: Path, byte: int) -> str:
    data = path.read_bytes()[:byte]
    return hashlib.sha256(data[-cutlist.TAIL_BYTES:]).hexdigest()


# --- making a cut list --------------------------------------------------------------------

def test_a_file_changed_after_the_moment_is_cut_at_its_last_record_before_it(roots, tmp_path):
    t = claude_session(roots["claude"])
    path = t.write()
    dest = tmp_path / "snap" / "cut-list.jsonl"

    made = api.make_cut_list(START + 2, dest)

    head, entries = entries_of(dest)
    assert head == {"cut_list": 1, "at": START + 2, "harnesses": ["claude", "codex", "pi"],
                    "left_out": ["opencode", "muse", "grok", "antigravity", "copilot", "chat"]}
    assert len(entries) == 1
    entry = entries[0]
    assert entry["byte"] == t.offset(3) < path.stat().st_size
    assert entry["tail_sha256"] == tail(path, t.offset(3))
    assert (entry["harness"], entry["session"], entry["role"], entry["agent"]) == (
        "claude", SESSION_A, "main", None)
    assert entry["path"] == str(path) and entry["root"] == str(roots["claude"])
    assert entry["rel_path"] == f"-work-project/{SESSION_A}.jsonl"
    assert (entry["held_in"], entry["archive"]) == ("live", None)
    assert (made.entries, made.whole, made.cut, made.sessions) == (1, 0, 1, 1)
    assert made.left_out == ("opencode", "muse", "grok", "antigravity", "copilot", "chat")
    assert made.at == START + 2 and made.path == str(dest) and made.problems == ()


def test_the_moment_may_be_an_aware_datetime_and_never_a_naive_one(roots, tmp_path):
    claude_session(roots["claude"]).write()
    at = datetime.fromtimestamp(START + 2, timezone.utc)
    assert api.make_cut_list(at, tmp_path / "c.jsonl").at == START + 2
    with pytest.raises(ValueError, match="zone"):
        api.make_cut_list(at.replace(tzinfo=None), tmp_path / "d.jsonl")


def test_a_file_last_modified_before_the_moment_is_read_whole_with_one_stat(
        roots, tmp_path):
    t = claude_session(roots["claude"])
    path = t.write()
    set_mtime(path, START + 10)

    made = api.make_cut_list(START + 60, tmp_path / "c.jsonl")

    _, entries = entries_of(tmp_path / "c.jsonl")
    assert entries[0]["byte"] == path.stat().st_size
    assert entries[0]["tail_sha256"] == tail(path, path.stat().st_size)
    assert (made.whole, made.cut) == (1, 0)


def test_a_file_modified_within_two_seconds_before_the_moment_is_scanned_not_read_whole(
        roots, tmp_path):
    # A filesystem that keeps whole seconds floors a write at START + 1.6 to START + 1.
    t = ClaudeTranscript(roots["claude"], session_id=SESSION_A)
    t.user("before")                                                 # START
    t.clock = START + 1.6
    t.user("AFTERWORD")
    path = t.write()
    set_mtime(path, START + 1)
    results = t.path.parent / SESSION_A / "tool-results"
    results.mkdir(parents=True)
    saved = results / "toolu_1.txt"
    saved.write_text("saved at START + 1.6", encoding="utf-8")
    set_mtime(saved, START + 1)

    made = api.make_cut_list(START + 1.3, tmp_path / "c.jsonl")

    listed = cutlist.load(tmp_path / "c.jsonl").entries
    assert [(e.role, e.byte) for e in listed] == [("main", t.offset(2))]
    assert (made.whole, made.cut) == (0, 1)
    # Two seconds before the moment or more, a file is read whole and saved output listed.
    made = api.make_cut_list(START + 3, tmp_path / "d.jsonl")
    listed = cutlist.load(tmp_path / "d.jsonl").entries
    assert [(e.role, e.byte) for e in listed] == [("main", path.stat().st_size),
                                                  ("tool_result", saved.stat().st_size)]


def test_a_session_whose_first_record_is_at_or_after_the_moment_gets_no_entry(
        roots, tmp_path):
    claude_session(roots["claude"], SESSION_A).write()
    claude_session(roots["claude"], SESSION_B, start=START + 100).write()

    made = api.make_cut_list(START + 100, tmp_path / "c.jsonl")

    _, entries = entries_of(tmp_path / "c.jsonl")
    assert {e["session"] for e in entries} == {SESSION_A}
    assert (made.sessions, made.later) == (1, 1)


def test_an_undated_line_stays_only_when_a_record_dated_before_the_moment_follows(
        roots, tmp_path):
    t = ClaudeTranscript(roots["claude"], session_id=SESSION_A)
    t.user("one")                                       # START
    t.add({"type": "summary", "summary": "kept"})       # undated, before a dated record
    t.assistant("two")                                  # START + 1
    t.add({"type": "custom-title", "customTitle": "x"})  # undated, nothing dated follows
    t.user("three")                                     # START + 2
    t.write()

    api.make_cut_list(START + 2, tmp_path / "c.jsonl")

    _, entries = entries_of(tmp_path / "c.jsonl")
    assert entries[0]["byte"] == t.offset(4)


def stamp(epoch: float) -> str:
    """A Claude Code line's time for `epoch`."""
    return datetime.fromtimestamp(epoch, timezone.utc).isoformat().replace("+00:00", "Z")


def test_the_cut_stops_at_the_first_record_dated_at_or_after_the_moment_when_times_fall(
        roots, tmp_path):
    moment = START + 10
    # A bookkeeping line dated after the moment, then an assistant line dated before it.
    a = ClaudeTranscript(roots["claude"], session_id=SESSION_A)
    a.user("before")                                                 # START
    a.other("call-started", timestamp=stamp(moment + 5), text="QUEUED-AFTER")
    a.clock = moment - 2
    a.assistant("DROPPED-BEFORE")
    a.clock = moment + 20
    a.user("AFTER")
    a.write()
    # Conversation records falling by 0.3 s across the moment.
    b = ClaudeTranscript(roots["claude"], session_id=SESSION_B)
    b.user("before")                                                 # START
    b.clock = moment + 0.1
    b.assistant("AT-OR-AFTER")
    b.clock = moment - 0.2
    b.user("FALLEN-BEFORE")
    b.clock = moment + 5
    b.assistant("AFTER")
    b.write()

    api.make_cut_list(moment, tmp_path / "c.jsonl")

    by_session = {e.session: e for e in cutlist.load(tmp_path / "c.jsonl").entries}
    for t, later_line, texts in ((a, 2, ("QUEUED-AFTER", "DROPPED-BEFORE", "AFTER")),
                                 (b, 2, ("AT-OR-AFTER", "FALLEN-BEFORE", "AFTER"))):
        entry = by_session[t.session_id]
        assert entry.byte == t.offset(later_line), t.session_id
        kept = t.path.read_bytes()[:entry.byte]
        assert b"before" in kept
        assert not any(text.encode() in kept for text in texts), t.session_id


def test_a_last_line_with_no_newline_is_never_kept(roots, tmp_path):
    t = claude_session(roots["claude"], texts=("one", "two"))
    path = t.write(terminated=False)

    api.make_cut_list(START + 60, tmp_path / "c.jsonl")

    _, entries = entries_of(tmp_path / "c.jsonl")
    assert entries[0]["byte"] == t.offset(2) < path.stat().st_size


def test_subagents_are_cut_at_their_own_records_and_tool_results_by_their_time(
        roots, tmp_path):
    t = claude_session(roots["claude"], texts=("one", "two"))
    agent = t.subagent("a0190b0000000001")
    agent.user("look")                                   # START + 2
    agent.assistant("seen")                              # START + 3
    later_agent = t.subagent("a0190b0000000002")
    later_agent.clock = START + 50
    later_agent.user("too late")
    t.write()
    results = t.path.parent / SESSION_A / "tool-results"
    results.mkdir(parents=True)
    early, late = results / "toolu_early.txt", results / "toolu_late.txt"
    early.write_text("early output", encoding="utf-8")
    late.write_text("late output", encoding="utf-8")
    set_mtime(early, START + 1)
    set_mtime(late, START + 30)

    api.make_cut_list(START + 3, tmp_path / "c.jsonl")

    _, entries = entries_of(tmp_path / "c.jsonl")
    by_role = {(e["role"], e["agent"]): e for e in entries}
    assert set(by_role) == {("main", None), ("subagent", "a0190b0000000001"),
                            ("tool_result", None)}
    assert by_role[("subagent", "a0190b0000000001")]["byte"] == agent.offset(2)
    result = by_role[("tool_result", None)]
    assert result["path"] == str(early) and result["byte"] == early.stat().st_size
    assert result["rel_path"] == f"-work-project/{SESSION_A}/tool-results/toolu_early.txt"


def test_excluded_sessions_and_a_sessions_own_moment(roots, tmp_path):
    a = claude_session(roots["claude"], SESSION_A)
    a.write()
    claude_session(roots["claude"], SESSION_B).write()
    third = "0190b000-0000-7000-8000-0000000000c3"
    claude_session(roots["claude"], third).write()

    made = api.make_cut_list(START + 60, tmp_path / "c.jsonl",
                             exclude_sessions=[SESSION_B.upper()],
                             session_cuts={SESSION_A: START + 1, third: START + 600})

    _, entries = entries_of(tmp_path / "c.jsonl")
    by_session = {e["session"]: e for e in entries}
    assert set(by_session) == {SESSION_A, third}
    assert by_session[SESSION_A]["byte"] == a.offset(2)     # cut before its own moment
    assert by_session[third]["byte"] == (roots["claude"] / "-work-project"
                                         / f"{third}.jsonl").stat().st_size
    assert (made.excluded, made.sessions, made.sessions_cut) == (1, 2, 1)


def test_codex_and_pi_are_cut_and_other_harnesses_are_refused(roots, tmp_path):
    rollout = CodexRollout(roots["codex"], thread_id=THREAD, start=START)
    rollout.user("one")
    rollout.assistant("two")
    rollout.user("three")
    rollout.write()
    pi = PiSession(roots["pi"], session_id=PI_SESSION, start=START)
    pi.user("one")                                       # START + 1
    pi.assistant("two")                                  # START + 2
    pi_path = pi.write()

    made = api.make_cut_list(START + 2, tmp_path / "c.jsonl", harnesses=["codex", "pi"])

    head, entries = entries_of(tmp_path / "c.jsonl")
    assert head["harnesses"] == ["codex", "pi"]
    assert head["left_out"] == ["claude", "opencode", "muse", "grok", "antigravity",
                                "copilot", "chat"]
    by_harness = {e["harness"]: e for e in entries}
    assert by_harness["codex"]["session"] == THREAD
    assert by_harness["codex"]["byte"] == rollout.offset(3)  # meta, then the first user
    pi_lines = pi_path.read_bytes().split(b"\n")
    assert by_harness["pi"]["byte"] == len(pi_lines[0]) + len(pi_lines[1]) + 2
    assert made.sessions == 2
    with pytest.raises(ValueError, match="opencode"):
        api.make_cut_list(START, tmp_path / "x.jsonl", harnesses=["opencode"])


def test_an_archive_copy_is_named_and_read_when_the_live_file_is_gone(
        roots, tmp_path, own_config):
    archive = tmp_path / "archive"
    write_config(own_config, f"[claude]\narchives = [{str(archive)!r}]\n")
    t = claude_session(roots["claude"])
    path = t.write()
    copy = archive / "-work-project" / f"{SESSION_A}.jsonl"
    copy.parent.mkdir(parents=True)
    copy.write_bytes(path.read_bytes())

    api.make_cut_list(START + 2, tmp_path / "c.jsonl")

    listed = cutlist.load(tmp_path / "c.jsonl")
    entry = listed.entries[0]
    assert entry.archive == str(copy) and entry.held_in == "live"
    assert cutlist.check_entry(entry) == cutlist.EntryCheck(ok=True, path=str(path))
    path.unlink()
    assert cutlist.check_entry(entry) == cutlist.EntryCheck(ok=True, path=str(copy))
    copy.write_bytes(b"x" * entry.byte)
    assert cutlist.check_entry(entry) == cutlist.EntryCheck(ok=False, reason="changed")
    copy.unlink()
    assert cutlist.check_entry(entry) == cutlist.EntryCheck(ok=False, reason="gone")


def test_check_cut_list_counts_the_entries_that_no_longer_check_out_and_writes_nothing(
        roots, tmp_path, own_config):
    archive = tmp_path / "archive"
    write_config(own_config, f"[claude]\narchives = [{str(archive)!r}]\n")
    kept = claude_session(roots["claude"]).write()
    copied = claude_session(roots["claude"], SESSION_B).write()
    copy = archive / "-work-project" / f"{SESSION_B}.jsonl"
    copy.parent.mkdir(parents=True)
    copy.write_bytes(copied.read_bytes())
    gone = claude_session(roots["claude"], "c3c3c3c3-0000-4000-8000-000000000003").write()
    changed = claude_session(roots["claude"], "d4d4d4d4-0000-4000-8000-000000000004").write()
    api.make_cut_list(START + 2, tmp_path / "c.jsonl")
    assert api.check_cut_list(tmp_path / "c.jsonl") == api.CutListCheck(
        entries=4, changed=0, gone=0, offline=0, sessions=4)

    copied.unlink()
    gone.unlink()
    changed.write_bytes(b"x" * changed.stat().st_size)
    before = {p: p.stat().st_mtime_ns for p in (kept, copy, changed, tmp_path / "c.jsonl")}
    said = api.check_cut_list(tmp_path / "c.jsonl")

    assert said == api.CutListCheck(
        entries=4, changed=1, gone=1, offline=0, sessions=4,
        short_sessions=("c3c3c3c3-0000-4000-8000-000000000003",
                        "d4d4d4d4-0000-4000-8000-000000000004"))
    assert {p: p.stat().st_mtime_ns for p in before} == before
    (tmp_path / "bad.jsonl").write_text("{}\n", encoding="utf-8")
    with pytest.raises(cutlist.BadCutList):
        api.check_cut_list(tmp_path / "bad.jsonl")
    with pytest.raises(OSError):
        api.check_cut_list(tmp_path / "none.jsonl")


def test_appending_after_the_cut_keeps_an_entry_checking_out_and_a_rewrite_does_not(
        roots, tmp_path):
    t = claude_session(roots["claude"])
    path = t.write()
    api.make_cut_list(START + 2, tmp_path / "c.jsonl")
    entry = cutlist.load(tmp_path / "c.jsonl").entries[0]

    t.user("five")
    t.flush()
    assert cutlist.check_entry(entry).ok
    path.write_bytes(path.read_bytes()[:entry.byte - 1])
    assert cutlist.check_entry(entry).reason == "changed"


def test_load_reads_back_what_make_wrote_and_refuses_what_is_not_a_cut_list(
        roots, tmp_path):
    claude_session(roots["claude"]).write()
    api.make_cut_list(START + 2, tmp_path / "c.jsonl")
    listed = cutlist.load(tmp_path / "c.jsonl")
    assert listed.at == START + 2
    assert listed.harnesses == ("claude", "codex", "pi")
    assert [e.session for e in listed.entries] == [SESSION_A]

    bad = tmp_path / "bad.jsonl"
    for text in ("", '{"cut_list": 2, "at": 1}\n', '{"cut_list": 1}\n',
                 '{"cut_list": 1, "at": 1, "harnesses": [], "left_out": []}\n{"byte": 1}\n'):
        bad.write_text(text, encoding="utf-8")
        with pytest.raises(cutlist.BadCutList):
            cutlist.load(bad)


def test_the_cut_list_holds_no_record_text(roots, tmp_path):
    claude_session(roots["claude"], texts=("zebrafinch", "marmalade")).write()
    api.make_cut_list(START + 60, tmp_path / "c.jsonl")
    text = (tmp_path / "c.jsonl").read_text(encoding="utf-8")
    assert "zebrafinch" not in text and "marmalade" not in text


# --- the marker sweep ---------------------------------------------------------------------

def test_a_marker_in_a_typed_message_gives_that_records_time_and_writer(roots):
    t = ClaudeTranscript(roots["claude"], session_id=SESSION_A)
    t.user("hello")                                                  # START
    t.assistant("hi")                                                # START + 1
    t.user("So: The quiet  harbour\nholds seven blue Lanterns tonight!", origin="human")
    t.assistant("noted")                                             # START + 3
    t.write()
    claude_session(roots["claude"], SESSION_B).write()

    found = api.find_markers(START + 60, ["nothing like this is written anywhere", MARKER])

    assert set(found.hits) == {SESSION_A}
    hit = found.hits[SESSION_A]
    assert (hit.time, hit.marker, hit.role, hit.agent) == (START + 2, 1, "main", None)
    assert (hit.kind, hit.writer) == ("message", "person")
    assert hit.path == str(t.path) and hit.harness == "claude"
    assert found.files == 2 and found.at == START + 60


def test_a_marker_at_or_after_the_moment_is_not_found(roots):
    t = claude_session(roots["claude"], texts=("one", "two", MARKER))
    t.write()
    assert api.find_markers(START + 2, [MARKER]).hits == {}
    assert SESSION_A in api.find_markers(START + 3, [MARKER]).hits


def test_the_earliest_hit_across_a_sessions_files_wins(roots):
    t = claude_session(roots["claude"], texts=("one", "two", "three", MARKER))
    agent = t.subagent("a0190b0000000001")
    agent.clock = START + 1.5
    call = agent.request().tool_use("Read", {"file_path": "/work/notes.md"})
    agent.tool_result(call, f"notes: {MARKER}")            # START + 2.5
    t.write()

    hit = api.find_markers(START + 60, [MARKER]).hits[SESSION_A]

    assert (hit.time, hit.role, hit.agent) == (START + 2.5, "subagent", "a0190b0000000001")
    assert (hit.kind, hit.writer) == ("tool_result", None)


def test_an_undated_hit_takes_the_next_dated_records_time(roots):
    t = ClaudeTranscript(roots["claude"], session_id=SESSION_A)
    t.user("one")                                                    # START
    t.add({"type": "summary", "summary": MARKER})
    t.assistant("two")                                               # START + 1
    t.write()
    assert api.find_markers(START + 60, [MARKER]).hits[SESSION_A].time == START + 1

    late = ClaudeTranscript(roots["claude"], session_id=SESSION_B)
    late.user("one")                                                 # START
    late.add({"type": "summary", "summary": MARKER})
    path = late.write()
    # A file changed since the moment is cut at its last dated record, so a trailing
    # undated line is read only from a file last modified before the moment.
    assert SESSION_B not in api.find_markers(START + 60, [MARKER]).hits
    set_mtime(path, START + 30)
    hit = api.find_markers(START + 60, [MARKER]).hits[SESSION_B]
    assert hit.time == pytest.approx(START + 1e-6, abs=1e-7) and hit.time > START


def test_an_undated_hit_with_no_dated_record_around_it_cuts_at_the_files_time(
        roots, tmp_path):
    t = ClaudeTranscript(roots["claude"], session_id=SESSION_A)
    t.add({"type": "summary", "summary": MARKER, "leafUuid": "x"})
    path = t.write()
    set_mtime(path, START + 10)

    hit = api.find_markers(START + 60, [MARKER]).hits[SESSION_A]

    assert hit.time == pytest.approx(START + 10, abs=1e-6)
    made = api.make_cut_list(START + 60, tmp_path / "c.jsonl",
                             session_cuts={SESSION_A: hit.time})
    assert cutlist.load(tmp_path / "c.jsonl").entries == ()
    assert (made.sessions, made.later) == (0, 1)


def test_a_marker_in_a_tool_results_file_gives_the_files_time(roots):
    t = claude_session(roots["claude"])
    t.write()
    results = t.path.parent / SESSION_A / "tool-results"
    results.mkdir(parents=True)
    saved = results / "toolu_1.txt"
    saved.write_text(f"long output\n{MARKER}\nmore", encoding="utf-8")
    set_mtime(saved, START + 1.25)

    hit = api.find_markers(START + 60, [MARKER]).hits[SESSION_A]

    assert hit.time == pytest.approx(START + 1.25, abs=1e-6)
    assert (hit.role, hit.path, hit.kind) == ("tool_result", str(saved), None)


def test_codex_and_pi_files_are_swept(roots):
    rollout = CodexRollout(roots["codex"], thread_id=THREAD, start=START)
    rollout.user("one")
    rollout.user(MARKER.upper())
    rollout.write()
    pi = PiSession(roots["pi"], session_id=PI_SESSION, start=START)
    pi.user("one")
    pi.user(MARKER)                                                  # START + 2
    pi.write()

    hits = api.find_markers(START + 60, [MARKER]).hits

    assert set(hits) == {THREAD, PI_SESSION}
    assert hits[PI_SESSION].time == START + 2
    assert hits[THREAD].harness == "codex"


def test_a_marker_with_no_word_is_refused(roots):
    with pytest.raises(ValueError, match="marker 2"):
        api.find_markers(START, [MARKER, " -- "])


def test_cutting_a_session_at_its_hit_keeps_its_lead_up_and_drops_the_marker(
        roots, tmp_path):
    t = claude_session(roots["claude"], texts=("one", "two", f"plan: {MARKER}", "four"))
    agent = t.subagent("a0190b0000000001")
    agent.user("look")                                               # START + 4
    t.write()
    hits = api.find_markers(START + 60, [MARKER]).hits

    api.make_cut_list(START + 60, tmp_path / "c.jsonl",
                      session_cuts={s: hit.time for s, hit in hits.items()})

    listed = cutlist.load(tmp_path / "c.jsonl")
    assert [(e.role, e.byte) for e in listed.entries] == [("main", t.offset(3))]
    kept = t.path.read_bytes()[:listed.entries[0].byte].decode("utf-8")
    assert "two" in kept and "harbour" not in kept


# --- copying a cut session ----------------------------------------------------------------

#: A seat's working folder, with a space in it.
WORK = "/runs/r1/work/my project"


def files_under(top: Path) -> dict[str, bytes]:
    """Every file under `top`, by its path under it, with its bytes."""
    if not top.exists():
        return {}
    return {p.relative_to(top).as_posix(): p.read_bytes() for p in sorted(top.rglob("*"))
            if p.is_file()}


def lines_of(path: Path) -> list[dict]:
    return [json.loads(line) for line in path.read_text(encoding="utf-8").splitlines()]


def text_of(line: dict) -> str:
    """A Claude Code line's message text, whether its content is a string or blocks."""
    content = line["message"]["content"]
    return content if isinstance(content, str) else "".join(b["text"] for b in content)


def read_back(harness: str, session: str) -> tuple:
    """The one source sessions finds for `session` and the messages a read of it gives."""
    found = api.find(harness, session)
    mains = [hit for hit in found.hits if hit.source.agent_id is None]
    assert len(mains) == 1, found
    with api.records(mains[0].source, kinds={"message"}) as read:
        texts = [record.text for record in read]
    return mains[0].source, texts


def test_copy_cut_session_is_on_the_api_with_its_signature():
    assert "copy_cut_session" in api.__all__
    assert api.copy_cut_session is cutlist.copy_cut_session
    assert list(inspect.signature(api.copy_cut_session).parameters) == [
        "cut_list", "session", "work_dir", "env"]
    for name in ("work_dir", "env"):
        parameter = inspect.signature(api.copy_cut_session).parameters[name]
        assert parameter.kind is inspect.Parameter.KEYWORD_ONLY


def test_cut_list_holds_a_session_of_its_own_harness_alone(roots, tmp_path):
    claude_session(roots["claude"]).write()
    api.make_cut_list(START + 60, tmp_path / "c.jsonl")
    assert "cut_list_holds" in api.__all__
    assert api.cut_list_holds(tmp_path / "c.jsonl", SESSION_A.upper(), harness="claude")
    assert not api.cut_list_holds(tmp_path / "c.jsonl", SESSION_A, harness="codex")
    assert not api.cut_list_holds(tmp_path / "c.jsonl", THREAD, harness="claude")
    with pytest.raises(OSError):
        api.cut_list_holds(tmp_path / "none.jsonl", SESSION_A, harness="claude")
    (tmp_path / "bad.jsonl").write_text("{}\n", encoding="utf-8")
    with pytest.raises(cutlist.BadCutList):
        api.cut_list_holds(tmp_path / "bad.jsonl", SESSION_A, harness="claude")


@pytest.mark.parametrize(("harness", "variable"), [
    ("claude", "CLAUDE_CONFIG_DIR"), ("codex", "CODEX_HOME"),
    ("pi", "PI_CODING_AGENT_DIR"), ("pi", "PI_CODING_AGENT_SESSION_DIR")])
def test_a_copy_lies_in_the_home_env_names_and_its_source_is_read_where_it_lies(
        roots, tmp_path, harness, variable):
    if harness == "claude":
        session, kept = SESSION_A, claude_session(roots["claude"])
    elif harness == "codex":
        session = THREAD
        kept = CodexRollout(roots["codex"], thread_id=THREAD, start=START,
                            cwd="/work/project")
        kept.user("one")
    else:
        session = PI_SESSION
        kept = PiSession(roots["pi"], session_id=PI_SESSION, start=START,
                         cwd="/work/project")
        kept.user("one")
    kept.write()
    api.make_cut_list(START + 60, tmp_path / "c.jsonl")
    before = {name: files_under(root) for name, root in roots.items()}
    other = tmp_path / "other home"
    env = {**os.environ, "PI_CODING_AGENT_SESSION_DIR": "", variable: str(other)}

    new = api.copy_cut_session(tmp_path / "c.jsonl", session, work_dir=WORK, env=env)

    assert {name: files_under(root) for name, root in roots.items()} == before
    [copy] = files_under(other)
    assert copy.endswith(f"{new}.jsonl")
    [hit] = api.find(harness, new, root=api.root(harness, env)).hits
    assert hit.source.path == str(other / copy)


def test_a_claude_copy_lies_in_the_project_dir_of_work_dir_cut_at_each_byte(
        roots, tmp_path):
    t = claude_session(roots["claude"])
    agent = t.subagent("a0190b0000000001")
    agent.user("look")                                   # START + 4
    agent.assistant("seen")                              # START + 5
    path = t.write()
    results = t.path.parent / SESSION_A / "tool-results"
    results.mkdir(parents=True)
    saved = results / "toolu_1.txt"
    saved.write_text("saved output", encoding="utf-8")
    set_mtime(saved, START + 1)
    api.make_cut_list(START + 5, tmp_path / "c.jsonl")
    before = files_under(roots["claude"])
    sources = {p: p.stat().st_mtime_ns for p in (path, agent.path, saved)}

    new = api.copy_cut_session(tmp_path / "c.jsonl", SESSION_A, work_dir=WORK)

    assert new != SESSION_A and uuid.UUID(new).version == uuid.UUID(SESSION_A).version
    project = roots["claude"] / "-runs-r1-work-my-project"
    main = project / f"{new}.jsonl"
    copied = lines_of(main)
    assert [text_of(line) for line in copied] == ["one", "two", "three", "four"]
    assert {line["sessionId"] for line in copied} == {new}
    assert {line["cwd"] for line in copied} == {WORK}
    entry = {e.role: e for e in cutlist.load(tmp_path / "c.jsonl").entries}
    assert entry["main"].byte == path.stat().st_size
    sub = project / new / "subagents" / "agent-a0190b0000000001.jsonl"
    assert [text_of(line) for line in lines_of(sub)] == ["look"]
    assert {line["sessionId"] for line in lines_of(sub)} == {new}
    assert (project / new / "tool-results" / "toolu_1.txt").read_bytes() == b"saved output"
    # The source files are only read, and nothing else under the root changed.
    assert {p: p.stat().st_mtime_ns for p in sources} == sources
    after = files_under(roots["claude"])
    assert {k: v for k, v in after.items() if k in before} == before
    assert set(after) - set(before) == {
        f"-runs-r1-work-my-project/{new}.jsonl",
        f"-runs-r1-work-my-project/{new}/subagents/agent-a0190b0000000001.jsonl",
        f"-runs-r1-work-my-project/{new}/tool-results/toolu_1.txt"}
    source, texts = read_back("claude", new)
    assert source.path == str(main) and texts == ["one", "two", "three", "four"]
    assert [s.source.agent_id for s in api.subagents(source)] == ["a0190b0000000001"]


def test_a_claude_copy_ends_at_the_cut_and_keeps_unchanged_lines_byte_for_byte(
        roots, tmp_path):
    t = ClaudeTranscript(roots["claude"], session_id=SESSION_A, cwd="/work/project")
    t.user("one")                                                   # START
    t.add({"type": "summary", "summary": "no session or folder"})   # kept as written
    t.assistant("two")                                              # START + 1
    t.user("AFTER")                                                 # START + 2
    path = t.write()
    api.make_cut_list(START + 2, tmp_path / "c.jsonl")

    new = api.copy_cut_session(tmp_path / "c.jsonl", SESSION_A, work_dir=WORK)

    main = roots["claude"] / "-runs-r1-work-my-project" / f"{new}.jsonl"
    data = main.read_bytes()
    assert b"AFTER" not in data and data.endswith(b"\n")
    source_lines = path.read_bytes()[:t.offset(4)].splitlines(keepends=True)
    copy_lines = data.splitlines(keepends=True)
    assert len(copy_lines) == 3 and copy_lines[1] == source_lines[1]
    assert json.loads(copy_lines[0])["sessionId"] == new


def test_a_codex_copy_lies_under_its_date_with_a_new_thread_id(roots, tmp_path):
    rollout = CodexRollout(roots["codex"], thread_id=THREAD, start=START,
                           cwd="/work/project")
    rollout.user("one")
    rollout.assistant("two")
    rollout.user("AFTER")
    rollout.write()
    api.make_cut_list(START + 3, tmp_path / "c.jsonl", harnesses=["codex"])

    new = api.copy_cut_session(tmp_path / "c.jsonl", THREAD.upper(), work_dir=WORK)

    assert new != THREAD and uuid.UUID(new).version == 7
    main = rollout.path.parent / rollout.path.name.replace(THREAD, new)
    assert main.parent.relative_to(roots["codex"]).as_posix() == datetime.fromtimestamp(
        START, timezone.utc).strftime("%Y/%m/%d")
    copied = lines_of(main)
    assert (copied[0]["payload"]["id"], copied[0]["payload"]["cwd"]) == (new, WORK)
    assert {line["payload"]["cwd"] for line in copied if "cwd" in line["payload"]} == {WORK}
    assert main.stat().st_size and b"AFTER" not in main.read_bytes()
    assert b'"two"' in main.read_bytes()
    source, texts = read_back("codex", new)
    assert source.path == str(main) and texts == ["one", "two"]


def test_a_pi_copy_lies_where_pi_looks_for_work_dirs_sessions(roots, tmp_path, monkeypatch):
    pi = PiSession(roots["pi"], session_id=PI_SESSION, start=START, cwd="/work/project")
    pi.user("one")                                       # START + 1
    pi.assistant("two")                                  # START + 2
    pi.user("AFTER")                                     # START + 3
    pi.write()
    api.make_cut_list(START + 3, tmp_path / "c.jsonl", harnesses=["pi"])

    # With a session folder set, Pi keeps every session flat in it.
    flat = api.copy_cut_session(tmp_path / "c.jsonl", PI_SESSION, work_dir=WORK)
    [placed] = [p for p in roots["pi"].iterdir() if p.is_file()]
    assert placed.name.endswith(f"_{flat}.jsonl") and uuid.UUID(flat).version == 7
    header = lines_of(placed)[0]
    assert (header["type"], header["id"], header["cwd"]) == ("session", flat, WORK)
    assert b"AFTER" not in placed.read_bytes() and b"two" in placed.read_bytes()
    _, texts = read_back("pi", flat)
    assert "one" in texts and "two" in texts and "AFTER" not in texts

    # With none, in the folder of the working directory under the agent folder.
    monkeypatch.delenv("PI_CODING_AGENT_SESSION_DIR")
    monkeypatch.setenv("PI_CODING_AGENT_DIR", str(tmp_path / "agent"))
    nested = api.copy_cut_session(tmp_path / "c.jsonl", PI_SESSION, work_dir=WORK)
    session_dir = tmp_path / "agent" / "sessions" / "--runs-r1-work-my project--"
    assert [p.name.endswith(f"_{nested}.jsonl") for p in session_dir.iterdir()] == [True]


def test_the_archive_copy_is_read_when_the_live_file_is_gone(roots, tmp_path, own_config):
    archive = tmp_path / "archive"
    write_config(own_config, f"[claude]\narchives = [{str(archive)!r}]\n")
    t = claude_session(roots["claude"])
    path = t.write()
    copy = archive / "-work-project" / f"{SESSION_A}.jsonl"
    copy.parent.mkdir(parents=True)
    copy.write_bytes(path.read_bytes())
    api.make_cut_list(START + 2, tmp_path / "c.jsonl")
    path.unlink()

    new = api.copy_cut_session(tmp_path / "c.jsonl", SESSION_A, work_dir=WORK)

    main = roots["claude"] / "-runs-r1-work-my-project" / f"{new}.jsonl"
    assert [text_of(line) for line in lines_of(main)] == ["one", "two"]


def test_a_session_the_list_holds_no_entry_for_is_refused_with_nothing_written(
        roots, tmp_path):
    claude_session(roots["claude"]).write()
    claude_session(roots["claude"], SESSION_B, start=START + 100).write()
    api.make_cut_list(START + 2, tmp_path / "c.jsonl")
    before = files_under(tmp_path)

    for session in (SESSION_B, "not-a-session"):
        with pytest.raises(cutlist.CopyRefused, match="holds no entry for session"):
            api.copy_cut_session(tmp_path / "c.jsonl", session, work_dir=WORK)
    assert files_under(tmp_path) == before


@pytest.mark.parametrize("how", ["changed", "gone"])
def test_a_file_changed_or_gone_since_the_cut_is_refused_by_name_with_nothing_written(
        roots, tmp_path, how):
    t = claude_session(roots["claude"])
    agent = t.subagent("a0190b0000000001")
    agent.user("look")
    t.write()
    api.make_cut_list(START + 60, tmp_path / "c.jsonl")
    if how == "changed":
        agent.path.write_bytes(b"x" * agent.path.stat().st_size)
    else:
        agent.path.unlink()
    before = files_under(tmp_path)

    with pytest.raises(cutlist.CopyRefused) as caught:
        api.copy_cut_session(tmp_path / "c.jsonl", SESSION_A, work_dir=WORK)

    assert str(agent.path) in str(caught.value) and f"{how} since it was listed" in str(
        caught.value)
    assert "snapshot" not in str(caught.value).replace(str(tmp_path), "")
    assert files_under(tmp_path) == before


def test_a_session_that_is_there_is_never_written_over(roots, tmp_path, monkeypatch):
    claude_session(roots["claude"]).write()
    api.make_cut_list(START + 2, tmp_path / "c.jsonl")
    there = roots["claude"] / "-runs-r1-work-my-project" / f"{SESSION_B}.jsonl"
    there.parent.mkdir(parents=True)
    there.write_bytes(b"kept\n")
    before = files_under(tmp_path)
    monkeypatch.setattr(cutlist, "_new_id", lambda like: SESSION_B)

    with pytest.raises(cutlist.CopyRefused, match="there already"):
        api.copy_cut_session(tmp_path / "c.jsonl", SESSION_A, work_dir=WORK)

    assert files_under(tmp_path) == before and there.read_bytes() == b"kept\n"


def test_a_copy_that_fails_while_placing_takes_back_everything_it_placed(
        roots, tmp_path, monkeypatch):
    t = claude_session(roots["claude"])
    agent = t.subagent("a0190b0000000001")
    agent.user("look")
    t.write()
    api.make_cut_list(START + 60, tmp_path / "c.jsonl")
    before = sorted(p.relative_to(tmp_path).as_posix() for p in tmp_path.rglob("*"))
    real = os.rename

    def rename(src, dst):
        if str(dst).endswith(".jsonl") and "subagents" not in str(dst):
            raise OSError(28, "No space left on device")
        return real(src, dst)

    monkeypatch.setattr(cutlist.os, "rename", rename)
    with pytest.raises(OSError, match="No space"):
        api.copy_cut_session(tmp_path / "c.jsonl", SESSION_A, work_dir=WORK)

    assert sorted(p.relative_to(tmp_path).as_posix() for p in tmp_path.rglob("*")) == before


def any_length(path: Path) -> Path:
    """`path` as Windows opens it past 260 characters; elsewhere `path` as it is."""
    return Path("\\\\?\\" + str(path)) if os.name == "nt" else path


@pytest.mark.parametrize("dir_chars", [240, 300], ids=["file-past-260", "dir-past-260"])
@pytest.mark.parametrize(("harness", "variable", "below"), [
    ("claude", "CLAUDE_CONFIG_DIR", "projects/-runs-r1-work-my-project"),
    ("codex", "CODEX_HOME", "sessions/{date}"),
    ("pi", "PI_CODING_AGENT_DIR", "sessions/--runs-r1-work-my project--")])
def test_a_copy_past_260_characters_is_placed_whole_and_taken_back_whole(
        roots, tmp_path, monkeypatch, harness, variable, below, dir_chars):
    """Windows stops a plain path at 260 characters, and at 248 a folder to be made; the
    harnesses read and write past both."""
    if harness == "claude":
        session, kept = SESSION_A, claude_session(roots["claude"], texts=("one",))
        agent = kept.subagent("a0190b0000000001")
        agent.user("look")
    elif harness == "codex":
        session = THREAD
        kept = CodexRollout(roots["codex"], thread_id=THREAD, start=START,
                            cwd="/work/project")
        kept.user("one")
    else:
        session = PI_SESSION
        kept = PiSession(roots["pi"], session_id=PI_SESSION, start=START,
                         cwd="/work/project")
        kept.user("one")
    kept.write()
    api.make_cut_list(START + 60, tmp_path / "c.jsonl")
    [listed] = [e for e in cutlist.load(tmp_path / "c.jsonl").entries if e.role == "main"]
    below = below.format(date=listed.rel_path.rsplit("/", 1)[0])
    # The harness's home is as deep as makes the main file's folder `dir_chars` long.
    top = home = tmp_path / "deep"
    while (short := dir_chars - len(str(home / below))) > 0:
        home = home / ("h" * (short - 1 if short <= 100 else 90))
    assert len(str(home / below)) in (dir_chars, dir_chars + 1)
    env = {**os.environ, "PI_CODING_AGENT_SESSION_DIR": "", variable: str(home)}

    new = api.copy_cut_session(tmp_path / "c.jsonl", session, work_dir=WORK, env=env)

    copied = files_under(any_length(home))
    [main] = [name for name in copied if name.endswith(f"{new}.jsonl")]
    assert main.rsplit("/", 1)[0] == below and len(str(home / main)) > 260
    assert b"one" in copied[main] and new.encode() in copied[main]
    assert session.encode() not in copied[main]
    if harness == "claude":
        assert set(copied) == {main, f"{below}/{new}/subagents/agent-a0190b0000000001.jsonl"}
    else:
        assert set(copied) == {main}

    # One that fails at its main file, the last, leaves what was there and no more.
    before = sorted(any_length(top).rglob("*"))
    real = os.rename

    def rename(src, dst):
        if str(dst).endswith(".jsonl") and "subagents" not in str(dst):
            raise OSError(28, "No space left on device")
        return real(src, dst)

    monkeypatch.setattr(cutlist.os, "rename", rename)
    with pytest.raises(OSError, match="No space"):
        api.copy_cut_session(tmp_path / "c.jsonl", session, work_dir=WORK, env=env)
    assert sorted(any_length(top).rglob("*")) == before


def test_a_windows_shaped_work_dir_is_placed_as_each_harness_names_it(
        roots, tmp_path, monkeypatch):
    work = "C:\\Users\\you\\my work\\proj"
    claude_session(roots["claude"]).write()
    pi = PiSession(roots["pi"], session_id=PI_SESSION, start=START)
    pi.user("one")
    pi.write()
    api.make_cut_list(START + 60, tmp_path / "c.jsonl")

    new = api.copy_cut_session(tmp_path / "c.jsonl", SESSION_A, work_dir=work)
    main = roots["claude"] / "C--Users-you-my-work-proj" / f"{new}.jsonl"
    assert {line["cwd"] for line in lines_of(main)} == {work}

    monkeypatch.delenv("PI_CODING_AGENT_SESSION_DIR")
    monkeypatch.setenv("PI_CODING_AGENT_DIR", str(tmp_path / "agent"))
    pi_new = api.copy_cut_session(tmp_path / "c.jsonl", PI_SESSION, work_dir=work)
    session_dir = tmp_path / "agent" / "sessions" / "--C--Users-you-my work-proj--"
    [placed] = list(session_dir.iterdir())
    assert placed.name.endswith(f"_{pi_new}.jsonl")
    assert lines_of(placed)[0]["cwd"] == work


def test_a_path_below_the_sessions_work_dir_moves_with_it():
    assert cutlist._moved("/work/project/sub", "/work/project", WORK) == WORK + "/sub"
    assert cutlist._moved("/work/project", "/work/project", WORK) == WORK
    assert cutlist._moved("/work/projectile", "/work/project", WORK) == "/work/projectile"
    assert cutlist._moved("C:\\w\\p\\sub", "C:\\w\\p", "D:\\seat") == "D:\\seat\\sub"


def test_claude_project_names_follow_claude_codes_rule():
    assert cutlist.claude_project_name("/home/you/my proj.v2") == "-home-you-my-proj-v2"
    assert cutlist.claude_project_name("/w/caf\u00e9/\U0001F600") == "-w-caf----"
    long = "/" + "a" * 250
    name = cutlist.claude_project_name(long)
    assert name.startswith("-" + "a" * 199 + "-") and len(name) > 201
    assert name == cutlist.claude_project_name(long)
