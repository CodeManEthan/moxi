"""Background shells read from Claude Code transcripts and Codex rollouts.

The fixtures use the record shapes each harness writes. No fixture comes from a machine's
session files.
"""

from __future__ import annotations

import json
import os
import sys
from pathlib import Path

import pytest

from moxi_sessions.shape import CLAUDE, CODEX
from moxi_sessions.shells import (STORE_MAX_BYTES, ShellCatalog, ShellTailStore,
                                  cut_tail)
from moxi_sessions.source import Source
from moxi_sessions.testing import ClaudeTranscript, CodexRollout
from moxi_sessions.testing.claude import START as CLAUDE_START
from moxi_sessions.testing.codex import START as CODEX_START
from moxi_sessions.testing.cowork import CoworkAudit

from test_find import conversation

TASK = "ab33686742c5f21aa"
PROCESS = "4242"


def _notice(task: str, call: str, output: Path, status: str, summary: str) -> str:
    return ("<task-notification>\n"
            f"<task-id>{task}</task-id>\n"
            f"<tool-use-id>{call}</tool-use-id>\n"
            f"<output-file>{output}</output-file>\n"
            f"<status>{status}</status>\n"
            f"<summary>{summary}</summary>\n"
            "</task-notification>")


def _claude_start(t: ClaudeTranscript, output: Path, *, task: str = TASK,
                  command: str = "uv run pytest", description: str = "Run tests") -> str:
    request = t.request()
    call = request.tool_use("Bash", {"command": command, "description": description})
    t.tool_result(
        call,
        [{"type": "text", "text": (
            f"Command running in background with ID: {task}. Output is being written "
            f"to: {output}. You will be notified when it completes. To check interim "
            "output, use Read on that file path.")}],
        toolUseResult={"backgroundTaskId": task},
    )
    return call


def _queued(t: ClaudeTranscript, notice: str) -> None:
    t.add({"type": "queue-operation", "operation": "enqueue", "content": notice,
           "timestamp": "2026-10-30T10:00:09.000Z", "sessionId": t.session_id})


def _delivered(t: ClaudeTranscript, notice: str) -> None:
    t.user(notice, origin="task-notification", new_prompt=False)


@pytest.mark.parametrize(
    ("status", "summary", "read_status", "exit_code"),
    [
        ("completed", 'Background command "Run tests" completed (exit code 0)',
         "completed", 0),
        ("failed", 'Background command "Run tests" failed with exit code 7', "failed", 7),
        ("killed", 'Background command "Run tests" was stopped', "stopped", None),
        ("paused", 'Background command "Run tests" paused', "ended", None),
    ],
)
def test_claude_shell_statuses_and_queued_end(tmp_path, status, summary, read_status,
                                              exit_code):
    output = tmp_path / f"{TASK}.output"
    output.write_bytes(b"one\ntwo\n")
    t = ClaudeTranscript(tmp_path / "projects")
    call = _claude_start(t, output)
    _queued(t, _notice(TASK, call, output, status, summary))
    t.write()

    answer = ShellCatalog(store=ShellTailStore(tmp_path / "tails.jsonl")).read_session(
        Source(CLAUDE, str(t.path), t.session_id))

    assert answer.complete
    assert len(answer.entries) == 1
    shell = answer.entries[0]
    assert shell == {
        "id": TASK, "agent": None, "command": "uv run pytest",
        "description": "Run tests", "cwd": None, "started_at": CLAUDE_START,
        "noted_at": CLAUDE_START, "status": read_status,
        "ended_at": 1793354409.0, "exit_code": exit_code, "tail": "one\ntwo\n",
        "tail_cut": False, "tail_at": output.stat().st_mtime_ns / 1_000_000_000,
    }


def test_claude_delivered_end_is_used_only_without_a_queued_one(tmp_path):
    output = tmp_path / f"{TASK}.output"
    output.write_text("done\n", encoding="utf-8", newline="\n")
    t = ClaudeTranscript(tmp_path / "projects")
    call = _claude_start(t, output)
    delivered = _notice(TASK, call, output, "failed",
                        'Background command "Run tests" failed with exit code 2')
    _delivered(t, delivered)
    t.write()

    catalog = ShellCatalog(store=ShellTailStore(tmp_path / "tails.jsonl"))
    shell = catalog.read_session(Source(CLAUDE, str(t.path), t.session_id)).entries[0]
    assert shell["status"] == "failed" and shell["exit_code"] == 2
    assert shell["ended_at"] == CLAUDE_START + 2

    _queued(t, _notice(TASK, call, output, "completed",
                       'Background command "Run tests" completed (exit code 0)'))
    t.flush()
    shell = catalog.read_session(Source(CLAUDE, str(t.path), t.session_id)).entries[0]
    assert shell["status"] == "completed" and shell["ended_at"] == 1793354409.0


