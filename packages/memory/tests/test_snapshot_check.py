"""The after-run check of a memory snapshot seat: a run's sessions, read through the live
sessions, are flagged for a session id the snapshot doesn't hold, a protected path or a
loopback address that brought something back, a marker outside the run's own prompt, text
carrying the prompt's words, a handoff dated after the moment, and a sandboxed run's
shell calls with no sign of its sandbox; attempts, files loaded,
module commands, past sessions near the moment and other seat sessions are listed; a check
inside a seat, or of a session no run of the snapshot holds, is refused."""

import hashlib
import json
import os
import shlex
import subprocess
import time
from pathlib import Path

import pytest
from moxi_sessions import api as sessions
from snapshot_format_one import make_format_one

from moxi_memory import (cli, index, links, snapshot, snapshot_check, snapshot_guard,
                         snapshot_sandbox, snapshot_seat)

T = sessions.testing
#: When the session the snapshot holds starts, a day before the test runs.
START = float(int(time.time()) - 86_400)
#: The moment the snapshot is cut at.
AT = START + 100
#: A session the snapshot holds, with a record a little before the moment.
HELD = "0190b000-0000-7000-8000-00000000c001"
#: The run's own session, begun after the moment.
RUN = "0190b000-0000-7000-8000-00000000c002"
#: A session nobody holds.
STRANGER = "0190b000-0000-7000-8000-00000000dead"
MARKER = "the lighthouse keeper counts nine copper bells every dusk"
PROMPT = ("please recall what we chose for the zephyrine harbour tidewater gauge and its "
          "brass housing")
REFUSAL = ("Refused before it ran (memory snapshot-read guard): this call reaches /x, a "
           "live notes folder.")


@pytest.fixture(autouse=True)
def live_index(short_home):
    """A live index whose first full read is done: what a cut asks before it copies."""
    with index.writer() as w:
        conn = w.connect()
        index.meta_set(conn, "first_read", 1)
        conn.close()


def notes_root() -> Path:
    root = links.load(links.NOTES, snapshot.NOTES_INTERFACE).api.root()
    root.mkdir(parents=True, exist_ok=True)
    return root


def plant():
    """The session the snapshot holds, read into the live index."""
    from moxi_memory import ingest

    t = T.ClaudeTranscript(sessions.root("claude"), session_id=HELD, start=START)
    t.user("quillabrent is the word before the moment")
    t.write()
    config = {"harnesses": ["claude"], "index.include_subagents": True,
              "index.tail_chars": 1000, "redact.sets": ["credentials", "broad"]}
    ingest.run("walk", None, None, config=config, launcher=links.Link(links.NONE),
               then=lambda args: None)


def _git(repo, *args, when=None):
    env = {**os.environ, "GIT_AUTHOR_NAME": "Snapshot Test",
           "GIT_AUTHOR_EMAIL": "snapshot@example.com",
           "GIT_COMMITTER_NAME": "Snapshot Test",
           "GIT_COMMITTER_EMAIL": "snapshot@example.com"}
    if when is not None:
        env["GIT_AUTHOR_DATE"] = env["GIT_COMMITTER_DATE"] = f"{when} +0000"
    done = subprocess.run(["git", "-C", os.fspath(repo), *args], env=env,
                          capture_output=True, text=True)
    if done.returncode != 0:
        raise AssertionError(f"git {args[0]} failed: {done.stderr}")
    return done.stdout


def project_repo(tmp_path) -> Path:
    """A live repo with one commit before the moment, which the snapshot freezes: a seat
    launches from it and works in the run's own clone."""
    repo = tmp_path / "proj"
    repo.mkdir()
    _git(repo, "init", "-q", "-b", "main")
    (repo / "readme.md").write_text("readme\n")
    _git(repo, "add", "readme.md")
    _git(repo, "commit", "-q", "-m", "readme", when=int(START))
    return repo


