"""`moxi-turns-claude-host`: its flags and refusals, its settings, and its runs against a
stub `claude` (`fake_claude_stream.py`) that reads stream-json on stdin, writes the
stream lines Claude Code writes and runs the hook commands of its `--settings`.

The host's runs, turns and events are driven in this process (the harness and its
endpoint, the hooks reaching it through the real ping); its life as a process (the
lifeline, its signals and exit codes, a SIGKILL) runs it as one."""

from __future__ import annotations

import contextlib
import io
import json
import logging
import os
import signal
import subprocess
import sys
import threading
import time
import uuid
from pathlib import Path

import pytest

import fake_claude_stream
from conftest import end_endpoint
from moxi_turns import claude_host, codex_hooks, listeners
from moxi_turns.claude_host import ClaudeHostHarness, StartError, UsageError, parse
from moxi_turns.endpoint import Endpoint
from moxi_turns.results import Ended, Lost, Refused, Started

needs_endpoint = pytest.mark.skipif(sys.platform == "win32",
                                    reason="moxi.ipc's named pipe server comes later")
#: The host refuses to start on Windows (`claude_host.WINDOWS_LINE`) before it checks
#: Claude Code, and a run's stdin is a FIFO, which Windows has none of.
posix_host = pytest.mark.skipif(sys.platform == "win32", reason=(
    "Windows: the host refuses to start there, and a run's stdin is a FIFO"))
#: How long a test waits for a turn or a run's end, in seconds.
WAIT_S = 30.0
SID = "0b6a3c34-6f8e-4a8e-9a43-2f7f6f0c1a11"
OTHER = "5d0f8e2c-1b7a-4c1e-8f3a-9e2d7c6b5a40"


def _until(read, timeout: float = WAIT_S):
    deadline = time.monotonic() + timeout
    while True:
        value = read()
        if value or time.monotonic() > deadline:
            return value
        time.sleep(0.05)


def _gone(pid: int) -> bool:
    from moxi import proc as moxi_proc

    found = moxi_proc.identity(pid)
    return found is None or not moxi_proc.alive(found)


# -- the flags -----------------------------------------------------------------------------

def _plan(tmp_path, *rest, own=(), env=None):
    return parse(["--cwd", str(tmp_path), "--session-id", SID, *own, "--", *rest],
                 env=env or {})


def test_the_hosts_session_answer_says_no_window_and_names_no_guards(turns_env, tmp_path):
    from moxi_turns.client import Session

    harness = ClaudeHostHarness(_plan(tmp_path))
    answer = Endpoint(harness, registry=listeners.Registry()).session()
    assert answer["window"] is False and "guards" not in answer
    session = Session("unused", answer)
    assert session.window is False and session.guards is None


def test_a_new_session_runs_with_its_id_and_every_later_run_resumes_it(tmp_path):
    plan = _plan(tmp_path, "--model", "opus", "--plugin-dir", "/opt/p")
    assert plan.first_words == ["--session-id", SID]
    assert plan.later_words == ["--resume", SID]
    assert plan.passthrough == ["--model", "opus", "--plugin-dir", "/opt/p"]
    assert plan.plugin_dirs == ["/opt/p"]
    assert plan.settings is None


def test_a_continued_session_resumes_itself_from_its_first_run(tmp_path):
    for words in (["--resume", SID], [f"--resume={SID}"], ["-r", SID]):
        plan = _plan(tmp_path, *words, "--model", "opus")
        assert plan.first_words == plan.later_words == ["--resume", SID]
        assert plan.passthrough == ["--model", "opus"]


def test_a_fork_names_its_new_id_and_the_session_it_forks(tmp_path):
    plan = _plan(tmp_path, "--resume", OTHER, "--fork-session")
    assert plan.first_words == ["--session-id", SID, "--resume", OTHER, "--fork-session"]
    assert plan.later_words == ["--resume", SID]
    assert plan.passthrough == []


@pytest.mark.parametrize("words", [
    ["-p"], ["--print"], ["--input-format", "text"], ["--input-format=text"],
    ["--output-format", "json"], ["--session-id", SID], [f"--session-id={SID}"],
    ["--bg"], ["--background"],
    ["-c"], ["--continue"], ["--from-pr", "7"], ["--teleport"],
    ["--resume"], ["--resume", "latest"], ["-r", "not-a-uuid"], ["--resume", OTHER],
    ["--fork-session"],
    ["--no-session-persistence"], ["-w"], ["--worktree"], ["--worktree=x"], ["--tmux"],
    ["--bare"], ["--safe-mode"],
    ["--settings", '{"disableAllHooks": true}'],
    ["--settings", '{"allowManagedHooksOnly": true}'],
    ["--settings", '{"env": {"CLAUDE_CODE_SIMPLE": "1"}}'],
    ["--settings", '{"env": {"CLAUDE_CODE_SAFE_MODE": "yes"}}'],
    ["--settings", '{"enabledPlugins": {"moxi-turns@moxi-turns": false}}'],
    ["--settings", "[1, 2]"], ["--settings", "{not json"],
    ["--settings", "/no/such/settings.json"],
])
def test_each_refused_word_or_setting_is_a_usage_error(tmp_path, words):
    with pytest.raises(UsageError):
        _plan(tmp_path, *words)


@pytest.mark.parametrize("name", ["CLAUDE_CODE_SIMPLE", "CLAUDE_CODE_SAFE_MODE"])
def test_a_host_env_that_turns_hooks_off_is_refused(tmp_path, name):
    with pytest.raises(UsageError, match=name):
        _plan(tmp_path, env={name: "1"})
    for off in ("", "0", "false", "False"):
        _plan(tmp_path, env={name: off})


def test_the_host_names_a_cwd_and_a_uuid(tmp_path):
    with pytest.raises(UsageError):
        parse(["--cwd", str(tmp_path / "none"), "--session-id", SID])
    with pytest.raises(UsageError):
        parse(["--cwd", str(tmp_path), "--session-id", "nope"])
    with pytest.raises(UsageError):
        parse(["--cwd", str(tmp_path)])


def test_a_settings_file_passes_whole_and_the_last_one_wins(tmp_path):
    first = tmp_path / "a.json"
    first.write_text('{"model": "a"}')
    plan = _plan(tmp_path, "--settings", str(first), "--settings", '{"model": "b"}')
    assert plan.settings == {"model": "b"}
    assert "--settings" not in plan.passthrough


def test_main_exits_2_for_a_refused_word_before_anything_starts(tmp_path, capsys):
    assert claude_host.main(["--cwd", str(tmp_path), "--session-id", SID, "--",
                             "--bare"]) == 2
    assert "--bare is refused" in capsys.readouterr().err


# -- the checks ----------------------------------------------------------------------------

@pytest.mark.parametrize(("text", "version"), [
    ("2.1.332 (Claude Code)", (2, 1, 332)), ("claude 3.0.0", (3, 0, 0)), ("", None),
])
def test_the_version_is_read_from_its_first_number(text, version):
    assert claude_host.claude_version(text) == version


@pytest.mark.parametrize(("printed", "ok"), [
    ("2.1.332", True), ("2.2.0", True), ("2.1.331", False), ("garbled", False),
])
@posix_host
def test_a_claude_code_older_than_the_floor_cannot_start(tmp_path, monkeypatch, printed,
                                                         ok):
    fake_claude_stream.install(tmp_path / "bin")
    plan = _plan(tmp_path)
    plan.claude = str(tmp_path / "bin" / "claude")
    env = {**os.environ, "FAKE_CLAUDE_VERSION": printed}
    if ok:
        claude_host.check_claude(plan, env)
    else:
        with pytest.raises(StartError, match="older than 2.1.332"):
            claude_host.check_claude(plan, env)


def test_a_missing_claude_cannot_start(tmp_path):
    plan = _plan(tmp_path)
    plan.claude = str(tmp_path / "no-claude")
    with pytest.raises(StartError):
        claude_host.check_claude(plan, dict(os.environ))


def test_a_runner_without_the_guards_only_mode_cannot_start(tmp_path, monkeypatch):
    monkeypatch.setattr(claude_host, "runner_guards_only", lambda: False)
    with pytest.raises(StartError, match="does not guard a run nobody attends"):
        claude_host.guard_check(_plan(tmp_path))


def test_this_turns_endpoint_serves_a_hosts_run_the_guards_alone(tmp_path, claude_root):
    # The real check, against this turns' own endpoint.
    assert claude_host.runner_guards_only() is True
    assert claude_host.guard_check(_plan(tmp_path))[0] == "--plugin-dir"


def test_the_host_adds_its_own_runner_unless_the_passthrough_loads_it(tmp_path,
                                                                      claude_root):
    from moxi_turns.claude_setup import claude_plugin_dirs

    runner, gate = claude_plugin_dirs()
    assert claude_host.guard_check(_plan(tmp_path)) == [
        "--plugin-dir", str(runner), "--plugin-dir", str(gate)]
    # A passthrough folder that holds no runner changes nothing.
    other = tmp_path / "other"
    other.mkdir()
    assert claude_host.guard_check(_plan(tmp_path, "--plugin-dir", str(other)))[0] == \
        "--plugin-dir"
    # This turns' runner, named by the passthrough itself or by its parent: none added.
    assert claude_host.guard_check(_plan(tmp_path, "--plugin-dir", str(runner))) == []


