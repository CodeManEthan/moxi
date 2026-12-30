"""Synthetic fixtures for sessions' suite, built from the shapes Claude Code and Codex
write. No line here is cut from a real record.

Every test runs inside the kit's fence (the package's root `conftest.py`), whose module
homes and XDG homes are the test's own, so no test reads the config file of the user
running it. A test that sets a key asks for `own_config`.
"""

from __future__ import annotations

import json
from pathlib import Path

import pytest
from cloud_kit import _sessions_logger, enabled, fake, logged  # noqa: F401 -- fixtures


@pytest.fixture
def own_config(tmp_path, monkeypatch) -> Path:
    """sessions' config root, empty, for a test that sets a key: write `config.toml` into
    `<own_config>/sessions/` (see `write_config`)."""
    root = tmp_path / "config-home"
    root.mkdir()
    monkeypatch.setenv("MOXI_SESSIONS_CONFIG_HOME", str(root))
    return root


@pytest.fixture
def short_base_dir(fence, monkeypatch) -> Path:
    """The test's short folder, which the fence removes, with sessions' home moved into it.

    Claude Code names a project folder from the whole path of the folder a session ran in,
    so the path of a pull's copy holds the pull folder's path as well as its own root.
    A test that writes one puts both here: under `tmp_path` the two together pass Windows'
    260 characters with long paths off, as it ships."""
    monkeypatch.setenv("MOXI_SESSIONS_HOME", str(fence.short / "s"))
    return fence.short


def write_config(own_config: Path, text: str) -> Path:
    config_dir = own_config / "sessions"
    config_dir.mkdir(parents=True, exist_ok=True)
    path = config_dir / "config.toml"
    path.write_text(text, encoding="utf-8")
    return path


# --- Claude transcripts ---------------------------------------------------------------

def assistant_line(*, request_id: str = "req_A", uuid: str = "a1",
                   ts: str = "2026-08-12T11:00:00.000Z", model: str = "claude-model-x",
                   sidechain: bool = False, session_id: str = "sess",
                   usage: dict | None = None) -> str:
    """One `assistant` line in the shape Claude Code writes."""
    return json.dumps({
        "parentUuid": None,
        "isSidechain": sidechain,
        "message": {
            "model": model,
            "id": f"msg_{uuid}",
            "type": "message",
            "role": "assistant",
            "stop_reason": "end_turn",
            "usage": usage if usage is not None else {
                "input_tokens": 2,
                "cache_creation_input_tokens": 0,
                "cache_read_input_tokens": 10,
                "output_tokens": 100,
            },
        },
        "requestId": request_id,
        "type": "assistant",
        "uuid": uuid,
        "timestamp": ts,
        "sessionId": session_id,
        "cwd": "/work/project",
    })


def user_line(*, uuid: str = "u1", ts: str = "2026-08-12T11:00:00.000Z",
              session_id: str = "sess") -> str:
    return json.dumps({"type": "user", "uuid": uuid, "timestamp": ts,
                       "isSidechain": False, "sessionId": session_id,
                       "message": {"role": "user", "content": "hi"}})


def write_transcript(projects_root: Path, project: str, session_id: str,
                     lines: list[str], *, newline_at_end: bool = True) -> Path:
    project_dir = projects_root / project
    project_dir.mkdir(parents=True, exist_ok=True)
    path = project_dir / f"{session_id}.jsonl"
    path.write_text("\n".join(lines) + ("\n" if newline_at_end else ""), encoding="utf-8")
    return path


@pytest.fixture
def projects(tmp_path) -> Path:
    """A projects root the test owns and passes in."""
    root = tmp_path / "projects"
    root.mkdir()
    return root


# --- Codex rollouts -------------------------------------------------------------------

THREAD = "0190a000-0000-7000-8000-000000000001"
THREAD_B = "0190a000-0000-7000-8000-000000000002"
ROLLOUT_ID = "0190a000-1111-7000-8000-000000000001"


def rollout_lines(thread: str = THREAD) -> list[str]:
    """A short rollout: line 1's `session_meta`, a turn, its usage record."""
    stamp = "2026-10-06T10:00:00.000Z"
    return [
        json.dumps({"timestamp": stamp, "type": "session_meta",
                    "payload": {"id": thread, "session_id": thread,
                                "history_mode": "paginated", "cli_version": "0.0.0"}}),
        json.dumps({"timestamp": stamp, "type": "event_msg",
                    "payload": {"type": "task_started", "turn_id": "t1"}}),
        json.dumps({"timestamp": stamp, "type": "turn_context",
                    "payload": {"turn_id": "t1", "model": "model-x"}}),
        json.dumps({"timestamp": stamp, "type": "token_usage_record",
                    "payload": {"thread_id": thread, "session_id": thread,
                                "turn_id": "t1", "usage": {"input_tokens": 100}}}),
    ]


def write_rollout(sessions_root: Path, thread: str = THREAD, *, day: str = "2026/10/06",
                  stamp: str = "2026-10-06T10-00-00", suffix: str = "",
                  zst: bool = False, lines: list[str] | None = None) -> Path:
    day_dir = sessions_root / day
    day_dir.mkdir(parents=True, exist_ok=True)
    name = f"rollout-{stamp}-{thread}{suffix}.jsonl" + (".zst" if zst else "")
    path = day_dir / name
    body = "\n".join(lines if lines is not None else rollout_lines(thread)) + "\n"
    path.write_bytes(body.encode("utf-8"))
    return path


@pytest.fixture
def sessions(tmp_path) -> Path:
    root = tmp_path / "codex-sessions"
    root.mkdir()
    return root
