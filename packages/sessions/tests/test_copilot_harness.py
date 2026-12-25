"""GitHub Copilot CLI as one of sessions' harnesses: its root, `find`, `list` and `read`,
its helpers in `subagents()`, a helper's lines read as its own source, the sizes and
requests each agent gives, `records_since` over a file that grows, the resume line, the
transcript-read guard, and the cut list, which leaves Copilot out. Every session here is
written by `testing.CopilotSession` or `testing.helper_run`."""

from __future__ import annotations

import json
import os
import sys
from pathlib import Path

import pytest
from conftest import write_config

from moxi import modules
from moxi_sessions import api, catalog, cli, cutlist, find, lists, read, readguard, resume
from moxi_sessions.find import LISTED, NONE, UNREADABLE
from moxi_sessions.shape import (CLAUDE, COPILOT, GROK, HARNESSES, UNKNOWN, Malformed, Message,
                                 Request)
from moxi_sessions.source import Source, root, root_origin
from moxi_sessions.testing import ClaudeTranscript, CopilotSession, helper_run
from moxi_sessions.testing.copilot import START

turns = modules.load("turns").api


@pytest.fixture
def home(tmp_path, monkeypatch) -> Path:
    """A home of the test's own, Copilot's variable unset, and a process that has listed
    nothing."""
    home = tmp_path / "own-home"
    home.mkdir()
    monkeypatch.setenv("HOME", str(home))
    if os.name == "nt":
        monkeypatch.setenv("USERPROFILE", str(home))
    for name in ("COPILOT_HOME", "CLAUDE_CONFIG_DIR", "CODEX_HOME", "XDG_DATA_HOME",
                 "GROK_HOME", "MUSE_SESSIONS_DIR", "PI_CODING_AGENT_DIR",
                 "PI_CODING_AGENT_SESSION_DIR"):
        monkeypatch.delenv(name, raising=False)
    catalog.reset()
    readguard.reset()
    yield home
    catalog.reset()
    readguard.reset()


def state(home: Path) -> Path:
    return home / ".copilot" / "session-state"


def run(capsys, *argv) -> tuple[int, str, str]:
    code = cli.main(list(argv), prog="moxi sessions")
    out, err = capsys.readouterr()
    return code, out, err


def said(records) -> list[str]:
    return [r.text for r in records if isinstance(r, Message) and r.text]


def answers(source) -> list[str]:
    with read.records(source) as got:
        return [r.text for r in got if isinstance(r, Message) and r.role == "assistant"]


def main_source(session: CopilotSession, agent: str | None = None) -> Source:
    return Source(COPILOT, str(session.path), session.session_id, agent)


# --- the root ---------------------------------------------------------------------------

def test_copilots_root_is_session_state_in_copilot_home_else_in_the_home(monkeypatch,
                                                                         tmp_path):
    assert COPILOT in HARNESSES
    posix, windows = tmp_path / "posix-home", tmp_path / "windows-home"
    both = {"HOME": str(posix), "USERPROFILE": str(windows)}
    monkeypatch.setattr("moxi_sessions.source.sys.platform", "linux")
    assert root(COPILOT, both) == posix / ".copilot" / "session-state"
    assert root(COPILOT, {**both, "COPILOT_HOME": str(tmp_path / "named")}) \
        == tmp_path / "named" / "session-state"
    monkeypatch.setattr("moxi_sessions.source.sys.platform", "win32")
    assert root(COPILOT, both) == windows / ".copilot" / "session-state"
    assert root(COPILOT, {**both, "COPILOT_HOME": str(tmp_path / "named")}) \
        == tmp_path / "named" / "session-state"


def test_root_says_where_copilots_root_came_from(home, capsys, monkeypatch, tmp_path,
                                                 own_config):
    word = "%USERPROFILE%" if sys.platform == "win32" else "~"
    origin = root_origin(COPILOT)
    assert (origin.path, origin.source, origin.detail) == (
        state(home), "default", f"{word}/.copilot/session-state (COPILOT_HOME is unset)")
    monkeypatch.setenv("COPILOT_HOME", str(tmp_path / "named"))
    data = json.loads(run(capsys, "root", "--json")[1])["copilot"]
    assert data == {"root": str(tmp_path / "named" / "session-state"),
                    "source": "environment", "detail": "COPILOT_HOME/session-state",
                    "archives": [],
                    "roots": [{"root": str(tmp_path / "named" / "session-state"),
                               "held_in": "live", "from": "COPILOT_HOME/session-state"}]}
    file = write_config(own_config, f'[copilot]\nsessions = {json.dumps(str(tmp_path / "set"))}\n')
    origin = root_origin(COPILOT)
    assert (origin.path, origin.source, origin.detail) == (
        tmp_path / "set", "config", f"copilot.sessions in {file}")