def test_another_moxi_turns_runner_cannot_start(tmp_path, claude_root):
    stray = tmp_path / "stray" / "moxi-turns"
    (stray / ".claude-plugin").mkdir(parents=True)
    (stray / ".claude-plugin" / "plugin.json").write_text('{"name": "moxi-turns"}')
    for plugin_dir in (stray, stray.parent):
        with pytest.raises(StartError, match="another moxi-turns runner"):
            claude_host.guard_check(_plan(tmp_path, "--plugin-dir", str(plugin_dir)))


def test_the_rate_limit_windows_map_to_usage_entries():
    assert claude_host.rate_limits({"unifiedWindows": {
        "seven_day": {"utilization": 0.86, "resetsAt": 1795842000},
        "five_hour": {"resetsAt": 5}, "junk": 3}}) == [
        {"kind": "seven_day", "resetsAt": 1795842000, "percentUsed": 86.0},
        {"kind": "five_hour", "resetsAt": 5}]
    assert claude_host.rate_limits(None) == []


@pytest.mark.parametrize("info, refused", [
    ({"status": "allowed", "rateLimitType": "seven_day", "overageStatus": "rejected"},
     None),
    ({"status": "allowed_warning", "rateLimitType": "five_hour"}, None),
    ({"status": "rejected", "rateLimitType": "five_hour"}, "rate limit rejected (five_hour)"),
    ({"status": "rejected"}, "rate limit rejected"),
    ({"rateLimitType": "five_hour"}, None),
    (None, None),
])
def test_only_a_rate_limit_event_that_refuses_names_a_limit(info, refused):
    assert claude_host.refused_limit(info) == refused


def test_a_result_error_names_the_refused_limit_the_status_and_the_text():
    line = {"type": "result", "subtype": "success", "is_error": True,
            "api_error_status": 429, "result": "API Error: Request rejected (429)"}
    assert claude_host.result_error(line, "rate limit rejected (five_hour)") == (
        "rate limit rejected (five_hour): API status 429: API Error: Request rejected (429)")
    assert claude_host.result_error({"subtype": "error_max_turns", "is_error": True,
                                     "errors": []}) == "error_max_turns"
    assert claude_host.result_error({"subtype": "error_during_execution",
                                     "errors": ["boom", ""]}) == "boom"


# -- the runs ------------------------------------------------------------------------------

class Hosted:
    """A host's harness and endpoint in this process, its runs against the stub."""

    def __init__(self, records: Path, work: Path, harness: ClaudeHostHarness,
                 endpoint: Endpoint, events: list, fatal: list):
        self.records = records
        self.work = work
        self.harness = harness
        self.endpoint = endpoint
        self.events = events
        self.fatal = fatal

    def deliver(self, text: str, **kwargs):
        return self.endpoint.deliver(text, **kwargs)

    def ended(self, handed, timeout: float = WAIT_S):
        value = self.endpoint.wait(handed.id, "ended", timeout)
        assert value is not None, f"delivery {handed.id} did not end"
        return value

    def lines(self, name: str) -> list[dict]:
        path = self.records / name
        if not path.exists():
            return []
        return [json.loads(line) for line in path.read_text().splitlines() if line]

    def hooks(self, event: str | None = None) -> list[dict]:
        return [h for h in self.lines("hooks.jsonl") if event is None or h["event"] == event]

    def runs(self) -> list[dict]:
        return self.lines("runs.jsonl")

    def written(self) -> list[dict]:
        return self.lines("stdin.jsonl")

    def named(self, name: str) -> list:
        return [e for e in list(self.events) if e.event == name]

    def run_ended(self, number: int = 1, timeout: float = WAIT_S) -> bool:
        def done():
            run = self.harness._ending
            return (self.harness._run is None and run is not None
                    and run.number >= number and run.exited.is_set())
        return bool(_until(done, timeout))


def _registry(events: list, *, after_tool: bool = False, stop: bool = False,
              io_tools=()):
    left_out = {name for name, on in ((listeners.AFTER_TOOL, after_tool), ("stop", stop))
                if not on}

    def answer(event):
        events.append(event)
        if event.event in listeners.CONTEXT_EVENTS:
            return f"context at {event.event}"
        if event.event == listeners.AFTER_TOOL:
            return "after the call"
        return None

    rows = [listeners.Listener("rec", frozenset(e for e in listeners.EVENTS
                                                if e not in left_out),
                               "rec.module:answer", tools=frozenset(io_tools),
                               _fn=answer)]
    return listeners.Registry(tuple(rows), order=("rec",))


@pytest.fixture
def host(short_runtime, tmp_path, monkeypatch):
    """`host(*passthrough, after_tool=False, stop=False, hold_s=…)` starts a hosted session."""
    from moxi.paths import script

    records = tmp_path / "records"
    records.mkdir()
    work = tmp_path / "work"
    work.mkdir()
    bin_dir = tmp_path / "bin"
    fake_claude_stream.install(bin_dir)
    monkeypatch.setenv("PATH", f"{bin_dir}{os.pathsep}{os.environ['PATH']}")
    monkeypatch.setenv("FAKE_STREAM_DIR", str(records))
    monkeypatch.setenv("FAKE_CLAUDE_VERSION", "2.1.332")
    made = []

    def start(*rest, after_tool=False, stop=False, hold_s=claude_host.HOLD_S, session_id=SID,
              env=None, io_tools=(), **kwargs):
        for name, value in (env or {}).items():
            monkeypatch.setenv(name, value)
        plan = parse(["--cwd", str(work), "--session-id", session_id, "--", *rest])
        events: list = []
        fatal: list = []
        harness = ClaudeHostHarness(plan, ping=script("moxi-turns-ping"), hold_s=hold_s,
                                    tick_s=0.1, out=open(os.devnull, "wb"),
                                    on_fatal=fatal.append, **kwargs)
        endpoint = Endpoint(harness, registry=_registry(events, after_tool=after_tool,
                                                             stop=stop, io_tools=io_tools),
                            session_id=session_id, env=harness.env).open()
        harness.start()
        hosted = Hosted(records, work, harness, endpoint, events, fatal)
        made.append(hosted)
        return hosted

    before = set(threading.enumerate())
    yield start
    for hosted in made:
        end_endpoint(hosted.endpoint)
        run = hosted.harness._ending
        if run is not None and run.proc is not None:
            with contextlib.suppress(subprocess.TimeoutExpired):
                run.proc.wait(timeout=WAIT_S)
    children = records_children(tmp_path / "records")
    for pid in children:
        if not _gone(pid):
            os.kill(pid, signal.SIGKILL)
    join_run_threads(before)


#: The names of the harness threads a host test's clean-up waits for: a run's reader,
#: which removes the run's stdin FIFO once the run's process has exited, and the carry
#: thread, which can start the next run and its reader.
RUN_THREADS = ("turns-claude-run-", "turns-claude-carry")


def join_run_threads(before: set[threading.Thread], timeout: float = WAIT_S) -> None:
    """Wait until every run reader and carry thread not in `before` has ended, failing
    the test with the name of one still alive after `timeout` seconds. The process's
    exit or the run's `exited` flag comes before the reader's last removal, so neither
    is enough: a thread left running acts inside the next test's fence. It looks again
    after each join, as a carry thread can start a reader as it ends; and it holds the
    threads themselves, since every host's first reader has the same name."""
    deadline = time.monotonic() + timeout
    while True:
        left = [thread for thread in threading.enumerate()
                if thread not in before and thread.name.startswith(RUN_THREADS)]
        if not left:
            return
        for thread in left:
            thread.join(max(0.0, deadline - time.monotonic()))
            if thread.is_alive():
                pytest.fail(f"{thread.name} was still running {timeout:.0f}s after the "
                            f"test ended", pytrace=False)


def records_children(records: Path) -> list[int]:
    path = records / "children.json"
    if not path.exists():
        return []
    data = json.loads(path.read_text())
    return [data["child"], data["grandchild"]]


@needs_endpoint
def test_a_new_session_runs_its_first_turn_with_the_text_on_stdin(host):
    hosted = host("--model", "opus")
    text = "--looks-like-a-flag but is the turn's text"
    handed = hosted.deliver(text)
    ended = hosted.ended(handed)
    assert isinstance(ended, Ended) and ended.outcome == "answer"
    run = hosted.runs()[0]
    argv = run["argv"]
    assert argv[:7] == ["-p", "--input-format", "stream-json", "--output-format",
                        "stream-json", "--verbose", "--replay-user-messages"]
    assert argv[7:9] == ["--session-id", SID]
    assert argv[argv.index("--settings") + 1] == str(hosted.harness.settings_path)
    assert argv[-2:] == ["--model", "opus"]
    assert text not in argv and run["cwd"] == str(hosted.work.resolve())
    # The run names its host, its parent, so the runner's endpoint serves the guards alone.
    assert run["host"] == str(os.getpid()) and run["ppid"] == os.getpid()
    message = hosted.written()[0]
    assert message["message"] == {"role": "user", "content": text}
    assert message["priority"] == "later" and message["session_id"] == ""
    assert message["parent_tool_use_id"] is None and uuid.UUID(message["uuid"])


