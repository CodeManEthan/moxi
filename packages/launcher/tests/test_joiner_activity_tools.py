"""The joiner's activity read for the tools with no prompt cache whose transcripts sessions
reads (Grok Build, Muse Code, Antigravity): what it reads from made-up transcripts through
sessions' own finding and reading, that it reads nothing else of them, and that it reads
nothing without sessions."""

from __future__ import annotations

import json
from types import SimpleNamespace

import pytest

from moxi_launcher import catalog, joiner

sessions_api = pytest.importorskip("moxi_sessions.api", reason="sessions is not installed")
GrokSession = pytest.importorskip("moxi_sessions.testing.grok").GrokSession
MuseSession = pytest.importorskip("moxi_sessions.testing.muse").MuseSession

GROK_SID = "0190d000-0000-7000-8000-00000000a10a"
MUSE_SID = "0190e000-0000-7000-8000-00000000b20b"
AGY_SID = "4f1c2d3e-0000-4000-8000-0000000000a7"


@pytest.fixture
def roots(tmp_path, monkeypatch):
    """Each tool's sessions root under `tmp_path`, as sessions finds it with no root
    handed in."""
    home = tmp_path / "tool-home"
    home.mkdir()
    monkeypatch.setenv("HOME", str(home))
    monkeypatch.setenv("USERPROFILE", str(home))
    monkeypatch.setenv("GROK_HOME", str(tmp_path / "grok"))
    monkeypatch.setenv("MUSE_SESSIONS_DIR", str(tmp_path / "muse"))
    return SimpleNamespace(grok=tmp_path / "grok" / "sessions", muse=tmp_path / "muse",
                           antigravity=home / ".gemini" / "antigravity-cli")


def write_grok(roots, said: str):
    session = GrokSession(roots.grok, session_id=GROK_SID)
    session.user("Look at the joiner.")
    session.assistant(said, turn_id="p1")
    session.turn_end("p1")
    return session.write()


def write_muse(roots, said: str):
    session = MuseSession(roots.muse, session_id=MUSE_SID)
    session.head()
    session.user("Look at the joiner.")
    session.started("run-1", prompt="Look at the joiner.")
    session.assistant(said, run_id="run-1")
    session.terminal(run_id="run-1")
    return session.write()


def agy_entries(said: str) -> list[dict]:
    return [
        {"type": "USER_INPUT", "created_at": "2026-12-01T01:02:03Z", "step_index": 0,
         "content": "<USER_REQUEST>Look at the joiner.</USER_REQUEST>"},
        {"type": "PLANNER_RESPONSE", "created_at": "2026-12-01T01:02:04Z",
         "step_index": 1, "model": "model-a", "input_tokens": 3, "output_tokens": 2,
         "content": said},
    ]


def write_antigravity(roots, said: str):
    path = (roots.antigravity / "brain" / AGY_SID / ".system_generated" / "logs"
            / "transcript.jsonl")
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text("".join(json.dumps(entry) + "\n" for entry in agy_entries(said)))
    return path


TOOLS = {
    "grok": (GROK_SID, write_grok, "2026-10-30T10:00:01.000Z"),
    "muse": (MUSE_SID, write_muse, "2026-10-30T10:00:05.000Z"),
    "antigravity": (AGY_SID, write_antigravity, "2026-12-01T01:02:04.000Z"),
}


def launch_of(harness: str, session_id: str, *, target: str = "terminal"):
    row = SimpleNamespace(harness=harness, target=target, request_id="r1")
    return SimpleNamespace(row=row, session_id=session_id, request_id="r1")


def a_pass(sessions, join=None):
    join = join or joiner.Joiner()
    return joiner.Pass(join, deadline=join.clock() + 60.0, cache=None, sessions=sessions,
                       env={})


@pytest.fixture
def sessions():
    return sessions_api


@pytest.mark.parametrize("harness", sorted(TOOLS))
def test_a_session_s_line_has_its_last_message_and_its_time(harness, roots, sessions):
    session_id, write, at = TOOLS[harness]
    write(roots, "The joiner reads three more tools.\nA second line.")
    facts = joiner.work(a_pass(sessions), launch_of(harness, session_id))
    assert facts == {"activity": facts["activity"], "next_keep_alive_at": None}
    activity = facts["activity"]
    assert activity["by"] == "agent"
    assert activity["text"] == "The joiner reads three more tools."
    assert activity["at"] == at


@pytest.mark.parametrize("harness", sorted(TOOLS))
def test_the_window_is_read_again_only_when_the_transcript_changed(harness, roots,
                                                                   sessions, monkeypatch):
    session_id, write, _ = TOOLS[harness]
    write(roots, "First answer.")
    windows = []
    counted = SimpleNamespace(find=sessions.find,
                              window=lambda *a, **k: windows.append(1)
                              or sessions.window(*a, **k))
    join = joiner.Joiner()
    launch = launch_of(harness, session_id, target="acp")
    first = joiner.read_activity(a_pass(counted, join), launch)
    again = joiner.read_activity(a_pass(counted, join), launch)
    assert first == again and first["activity"]["text"] == "First answer."
    assert len(windows) == 1
    write(roots, "A longer second answer than the first.")
    later = joiner.read_activity(a_pass(counted, join), launch)
    assert later["activity"]["text"] == "A longer second answer than the first."
    assert len(windows) == 2


@pytest.mark.parametrize("harness", sorted(TOOLS))
def test_a_session_sessions_does_not_find_has_no_activity(harness, roots, sessions):
    session_id, _, _ = TOOLS[harness]
    assert joiner.read_activity(a_pass(sessions), launch_of(harness, session_id)) == {
        "activity": None}


@pytest.mark.parametrize("harness", sorted(TOOLS))
def test_these_tools_keep_no_cache_trait_and_get_no_cache_read(harness):
    assert catalog.traits(harness).cache is False
    assert joiner.reads_activity(harness) is True
    each = SimpleNamespace(cache=object(), sessions=None,
                           call=lambda *a, **k: pytest.fail("made a read"))
    launch = launch_of(harness, "s1")
    assert joiner.read_cache(each, launch) == {}
    assert joiner.read_activity(each, launch) == {}


def test_a_terminal_launch_of_these_tools_gets_its_activity_read_alone(monkeypatch):
    made = []

    def read(name):
        def one(each, launch):
            made.append(name)
            return {}
        one.__name__ = name
        return one

    monkeypatch.setattr(joiner, "READS", (read("cache"), read("waits")))
    monkeypatch.setattr(joiner, "read_activity", read("activity"))
    assert joiner.work(SimpleNamespace(), launch_of("grok", "s1")) == {
        "next_keep_alive_at": None}
    assert made == ["activity"]
    made.clear()
    joiner.work(SimpleNamespace(), launch_of("grok", "s1", target="acp"))
    assert made == ["cache", "waits"]