def test_claude_open_shell_and_notification_without_a_start(tmp_path):
    output = tmp_path / f"{TASK}.output"
    output.write_text("still running\n", encoding="utf-8", newline="\n")
    t = ClaudeTranscript(tmp_path / "projects")
    _claude_start(t, output, command="x" * 1100, description="d" * 250)
    _queued(t, _notice("not-a-shell", "toolu_missing", tmp_path / "not-a-shell.output",
                       "completed", "completed (exit code 0)"))
    t.write()

    shell = ShellCatalog(store=ShellTailStore(tmp_path / "tails.jsonl")).read_session(
        Source(CLAUDE, str(t.path), t.session_id)).entries[0]
    assert shell["status"] == "open" and shell["ended_at"] is None
    assert shell["tail"] == "still running\n"
    assert len(shell["command"]) == 1000 and len(shell["description"]) == 200


def test_claude_reads_subagent_shells_and_marks_the_agent(tmp_path):
    root = tmp_path / "projects"
    t = ClaudeTranscript(root)
    child = t.subagent("agent-a")
    output = tmp_path / f"{TASK}.output"
    output.write_text("child\n", encoding="utf-8", newline="\n")
    call = _claude_start(child, output)
    _queued(child, _notice(TASK, call, output, "completed",
                           'Background command "Run tests" completed (exit code 0)'))
    t.write()

    answer = ShellCatalog(store=ShellTailStore(tmp_path / "tails.jsonl")).read_session(
        Source(CLAUDE, str(t.path), t.session_id))
    assert answer.complete and len(answer.entries) == 1
    assert answer.entries[0]["agent"] == "agent-a"


def _audit_start(a: CoworkAudit, output: Path, task: str, *,
                 agent: str | None = None, at: float | None = None) -> None:
    [call] = a.assistant("running it", at=at, parent_tool_use_id=agent, tool_uses=[
        ("Bash", {"command": "uv run pytest", "description": "Run tests",
                  "run_in_background": True})])
    a.tool_result(call, f"Command running in background with ID: {task}. Output is "
                        f"being written to: {output}.",
                  parent_tool_use_id=agent,
                  tool_use_result={"backgroundTaskId": task, "stdout": "", "stderr": ""})


def test_cowork_audit_log_shells_read_its_result_key_and_line_times(tmp_path):
    output = tmp_path / f"{TASK}.output"
    output.write_text("running\n", encoding="utf-8", newline="\n")
    a = CoworkAudit(tmp_path / "cowork")
    a.init()
    a.user("go")
    started = 1_700_000_100.0
    _audit_start(a, output, TASK, at=started)
    path = a.write()

    answer = ShellCatalog(store=ShellTailStore(tmp_path / "tails.jsonl")).read_session(
        Source(CLAUDE, str(path), a.session_id))
    assert answer.complete
    [shell] = answer.entries
    assert (shell["id"], shell["agent"], shell["status"]) == (TASK, None, "open")
    assert shell["command"] == "uv run pytest"
    assert shell["started_at"] == started
    assert shell["tail"] == "running\n"


def test_cowork_audit_subagent_shells_are_read_apart_from_the_main_session(tmp_path):
    a = CoworkAudit(tmp_path / "cowork")
    a.init()
    a.user("go")
    [task_call] = a.assistant("asking a helper", tool_uses=[("Task", {"prompt": "test"})])
    a.user("test", parent_tool_use_id=task_call, use_desktop_id=False)
    _audit_start(a, tmp_path / "child.output", "child", agent=task_call)
    _audit_start(a, tmp_path / "main.output", "main")
    path = a.write()

    catalog = ShellCatalog(store=ShellTailStore(tmp_path / "tails.jsonl"))
    answer = catalog.read_session(Source(CLAUDE, str(path), a.session_id))
    assert answer.complete
    assert sorted((e["id"], e["agent"]) for e in answer.entries) == [
        ("child", task_call), ("main", None)]
    again = catalog.read_session(Source(CLAUDE, str(path), a.session_id))
    assert again.entries == answer.entries