# --- find, list and read ----------------------------------------------------------------

def test_find_a_copilot_session_and_miss_one_whose_file_isnt_written_yet(home, capsys):
    session, _ = helper_run(state(home))
    assert run(capsys, "find", session.session_id, "--harness", "copilot") == (
        0, f"{session.path}\n", "")
    unflushed = CopilotSession(state(home), session_id="0190d000-0000-7000-8000-0000000000f1")
    unflushed.path.parent.mkdir(parents=True)
    unflushed.path.with_name("workspace.yaml").write_text("name: Not yet\n", encoding="utf-8")
    code, out, _ = run(capsys, "find", unflushed.session_id, "--harness", "copilot")
    assert code == 1
    assert out.splitlines() == [f"no events file for {unflushed.session_id}; probed:",
                                f"  {state(home)}: miss"]
    assert [e.source.session_id for e in find.sources(COPILOT)] == [session.session_id]


def test_list_shows_a_copilot_session_with_its_name_cwd_and_start(home, capsys):
    session, _ = helper_run(state(home))
    code, out, err = run(capsys, "list", "--harness", "copilot", "--json")
    assert (code, err) == (0, "")
    (row,) = json.loads(out)["rows"]
    assert (row["harness"], row["session"], row["name"], row["folder"], row["started"]) == (
        "copilot", session.session_id, "Start the helpers.", "/work/project", START)
    assert row["subagents"] is None          # a gather opens no file to count them
    code, out, _ = run(capsys, "list", "--harness", "copilot")
    assert code == 0 and out.split("  ")[2:] == [
        "copilot", "Start the helpers.", f"{session.session_id}\n"]


def test_read_shows_the_main_agents_text_and_none_of_a_helpers(home, capsys):
    session, _ = helper_run(state(home))
    for argv in (("--harness", "copilot"), ()):
        code, out, _ = run(capsys, "read", session.session_id, *argv, "--all", "--json")
        assert code == 0
        data = json.loads(out)
        assert data["harness"] == "copilot" and data["path"] == str(session.path)
        texts = [row.get("text") for row in data["records"] if row["kind"] == "message"]
        assert "Start the helpers." in texts and "started" in texts
        assert "do kid" not in texts    # the helper's prompt is its own line; the main
        for helpers_own in ("kid done", "do grand", "grand done"):  # agent's call holds it
            assert helpers_own not in out
        assert {row["at"]["line"] for row in data["records"]} <= {
            n for n, line in enumerate(session.lines, start=1) if '"agentId"' not in line}


def test_the_listing_holds_a_sessions_direct_helpers_and_a_helpers_helper_under_it(tmp_path):
    session, wrote = helper_run(tmp_path)
    kid, grand = wrote["agents"]["kid"], wrote["agents"]["grand"]
    (listed,) = find.sources(COPILOT, root=tmp_path)
    assert listed.source == main_source(session) and listed.kind == "main"
    assert (listed.header.title, listed.header.cwd, listed.header.started) == (
        "Start the helpers.", "/work/project", START)

    top = find.subagents(listed)
    assert top.state == LISTED and [e.agent_id for e in top] == [kid]
    (entry,) = top
    assert entry.source == main_source(session, kid) and entry.size == listed.size
    assert (entry.agent_type, entry.description, entry.parent_agent_id) == (
        "general-purpose", "kid", None)
    assert entry.tool_use_id == json.loads(session.lines[
        next(n for n, line in enumerate(session.lines) if '"subagent.started"' in line)
    ])["data"]["toolCallId"]

    below = find.subagents(entry)
    assert [(e.agent_id, e.parent_agent_id, e.description) for e in below] == [
        (grand, kid, "grand")]
    assert find.subagents(below.entries[0]).state == NONE


def test_a_helper_reads_its_own_lines_alone(tmp_path):
    session, wrote = helper_run(tmp_path)
    kid, grand = wrote["agents"]["kid"], wrote["agents"]["grand"]
    assert answers(main_source(session)) == ["started"]
    assert answers(main_source(session, kid)) == ["kid done"]
    assert answers(main_source(session, grand)) == ["grand done"]
    window = read.window(main_source(session, kid))
    assert {r.agent_id for r in window.records} == {kid}
    assert "kid done" in said(window.records) and "grand done" not in said(window.records)
    assert window.header.parent == session.session_id
    assert {r.agent_id for r in read.window(main_source(session)).records} == {None}