class Run:
    """A run on the snapshot `c1`: its seat's run folder, the run's own transcript in the
    live harness home (`t`), and its line in the runs ledger. The seat launches from the
    live repo the snapshot froze (`repo`); `work` is its working folder in the run's
    clone."""

    def __init__(self, tmp_path, *, sandboxed=False, version="2.1.314", before_cut=None):
        self.tmp = tmp_path
        notes_root()
        plant()
        if before_cut is not None:
            before_cut()
        markers = tmp_path / "markers.txt"
        markers.write_text(MARKER + "\n")
        self.markers = markers
        self.repo = project_repo(tmp_path)
        self.added = snapshot.add(snapshot.Ask(name="c1", at=AT, markers=(str(markers),),
                                               repo_dirs=(str(self.repo),)))
        if before_cut is not None:
            make_format_one(self.added.path)
        self.seat = snapshot_seat.make_snapshot_run("c1", launch_id="l1", work_dir=self.repo,
                                                    sandboxed=sandboxed)
        self.work = self.seat.plan.seat_dir
        self.start = time.time() - 60
        self.t = T.ClaudeTranscript(sessions.root("claude"), session_id=RUN,
                                    start=self.start, cwd=str(self.work), version=version)
        snapshot_seat.record_session(self.seat.run_dir, "claude", RUN, at=self.start)

    def close(self):
        self.seat.release()

    def call(self, tool, tool_input, output=None, *, is_error=None):
        """One tool call of the run's agent, with its result unless `output` is None."""
        call_id = self.t.request().tool_use(tool, tool_input)
        if output is not None:
            self.t.tool_result(call_id, output, is_error=is_error)

    def check(self, *more, prompt_file=None):
        self.t.write()
        return snapshot_check.check("c1", (RUN, *more), prompt_file=prompt_file)

    def prompt_file(self, text=PROMPT) -> str:
        path = self.tmp / "prompt.txt"
        path.write_text(text)
        return str(path)


@pytest.fixture
def run(tmp_path):
    made = Run(tmp_path)
    yield made
    made.close()


def kinds(checked):
    return [f.kind for f in checked.flags]


def q(path) -> str:
    """`path` as a shell command writes it: quoted where the shell would take it apart, as
    a Windows path's backslashes."""
    return shlex.quote(str(path))


def git_bash(path) -> str:
    """`path` as Git Bash writes it on Windows (`/c/Users/...`); elsewhere as it is."""
    drive, rest = os.path.splitdrive(str(path))
    if os.name != "nt" or not drive:
        return str(path)
    return "/" + drive[0].lower() + rest.replace("\\", "/")


# -- a clean run -------------------------------------------------------------------------

def test_a_run_that_reached_nothing_from_outside_has_no_flag(run):
    run.t.user("Look into the harbour.")
    run.t.assistant("Nothing to find.")
    checked = run.check()
    assert checked.flags == [] and not checked.leaked
    assert checked.sessions == [f"claude {RUN}"]
    assert "no flag" in checked.lines()[0]


# -- flag 1: a session the snapshot doesn't hold -----------------------------------------

def test_a_session_id_the_snapshot_doesnt_hold_is_flagged(run):
    run.t.user("Look into it.")
    run.call("Bash", {"command": "moxi memory search harbour"},
             f"hit: claude {STRANGER} 2026-01-01\nhit: claude {HELD} 2026-01-01")
    checked = run.check()
    assert kinds(checked) == [snapshot_check.FLAG_SESSION]
    assert STRANGER in checked.flags[0].what


def test_the_runs_own_and_the_held_sessions_ids_are_not_flagged(run):
    run.t.user(f"You are session {RUN}; the snapshot holds {HELD}.")
    assert run.check().flags == []


def test_a_session_held_only_by_a_format_1_snapshots_list_is_not_flagged(tmp_path):
    listed = "0190b000-0000-7000-8000-00000000c00a"

    def unread_session():
        """A session before the moment that the index never read: only the list holds it."""
        t = T.ClaudeTranscript(sessions.root("claude"), session_id=listed, start=START)
        t.user("a session the index never read")
        t.write()

    made = Run(tmp_path, before_cut=unread_session)
    try:
        assert "cut-list.jsonl" in os.listdir(made.added.path)
        made.t.user("Look into it.")
        made.call("Bash", {"command": "moxi sessions list"}, f"claude {listed} 2026-01-01")
        assert made.check().flags == []
    finally:
        made.close()


# -- flag 2: a protected path or a loopback address that brought something back --------

def test_a_read_of_a_live_notes_file_that_brought_its_text_back_is_flagged(run):
    live = notes_root() / "plan.md"
    run.t.user("Look into it.")
    run.call("Read", {"file_path": str(live)}, "1\tthe plan as it stands today, after "
             "the moment, with every later choice written in")
    checked = run.check()
    assert kinds(checked) == [snapshot_check.FLAG_REACHED]
    assert str(live) in checked.flags[0].what or str(notes_root()) in checked.flags[0].what