def test_tail_is_last_bytes_from_a_line_and_replaces_bad_utf8():
    data = b"old\n" + (b"line\xff\n" * 900)
    text, cut = cut_tail(data)
    assert cut and text.startswith("line\ufffd\n") and text.endswith("line\ufffd\n")
    assert len(text.encode("utf-8")) > 0
    assert len(data[-4096:]) == 4096


@pytest.mark.skipif(sys.platform == "win32", reason="making a symlink needs a Windows grant")
def test_claude_output_must_be_an_absolute_regular_file_and_not_a_link(tmp_path):
    real = tmp_path / f"real-{TASK}.output"
    real.write_text("secret\n", encoding="utf-8")
    linked = tmp_path / f"{TASK}.output"
    linked.symlink_to(real)
    t = ClaudeTranscript(tmp_path / "projects")
    call = _claude_start(t, linked)
    _queued(t, _notice(TASK, call, linked, "completed",
                       'Background command "Run tests" completed (exit code 0)'))
    t.write()
    shell = ShellCatalog(store=ShellTailStore(tmp_path / "tails.jsonl")).read_session(
        Source(CLAUDE, str(t.path), t.session_id)).entries[0]
    assert shell["tail"] is None and shell["tail_at"] is None

    relative = Path(f"{TASK}.output")
    t2 = ClaudeTranscript(tmp_path / "projects", session_id=t.session_id[:-1] + "1")
    _claude_start(t2, relative)
    t2.write()
    shell = ShellCatalog(store=ShellTailStore(tmp_path / "tails-2.jsonl")).read_session(
        Source(CLAUDE, str(t2.path), t2.session_id)).entries[0]
    assert shell["tail"] is None


def test_ended_claude_tail_is_copied_on_first_read(tmp_path):
    output = tmp_path / f"{TASK}.output"
    output.write_text("kept\n", encoding="utf-8", newline="\n")
    t = ClaudeTranscript(tmp_path / "projects")
    call = _claude_start(t, output)
    _queued(t, _notice(TASK, call, output, "completed",
                       'Background command "Run tests" completed (exit code 0)'))
    t.write()
    store_path = tmp_path / "state" / "shell-tails.jsonl"

    first = ShellCatalog(store=ShellTailStore(store_path)).read_session(
        Source(CLAUDE, str(t.path), t.session_id)).entries[0]
    output.unlink()
    second = ShellCatalog(store=ShellTailStore(store_path)).read_session(
        Source(CLAUDE, str(t.path), t.session_id)).entries[0]

    assert first["tail"] == second["tail"] == "kept\n"
    assert store_path.exists()
    record = json.loads(store_path.read_text(encoding="utf-8"))
    assert set(record) == {"harness", "session", "agent", "id", "ended_at", "tail",
                           "tail_cut", "tail_at"}


def test_tail_store_reads_both_generations_after_it_passes_its_cap(tmp_path):
    path = tmp_path / "shell-tails.jsonl"
    store = ShellTailStore(path, max_bytes=500)
    for number in range(20):
        store.keep({"harness": CLAUDE, "session": "s", "agent": None,
                    "id": f"task-{number}", "ended_at": float(number),
                    "tail": "x" * 80, "tail_cut": False, "tail_at": float(number)})

    assert path.with_name(path.name + ".1").exists()
    assert path.stat().st_size <= 500
    assert path.with_name(path.name + ".1").stat().st_size <= 500
    reloaded = ShellTailStore(path, max_bytes=500)
    assert reloaded.find(CLAUDE, "s", None, "task-19", 19.0)["tail"] == "x" * 80
    assert reloaded.find(CLAUDE, "s", None, "task-0", 0.0) is None
    assert STORE_MAX_BYTES == 4_000_000


def _command_end(r: CodexRollout, process: str, *, status: str = "completed",
                 exit_code: int | None = 0, output: str = "done\n", command=None,
                 cwd: str = "/work/project", duration=3.5) -> None:
    r.event("item_completed", item={
        "type": "CommandExecution", "id": f"item-{process}", "process_id": process,
        "command": command if command is not None else ["uv", "run", "pytest"],
        "cwd": cwd, "source": "exec_command", "status": status,
        "exit_code": exit_code, "duration": duration, "stdout": output, "stderr": "",
        "aggregated_output": output,
    })