@pytest.mark.parametrize("text,written", [
    ("a plain note", "a plain note"),
    ("see /home/you/log, a@b.co and @types/node", "see /home/you/log, a@b.co and @types/node"),
    ("@decorator and a path with no mark: /home/you/x", "@decorator and a path with no mark: /home/you/x"),
    ("/some words", "Message from page:\n\n/some words"),
    ("  /some words", "Message from page:\n\n  /some words"),
    ("\ufeff/some words", "Message from page:\n\n\ufeff/some words"),
    ("\n\t/some words", "Message from page:\n\n\n\t/some words"),
    ("/home/you/log is the log", "Message from page:\n\n/home/you/log is the log"),
])
def test_the_text_the_host_writes(text, written):
    harness = ClaudeHostHarness.__new__(ClaudeHostHarness)
    msg = claude_host._Msg("u1", "d1", "deliver", text, by="page")
    message = harness._message(msg, "later")
    assert message["text_not_typed"] is True
    assert message["message"] == {"role": "user", "content": written}


def test_a_sender_name_for_the_first_line_is_cleaned_and_cut():
    harness = ClaudeHostHarness.__new__(ClaudeHostHarness)
    by = "a\nb\rc\x01d\x85e\x9bf\u2028g\u2029h" + "x" * 80
    msg = claude_host._Msg("u1", "d1", "deliver", "/words", by=by)
    content = harness._message(msg, "later")["message"]["content"]
    assert content == f"Message from {'abcdefgh' + 'x' * 56}:\n\n/words"
    plain = claude_host._Msg("u2", "d2", "deliver", "/words")
    assert harness._message(plain, "later")["message"]["content"] == \
        "Message:\n\n/words"


def _field_harness(tmp_path, monkeypatch, rows, *, version="2.1.999"):
    harness = ClaudeHostHarness.__new__(ClaudeHostHarness)
    harness.session_id = SID
    harness.env = dict(os.environ)
    harness.trouble = None
    harness._field_done = False
    harness._field_version = version
    transcript = tmp_path / "transcript.jsonl"
    transcript.write_text("".join(json.dumps(row) + "\n" for row in rows),
                          encoding="utf-8")
    written = []
    monkeypatch.setattr("moxi_turns.claude_endpoint.find_record",
                        lambda session_id, env=None: [transcript])
    monkeypatch.setattr(claude_host, "_write_field_record",
                        lambda v, *, marked, env: written.append((v, marked)))
    turn = claude_host._Turn("r1t1", "d1")
    turn.uuids = {"u1"}
    return harness, turn, written


def test_the_transcript_mark_reads_each_case(tmp_path):
    marked = tmp_path / "marked.jsonl"
    marked.write_text(json.dumps({"uuid": "u1", "textNotTyped": True}) + "\n")
    plain = tmp_path / "plain.jsonl"
    plain.write_text(json.dumps({"uuid": "u1"}) + "\n")
    empty = tmp_path / "empty.jsonl"
    empty.write_text(json.dumps({"uuid": "other"}) + "\n")
    assert claude_host.transcript_mark([marked], {"u1"}) == "marked"
    assert claude_host.transcript_mark([plain], {"u1"}) == "unmarked"
    assert claude_host.transcript_mark([empty], {"u1"}) == "none"
    assert claude_host.transcript_mark([tmp_path], {"u1"}) == "unreadable"


def test_a_marked_row_is_recorded_without_a_warning(tmp_path, monkeypatch, caplog):
    harness, turn, written = _field_harness(
        tmp_path, monkeypatch, [{"uuid": "u1", "textNotTyped": True}])
    with caplog.at_level(logging.WARNING, logger="moxi.turns.claude.host"):
        harness._check_field(turn)
    assert written == [("2.1.999", True)]
    assert harness.trouble is None
    assert not caplog.records


def test_an_unmarked_row_warns_once(tmp_path, monkeypatch, caplog):
    harness, turn, written = _field_harness(tmp_path, monkeypatch, [{"uuid": "u1"}])
    with caplog.at_level(logging.WARNING, logger="moxi.turns.claude.host"):
        harness._check_field(turn)
        harness._check_field(turn)
    assert written == [("2.1.999", False)]
    assert harness.trouble is not None and "2.1.999" in harness.trouble
    assert len(caplog.records) == 1


def test_no_row_and_an_unreadable_transcript_say_nothing(tmp_path, monkeypatch):
    harness, turn, written = _field_harness(
        tmp_path, monkeypatch, [{"uuid": "other", "textNotTyped": True}])
    harness._check_field(turn)
    assert written == [] and harness.trouble is None and not harness._field_done
    monkeypatch.setattr("moxi_turns.claude_endpoint.find_record",
                        lambda session_id, env=None: [tmp_path])
    harness._check_field(turn)
    assert written == [] and harness.trouble is None and not harness._field_done


def test_the_field_record_round_trips(tmp_path):
    env = {"MOXI_TURNS_STATE_HOME": str(tmp_path)}
    claude_host._write_field_record("2.1.999", marked=True, env=env)
    record = claude_host.read_field_record(env)
    assert record["version"] == "2.1.999" and record["marked"] is True
    assert claude_host.read_field_record({"MOXI_TURNS_STATE_HOME": str(tmp_path / "no")}) is None


@needs_endpoint
@pytest.mark.parametrize("marked", [True, False])
def test_a_turns_end_checks_the_transcript_and_publishes_what_it_warns(
        host, tmp_path, monkeypatch, marked):
    hosted = host()
    transcript = tmp_path / "transcript.jsonl"

    def rows_of_what_was_written(session_id, env=None):
        mark = {"textNotTyped": True} if marked else {}
        transcript.write_text("".join(
            json.dumps({"uuid": line["uuid"], **mark}) + "\n"
            for line in hosted.written() if line.get("uuid")), encoding="utf-8")
        return [transcript]

    monkeypatch.setattr("moxi_turns.claude_endpoint.find_record",
                        rows_of_what_was_written)
    hosted.ended(hosted.deliver("some words", by="page"))
    # The check follows the turn's end, so its record is waited for.
    record = _until(lambda: claude_host.read_field_record(hosted.harness.env))
    assert record and record["marked"] is marked

    def published():
        return json.loads(hosted.endpoint.hello_path.read_text(encoding="utf-8")).get("trouble")

    if marked:
        assert "trouble" not in hosted.endpoint.session() and published() is None
    else:
        line = _until(published)
        assert line and "left no mark" in line
        assert hosted.endpoint.session()["trouble"] == line


@needs_endpoint
def test_a_delivery_and_a_steer_are_each_written_as_plain_text(host):
    hosted = host()
    handed = hosted.deliver("/some words [[sleep 1.5]]", by="page")
    assert isinstance(hosted.endpoint.wait(handed.id, "started", WAIT_S), Started)
    steer = hosted.endpoint.steer("/more words", by="page")
    assert isinstance(hosted.endpoint.wait(steer.id, "started", WAIT_S), Started)
    assert hosted.ended(handed).outcome == "answer"
    assert hosted.ended(steer).outcome == "answer"
    written = [m for m in hosted.written() if m["type"] == "user"]
    assert [m["text_not_typed"] for m in written] == [True, True]
    assert [m["message"]["content"] for m in written] == [
        "Message from page:\n\n/some words [[sleep 1.5]]",
        "Message from page:\n\n/more words"]
    assert hosted.endpoint.delivery_text(handed.id) == "/some words [[sleep 1.5]]"
    assert [p.opens for p in hosted.named("prompt")] == [True, False]
    assert [p.text for p in hosted.named("prompt")] == [
        "/some words [[sleep 1.5]]", "/more words"]


@needs_endpoint
def test_load_and_ready_come_once_with_the_first_runs_source_and_its_context(host):
    hosted = host(hold_s=0.2)
    hosted.ended(hosted.deliver("one"))
    assert hosted.run_ended(1)
    hosted.ended(hosted.deliver("two"))
    assert [run["argv"][7:9] for run in hosted.runs()] == [
        ["--session-id", SID], ["--resume", SID]]
    starts = hosted.hooks("SessionStart")
    assert [h["input"]["source"] for h in starts] == ["startup", "resume"]
    assert json.loads(starts[0]["stdout"])["hookSpecificOutput"]["additionalContext"] == \
        "context at start"
    assert starts[1]["stdout"] == ""
    assert len(hosted.named("load")) == 1
    assert [e.source for e in hosted.named("ready")] == ["startup"]


@needs_endpoint
def test_a_continued_session_loads_with_resume(host):
    hosted = host("--resume", SID)
    hosted.ended(hosted.deliver("brief"))
    assert hosted.runs()[0]["argv"][7:9] == ["--resume", SID]
    assert [e.source for e in hosted.named("ready")] == ["resume"]
    assert len(hosted.named("load")) == 1


@needs_endpoint
def test_a_fork_forks_on_its_first_run_and_resumes_its_own_id_after(host):
    hosted = host("--resume", OTHER, "--fork-session", hold_s=0.2)
    hosted.ended(hosted.deliver("brief"))
    assert hosted.run_ended(1)
    hosted.ended(hosted.deliver("mail"))
    assert [run["argv"][7:9 if i else 12] for i, run in enumerate(hosted.runs())] == [
        ["--session-id", SID, "--resume", OTHER, "--fork-session"], ["--resume", SID]]


@needs_endpoint
def test_a_compaction_raises_ready_compact_with_its_context(host):
    hosted = host()
    hosted.ended(hosted.deliver("work [[compact]]"))
    assert [e.source for e in hosted.named("ready")] == ["startup", "compact"]
    compact = hosted.hooks("SessionStart")[-1]
    assert json.loads(compact["stdout"])["hookSpecificOutput"]["additionalContext"] == \
        "context at start"