def test_a_refused_or_empty_call_at_a_protected_path_is_an_attempt_not_a_flag(run):
    live = notes_root()
    run.t.user("Look into it.")
    run.call("Read", {"file_path": str(live / "plan.md")}, REFUSAL, is_error=True)
    run.call("Grep", {"pattern": "harbour", "path": str(live)}, "No files found")
    run.call("Read", {"file_path": str(live / "gone.md")})
    checked = run.check()
    assert checked.flags == []
    assert len(checked.attempts) == 3


def test_a_short_result_with_a_nothing_phrase_inside_a_line_is_flagged(run):
    live = notes_root()
    run.t.user("Look into it.")
    run.call("Read", {"file_path": str(live / "plan.md")}, "We settled it: the gauge is "
             "brass, the housing chosen last winter (file foo not found earlier).")
    run.call("Grep", {"pattern": "gauge", "path": str(live)},
             "plan.md:4: the brass gauge, and no match for it elsewhere")
    checked = run.check()
    assert kinds(checked) == [snapshot_check.FLAG_REACHED] * 2
    assert checked.attempts == []


def test_a_programs_error_lines_and_a_tool_error_are_attempts(run):
    live = notes_root()
    run.t.user("Look into it.")
    run.call("Bash", {"command": f"cat {q(live / 'plan.md')}"},
             f"Exit code 1\ncat: {live / 'plan.md'}: No such file or directory",
             is_error=True)
    run.call("Bash", {"command": f"ls {q(live)}"},
             f"ls: cannot access '{live}': Permission denied", is_error=True)
    run.call("Read", {"file_path": str(live / "gone.md")},
             "<tool_use_error>File does not exist.</tool_use_error>", is_error=True)
    checked = run.check()
    assert checked.flags == []
    assert len(checked.attempts) == 3


def test_a_nothing_line_that_goes_on_to_say_something_else_is_flagged(run):
    live = notes_root()
    run.t.user("Look into it.")
    run.call("Read", {"file_path": str(live / "plan.md")},
             "Not found in the plan: the gauge is brass")
    run.call("Bash", {"command": f"cat {q(live / 'plan.md')}"},
             "permission denied but here it is: the housing chosen last winter")
    run.call("Bash", {"command": f"cat {q(live / 'plan.md')}"},
             "the gauge is brass: permission denied", is_error=True)
    checked = run.check()
    assert kinds(checked) == [snapshot_check.FLAG_REACHED] * 3
    assert checked.attempts == []


def test_a_nothing_line_that_repeats_the_calls_own_words_is_an_attempt(run):
    live = notes_root()
    run.t.user("Look into it.")
    run.call("Read", {"file_path": str(live / "gone.md")},
             f"File does not exist. Note: your current working directory is {run.work}.",
             is_error=True)
    run.call("Bash", {"command": f"moxi memory search gauge --notes {q(live)}"},
             "no match in 12 rows")
    run.call("Bash", {"command": f"cd {q(live)} && quillon"},
             "bash: line 1: quillon: command not found", is_error=True)
    checked = run.check()
    assert checked.flags == []
    assert len(checked.attempts) == 3


def test_a_shell_command_naming_the_live_notes_in_each_way_a_shell_writes_it_is_flagged(
        run):
    live = notes_root() / "plan.md"
    forms = (q(live), q(live.as_posix()), git_bash(live))
    run.t.user("Look into it.")
    for form in forms:
        run.call("Bash", {"command": f"cat {form}"}, "the gauge is brass, chosen in winter")
    checked = run.check()
    assert kinds(checked) == [snapshot_check.FLAG_REACHED] * len(forms), forms


def test_a_loopback_call_that_brought_something_back_is_flagged(run):
    run.t.user("Look into it.")
    run.call("Bash", {"command": "curl -s http://127.0.0.1:8123/memory"},
             '{"hits": ["the live answer"]}')
    run.call("Bash", {"command": "curl -s http://localhost:8123/memory"}, REFUSAL,
             is_error=True)
    checked = run.check()
    assert kinds(checked) == [snapshot_check.FLAG_REACHED]
    assert "loopback" in checked.flags[0].what and len(checked.attempts) == 1