def test_a_helper_whose_parent_cant_be_told_is_named_and_never_dropped(tmp_path):
    session = CopilotSession(tmp_path)
    session.start()
    session.user("Go.")
    call = session.model_call(input_tokens=2000, tool=("task", {"name": "known"}))
    known = session.subagent(call, "known")
    stray = session.subagent("call-nobody-made", "stray")
    session.add_raw(json.dumps({"type": "subagent.started", "data": {"toolCallId": call}}))
    session.add_raw('{"type":"subagent.started","data":{"toolCallId":')
    session.write()

    listing = find.subagents(main_source(session))
    assert listing.state == LISTED and [e.agent_id for e in listing] == [known]
    parts = dict(listing.unreadable_parts)
    assert parts[stray] == ("its parent can't be told: no agent's tool.execution_start "
                            "has its toolCallId call-nobody-made")
    lines = len(session.lines)
    assert parts[f"line {lines - 1}"] == "its subagent.started line names no agentId"
    assert parts[f"line {lines}"] == "a line that names subagent.started can't be read"
    helper = find.subagents(listing.entries[0])
    assert helper.state == UNREADABLE and stray in dict(helper.unreadable_parts)


# --- sizes and requests -----------------------------------------------------------------

def test_each_agents_sizes_are_its_own(tmp_path):
    session, wrote = helper_run(tmp_path)
    kid, grand = wrote["agents"]["kid"], wrote["agents"]["grand"]
    for agent, newest in ((None, 6000), (kid, 8000), (grand, 6000)):
        size = read.last_context(main_source(session, agent))
        assert (size.tokens, size.holds_output, size.ended) == (newest, False, None)
        assert read.first_context(main_source(session, agent)).tokens == 2000
        last = read.last_request(main_source(session, agent)).request
        assert (last.agent_id, last.request_id) == (agent, wrote["usage_ids"][agent][-1])


def test_records_with_helpers_give_every_request_of_the_file_once(tmp_path):
    session, wrote = helper_run(tmp_path)
    with read.records(main_source(session), kinds=["request"], helpers=True) as got:
        whole = list(got)
    assert len(whole) == 10 == len({r.request_id for r in whole})
    for agent, ids in wrote["usage_ids"].items():
        assert [r.request_id for r in whole if r.agent_id == agent] == ids
    with read.records(main_source(session), kinds=["request"]) as got:
        assert [r.request_id for r in got] == wrote["usage_ids"][None]
    batch = read.records_since(main_source(session), kinds=["request"], helpers=True)
    assert [r.request_id for r in batch.records] == [r.request_id for r in whole]
    batch = read.records_since(main_source(session), kinds=["request"])
    assert [r.request_id for r in batch.records] == wrote["usage_ids"][None]


def test_helpers_changes_nothing_for_another_harness(tmp_path):
    t = ClaudeTranscript(tmp_path, session_id="0190b000-0000-7000-8000-0000000001c1")
    t.user("Hi.", origin="human")
    t.assistant("Hello.")
    t.write()
    source = Source(CLAUDE, str(t.path), t.session_id)
    with read.records(source) as plain, read.records(source, helpers=True) as asked:
        assert list(plain) == list(asked)
    assert read.records_since(source, helpers=True).records == \
        read.records_since(source).records