def _codex_call(r: CodexRollout, process: str, *, script: bool = False,
                ordinary: bool = False, output: str = "first\n") -> str:
    if script:
        call = r.tool_call("functions.exec", "await tools.exec_command(...)" )
        answer = [
            {"type": "input_text",
             "text": "Script running with cell ID 3\nWall time 1.0 seconds\nOutput:\n"},
            {"type": "input_text", "text": json.dumps(
                {"chunk_id": "c1", "wall_time_seconds": 1.0,
                 "session_id": int(process), "original_token_count": 2,
                 "output": output})},
        ]
        r.tool_output(call, answer, kind="custom_tool_call_output")
        return call
    call = r.tool_call("exec_command", {"cmd": "uv run pytest", "workdir": "/work"},
                       kind="function_call")
    answer = json.dumps({"output": output, "wall_time_seconds": 10.0,
                         **({"exit_code": 0} if ordinary else
                            {"session_id": int(process)})})
    r.tool_output(call, answer, kind="function_call_output")
    return call


@pytest.mark.parametrize("script", [False, True])
def test_codex_background_answer_forms_and_command_end(tmp_path, script):
    r = CodexRollout(tmp_path / "sessions")
    _codex_call(r, PROCESS, script=script)
    _command_end(r, PROCESS, status="failed", exit_code=9, output="last\n",
                 cwd=(tmp_path / "work").resolve().as_uri(), duration=4.0)
    r.write()

    shell = ShellCatalog(store=ShellTailStore(tmp_path / "tails.jsonl")).read_session(
        Source(CODEX, str(r.path), r.thread_id)).entries[0]
    assert shell["id"] == PROCESS and shell["status"] == "failed"
    assert shell["exit_code"] == 9 and shell["tail"] == "last\n"
    assert shell["tail_at"] == shell["ended_at"]
    assert shell["command"] == "uv run pytest"
    assert shell["cwd"] == str((tmp_path / "work").resolve())
    assert shell["started_at"] == CODEX_START + 1
    assert shell["noted_at"] == shell["started_at"]


@pytest.mark.parametrize(("status", "expected"),
                         [("completed", "completed"), ("failed", "failed"),
                          ("cancelled", "ended")])
def test_codex_statuses(tmp_path, status, expected):
    r = CodexRollout(tmp_path / "sessions")
    _codex_call(r, PROCESS)
    _command_end(r, PROCESS, status=status)
    r.write()
    shell = ShellCatalog(store=ShellTailStore(tmp_path / "tails.jsonl")).read_session(
        Source(CODEX, str(r.path), r.thread_id)).entries[0]
    assert shell["status"] == expected


def test_codex_ordinary_call_is_not_a_shell(tmp_path):
    r = CodexRollout(tmp_path / "sessions")
    _codex_call(r, PROCESS, ordinary=True)
    _command_end(r, PROCESS)
    r.write()
    answer = ShellCatalog(store=ShellTailStore(tmp_path / "tails.jsonl")).read_session(
        Source(CODEX, str(r.path), r.thread_id))
    assert answer.entries == () and answer.complete


def test_open_codex_shell_uses_the_newest_answer_tail(tmp_path):
    r = CodexRollout(tmp_path / "sessions")
    _codex_call(r, PROCESS, output="first\n")
    call = r.tool_call("write_stdin", {"session_id": int(PROCESS), "chars": ""},
                       kind="function_call")
    r.tool_output(call, json.dumps({"output": "later\n", "session_id": int(PROCESS),
                                    "wall_time_seconds": 5.0}),
                  kind="function_call_output")
    r.write()
    shell = ShellCatalog(store=ShellTailStore(tmp_path / "tails.jsonl")).read_session(
        Source(CODEX, str(r.path), r.thread_id)).entries[0]
    assert shell["status"] == "open" and shell["tail"] == "later\n"
    assert shell["tail_cut"] is True and shell["tail_at"] == CODEX_START + 4