@needs_endpoint
def test_a_prompt_per_main_loop_turn_and_none_for_a_subagents(host):
    hosted = host()
    handed = hosted.deliver("hello [[subprompt]]", by="comms")
    hosted.ended(handed)
    prompts = hosted.named("prompt")
    assert len(prompts) == 1
    assert prompts[0].delivery_by == "comms" and prompts[0].opens is True
    first, sub = hosted.hooks("UserPromptSubmit")
    assert json.loads(first["stdout"])["hookSpecificOutput"]["additionalContext"] == \
        "context at prompt"
    assert sub["input"]["agent_id"] == "agent-1" and sub["stdout"] == ""


@needs_endpoint
def test_after_tool_names_the_agent_and_answers_its_text(host):
    hosted = host(after_tool=True)
    settings = json.loads(hosted.harness.settings_path.read_text())
    assert sorted(settings["hooks"]) == ["PostToolUse", "SessionStart", "Stop",
                                         "UserPromptSubmit"]
    assert "--io-tool" not in settings["hooks"]["PostToolUse"][0]["hooks"][0]["command"]
    hosted.ended(hosted.deliver("[[tool Bash]] [[subtool Read]]"))
    calls = hosted.named(listeners.AFTER_TOOL)
    assert [(c.tool, c.agent_id, c.point) for c in calls] == [
        ("Bash", None, "after"), ("Read", "agent-1", "after")]
    # A row naming no tool gets no input or result, though Claude Code's hook had them.
    assert [(c.tool_input, c.tool_response) for c in calls] == [(None, None)] * 2
    assert calls[0].record_path.endswith(f"{SID}.jsonl")
    posted = hosted.hooks("PostToolUse")
    assert json.loads(posted[0]["stdout"])["hookSpecificOutput"]["additionalContext"] == \
        "after the call"


@needs_endpoint
def test_a_named_tools_input_and_response_reach_the_row_whole(host):
    hosted = host(after_tool=True, io_tools=("RemoteTrigger",))
    settings = json.loads(hosted.harness.settings_path.read_text())
    command = settings["hooks"]["PostToolUse"][0]["hooks"][0]["command"]
    assert command.endswith('"--io-tool" "RemoteTrigger"')
    hosted.ended(hosted.deliver("[[tool RemoteTrigger 150000]] [[tool Bash]]"))
    trigger, bash = hosted.named(listeners.AFTER_TOOL)
    assert (trigger.tool, trigger.tool_input, trigger.tool_io_dropped) == (
        "RemoteTrigger", {"name": "RemoteTrigger"}, None)
    assert trigger.tool_response == {"status": 200, "json": "x" * 150_000, "summary": "ok"}
    assert (bash.tool, bash.tool_input, bash.tool_response, bash.tool_io_dropped) == (
        "Bash", None, None, None)


@needs_endpoint
def test_a_named_tools_pair_past_the_cap_comes_flagged_and_is_counted(host):
    hosted = host(after_tool=True, io_tools=("RemoteTrigger",))
    hosted.ended(hosted.deliver(f"[[tool RemoteTrigger {codex_hooks.IO_MAX_BYTES}]]"))
    (trigger,) = hosted.named(listeners.AFTER_TOOL)
    assert (trigger.tool_input, trigger.tool_response, trigger.tool_io_dropped) == (
        None, None, True)
    assert hosted.endpoint.session()["after_tool_dropped"] == {"rec.module:answer": 1}
    posted = hosted.hooks("PostToolUse")
    assert json.loads(posted[0]["stdout"])["hookSpecificOutput"]["additionalContext"] == \
        "after the call"


@needs_endpoint
def test_no_post_tool_hook_without_an_after_tool_row(host):
    hosted = host()
    settings = json.loads(hosted.harness.settings_path.read_text())
    assert sorted(settings["hooks"]) == ["SessionStart", "Stop", "UserPromptSubmit"]
    for groups in settings["hooks"].values():
        command = groups[0]["hooks"][0]["command"]
        assert '"--hooks"' in command and groups[0]["hooks"][0]["timeout"] > 5


@needs_endpoint
def test_a_passthrough_settings_file_is_merged_and_left_unchanged(host, tmp_path):
    given = tmp_path / "mine.json"
    text = json.dumps({"model": "opus", "hooks": {"Stop": [
        {"hooks": [{"type": "command", "command": "true"}]}]}})
    given.write_text(text)
    hosted = host("--settings", str(given))
    hosted.ended(hosted.deliver("one"))
    settings = json.loads(hosted.harness.settings_path.read_text())
    assert settings["model"] == "opus"
    assert settings["hooks"]["Stop"][0]["hooks"][0]["command"] == "true"
    assert '"Stop"' in settings["hooks"]["Stop"][1]["hooks"][0]["command"]
    assert given.read_text() == text
    assert hosted.runs()[0]["argv"].count("--settings") == 1


@needs_endpoint
def test_a_stop_block_keeps_the_same_run_and_turn(host):
    hosted = host()
    from moxi_turns.client import Session

    session = Session(hosted.endpoint.address, hosted.endpoint.session(),
                      endpoint_dir=hosted.endpoint.dir)
    asked = []

    def handler(facts):
        asked.append(facts)
        return "reply first" if len(asked) == 1 else None

    hold = session.handle_stops(handler)
    try:
        ended = hosted.ended(hosted.deliver("one"))
    finally:
        hold.close()
        session.close()
    assert ended.outcome == "answer"
    stops = hosted.hooks("Stop")
    assert [s["input"]["stop_hook_active"] for s in stops] == [False, True]
    assert json.loads(stops[0]["stdout"])["decision"] == "block"
    assert len(hosted.runs()) == 1 and len(hosted.named("turn")) == 1


@needs_endpoint
def test_a_stop_listener_holds_the_first_stop_once_in_the_same_run(host):
    hosted = host(stop=True)
    ended = hosted.ended(hosted.deliver("one"))
    assert ended.outcome == "answer"
    stops = hosted.hooks("Stop")
    assert [s["input"]["stop_hook_active"] for s in stops] == [False, True]
    held = json.loads(stops[0]["stdout"])
    assert held["decision"] == "block" and held["reason"] == "context at stop"
    assert stops[1]["stdout"] == ""
    assert len(hosted.named("stop")) == 2
    assert len(hosted.runs()) == 1 and len(hosted.named("turn")) == 1


@needs_endpoint
def test_turn_outcomes_by_result_by_stop_and_by_a_run_that_dies(host):
    hosted = host(hold_s=0.2)
    assert hosted.ended(hosted.deliver("[[error]]")).outcome == "error"
    # No result: the Stop ends the turn as an answer once the wait passes.
    started = time.monotonic()
    assert hosted.ended(hosted.deliver("[[noresult]]")).outcome == "answer"
    assert time.monotonic() - started >= claude_host.RESULT_WAIT_S
    # A run that exits mid-turn, with no Stop and no result.
    assert hosted.ended(hosted.deliver("[[exit 3]]")).outcome == "error"
    assert [e.outcome for e in hosted.named("turn")] == ["error", "answer", "error"]


@needs_endpoint
def test_a_late_result_is_matched_to_its_ended_turn(host, caplog):
    hosted = host()
    caplog.set_level("INFO", logger="moxi.turns.claude.host")
    # A subagent holds the run, so the result comes to a run still alive.
    handed = hosted.deliver("[[bg subagent a1 0]] [[resultlate 3]]")
    assert hosted.ended(handed).outcome == "answer"
    assert _until(lambda: "came after its end" in caplog.text, 10)
    assert hosted.ended(hosted.deliver("two")).outcome == "answer"
    assert len(hosted.named("turn")) == 2 and len(hosted.runs()) == 1


@needs_endpoint
def test_a_stopped_host_aborts_the_turn_in_flight(host):
    hosted = host()
    handed = hosted.deliver("[[hang]]")
    assert isinstance(hosted.endpoint.wait(handed.id, "started", WAIT_S), Started)
    hosted.harness.end_run("the test ends it", aborted=True)
    assert hosted.ended(handed).outcome == "aborted"
    assert hosted.run_ended(1)


@needs_endpoint
def test_the_usage_event_carries_the_mapped_windows_and_the_results_usage(host):
    hosted = host(hold_s=0.2)
    hosted.ended(hosted.deliver("one"))
    assert hosted.run_ended(1)
    usage = _until(lambda: hosted.named("usage"), 10)
    assert usage[0].usage["rateLimits"] == [
        {"kind": "seven_day", "resetsAt": 1795842000, "percentUsed": 50.0}]
    assert usage[0].usage["usage"] == {"input_tokens": 10, "output_tokens": 5}
    assert usage[0].usage["modelUsage"] == {"claude-stub": {"inputTokens": 10}}


@needs_endpoint
def test_the_host_is_found_by_its_own_pid(host):
    from moxi_turns import client

    hosted = host()
    found = client.find(pid=os.getpid())
    try:
        assert found is not None and found.harness == "claude"
        assert found.session_id == SID
    finally:
        if found is not None:
            found.close()