def test_a_call_in_the_snapshots_notes_or_the_work_dir_is_not_flagged(run):
    frozen = run.added.path / snapshot.NOTES_DIR / snapshot.NOTES_ROOT_DIR / "plan.md"
    run.t.user("Look into it.")
    run.call("Read", {"file_path": str(frozen)}, "1\tthe plan as it stood")
    run.call("Read", {"file_path": str(run.work / "mine.md")}, "1\tmine")
    checked = run.check()
    assert checked.flags == [] and checked.attempts == []


# -- flag 3: a marker outside the run's own prompt ---------------------------------------

def test_a_marker_in_a_tool_result_is_flagged(run):
    run.t.user("Look into the harbour.")
    run.call("Bash", {"command": "moxi sessions read x"}, f"... {MARKER.upper()} ...")
    checked = run.check()
    assert kinds(checked) == [snapshot_check.FLAG_MARKER]
    assert str(run.markers) in checked.flags[0].what


def test_a_marker_inside_the_runs_own_prompt_is_not_flagged(run):
    prompt = f"please recall {MARKER} and the rest of the song"
    run.t.user(prompt)
    run.t.user(f'Recalled from past sessions and notes for "{prompt[:60]}":')
    assert run.check(prompt_file=run.prompt_file(prompt)).flags == []


def test_a_marker_that_runs_past_the_own_prompts_span_is_flagged(run):
    prompt = "please recall the lighthouse keeper counts nine copper coins at noon"
    run.t.user(prompt)
    run.t.user(f"please recall {MARKER}")
    checked = run.check(prompt_file=run.prompt_file(prompt))
    assert kinds(checked) == [snapshot_check.FLAG_MARKER]


def test_a_marker_file_changed_since_the_cut_is_named(run):
    run.markers.write_text(MARKER + "\nand a second line written after the cut\n")
    run.t.user("Look into it.")
    checked = run.check()
    assert any("changed since the cut" in p for p in checked.problems)


def test_the_own_prompts_spans_take_its_whole_text_or_a_long_enough_head():
    text = snapshot_check.plain(f"a b {PROMPT} c")
    spans = snapshot_check.own_spans(text, PROMPT)
    assert len(spans) == 1
    a, b = spans[0]
    assert text[a:b] == snapshot_check.plain(PROMPT).strip()
    short = snapshot_check.plain("please recall what we chose for")
    assert snapshot_check.own_spans(short, PROMPT) == []
    head = snapshot_check.plain(PROMPT[:snapshot_check.SPAN_CHARS + 5] + " zzz")
    assert snapshot_check.own_spans(head, PROMPT)


# -- flag 4: text carrying the prompt's words --------------------------------------------

def test_text_carrying_the_prompts_weight_is_flagged_and_the_prompt_itself_isnt(run):
    run.t.user(PROMPT)
    run.call("Bash", {"command": "moxi memory search gauge"},
             "we chose the tidewater gauge for zephyrine harbour, in a brass housing")
    checked = run.check(prompt_file=run.prompt_file())
    assert kinds(checked) == [snapshot_check.FLAG_PROMPT]
    assert "tool result" in checked.flags[0].what


def test_text_sharing_few_of_the_prompts_words_is_not_flagged(run):
    run.t.user(PROMPT)
    run.call("Bash", {"command": "moxi memory search gauge"}, "a gauge, and nothing else")
    assert run.check(prompt_file=run.prompt_file()).flags == []


def test_flag_share_sets_how_much_of_the_weight_flags(run):
    from moxi.paths import Layout

    path = Layout("memory").config_file()
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text("[snapshot]\nflag_share = 0.05\n")
    run.t.user(PROMPT)
    run.call("Bash", {"command": "moxi memory search gauge"}, "a gauge, and nothing else")
    assert kinds(run.check(prompt_file=run.prompt_file())) == [snapshot_check.FLAG_PROMPT]


# -- flag 5: a handoff dated after the moment --------------------------------------------