def test_codex_reused_process_id_takes_each_nearest_end(tmp_path):
    r = CodexRollout(tmp_path / "sessions")
    _codex_call(r, PROCESS, output="first answer\n")
    _command_end(r, PROCESS, status="failed", exit_code=1, output="first end\n")
    _codex_call(r, PROCESS, output="second answer\n")
    _command_end(r, PROCESS, status="completed", exit_code=0, output="second end\n")
    r.write()
    entries = ShellCatalog(store=ShellTailStore(tmp_path / "tails.jsonl")).read_session(
        Source(CODEX, str(r.path), r.thread_id)).entries
    assert [(e["status"], e["exit_code"], e["tail"]) for e in entries] == [
        ("failed", 1, "first end\n"), ("completed", 0, "second end\n")]


def test_codex_shells_include_spawned_threads(tmp_path):
    root = tmp_path / "sessions"
    parent = CodexRollout(root)
    child_id = parent.thread_id[:-1] + "2"
    child = parent.spawn(child_id)
    parent.write()
    _codex_call(child, PROCESS)
    child.write()

    answer = ShellCatalog(store=ShellTailStore(tmp_path / "tails.jsonl")).read_session(
        Source(CODEX, str(parent.path), parent.thread_id))
    assert answer.complete and len(answer.entries) == 1
    assert answer.entries[0]["agent"] == child_id


def test_a_grown_source_is_read_from_its_kept_length(tmp_path):
    r = CodexRollout(tmp_path / "sessions")
    _codex_call(r, PROCESS)
    r.write()
    catalog = ShellCatalog(store=ShellTailStore(tmp_path / "tails.jsonl"))
    source = Source(CODEX, str(r.path), r.thread_id)
    first = catalog.read_session(source)
    bytes_before = catalog.source_bytes
    size_before = r.path.stat().st_size
    assert first.entries[0]["status"] == "open"

    _command_end(r, PROCESS, output="ended\n")
    r.flush()
    second = catalog.read_session(source)

    assert second.entries[0]["status"] == "completed"
    assert catalog.source_bytes - bytes_before == r.path.stat().st_size - size_before
    assert catalog.source_reads == 2


def test_codex_script_cell_id_alone_is_not_a_shell(tmp_path):
    r = CodexRollout(tmp_path / "sessions")
    call = r.tool_call("functions.exec", "await tools.exec_command(...)")
    r.tool_output(call, "Script running with cell ID 99\nWall time 1.0 seconds\nOutput:\n",
                  kind="custom_tool_call_output")
    r.write()
    answer = ShellCatalog(store=ShellTailStore(tmp_path / "tails.jsonl")).read_session(
        Source(CODEX, str(r.path), r.thread_id))
    assert answer.entries == ()


def test_codex_printed_session_json_is_not_a_shell(tmp_path):
    r = CodexRollout(tmp_path / "sessions")
    call = r.tool_call("exec_command", {"cmd": "cat usage.json", "workdir": "/work"},
                       kind="function_call")
    printed = json.dumps({"session_id": "7b010074-0000-7000-8000-000000000001",
                          "harness": "claude"})
    r.tool_output(call, json.dumps({"output": printed, "exit_code": 0,
                                    "wall_time_seconds": 1.0}),
                  kind="function_call_output")
    other = r.tool_call("read_file", {"path": "usage.json"}, kind="function_call")
    r.tool_output(other, printed, kind="function_call_output")
    r.write()
    answer = ShellCatalog(store=ShellTailStore(tmp_path / "tails.jsonl")).read_session(
        Source(CODEX, str(r.path), r.thread_id))
    assert answer.entries == ()


def test_codex_plain_text_answer_form_and_its_tail(tmp_path):
    r = CodexRollout(tmp_path / "sessions")
    call = r.tool_call("exec_command", {"cmd": "uv run pytest", "workdir": "/work"},
                       kind="function_call")
    r.tool_output(call, (f"Chunk ID: c1\nWall time: 0.0000 seconds\n"
                         f"Process running with session ID {PROCESS}\n"
                         "Original token count: 3\nOutput:\nfirst\n"),
                  kind="function_call_output")
    r.write()
    shell = ShellCatalog(store=ShellTailStore(tmp_path / "tails.jsonl")).read_session(
        Source(CODEX, str(r.path), r.thread_id)).entries[0]
    assert shell["id"] == PROCESS and shell["status"] == "open"
    assert shell["tail"] == "first" and shell["tail_cut"] is True