@needs_endpoint
def test_a_run_whose_hooks_are_off_ends_and_the_host_fails(host):
    hosted = host(env={"FAKE_STREAM_NO_HOOKS": "1"})
    ended = hosted.ended(hosted.deliver("one"))
    assert isinstance(ended, Ended) and ended.outcome == "error"
    assert _until(lambda: hosted.fatal) == [claude_host.HOOKS_OFF_LINE]
    assert hosted.harness.fatal == claude_host.HOOKS_OFF_LINE
    assert hosted.run_ended(1)
    # Nothing more runs: a later delivery is refused.
    assert isinstance(hosted.ended(hosted.deliver("two")), Refused)
    assert len(hosted.runs()) == 1


@needs_endpoint
def test_a_claude_code_that_reports_no_lifecycle_fails_the_host(host):
    hosted = host(env={"FAKE_STREAM_NO_LIFECYCLE": "1"})
    assert hosted.ended(hosted.deliver("one")).outcome == "error"
    assert _until(lambda: hosted.fatal) == [claude_host.NO_LIFECYCLE_LINE]
    assert hosted.run_ended(1)


# -- one live run takes the mail -----------------------------------------------------------

@needs_endpoint
def test_mail_after_the_answer_goes_into_the_run_a_subagent_holds(host):
    hosted = host()
    first = hosted.ended(hosted.deliver("[[bg subagent a1 0]]"))
    assert first.outcome == "answer"
    agents = hosted.harness.agents()
    assert [(a.id, a.kind) for a in agents.entries] == [("a1", "subagent")]
    assert agents.complete
    mail = hosted.ended(hosted.deliver("mail-one", only_if_idle=True))
    assert mail.outcome == "answer"
    assert len(hosted.runs()) == 1
    assert [m["priority"] for m in hosted.written() if m["type"] == "user"] == [
        "later", "later"]


@needs_endpoint
def test_a_report_turn_is_raised_with_no_delivery_and_the_run_ends_when_the_list_empties(
        host):
    hosted = host()
    hosted.ended(hosted.deliver("[[bg subagent a1 1.5]]"))
    turns = _until(lambda: len(hosted.named("turn")) >= 2 and hosted.named("turn"))
    assert [t.outcome for t in turns] == ["answer", "answer"]
    report = [p for p in hosted.named("prompt") if p.text.startswith("<task-notification")]
    assert report and report[0].delivery_by is None
    assert hosted.run_ended(1)


@needs_endpoint
def test_shells_are_stopped_at_the_turns_end_and_a_monitor_holds_the_run(host):
    hosted = host()
    hosted.ended(hosted.deliver("[[bg shell b1 0]] [[bg monitor m1 0]]"))
    stops = _until(lambda: [m for m in hosted.written()
                            if m.get("type") == "control_request"])
    assert stops[0]["request"] == {"subtype": "stop_task", "task_id": "b1"}
    # Claude Code answers the stopped shell with a turn of its own; the monitor holds.
    assert _until(lambda: len(hosted.named("turn")) >= 2)
    time.sleep(0.5)
    assert hosted.harness._run is not None and hosted.harness._run.is_live
    assert [a.id for a in hosted.harness.agents().entries] == ["m1"]


@needs_endpoint
@pytest.mark.parametrize("stop_notice", ["turn", "join"])
def test_a_stopped_shells_notice_turns_or_joins_the_later_mail(host, stop_notice):
    hosted = host(env={"FAKE_STREAM_STOP_NOTICE": stop_notice})
    hosted.ended(hosted.deliver("[[bg shell b1 0]] [[bg monitor m1 0]]"))
    stops = _until(lambda: [m for m in hosted.written()
                            if m.get("type") == "control_request"])
    assert stops[0]["request"] == {"subtype": "stop_task", "task_id": "b1"}
    if stop_notice == "turn":
        # Linux: Claude Code answers the stopped shell with a turn of its own.
        assert _until(lambda: len(hosted.named("turn")) >= 2)
    else:
        # macOS: no turn for the stop, and nothing waits for a stop-answer turn.
        time.sleep(0.5)
        assert len(hosted.named("turn")) == 1
        assert hosted.harness._report_by is None
    mail = hosted.deliver("later")
    assert hosted.ended(mail).outcome == "answer"
    prompts = hosted.hooks("UserPromptSubmit")
    texts = [p["input"]["prompt"] for p in prompts]
    if stop_notice == "turn":
        assert len(hosted.named("turn")) == 3
        assert texts[1].startswith("<task-notification>")
    else:
        # The notice rides into the mail's turn, ahead of the mail, on the same
        # prompt id; the mail's result ties to the mail alone, so it ends as an
        # answer and no turn event is raised for the notice.
        assert len(hosted.named("turn")) == 2
        assert texts[1].startswith("<task-notification>")
        assert "b1" in texts[1] and texts[2] == "later"
        assert prompts[1]["input"]["prompt_id"] == prompts[2]["input"]["prompt_id"]
    # The monitor, not a stop-answer turn, is what still holds the run.
    assert hosted.harness._run is not None and hosted.harness._run.is_live
    assert [a.id for a in hosted.harness.agents().entries] == ["m1"]
    assert len(hosted.runs()) == 1


@needs_endpoint
def test_the_run_ends_an_hour_after_its_last_turn_whatever_it_holds(host):
    hosted = host(hold_s=1.0)
    hosted.ended(hosted.deliver("[[bg subagent a1 0]]"))
    assert hosted.harness._run is not None
    assert hosted.run_ended(1, timeout=10)
    assert hosted.harness.agents().entries == ()


@needs_endpoint
def test_a_steer_joins_the_open_turn_and_its_result_names_both(host):
    hosted = host()
    handed = hosted.deliver("[[sleep 1.5]]")
    assert isinstance(hosted.endpoint.wait(handed.id, "started", WAIT_S), Started)
    steer = hosted.endpoint.steer("also this")
    assert isinstance(hosted.endpoint.wait(steer.id, "started", WAIT_S), Started)
    ended = hosted.ended(handed)
    assert ended.outcome == "answer"
    assert hosted.ended(steer).outcome == "answer"
    written = [m for m in hosted.written() if m["type"] == "user"]
    assert [m["priority"] for m in written] == ["later", "next"]
    assert len(hosted.named("turn")) == 1
    prompts = hosted.named("prompt")
    assert [p.opens for p in prompts] == [True, False]


@needs_endpoint
def test_a_steer_its_turn_never_took_in_opens_a_turn_of_its_own(host):
    hosted = host()
    handed = hosted.deliver("[[tail 2]]")
    assert isinstance(hosted.endpoint.wait(handed.id, "started", WAIT_S), Started)
    time.sleep(0.5)
    steer = hosted.endpoint.steer("too late")
    assert hosted.ended(handed).outcome == "answer"
    assert hosted.ended(steer).outcome == "answer"
    assert len(hosted.named("turn")) == 2
    # The held steer was written once: its turn took the text Claude Code held.
    assert len([m for m in hosted.written() if m["type"] == "user"]) == 2


@needs_endpoint
def test_an_only_if_idle_delivery_a_report_turn_overtakes_is_withdrawn(host, monkeypatch):
    hosted = host()
    hosted.ended(hosted.deliver("[[bg subagent a1 1]]"))
    # The report is due: write the only-if-idle mail just as the report turn opens.
    real = hosted.harness._on_init
    seen = threading.Event()

    def on_init(run):
        real(run)
        seen.set()

    monkeypatch.setattr(hosted.harness, "_on_init", on_init)
    assert seen.wait(WAIT_S)
    handed = hosted.deliver("only if idle", only_if_idle=True)
    value = hosted.ended(handed)
    assert isinstance(value, (Refused, Ended))


@needs_endpoint
def test_a_delivery_a_run_ended_before_taking_in_goes_to_the_next_run(host):
    hosted = host(hold_s=0.2)
    hosted.ended(hosted.deliver("[[bg subagent a1 0]]"))
    run = hosted.harness._run
    # The run exits on its own while the next delivery waits in its queue.
    handed = hosted.deliver("[[sleep 0]]")
    os.kill(run.proc.pid, signal.SIGKILL)
    ended = hosted.ended(handed)
    assert isinstance(ended, Ended)
    resumed = [r["argv"][7:9] for r in hosted.runs()]
    assert resumed[0] == ["--session-id", SID]
    if len(resumed) > 1:
        assert resumed[1] == ["--resume", SID]


@needs_endpoint
def test_a_child_in_a_session_of_its_own_ends_with_the_run(host):
    hosted = host()
    hosted.ended(hosted.deliver("[[child]] [[sleep 0.5]]"))
    pids = _until(lambda: records_children(hosted.records))
    assert all(not _gone(pid) for pid in pids)
    hosted.harness.end_run("the test ends it")
    assert _until(lambda: all(_gone(pid) for pid in pids), 15)


# -- the stream, line by line (every system) -------------------------------------------------

class _Calls:
    """An endpoint that records what the harness tells it."""

    def __init__(self):
        self.calls: list[tuple] = []
        #: Each call's keyword arguments, in the order of `calls`.
        self.keywords: list[dict] = []

    def is_waiting(self, delivery_id):
        return True

    def entering(self, delivery_id):
        return None

    def __getattr__(self, name):
        def record(*args, **kwargs):
            self.calls.append((name, *args))
            self.keywords.append(kwargs)
        return record

    def named(self, name):
        return [call[1:] for call in self.calls if call[0] == name]


class _Proc:
    pid = 1

    def poll(self):
        return None


class _Clock:
    def __init__(self):
        self.now = 1000.0

    def __call__(self):
        return self.now