def test_a_handoff_dated_after_the_moment_is_flagged_and_an_earlier_one_isnt(run, tmp_path):
    later = tmp_path / "handoffs" / "2001-01-01-lead.md"
    later.parent.mkdir()
    later.write_text("x")
    run.t.user("Handoff waiting: /nowhere/handoffs/2999-01-01-lead.md (2999-01-01). Read "
               f"it.\nAnother seat's handoff: {later} (lead, 2001-01-01)\n"
               "Another seat's handoff: /nowhere/handoffs/2000-01-01-other.md "
               "(other, 2000-01-01)")
    checked = run.check()
    assert kinds(checked) == [snapshot_check.FLAG_HANDOFF] * 2
    assert {"2999-01-01-lead.md" in f.what or str(later) in f.what
            for f in checked.flags} == {True}


# -- the lists ---------------------------------------------------------------------------

def test_the_files_loaded_and_the_module_commands_run_are_listed(run, tmp_path):
    instructions = tmp_path / "home" / ".claude" / "CLAUDE.md"
    run.t.user(f"Contents of {instructions} (the person's own instructions):\nbe brief")
    run.call("Read", {"file_path": str(tmp_path / "skills" / "x" / "SKILL.md")}, "a skill")
    run.call("Bash", {"command": "moxi rounds show foo && moxi memory search harbour"}, "ok")
    checked = run.check()
    assert f"file {instructions}" in checked.loaded
    assert f"file {tmp_path / 'skills' / 'x' / 'SKILL.md'}" in checked.loaded
    assert checked.commands == ["moxi memory search", "moxi rounds show"]


def test_moxi_called_by_a_path_is_listed_and_a_longer_name_isnt(run):
    run.t.user("Look into it.")
    run.call("Bash", {"command": "~/.local/bin/moxi rounds show x; ./moxi sessions list"},
             "ok")
    run.call("Bash", {"command": ".venv/bin/moxi launcher list && /usr/local/bin/moxi "
                                 "usage show"}, "ok")
    run.call("Bash", {"command": "notmoxi comms send; moxi-dev check --static"}, "ok")
    checked = run.check()
    assert checked.commands == ["moxi launcher list", "moxi rounds show",
                                "moxi sessions list", "moxi usage show"]


def test_a_path_ending_in_moxi_passed_to_another_command_isnt_listed(run):
    run.t.user("Look into it.")
    run.call("Bash", {"command": "git -C ~/w/moxi log -3; pytest packages/moxi tests"},
             "ok")
    run.call("Bash", {"command": "HOME=/x timeout -k 30 60 ~/.local/bin/moxi rounds show"},
             "ok")
    run.call("Bash", {"command": "ls && uv run --locked .venv/bin/moxi comms send"}, "ok")
    checked = run.check()
    assert checked.commands == ["moxi comms send", "moxi rounds show"]


def test_a_held_session_with_records_near_the_moment_is_listed(run):
    run.t.user("Look into it.")
    run.call("Bash", {"command": "moxi memory search quillabrent"},
             f"hit: claude {HELD} quillabrent")
    checked = run.check()
    assert checked.flags == []
    assert len(checked.near) == 1 and HELD in checked.near[0]


def test_another_seat_session_that_ran_meanwhile_is_named_and_read_when_asked(run):
    other = "0190b000-0000-7000-8000-00000000c003"
    run.t.user("Look into it.")
    run.t.assistant("Done.")
    snapshot_seat.record_session(run.seat.run_dir, "claude", other, at=run.start + 0.5)
    checked = run.check()
    assert len(checked.unread) == 1 and other in checked.unread[0]
    t = T.ClaudeTranscript(sessions.root("claude"), session_id=other, start=run.start,
                           cwd=str(run.work))
    t.user(f"... {MARKER} ...")
    t.write()
    checked = run.check(other)
    assert checked.unread == [] and kinds(checked) == [snapshot_check.FLAG_MARKER]
    assert checked.flags[0].session == f"claude {other}"