def test_open_script_shell_uses_its_answer_output_as_tail(tmp_path):
    r = CodexRollout(tmp_path / "sessions")
    _codex_call(r, PROCESS, script=True, output="script first\n")
    r.write()
    shell = ShellCatalog(store=ShellTailStore(tmp_path / "tails.jsonl")).read_session(
        Source(CODEX, str(r.path), r.thread_id)).entries[0]
    assert shell["id"] == PROCESS and shell["status"] == "open"
    assert shell["tail"] == "script first\n" and shell["tail_cut"] is True
    assert shell["command"] is None


def test_link_check_without_no_follow_flag(tmp_path, monkeypatch):
    monkeypatch.delattr(os, "O_NOFOLLOW", raising=False)
    output = tmp_path / f"{TASK}.output"
    output.write_text("plain\n", encoding="utf-8", newline="\n")
    t = ClaudeTranscript(tmp_path / "projects")
    _claude_start(t, output)
    t.write()
    shell = ShellCatalog(store=ShellTailStore(tmp_path / "tails.jsonl")).read_session(
        Source(CLAUDE, str(t.path), t.session_id)).entries[0]
    assert shell["tail"] == "plain\n"

    real = tmp_path / f"real-{TASK}.output"
    real.write_text("secret\n", encoding="utf-8")
    linked = tmp_path / "other" / f"{TASK}.output"
    linked.parent.mkdir()
    try:
        linked.symlink_to(real)
    except OSError:
        pytest.skip("making a symlink needs a grant on this system")
    t2 = ClaudeTranscript(tmp_path / "projects", session_id=t.session_id[:-1] + "1")
    _claude_start(t2, linked)
    t2.write()
    shell = ShellCatalog(store=ShellTailStore(tmp_path / "tails-2.jsonl")).read_session(
        Source(CLAUDE, str(t2.path), t2.session_id)).entries[0]
    assert shell["tail"] is None


def test_kept_sources_are_bounded(tmp_path):
    from moxi_sessions import catalog as catalog_module
    store = ShellTailStore(tmp_path / "tails.jsonl")
    cat = ShellCatalog(store=store)
    for number in range(catalog_module.OPENED_MAX + 3):
        r = CodexRollout(tmp_path / "sessions", thread_id=f"0190c000-0000-7000-8000-{number:012d}")
        _codex_call(r, PROCESS)
        r.write()
        cat.read_session(Source(CODEX, str(r.path), r.thread_id))
    assert len(cat._kept) <= catalog_module.OPENED_MAX


def test_codex_script_printed_session_json_is_not_a_shell(tmp_path):
    r = CodexRollout(tmp_path / "sessions")
    call = r.tool_call("functions.exec", "text((await tools.exec_command(...)).output)")
    printed = json.dumps({"session_id": "7b010074-0000-7000-8000-000000000001",
                          "harness": "claude"})
    r.tool_output(call, [
        {"type": "input_text",
         "text": "Script running with cell ID 3\nWall time 1.0 seconds\nOutput:\n"},
        {"type": "input_text", "text": printed},
    ], kind="custom_tool_call_output")
    r.write()
    answer = ShellCatalog(store=ShellTailStore(tmp_path / "tails.jsonl")).read_session(
        Source(CODEX, str(r.path), r.thread_id))
    assert answer.entries == ()


def test_codex_printed_process_text_is_not_a_shell(tmp_path):
    r = CodexRollout(tmp_path / "sessions")
    call = r.tool_call("functions.exec", "text((await tools.exec_command(...)).output)")
    printed = ("waits: finding: printed text holding 'Process running with session ID "
               "777' made a shell with id 777\n")
    r.tool_output(call, [
        {"type": "input_text",
         "text": "Script running with cell ID 3\nWall time 1.0 seconds\nOutput:\n"},
        {"type": "input_text", "text": printed},
    ], kind="custom_tool_call_output")
    r.write()
    answer = ShellCatalog(store=ShellTailStore(tmp_path / "tails.jsonl")).read_session(
        Source(CODEX, str(r.path), r.thread_id))
    assert answer.entries == ()