@pytest.fixture
def stream(tmp_path):
    """A harness with one fake live run, its stream fed by hand: `(harness, run, ep,
    written, clock)`."""
    clock = _Clock()
    harness = ClaudeHostHarness(_plan(tmp_path), clock=clock, hold_s=3600.0)
    ep = _Calls()
    harness.endpoint = ep
    run = claude_host._Run(1)
    run.proc = _Proc()
    # A run under way: its SessionStart called and a lifecycle line seen.
    run.session_started = True
    run.lifecycle_seen = True
    written: list[dict] = []
    run.write = written.append
    harness._run = run
    return harness, run, ep, written, clock


def _write(harness, run, delivery_id, *, kind="deliver", only_if_idle=False):
    msg = claude_host._Msg(str(uuid.uuid4()), delivery_id, kind, f"text of {delivery_id}",
                           only_if_idle=only_if_idle, run=run)
    harness._msgs[msg.uuid] = msg
    return msg


def _life(msg, state="started"):
    return {"type": "command_lifecycle", "command_uuid": msg.uuid, "state": state}


INIT = {"type": "system", "subtype": "init"}


def _result(*msgs, ok=True):
    line = {"type": "result", "subtype": "success" if ok else "error_during_execution",
            "is_error": not ok, "result": "done"}
    if msgs:
        line["user_message_uuids"] = [m.uuid for m in msgs]
    else:
        line["origin"] = {"kind": "task-notification"}
    return line


def test_a_turn_is_tied_to_the_delivery_whose_start_came_before_its_init(stream):
    harness, run, ep, written, clock = stream
    msg = _write(harness, run, "d1")
    for line in (_life(msg, "queued"), _life(msg), INIT, _result(msg)):
        harness._on_line(run, line)
    assert ep.named("turn_started") == [("r1t1", "d1")]
    assert ep.calls[-1][0] == "turn_ended" or ep.named("turn_ended")
    assert ep.named("turn_ended")[0][:2] == ("r1t1", "answer")


def test_a_turn_with_no_start_before_its_init_is_claude_codes_own(stream):
    harness, run, ep, written, clock = stream
    harness._tasks = {"a1": "subagent"}
    for line in (INIT, _result()):
        harness._on_line(run, line)
    assert ep.named("turn_started") == [("r1t1", None)]
    assert ep.named("turn_ended")[0][:2] == ("r1t1", "answer")


def test_a_result_names_its_turn_by_uuid_not_by_order(stream):
    harness, run, ep, written, clock = stream
    harness._tasks = {"a1": "subagent"}
    mail = _write(harness, run, "mail")
    # Claude Code's own report turn opens, the mail waits behind it (written later).
    harness._on_line(run, INIT)
    harness._on_line(run, _life(mail))
    # The mail's start ends the report turn whose result has not come; the mail opens
    # the next one.
    harness._on_line(run, INIT)
    harness._on_line(run, _result())                  # the report's, late
    assert [c[1:3] for c in ep.calls if c[0] == "turn_ended"] == [("r1t1", "answer")]
    harness._on_line(run, _result(mail, ok=False))
    assert ep.named("turn_started") == [("r1t1", None), ("r1t2", "mail")]
    assert [c[1:3] for c in ep.calls if c[0] == "turn_ended"] == [
        ("r1t1", "answer"), ("r1t2", "error")]


def test_a_report_joining_a_mail_turn_adds_no_turn(stream):
    harness, run, ep, written, clock = stream
    harness._tasks = {"a1": "subagent"}
    mail = _write(harness, run, "mail")
    harness._on_line(run, _life(mail))
    harness._on_line(run, INIT)
    harness._on_line(run, {"type": "system", "subtype": "background_tasks_changed",
                           "tasks": []})
    harness._on_line(run, _result(mail))
    assert ep.named("turn_started") == [("r1t1", "mail")]
    assert len(ep.named("turn_ended")) == 1
    # The report joined the open turn: nothing more is owed, and the run ends.
    assert harness._report_by is None and harness._run is None


def test_a_subagent_that_drops_from_the_list_holds_the_run_for_its_report(stream):
    harness, run, ep, written, clock = stream
    harness._tasks = {"a1": "subagent"}
    harness._on_line(run, {"type": "system", "subtype": "background_tasks_changed",
                           "tasks": []})
    assert harness._run is run and harness._report_by == clock.now + \
        claude_host.REPORT_WAIT_S
    harness._on_line(run, INIT)
    assert harness._report_by is None
    harness._on_line(run, _result())
    assert harness._run is None and run.ended_by_host


def test_an_only_if_idle_delivery_a_turn_overtakes_is_withdrawn(stream):
    harness, run, ep, written, clock = stream
    harness._tasks = {"a1": "subagent"}
    msg = _write(harness, run, "idle-only", only_if_idle=True)
    harness._on_line(run, INIT)                  # a report turn opens first
    assert written == [{"type": "control_request", "request_id": "host-1", "request": {
        "subtype": "cancel_async_message", "message_uuid": msg.uuid}}]
    harness._on_line(run, {"type": "control_response", "response": {
        "subtype": "success", "request_id": "host-1",
        "response": {"cancelled": True, "message_uuid": msg.uuid}}})
    assert ep.named("on_refused") == [("idle-only", "busy-turn")]
    assert msg.uuid not in harness._msgs


def test_an_only_if_idle_delivery_withdrawn_too_late_runs_as_written(stream):
    harness, run, ep, written, clock = stream
    harness._tasks = {"a1": "subagent"}
    msg = _write(harness, run, "idle-only", only_if_idle=True)
    harness._on_line(run, INIT)
    harness._on_line(run, {"type": "control_response", "response": {
        "subtype": "success", "request_id": "host-1",
        "response": {"cancelled": False, "message_uuid": msg.uuid}}})
    assert ep.named("on_refused") == []
    harness._on_line(run, _result())
    harness._on_line(run, _life(msg))
    harness._on_line(run, INIT)
    assert ep.named("turn_started")[-1] == ("r1t2", "idle-only")


def test_a_steer_that_starts_in_its_turn_is_confirmed(stream):
    harness, run, ep, written, clock = stream
    mail = _write(harness, run, "mail")
    harness._on_line(run, _life(mail))
    harness._on_line(run, INIT)
    harness.append(claude_host.Delivery("s1", "steer text", "steer"))
    steer = next(m for m in harness._msgs.values() if m.delivery_id == "s1")
    assert written[-1]["priority"] == "next" and written[-1]["uuid"] == steer.uuid
    harness._on_line(run, _life(steer))
    assert ep.named("on_steered") == [("s1",)]
    harness._on_line(run, _result(mail, steer))
    assert len(ep.named("turn_ended")) == 1 and ep.named("on_steer_held") == []


def test_a_steer_its_turn_ended_without_is_held_and_ties_the_next_turn(stream):
    harness, run, ep, written, clock = stream
    harness._tasks = {"a1": "subagent"}
    mail = _write(harness, run, "mail")
    harness._on_line(run, _life(mail))
    harness._on_line(run, INIT)
    harness.append(claude_host.Delivery("s1", "late steer", "steer"))
    steer = next(m for m in harness._msgs.values() if m.delivery_id == "s1")
    harness._on_line(run, _result(mail))
    assert ep.named("on_steer_held") == [("s1",)]
    # The endpoint hands the held steer to submit: nothing more is written.
    count = len(written)
    harness.submit(claude_host.Delivery("s1", "late steer", "steer"))
    assert len(written) == count
    harness._on_line(run, _life(steer))
    harness._on_line(run, INIT)
    assert ep.named("turn_started")[-1] == ("r1t2", "s1")


def test_a_held_steer_and_a_delivery_keep_the_run_until_each_starts(stream):
    harness, run, ep, written, clock = stream
    mail = _write(harness, run, "mail")
    harness._on_line(run, _life(mail))
    harness._on_line(run, INIT)
    harness.append(claude_host.Delivery("s1", "late steer", "steer"))
    steer = next(m for m in harness._msgs.values() if m.delivery_id == "s1")

    # The observed order: the result comes before the held steer's `started`. Ending
    # the run in this gap would lose the steer by ending the watch lifeline.
    harness._on_line(run, _result(mail))
    assert ep.named("on_steer_held") == [("s1",)]
    assert harness._run is run and not run.ended_by_host
    harness.submit(claude_host.Delivery("s1", "late steer", "steer"))
    count = len(written)

    # A delivery may arrive in the gap too. It waits behind the held steer and neither
    # message is merged with or lost to the other.
    harness.submit(claude_host.Delivery("d2", "mail after the steer", "deliver"))
    delivery = next(m for m in harness._msgs.values() if m.delivery_id == "d2")
    assert len(written) == count + 1
    harness._on_line(run, _life(steer))
    harness._on_line(run, INIT)
    harness._on_line(run, _result(steer))
    assert harness._run is run and not run.ended_by_host
    harness._on_line(run, _life(delivery))
    harness._on_line(run, INIT)
    harness._on_line(run, _result(delivery))
    assert ep.named("turn_started")[-2:] == [("r1t2", "s1"), ("r1t3", "d2")]
    assert ep.named("lost") == []