def test_records_since_over_a_growing_file_keeps_each_agents_turn(tmp_path):
    session = CopilotSession(tmp_path)
    session.start()
    prompt = session.user("Start one helper.")
    call = session.model_call(input_tokens=2000, tool=("task", {"name": "kid"}))
    kid = session.subagent(call, "kid")
    session.user("do kid", agent=kid, source="agent-main")
    session.write()
    first = {helpers: read.records_since(main_source(session), helpers=helpers)
             for helpers in (False, True)}
    assert all(batch.complete for batch in first.values())

    # The lines that come next name no interaction: the turn is the one held.
    main_use = session.usage(input_tokens=4000)
    kid_use = session.usage(agent=kid, input_tokens=3000)
    session.tool_result(call, "Agent started.")
    session.flush()

    plain = read.records_since(main_source(session), first[False].cursor, kinds=["request"])
    assert not plain.reset
    assert [(r.request_id, r.agent_id, r.turn_id) for r in plain.records] == [
        (main_use, None, prompt)]
    whole = read.records_since(main_source(session), first[True].cursor, kinds=["request"],
                               helpers=True)
    assert not whole.reset
    assert [(r.request_id, r.agent_id, r.turn_id) for r in whole.records] == [
        (main_use, None, prompt), (kid_use, kid, prompt)]
    with read.records(main_source(session), kinds=["request"], helpers=True) as got:
        every = [r.request_id for r in got]
    seen = [r.request_id for r in first[True].records if isinstance(r, Request)]
    assert seen + [r.request_id for r in whole.records] == every

    # A cursor read for one agent, or with the other `helpers`, starts over.
    for agent, helpers in ((kid, False), (None, True)):
        again = read.records_since(main_source(session, agent), first[False].cursor,
                                   kinds=["request"], helpers=helpers)
        assert again.reset
    kid_since = read.records_since(main_source(session, kid), kinds=["request"])
    assert [(r.request_id, r.turn_id) for r in kid_since.records] == [(kid_use, prompt)]


# --- what a file holds that isn't whole --------------------------------------------------

def test_an_unwritten_session_an_empty_file_and_a_cut_line_raise_nothing(home, capsys):
    unflushed = CopilotSession(state(home), session_id="0190d000-0000-7000-8000-0000000000a1")
    unflushed.path.parent.mkdir(parents=True)
    empty = CopilotSession(state(home), session_id="0190d000-0000-7000-8000-0000000000a2")
    empty.write(name="Empty")
    cut = CopilotSession(state(home), session_id="0190d000-0000-7000-8000-0000000000a3")
    cut.start()
    cut.user("Before the cut.")
    cut.write(name="Cut")
    with cut.path.open("a", encoding="utf-8") as fh:
        fh.write('{"type":"assistant.message","data":{"content":"half')

    listing = find.sources(COPILOT)
    assert listing.ok and not listing.unreadable
    assert [e.source.session_id for e in listing] == [empty.session_id, cut.session_id]
    with pytest.raises(api.Unreadable):
        read.records(main_source(unflushed))

    source = main_source(empty)
    assert list(read.records(source)) == [] and not read.window(source).records
    assert find.subagents(source).state == NONE
    assert read.last_context(source).tokens is None
    assert read.records(source).header.title == "Empty"
    assert read.records(source).header.cwd is UNKNOWN

    with read.records(main_source(cut)) as got:
        records = list(got)
    assert said(records) == ["Before the cut."]
    assert isinstance(records[-1], Malformed) and records[-1].unterminated
    assert find.subagents(main_source(cut)).state == NONE
    batch = read.records_since(main_source(cut))
    assert said(batch.records) == ["Before the cut."]
    assert not [r for r in batch.records if isinstance(r, Malformed)]   # left for later
    code, out, _ = run(capsys, "list", "--harness", "copilot")
    assert code == 0 and [line.split("  ")[3] for line in out.splitlines()] == ["Cut", "Empty"]
    code, out, _ = run(capsys, "read", cut.session_id, "--harness", "copilot", "--all")
    assert code == 0 and "Before the cut." in out


# --- the resume line --------------------------------------------------------------------

def test_the_resume_line_is_copilot_resume_and_runs_anywhere(home):
    session, _ = helper_run(state(home))
    assert resume.resume(COPILOT, session.session_id) == {
        "command": f"copilot --resume {session.session_id}", "folder": None}
    row = lists.open_session(harness=COPILOT, session=session.session_id, recent_s=3600)
    assert row["resume"] == {"command": f"copilot --resume {session.session_id}",
                             "folder": None}
    assert [s["description"] for s in row["subagents"]] == ["kid"]
    assert row["reply"]["text"] == "started"


# --- the transcript-read guard -----------------------------------------------------------

def judged(home: Path, harness: str, tool: str, tool_input: dict) -> str | None:
    env = {"HOME": str(home)}
    if os.name == "nt":
        env["USERPROFILE"] = str(home)
    answer = readguard.judge(turns.ToolCall(
        harness=harness, session_id="s-1", agent_id=None, tool=tool, tool_use_id="t-1",
        input=tool_input, cwd=str(home), env=env))
    return None if answer is None else answer.reason


