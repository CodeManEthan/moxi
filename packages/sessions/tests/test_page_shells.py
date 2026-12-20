"""The sessions page server's background-shell read."""

from __future__ import annotations

from pathlib import Path

import pytest

from moxi_sessions import module, page
from moxi_sessions.shells import SHELLS_MAX
from moxi_sessions.testing import ClaudeTranscript, CodexRollout, OpenCodeDb
from moxi_sessions.testing.claude import START

from test_page import LB, ROUTES, read


@pytest.fixture
def roots(tmp_path, monkeypatch) -> dict[str, Path]:
    claude_home = tmp_path / "claude-home"
    codex_home = tmp_path / "codex-home"
    data_home = tmp_path / "data-home"
    state_home = tmp_path / "state-home"
    monkeypatch.setenv("CLAUDE_CONFIG_DIR", str(claude_home))
    monkeypatch.setenv("CODEX_HOME", str(codex_home))
    monkeypatch.setenv("XDG_DATA_HOME", str(data_home))
    monkeypatch.setenv("MOXI_SESSIONS_STATE_HOME", str(state_home))
    return {"claude": claude_home / "projects", "codex": codex_home / "sessions",
            "opencode": data_home / "opencode"}


def _open_shell(t: ClaudeTranscript, number: int) -> tuple[str, str]:
    task = f"task-{number}"
    request = t.request()
    call = request.tool_use("Bash", {"command": f"command {number}",
                                      "description": f"shell {number}"})
    t.tool_result(call, f"Background task {task}",
                  toolUseResult={"backgroundTaskId": task})
    return task, call


def _end_shell(t: ClaudeTranscript, task: str, call: str, output: Path) -> None:
    notice = ("<task-notification>\n"
              f"<task-id>{task}</task-id>\n"
              f"<tool-use-id>{call}</tool-use-id>\n"
              f"<output-file>{output}</output-file>\n"
              "<status>completed</status>\n"
              "<summary>completed (exit code 0)</summary>\n"
              "</task-notification>")
    t.add({"type": "queue-operation", "operation": "enqueue", "content": notice,
           "timestamp": "2026-10-30T10:00:09.000Z", "sessionId": t.session_id})


def shells(harness: str, session: str, extra: str = "") -> dict:
    return read("/api/shells", f"harness={harness}&session={session}{extra}")


def test_the_route_shape_query_and_marks():
    routes = {route["path"]: route for route in LB.export(ROUTES)["routes"]}
    route = routes["/api/shells"]
    assert route["kind"] == "read" and not route["gateway"]
    assert set(route["query"]) == {"harness", "session", "since", "until"}
    assert set(route["returns"]) == {"entries", "complete"}
    entry = route["returns"]["entries"]["items"]["items"]
    assert list(entry) == ["id", "agent", "command", "description", "cwd", "started_at",
                           "noted_at", "status", "ended_at", "exit_code", "tail",
                           "tail_cut", "tail_at"]
    assert {key: value.get("mark") for key, value in entry.items() if value.get("mark")} == {
        "command": "redact", "description": "redact", "cwd": "path", "tail": "redact"}


def test_claude_shells_are_newest_first_and_filtered_by_either_time(roots):
    t = ClaudeTranscript(roots["claude"])
    task, call = _open_shell(t, 1)
    _end_shell(t, task, call, roots["claude"].parent / f"{task}.output")
    _open_shell(t, 2)
    t.write()

    body = shells("claude", t.session_id)
    assert body["complete"]
    assert [entry["id"] for entry in body["entries"]] == ["task-2", "task-1"]
    assert shells("claude", t.session_id,
                  f"&since={START + 2}&until={START + 2}")["entries"] == [body["entries"][0]]
    assert shells("claude", t.session_id,
                  "&since=1793354409&until=1793354409")["entries"] == [body["entries"][1]]


def test_opencode_has_no_shells(roots):
    database = OpenCodeDb(roots["opencode"])
    session = database.session()
    database.write()
    assert shells("opencode", session.id) == {"entries": [], "complete": True}


def test_a_compressed_codex_rollout_makes_the_answer_incomplete(roots):
    rollout = CodexRollout(roots["codex"])
    path = rollout.write()
    compressed = path.with_name(path.name + ".zst")
    path.rename(compressed)
    assert shells("codex", rollout.thread_id) == {"entries": [], "complete": False}


def test_more_than_the_route_bound_is_cut_and_incomplete(roots):
    t = ClaudeTranscript(roots["claude"])
    for number in range(SHELLS_MAX + 1):
        _open_shell(t, number)
    t.write()

    body = shells("claude", t.session_id)
    assert len(body["entries"]) == SHELLS_MAX and not body["complete"]
    assert body["entries"][0]["id"] == f"task-{SHELLS_MAX}"
    assert body["entries"][-1]["id"] == "task-1"


def test_the_announcement_declares_the_private_kept_tail_store():
    assert module.STORES == {
        "shell-tails": {"root": "state", "path": "shell-tails.jsonl", "kind": "jsonl",
                        "private": True, "retention": "8M", "rebuildable": False,
                        "lazy": True}}


def test_the_shell_shape_is_the_exported_shape():
    route = next(route for route in page.PAGE.routes if route.path == "/api/shells")
    assert dict(route.returns) == page.SHELLS