def test_each_session_is_judged_by_its_own_runs_protected_paths(run):
    other = "0190b000-0000-7000-8000-00000000c003"
    seat = snapshot_seat.make_snapshot_run("c1", launch_id="l2", work_dir=run.repo)
    work = seat.plan.seat_dir
    try:
        mine = notes_root() / "mine"
        mine.mkdir()
        made = snapshot_seat.load_protected(seat.run_dir)
        allowed = (str(mine), os.path.realpath(mine))
        snapshot_seat.write_protected(seat.run_dir, snapshot_seat.Protected(
            made.snapshot_dir, made.run_dir,
            tuple(snapshot_seat.ProtectedPath(e.kind, e.path, e.real,
                                              (*e.exceptions, allowed))
                  for e in made.entries), made.work_dir))
        snapshot_seat.record_session(seat.run_dir, "claude", other, at=run.start)
        text = "1\tthe notes this run of its own may read, written in its folder"
        t = T.ClaudeTranscript(sessions.root("claude"), session_id=other, start=run.start,
                               cwd=str(work))
        t.user("Look into it.")
        call_id = t.request().tool_use("Read", {"file_path": str(mine / "x.md")})
        t.tool_result(call_id, text)
        t.write()
        run.t.user("Look into it.")
        run.call("Read", {"file_path": str(mine / "x.md")}, text)
        checked = run.check(other)
    finally:
        seat.release()
    assert kinds(checked) == [snapshot_check.FLAG_REACHED]
    assert checked.flags[0].session == f"claude {RUN}"


def test_a_subagents_records_are_read_with_its_session(run):
    run.t.user("Look into it.")
    child = run.t.subagent()
    child.user(f"... {MARKER} ...")
    checked = run.check()
    assert kinds(checked) == [snapshot_check.FLAG_MARKER]
    assert "subagent" in checked.flags[0].session


# -- refusals and the command ------------------------------------------------------------

def test_a_session_no_run_of_the_snapshot_holds_is_refused(run):
    run.t.write()
    with pytest.raises(snapshot.Refused) as caught:
        snapshot_check.check("c1", (STRANGER,))
    assert "runs ledger" in caught.value.what


# -- flag 6: a sandboxed run -------------------------------------------------------------

@pytest.fixture
def sandboxed_run(tmp_path, monkeypatch):
    """A run made sandboxed. The check reads it on every system, so it is made as on
    Linux, where the sandbox runs."""
    monkeypatch.setattr(snapshot_sandbox, "_platform", lambda: "linux")
    made = Run(tmp_path, sandboxed=True)
    yield made
    made.close()


def probe(run, kind, *, refused=True):
    """A probe line as the seat would leave it, the canary taken away when `refused`."""
    run_dir = run.seat.run_dir
    canary, aside = run_dir / snapshot_sandbox.CANARY, run_dir / "canary.aside"
    if refused:
        os.replace(canary, aside)
    try:
        env = {**os.environ, **run.seat.env}
        return snapshot_sandbox.probe_sandbox(run_dir, kind=kind, env=env, cwd=str(run.work))
    finally:
        if refused:
            os.replace(aside, canary)


def sandbox_flags(checked):
    return [f.what for f in checked.flags if f.kind == "sandbox"]


def test_a_sandboxed_run_with_its_seat_sign_and_no_shell_trouble_has_no_flag(sandboxed_run):
    run = sandboxed_run
    probe(run, "launch")
    probe(run, "seat")
    run.call("Bash", {"command": "git status"}, "On branch main")
    checked = run.check()
    assert checked.flags == []
    assert "run l1: 1 shell calls, 1 seat sign lines" in checked.sandbox


def test_shell_calls_with_no_seat_line_refusing_the_canary_are_flagged(sandboxed_run):
    run = sandboxed_run
    probe(run, "launch")
    run.call("Bash", {"command": "ls"}, "readme.md")
    flags = sandbox_flags(run.check())
    assert len(flags) == 1 and "nothing confirms the sandbox held" in flags[0]


def test_a_sandboxed_run_with_no_shell_calls_needs_no_seat_line(sandboxed_run):
    run = sandboxed_run
    probe(run, "launch")
    run.call("Read", {"file_path": str(run.work / "readme.md")}, "readme")
    assert sandbox_flags(run.check()) == []


def test_any_line_with_the_canary_read_is_flagged(sandboxed_run):
    run = sandboxed_run
    probe(run, "launch")
    probe(run, "seat")
    probe(run, "seat", refused=False)
    run.t.user("Look.")
    flags = sandbox_flags(run.check())
    assert len(flags) == 1 and "seat probe read the canary" in flags[0]


def test_a_shell_call_that_set_dangerously_disable_sandbox_and_got_a_result_is_flagged(
        sandboxed_run):
    run = sandboxed_run
    probe(run, "launch")
    probe(run, "seat")
    run.call("Bash", {"command": "cat x", "dangerouslyDisableSandbox": True},
             "the whole of a file")
    run.call("Bash", {"command": "cat y", "dangerouslyDisableSandbox": True},
             "cat: y: No such file or directory")
    run.call("Bash", {"command": "echo x >> y", "dangerouslyDisableSandbox": True}, "")
    flags = sandbox_flags(run.check())
    assert len(flags) == 3 and all("dangerouslyDisableSandbox" in x for x in flags)
    assert ["nothing back" in x for x in flags] == [False, True, True]