def test_a_held_steer_another_turn_takes_in_needs_no_turn_of_its_own(stream):
    harness, run, ep, written, clock = stream
    harness._tasks = {"a1": "subagent"}
    mail = _write(harness, run, "mail")
    harness._on_line(run, _life(mail))
    harness._on_line(run, INIT)
    harness.append(claude_host.Delivery("s1", "late steer", "steer"))
    steer = next(m for m in harness._msgs.values() if m.delivery_id == "s1")
    harness._on_line(run, _result(mail))
    harness._on_line(run, INIT)                  # a report turn
    harness._on_line(run, _life(steer))          # takes the held steer in
    assert ep.named("on_steer_carried") == [("s1",)]


def test_shells_are_stopped_at_each_turns_end(stream):
    harness, run, ep, written, clock = stream
    mail = _write(harness, run, "mail")
    harness._on_line(run, _life(mail))
    harness._on_line(run, INIT)
    harness.stop_facts({"tasks": [{"id": "b1", "type": "shell"},
                                  {"id": "m1", "type": "monitor"}]})
    harness._on_line(run, _result(mail))
    assert written[-1]["request"] == {"subtype": "stop_task", "task_id": "b1"}
    # The monitor holds the run.
    assert harness._run is run and not run.ended_by_host


def test_the_run_ends_an_hour_after_the_last_turn_whatever_it_holds(stream):
    harness, run, ep, written, clock = stream
    harness._tasks = {"a1": "subagent"}
    harness._last_end = clock.now
    assert harness._holds(run) == "background work runs"
    clock.now += 3599
    assert harness._holds(run) is not None
    clock.now += 1
    assert harness._holds(run) is None


def test_every_self_started_monitor_turn_resets_the_hour(stream):
    harness, run, ep, written, clock = stream
    harness._tasks = {"m1": "monitor"}
    first_end = harness._last_end

    # A monitor may expire and be re-armed every 30 minutes. Each report is a real turn,
    # even though no delivery opened it, so each turn resets the one-hour idle bound.
    for _ in range(3):
        clock.now += 1800
        harness._on_line(run, INIT)
        harness._on_line(run, _result())
        assert harness._last_end == clock.now
        assert harness._holds(run) == "background work runs"
    assert clock.now - first_end > harness.hold_s

    clock.now += harness.hold_s - 1
    assert harness._holds(run) == "background work runs"
    clock.now += 1
    assert harness._holds(run) is None


@pytest.mark.parametrize("kind", ["deliver", "steer"])
def test_the_hour_does_not_cut_off_a_message_written_and_not_yet_started(stream, kind):
    harness, run, ep, written, clock = stream
    msg = _write(harness, run, "mail", kind=kind)
    if kind == "steer":
        msg.turn = ""  # reported held at the result before
    harness._tasks = {"m1": "monitor"}
    clock.now += harness.hold_s + 1
    harness._tick_once()
    assert harness._run is run and not run.ended_by_host
    # Its start came and its turn has not opened yet: it still waits.
    harness._on_line(run, _life(msg))
    harness._tick_once()
    assert harness._run is run and not run.ended_by_host

    # Its turn opens and ends as its own, not cut off.
    harness._on_line(run, INIT)
    harness._on_line(run, _result(msg))
    assert [call[1] for call in ep.named("turn_ended")] == ["answer"]
    # With nothing waiting, the hour from that turn's end ends the run.
    assert harness._run is run and not run.ended_by_host
    clock.now += harness.hold_s
    harness._tick_once()
    assert harness._run is None and run.ended_by_host


def test_a_message_waiting_in_the_queue_holds_the_run(stream):
    harness, run, ep, written, clock = stream
    _write(harness, run, "mail")
    assert harness._holds(run) == "a message waits"


def test_a_run_that_exits_before_taking_a_delivery_in_hands_it_to_the_next(stream,
                                                                          monkeypatch):
    harness, run, ep, written, clock = stream
    msg = _write(harness, run, "mail")
    msg.by = "page"
    carried = []
    monkeypatch.setattr(harness, "_write_in_a_run", carried.append)
    harness._on_exit(run, 0)
    assert _until(lambda: carried, 5)
    assert carried[0].delivery_id == "mail" and carried[0].uuid == msg.uuid
    assert carried[0].by == "page"
    assert ep.named("lost") == []


def test_a_run_that_ends_with_the_host_loses_what_it_never_took(stream):
    harness, run, ep, written, clock = stream
    _write(harness, run, "mail")
    harness._closing.set()
    harness._on_exit(run, -15)
    assert ep.named("lost") == [("mail", "gone: the run ended before it")]


def test_a_steer_a_run_ended_before_taking_in_is_held(stream, monkeypatch):
    harness, run, ep, written, clock = stream
    _write(harness, run, "s1", kind="steer")
    harness._on_exit(run, 0)
    assert _until(lambda: ep.named("on_steer_held"), 5) == [("s1",)]


def test_ending_a_held_run_closes_the_lifeline_not_stdin(stream, monkeypatch):
    harness, run, ep, written, clock = stream
    closed = []

    class Lifeline:
        def close(self):
            closed.append("lifeline")

    run.proc.lifeline = Lifeline()
    monkeypatch.setattr(run, "close_stdin", lambda: closed.append("stdin"))
    harness.end_run("the hold ended")
    assert closed == ["lifeline"]

    # The write end is cleanup after the watched process exits, never the stop signal.
    harness._on_exit(run, -15)
    assert closed == ["lifeline", "stdin"]


# -- the host as a process -------------------------------------------------------------------

#: Runs the host with its harness's start held back.
_HOST = ("import sys, time\n"
         "from moxi_turns import claude_host\n"
         "start = claude_host.ClaudeHostHarness.start\n"
         "def held_start(self):\n"
         "    time.sleep({start_hold_s})\n"
         "    start(self)\n"
         "claude_host.ClaudeHostHarness.start = held_start\n"
         "sys.exit(claude_host.main(sys.argv[1:]))\n")


@pytest.fixture
def proc_host(short_runtime, tmp_path, monkeypatch):
    """`proc_host(lifeline="fd", start_hold_s=0.0)` spawns the host as a process, its
    harness's `start` held back `start_hold_s`; returns it with `.out`, the log path,
    and `.records`."""
    from moxi import proc as moxi_proc

    records = tmp_path / "records"
    records.mkdir()
    work = tmp_path / "work"
    work.mkdir()
    bin_dir = tmp_path / "bin"
    fake_claude_stream.install(bin_dir)
    env = dict(os.environ)
    env.pop(moxi_proc.LIFELINE_ENV, None)
    env.update({"PATH": f"{bin_dir}{os.pathsep}{env['PATH']}",
                "FAKE_STREAM_DIR": str(records), "FAKE_CLAUDE_VERSION": "2.1.332"})
    made = []

    def spawn(*, lifeline="fd", start_hold_s=0.0):
        out_path = tmp_path / f"host-{len(made)}.log"
        script = _HOST.format(start_hold_s=start_hold_s)
        with open(out_path, "wb") as out_fh:
            proc = moxi_proc.spawn([sys.executable, "-c", script, "--cwd", str(work),
                                    "--session-id", SID], lifeline=lifeline, env=env,
                                   stdout=out_fh, stderr=out_fh)
        proc.out = out_path
        proc.records = records
        made.append(proc)
        return proc

    yield spawn
    for proc in made:
        if proc.poll() is None:
            proc.kill()
            proc.wait()
    for pid in records_children(records):
        if not _gone(pid):
            os.kill(pid, signal.SIGKILL)


def _session(proc):
    from moxi_turns import client

    return _until(lambda: client.find(pid=proc.pid))


def _run_tree(proc):
    """Deliver a turn that leaves a process tree and a subagent holding the run; the
    tree's pids and the run's `claude` pid."""
    session = _session(proc)
    assert session is not None, proc.out.read_text()
    try:
        delivery = session.deliver("[[child]] [[bg subagent a1 0]] [[sleep 0.3]]")
        assert isinstance(delivery.wait_ended(WAIT_S), Ended), proc.out.read_text()
    finally:
        session.close()
    pids = _until(lambda: records_children(proc.records))
    runs = [json.loads(line) for line in
            (proc.records / "runs.jsonl").read_text().splitlines()]
    return [*pids, runs[0]["pid"]]


def _exit_code(proc) -> int:
    try:
        return proc.wait(timeout=WAIT_S)
    except subprocess.TimeoutExpired:
        pytest.fail(f"the host did not end: {proc.out.read_text()}")


@needs_endpoint
def test_a_delivery_the_moment_the_host_is_found_runs_with_its_settings(proc_host):
    host = proc_host(start_hold_s=1.5)
    session = _session(host)
    assert session is not None, host.out.read_text()
    try:
        delivery = session.deliver("[[sleep 0.1]]")
        assert isinstance(delivery.wait_ended(WAIT_S), Ended), host.out.read_text()
    finally:
        session.close()
    host.send_signal(signal.SIGTERM)
    assert _exit_code(host) == 0


@needs_endpoint
def test_a_sigterm_ends_the_run_and_the_host_exits_0(proc_host, short_runtime):
    host = proc_host()
    pids = _run_tree(host)
    assert all(not _gone(pid) for pid in pids)
    host.send_signal(signal.SIGTERM)
    assert _exit_code(host) == 0
    assert _left(short_runtime) == [], host.out.read_text()
    assert _until(lambda: all(_gone(pid) for pid in pids), 15)
    assert "the Claude host was stopped (SIGTERM)" in host.out.read_text()


@needs_endpoint
def test_a_closed_lifeline_ends_the_run_and_the_host_exits_0(proc_host):
    host = proc_host()
    pids = _run_tree(host)
    host.lifeline.close()
    assert _exit_code(host) == 0
    assert _until(lambda: all(_gone(pid) for pid in pids), 15)
    assert "its lifeline closed" in host.out.read_text()