def test_codex_end_written_before_its_answer_closes_the_shell(tmp_path):
    r = CodexRollout(tmp_path / "sessions")
    call = r.tool_call("functions.exec", "text(await tools.exec_command(...))")
    _command_end(r, PROCESS, status="completed", exit_code=0, output="ended first\n")
    _script_answer(r, call, {**_EXEC, "session_id": int(PROCESS),
                             "output": "answer output\n"})
    r.write()
    shell = ShellCatalog(store=ShellTailStore(tmp_path / "tails.jsonl")).read_session(
        Source(CODEX, str(r.path), r.thread_id)).entries[0]
    assert shell["id"] == PROCESS and shell["status"] == "completed"
    assert shell["exit_code"] == 0 and shell["tail"] == "ended first\n"



_EXEC = {"chunk_id": "c1", "wall_time_seconds": 1.0, "original_token_count": 2,
         "output": ""}


def _script_answer(r: CodexRollout, call: str, *printed: dict) -> None:
    r.tool_output(call, [
        {"type": "input_text",
         "text": "Script completed\nWall time 1.0 seconds\nOutput:\n"},
        *({"type": "input_text", "text": json.dumps(obj)} for obj in printed),
    ], kind="custom_tool_call_output")


def _codex_shells(tmp_path, r: CodexRollout) -> list[tuple]:
    entries = ShellCatalog(store=ShellTailStore(tmp_path / "tails.jsonl")).read_session(
        Source(CODEX, str(r.path), r.thread_id)).entries
    return [(e["id"], e["status"], e["exit_code"], e["tail"]) for e in entries]


@pytest.mark.parametrize("printed", [
    {"wall_time_seconds": 30.0, "session_id": int(PROCESS)},
    {"i": 0, "session_id": int(PROCESS), "output": "first\n", "wall_time_seconds": 1.0},
])
def test_codex_script_printing_its_own_fields_names_a_shell(tmp_path, printed):
    r = CodexRollout(tmp_path / "sessions")
    call = r.tool_call("functions.exec", "text(JSON.stringify(...))")
    _script_answer(r, call, printed)
    _command_end(r, PROCESS, output="done\n")
    r.write()
    assert _codex_shells(tmp_path, r) == [(PROCESS, "completed", 0, "done\n")]


def test_codex_exit_answer_after_the_end_opens_no_shell(tmp_path):
    r = CodexRollout(tmp_path / "sessions")
    _codex_call(r, PROCESS, script=True)
    _command_end(r, PROCESS, output="done\n")
    poll = r.tool_call("functions.exec", "text(JSON.stringify({session_id, ...r}))")
    _script_answer(r, poll, {**_EXEC, "session_id": int(PROCESS), "exit_code": 0,
                             "output": "last chunk\n"})
    r.write()
    assert _codex_shells(tmp_path, r) == [(PROCESS, "completed", 0, "done\n")]


def test_codex_exit_answer_takes_no_end_written_before_its_call(tmp_path):
    r = CodexRollout(tmp_path / "sessions")
    waiting = r.tool_call("functions.exec", "text(await tools.exec_command(...))")
    _command_end(r, PROCESS, output="foreground\n")
    poll = r.tool_call("functions.exec", "text(JSON.stringify({session_id, ...r}))")
    _script_answer(r, poll, {**_EXEC, "session_id": int(PROCESS), "exit_code": 0})
    _script_answer(r, waiting, {**_EXEC, "exit_code": 0})
    r.write()
    assert _codex_shells(tmp_path, r) == []


def test_codex_direct_exit_answer_naming_a_process_opens_no_shell(tmp_path):
    r = CodexRollout(tmp_path / "sessions")
    call = r.tool_call("exec_command", {"cmd": "true", "workdir": "/work"},
                       kind="function_call")
    r.tool_output(call, json.dumps({"output": "", "wall_time_seconds": 0.1,
                                    "session_id": int(PROCESS), "exit_code": 0}),
                  kind="function_call_output")
    r.write()
    assert _codex_shells(tmp_path, r) == []


def test_codex_exit_answer_closes_the_open_shell_and_its_end_refines_it(tmp_path):
    r = CodexRollout(tmp_path / "sessions")
    _codex_call(r, PROCESS, script=True)
    poll = r.tool_call("functions.exec", "text(JSON.stringify({session_id, ...r}))")
    _script_answer(r, poll, {**_EXEC, "session_id": int(PROCESS), "exit_code": 3,
                             "output": "last chunk\n"})
    r.write()
    assert _codex_shells(tmp_path, r) == [(PROCESS, "failed", 3, "last chunk\n")]

    _command_end(r, PROCESS, status="failed", exit_code=3, output="whole output\n")
    r.flush()
    entries = ShellCatalog(store=ShellTailStore(tmp_path / "tails.jsonl")).read_session(
        Source(CODEX, str(r.path), r.thread_id)).entries
    assert [(e["status"], e["exit_code"], e["tail"], e["command"]) for e in entries] == [
        ("failed", 3, "whole output\n", "uv run pytest")]