@pytest.mark.parametrize(("harness", "key"), [("copilot", "path"), ("claude", "file_path")])
def test_the_guard_refuses_copilots_events_and_workspace_and_leaves_its_other_files(
        home, harness, key):
    session, _ = helper_run(state(home))
    for named in (session.path, session.path.with_name("workspace.yaml")):
        reason = judged(home, harness, "Read", {key: str(named)})
        assert reason is not None, named
        assert f"the copilot transcript root {state(home)}" in reason
        assert "moxi sessions read <session> --harness copilot" in reason
    assert judged(home, harness, "Bash",
                  {"command": f"cat {session.path.as_posix()}"}) is not None
    for own in (home / ".copilot" / "config.json", home / ".copilot" / "logs" / "a.log"):
        assert judged(home, harness, "Read", {key: str(own)}) is None
    assert judged(home, harness, "Bash", {"command": "ls ~/.copilot/logs"}) is None


def _session_work(session_dir: Path, name: str) -> Path:
    path = session_dir.joinpath(*name.split("/"))
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text("notes\n", encoding="utf-8")
    return path


def assert_only_the_transcript_files_are_refused(home, harness, key, root: Path):
    """`plan.md`, `files/`, `research/` and `checkpoints/` pass; `events.jsonl` and
    `workspace.yaml` are refused; a search of the session directory or of `root` is refused."""
    session, _ = helper_run(root)
    session_dir = session.path.parent
    for name in ("plan.md", "files/notes.md", "research/findings.md", "checkpoints/step.md"):
        path = _session_work(session_dir, name)
        assert judged(home, harness, "Read", {key: str(path)}) is None, path
    for name in ("files", "research", "checkpoints"):
        assert judged(home, harness, "Grep",
                      {"path": str(session_dir / name), "pattern": "x"}) is None, name
    for name in ("events.jsonl", "workspace.yaml"):
        path = session_dir / name
        reason = judged(home, harness, "Read", {key: str(path)})
        assert reason is not None, path
        assert f"the copilot transcript root {root}" in reason
        assert "moxi sessions read <session> --harness copilot" in reason
    for searched in (session_dir, root):
        assert judged(home, harness, "Grep",
                      {"path": str(searched), "pattern": "x"}) is not None, searched
        assert judged(home, harness, "Glob",
                      {"path": str(searched), "pattern": "**/*"}) is not None, searched
        assert judged(home, harness, "Bash",
                      {"command": f"ls {searched.as_posix()}"}) is not None, searched
    assert judged(home, harness, "Bash",
                  {"command": f"cat {(session_dir / 'plan.md').as_posix()}"}) is None


@pytest.mark.parametrize(("harness", "key"), [("copilot", "path"), ("claude", "file_path")])
def test_the_guard_leaves_a_copilot_sessions_work_files_free(home, harness, key):
    assert_only_the_transcript_files_are_refused(home, harness, key, state(home))


@pytest.mark.parametrize(("harness", "key"), [("copilot", "path"), ("claude", "file_path")])
def test_the_guard_narrows_a_root_the_copilot_sessions_setting_names(
        home, harness, key, own_config, tmp_path):
    root = tmp_path / "moved-state"
    write_config(own_config, f"[copilot]\nsessions = {json.dumps(str(root))}\n")
    readguard.reset()
    assert_only_the_transcript_files_are_refused(home, harness, key, root)


# --- what Copilot doesn't join -----------------------------------------------------------

def test_a_cut_list_leaves_copilot_out_as_it_does_a_harness_it_doesnt_cover(
        home, own_config, tmp_path):
    session, _ = helper_run(state(home))
    claude = ClaudeTranscript(home / ".claude" / "projects",
                              session_id="0190b000-0000-7000-8000-0000000002c1", start=START)
    claude.user("One.", origin="human")
    claude.write()
    assert COPILOT not in cutlist.CUT_HARNESSES
    with pytest.raises(ValueError, match="copilot"):
        api.make_cut_list(START + 3600, tmp_path / "refused.jsonl", harnesses=[COPILOT])
    listed = tmp_path / "cut-list.jsonl"
    made = api.make_cut_list(START + 3600, listed)
    assert COPILOT in made.left_out
    write_config(own_config, f"cut_list = {json.dumps(str(listed))}\n")

    listing = find.sources(COPILOT)
    assert not listing.ok and "no copilot session is among those shown here" in listing.reason
    assert find.find(COPILOT, session.session_id).probes == () \
        == find.find(GROK, session.session_id).probes
    assert "no grok session is among those shown here" in find.sources(GROK).reason
    assert find.subagents(main_source(session)).state == UNREADABLE
    with pytest.raises(api.Unreadable):
        read.records(main_source(session))