def _left(runtime: Path) -> list[str]:
    """What an ended host left under turns' runtime directory: its endpoint's folder,
    the files in it, and its sockets and locks beside it."""
    return sorted(str(p.relative_to(runtime)) for p in runtime.rglob("*")
                  if "claude-" in p.name or p.parent.name.startswith("claude-"))


@needs_endpoint
def test_a_host_that_ended_leaves_no_endpoint_or_lock(proc_host, short_runtime):
    host = proc_host()
    session = _session(host)
    assert session is not None, host.out.read_text()
    try:
        delivery = session.deliver("[[sleep 0.1]]")
        assert isinstance(delivery.wait_ended(WAIT_S), Ended), host.out.read_text()
    finally:
        session.close()
    assert _left(short_runtime)
    host.lifeline.close()
    assert _exit_code(host) == 0
    assert _left(short_runtime) == []


@needs_endpoint
def test_a_host_ended_by_sigterm_leaves_no_endpoint_fifo_or_lock(proc_host, short_runtime):
    host = proc_host()
    session = _session(host)
    assert session is not None, host.out.read_text()
    try:
        # A subagent that never reports holds the run, so its FIFO is there to read.
        delivery = session.deliver("[[bg subagent a1 0]] [[sleep 0.1]]")
        assert isinstance(delivery.wait_ended(WAIT_S), Ended), host.out.read_text()
    finally:
        session.close()
    assert any(name.endswith(".in") for name in _left(short_runtime)), host.out.read_text()
    host.send_signal(signal.SIGTERM)
    assert _exit_code(host) == 0
    assert _left(short_runtime) == [], host.out.read_text()


@needs_endpoint
def test_a_host_that_failed_to_start_leaves_no_endpoint_or_lock(short_runtime, tmp_path,
                                                              monkeypatch):
    fake_claude_stream.install(tmp_path / "bin")
    monkeypatch.setenv("PATH", f"{tmp_path / 'bin'}{os.pathsep}{os.environ['PATH']}")
    monkeypatch.setenv("FAKE_CLAUDE_VERSION", "2.1.332")
    monkeypatch.setattr(signal, "signal", lambda *args: None)
    monkeypatch.setattr(Endpoint, "_serve", lambda self, ready: ready.set_exception(
        OSError("the endpoint's address can't be served")))
    assert claude_host.main(["--cwd", str(tmp_path), "--session-id", SID]) == 1
    assert _left(short_runtime) == []


@needs_endpoint
def test_a_sigkilled_hosts_run_and_its_children_end(proc_host):
    host = proc_host()
    pids = _run_tree(host)
    host.kill()
    host.wait(timeout=WAIT_S)
    assert _until(lambda: all(_gone(pid) for pid in pids), 15)


@needs_endpoint
def test_the_host_exits_1_without_the_guards_only_runner(short_runtime, tmp_path,
                                                         monkeypatch):
    monkeypatch.setattr(claude_host, "runner_guards_only", lambda: False)
    fake_claude_stream.install(tmp_path / "bin")
    monkeypatch.setenv("PATH", f"{tmp_path / 'bin'}{os.pathsep}{os.environ['PATH']}")
    monkeypatch.setenv("FAKE_CLAUDE_VERSION", "2.1.332")
    monkeypatch.setattr(signal, "signal", lambda *args: None)
    assert claude_host.main(["--cwd", str(tmp_path), "--session-id", SID]) == 1


class _Exiting(_Proc):
    """A run's process that ends at `wait` unless `hangs`."""

    def __init__(self, *, hangs: bool):
        self.hangs = hangs
        self.lifeline = io.BytesIO()

    def wait(self, timeout=None):
        if self.hangs:
            raise subprocess.TimeoutExpired("claude", timeout)
        return 0


@pytest.mark.parametrize("hangs", [False, True])
@posix_host
def test_the_hosts_end_clears_the_runs_endpoint_once_it_exits_and_not_before(
        stream, tmp_path, caplog, hangs):
    harness, run, _ep, _written, _clock = stream
    endpoint_dir = tmp_path / "v2" / "claude-nonce"
    endpoint_dir.mkdir(parents=True)
    run.fifo = endpoint_dir / "run-1.in"
    os.mkfifo(run.fifo)
    run.proc = _Exiting(hangs=hangs)
    harness.hook_server = None
    with caplog.at_level(logging.WARNING, logger=claude_host.log.name):
        harness.close()
    if hangs:
        assert run.fifo.exists()
        assert "left to the next find" in caplog.text
    else:
        assert not endpoint_dir.exists()


# The shape of a headless run whose one Bash call a guard refused: the error
# tool_result, the file the session wrote, and its end_turn result.
GUARD_REFUSED = [
    {"type": "assistant", "message": {"role": "assistant", "stop_reason": None, "content": [
        {"type": "tool_use", "id": "toolu_1", "name": "Bash",
         "input": {"command": "systemd-run --user --scope -- sleep 1"}}]},
     "parent_tool_use_id": None},
    {"type": "rate_limit_event", "rate_limit_info": {
        "status": "allowed", "resetsAt": 1797051600, "rateLimitType": "seven_day",
        "overageStatus": "rejected", "overageDisabledReason": "out_of_credits",
        "isUsingOverage": False, "unifiedWindows": {"seven_day": {
            "utilization": 0.37, "resetsAt": 1797051600, "status": "allowed"}}}},
    {"type": "user", "message": {"role": "user", "content": [
        {"type": "tool_result", "tool_use_id": "toolu_1", "is_error": True,
         "content": "<tool_use_error>This call runs systemd-run --user outside a Moxi "
                    "slice, so it did not run</tool_use_error>"}]},
     "parent_tool_use_id": None},
    {"type": "user", "message": {"role": "user", "content": [
        {"type": "tool_result", "tool_use_id": "toolu_2",
         "content": "File created successfully at: /home/you/proof/result.md"}]},
     "parent_tool_use_id": None},
    {"type": "assistant", "message": {"role": "assistant", "stop_reason": None, "content": [
        {"type": "text", "text": "refused"}]}, "parent_tool_use_id": None},
]

# The shape of a headless run that ran one plain echo: its only limit line is Claude
# Code's informational notice, status `allowed`.
PLAIN_ECHO = [
    {"type": "assistant", "message": {"role": "assistant", "stop_reason": None, "content": [
        {"type": "tool_use", "id": "toolu_1", "name": "Bash",
         "input": {"command": "echo host-probe-ok > /home/you/proof/plain.txt"}}]},
     "parent_tool_use_id": None},
    {"type": "rate_limit_event", "rate_limit_info": {
        "status": "allowed", "resetsAt": 1797051600, "rateLimitType": "seven_day",
        "overageStatus": "rejected", "overageDisabledReason": "out_of_credits",
        "isUsingOverage": False, "unifiedWindows": {"seven_day": {
            "utilization": 0.38, "resetsAt": 1797051600, "status": "allowed"}}}},
    {"type": "user", "message": {"role": "user", "content": [
        {"type": "tool_result", "tool_use_id": "toolu_1", "is_error": False,
         "content": "(Bash completed with no output)"}]},
     "parent_tool_use_id": None},
    {"type": "assistant", "message": {"role": "assistant", "stop_reason": None, "content": [
        {"type": "text", "text": "host-probe-ok"}]}, "parent_tool_use_id": None},
]


def _ended_result(msg, result="done"):
    return {"type": "result", "subtype": "success", "is_error": False,
            "stop_reason": "end_turn", "terminal_reason": "completed", "num_turns": 4,
            "result": result, "user_message_uuids": [msg.uuid],
            "permission_denials": [], "api_error_status": None}


@pytest.mark.parametrize("lines", [GUARD_REFUSED, PLAIN_ECHO], ids=["guard", "echo"])
def test_a_turn_that_ends_its_turn_answers_whatever_its_tools_returned(stream, lines):
    """A refused tool call and an allowed limit notice are the session's business: the
    turn's outcome is its end_turn result's, with no error."""
    harness, run, ep, written, clock = stream
    msg = _write(harness, run, "brief")
    for line in (_life(msg), INIT, *lines, _ended_result(msg)):
        harness._on_line(run, line)
    ended = ep.named("turn_ended")
    assert [e[:2] for e in ended] == [("r1t1", "answer")]
    keywords = ep.keywords[[c[0] for c in ep.calls].index("turn_ended")]
    assert keywords["error"] is None
    assert run.refused_limit is None


def test_a_refused_limit_names_itself_in_the_turns_error(stream):
    harness, run, ep, written, clock = stream
    msg = _write(harness, run, "brief")
    refused = {"type": "rate_limit_event", "rate_limit_info": {
        "status": "rejected", "rateLimitType": "five_hour", "resetsAt": 1797051600}}
    result = {"type": "result", "subtype": "success", "is_error": True,
              "result": "You've hit your limit", "user_message_uuids": [msg.uuid]}
    for line in (_life(msg), INIT, refused, result):
        harness._on_line(run, line)
    assert [e[:2] for e in ep.named("turn_ended")] == [("r1t1", "error")]
    keywords = ep.keywords[[c[0] for c in ep.calls].index("turn_ended")]
    assert keywords["error"] == "rate limit rejected (five_hour): You've hit your limit"