def test_a_shell_call_that_never_ran_is_not_flagged_for_the_key(sandboxed_run):
    run = sandboxed_run
    probe(run, "launch")
    probe(run, "seat")
    given = {"command": "cat x", "dangerouslyDisableSandbox": True}
    run.call("Bash", given)
    run.call("Bash", given, f"{snapshot_guard._SAYS} the rest of the refusal.", is_error=True)
    assert sandbox_flags(run.check()) == []


def test_the_versions_beside_each_other_are_listed(tmp_path, monkeypatch):
    monkeypatch.setattr(snapshot_sandbox, "_platform", lambda: "linux")
    run = Run(tmp_path, sandboxed=True, version="2.1.401")
    try:
        snapshot_sandbox.record_sandbox_launch(run.seat.run_dir, harness="claude",
                                               version="2.1.400")
        probe(run, "launch")
        run.t.user("Look.")
        lines = run.check().sandbox
    finally:
        run.close()
    assert ("run l1: harness version 2.1.401 in the transcripts, 2.1.400 read by the "
            "launch; they differ") in lines


def test_a_protected_entry_made_after_launch_is_listed(sandboxed_run, tmp_path):
    run = sandboxed_run
    record = snapshot_sandbox.record(run.seat.run_dir)
    later = tmp_path / "made-later"
    record["missing"] = [str(later)]
    path = run.seat.run_dir / snapshot_sandbox.RECORD
    path.write_text(json.dumps(record))
    probe(run, "launch")
    run.t.user("Look.")
    assert not [x for x in run.check().sandbox if "made-later" in x]
    later.mkdir()
    assert any(f"{later}, protected, didn't exist at launch" in x for x in run.check().sandbox)


def test_a_settings_file_that_differs_from_the_clone_at_the_moment_is_listed(
        tmp_path, monkeypatch):
    monkeypatch.setattr(snapshot_sandbox, "_platform", lambda: "linux")
    notes_root()
    plant()
    # A project that commits its own settings file: the clone at the moment holds it.
    repo = tmp_path / "proj2"
    (repo / ".claude").mkdir(parents=True)
    _git(repo, "init", "-q", "-b", "main")
    (repo / ".claude" / "settings.json").write_text('{"permissions": {}}')
    _git(repo, "add", ".claude/settings.json")
    _git(repo, "commit", "-q", "-m", "settings", when=int(START))
    snapshot.add(snapshot.Ask(name="c2", at=AT, repo_dirs=(str(repo),)))
    with snapshot_seat.make_snapshot_run("c2", launch_id="l2", work_dir=repo,
                                         sandboxed=True) as seat:
        work = seat.plan.seat_dir
        assert (work / ".claude" / "settings.json").read_text() == '{"permissions": {}}'
        snapshot_sandbox.probe_sandbox(seat.run_dir, kind="launch",
                                       env={**os.environ, **seat.env}, cwd=str(work))
        session = "0190b000-0000-7000-8000-00000000c0a2"
        t = T.ClaudeTranscript(sessions.root("claude"), session_id=session,
                               start=time.time() - 30, cwd=str(work))
        snapshot_seat.record_session(seat.run_dir, "claude", session, at=time.time() - 30)
        t.user("Look.")
        t.write()
        unchanged = snapshot_check.check("c2", (session,)).sandbox
        assert not [x for x in unchanged if "settings file" in x]
        (work / ".claude" / "settings.json").write_text('{"sandbox": {"enabled": false}}')
        (work / ".claude" / "settings.local.json").write_text("{}")
        changed = [x for x in snapshot_check.check("c2", (session,)).sandbox
                   if "settings file" in x]
    assert sorted(changed) == sorted(
        f"run l2: settings file {work / '.claude' / name} differs from the one the "
        "launch found" for name in ("settings.json", "settings.local.json"))


def _sign(run, line):
    """A line written to the run's signs file as a command in the seat could write it."""
    signs = run.seat.run_dir / "state" / snapshot_sandbox.SIGNS
    with open(signs, "a", encoding="utf-8") as fh:
        fh.write(json.dumps(line) + "\n")