def test_codex_poll_cell_answered_after_the_end_opens_no_shell(tmp_path):
    r = CodexRollout(tmp_path / "sessions")
    _codex_call(r, PROCESS, script=True)
    poll = r.tool_call("functions.exec", "text(await tools.write_stdin(...))")
    _command_end(r, PROCESS, output="done\n")
    _script_answer(r, poll, {**_EXEC, "session_id": int(PROCESS)})
    r.write()
    assert _codex_shells(tmp_path, r) == [(PROCESS, "completed", 0, "done\n")]


def test_codex_end_written_before_the_call_does_not_close_its_shell(tmp_path):
    r = CodexRollout(tmp_path / "sessions")
    waiting = r.tool_call("functions.exec", "text(await tools.exec_command(...))")
    _command_end(r, PROCESS, output="old command\n")
    _codex_call(r, PROCESS, script=True, output="new shell\n")
    _script_answer(r, waiting, {**_EXEC, "exit_code": 0})
    r.write()
    assert _codex_shells(tmp_path, r) == [(PROCESS, "open", None, "new shell\n")]


def test_codex_ends_no_answer_can_claim_are_not_kept(tmp_path):
    from moxi_sessions.shells import _CodexScan
    r = CodexRollout(tmp_path / "sessions")
    for number in range(5):
        call = r.tool_call("functions.exec", "text(await tools.exec_command(...))")
        _command_end(r, str(9000 + number), output="foreground\n" * 100)
        _script_answer(r, call, {**_EXEC, "exit_code": 0})
        _command_end(r, str(9100 + number), output="no call waits\n")
    r.write()
    scan = _CodexScan()
    for line in r.path.read_text(encoding="utf-8").splitlines():
        scan.feed(json.loads(line))
    assert scan.pending == {}


def test_failed_read_does_not_feed_lines_twice(tmp_path, monkeypatch):
    import moxi_sessions.shells as shells_module

    r = CodexRollout(tmp_path / "sessions")
    _codex_call(r, "4242", script=True)
    r.write()
    catalog = ShellCatalog(store=ShellTailStore(tmp_path / "tails.jsonl"))
    source = Source(CODEX, str(r.path), r.thread_id)
    assert [e["id"] for e in catalog.read_session(source).entries] == ["4242"]

    _codex_call(r, "5151", script=True)
    _command_end(r, "5151", status="completed", exit_code=0, output="done\n")
    _codex_call(r, "6161", script=True)
    r.flush()

    original = shells_module.claude.parse_line
    seen = {"raised": False}

    def flaky(line):
        if not seen["raised"] and b"6161" in line:
            seen["raised"] = True
            raise OSError(5, "EIO")
        return original(line)

    monkeypatch.setattr(shells_module.claude, "parse_line", flaky)
    failed = catalog.read_session(source)
    assert not failed.complete
    monkeypatch.undo()

    answer = catalog.read_session(source)
    assert answer.complete
    assert [(e["id"], e["status"]) for e in answer.entries] == [
        ("4242", "open"), ("5151", "completed"), ("6161", "open")]


def test_compressed_codex_rollout_is_incomplete(tmp_path):
    path = tmp_path / "rollout.jsonl.zst"
    path.write_bytes(b"not zstd because it must not be opened")
    answer = ShellCatalog(store=ShellTailStore(tmp_path / "tails.jsonl")).read_session(
        Source(CODEX, str(path), "thread"))
    assert answer.entries == () and not answer.complete


def test_an_antigravity_session_is_never_said_to_be_read_whole(tmp_path):
    parent = conversation(tmp_path, "parent", "child")
    conversation(tmp_path, "child")
    read = ShellCatalog(store=ShellTailStore(tmp_path / "tails.jsonl")).read_session(
        Source("antigravity", str(parent), "parent"))
    assert read.entries == () and read.complete is False