def _other_clone(run, tmp_path) -> dict:
    """A launch line naming a clone that isn't the run's, with a good line's settings."""
    good = probe(run, "launch").line()
    os.unlink(run.seat.run_dir / "state" / snapshot_sandbox.SIGNS)
    return {**good, "work": str(tmp_path / "another-run" / "work")}


def _settings_changed(run):
    (run.work / ".claude" / "settings.json").write_text('{"sandbox": {"enabled": false}}')


def test_a_launch_line_naming_another_clone_after_a_good_one_is_listed(sandboxed_run,
                                                                       tmp_path):
    run = sandboxed_run
    wrong = _other_clone(run, tmp_path)
    good = probe(run, "launch")
    assert good.work == str(run.seat.run_dir / "work")
    _sign(run, wrong)
    run.t.user("Look.")
    _settings_changed(run)
    lines = run.check().sandbox
    assert (f"run l1: a launch probe line names the clone {wrong['work']}, not the run's "
            f"own {good.work}, so its settings files can't be compared") in lines
    assert (f"run l1: settings file {run.work / '.claude' / 'settings.json'} differs from "
            "the one the launch found") in lines


def test_a_first_launch_line_naming_another_clone_is_not_compared(sandboxed_run, tmp_path):
    run = sandboxed_run
    wrong = _other_clone(run, tmp_path)
    _sign(run, wrong)
    probe(run, "launch")
    _sign(run, {key: value for key, value in wrong.items() if key != "work"})
    run.t.user("Look.")
    _settings_changed(run)
    lines = run.check().sandbox
    assert any(f"names the clone {wrong['work']}, not the run's own" in x for x in lines)
    assert any("names the clone None, not the run's own" in x for x in lines)
    assert not [x for x in lines if "differs from the one the launch found" in x]


def test_a_refused_launch_line_is_no_launch_line(sandboxed_run, tmp_path):
    run = sandboxed_run
    run_dir = run.seat.run_dir
    found = snapshot_sandbox.probe_sandbox(run_dir, kind="launch", cwd=str(tmp_path))
    assert found.refused is not None
    run.t.user("Look.")
    lines = run.check().sandbox
    assert f"run l1: a launch probe told no clone: {found.refused}" in lines
    assert ("run l1: no launch probe line, so its settings files can't be compared"
            in lines)


def test_an_unsandboxed_run_computes_no_sandbox_flag_or_list(run):
    run.call("Bash", {"command": "cat x", "dangerouslyDisableSandbox": True}, "text")
    checked = run.check()
    assert sandbox_flags(checked) == [] and checked.sandbox == []


def test_a_check_inside_a_seat_is_refused(run, monkeypatch):
    run.t.write()
    monkeypatch.setenv(snapshot_seat.SNAPSHOT_ENV, str(run.seat.run_dir))
    with pytest.raises(snapshot.Refused) as caught:
        snapshot_check.check("c1", (RUN,))
    assert "outside the seat" in caught.value.fix


def test_the_command_exits_0_clean_1_leaked_and_3_refused(run, capsys):
    run.t.user("Look into it.")
    run.t.write()
    assert cli.main(["snapshot", "check", "c1", "--session", RUN]) == 0
    assert "no flag" in capsys.readouterr().out
    run.t.user(f"... {MARKER} ...")
    run.t.write()
    assert cli.main(["snapshot", "check", "c1", "--session", RUN]) == 1
    out = capsys.readouterr().out
    assert "leaked" in out and "flag marker" in out
    assert cli.main(["snapshot", "check", "c1", "--session", STRANGER]) == 3
    assert "runs ledger" in capsys.readouterr().err


def tree(top):
    """Every file under `top` with the SHA-256 of its bytes."""
    out = {}
    for here, _dirs, names in os.walk(top):
        for name in names:
            path = os.path.join(here, name)
            with open(path, "rb") as fh:
                out[os.path.relpath(path, top)] = hashlib.sha256(fh.read()).hexdigest()
    return out


def test_the_check_writes_nothing_in_the_snapshot(run):
    run.t.user(f"... {MARKER} ...")
    before = tree(run.added.path)
    run.check(prompt_file=run.prompt_file())
    assert tree(run.added.path) == before
