"""Two usage state homes keep one account's readings, marks and stop latch from the
other account."""

import json

from moxi import files, modules
from moxi_usage import api, mark, readings, stop

NOW = 1793400000.0


def _env(state_home):
    return {api.STATE_HOME_ENV: str(state_home)}


def _write(env, session_id, percent):
    result = [{"kind": "five_hour", "percentUsed": percent, "resetsAt": NOW + 3600}]
    assert readings.add_claude(result, observed_at=NOW, session_id=session_id, now=NOW,
                               env=env) == 1

    mark_path = mark.state_file("claude", session_id, env)
    body = {"schema": mark.SCHEMA, "harness": "claude", "session_id": session_id,
            "marks": {"notice": "1x"}, "readers": {}, "updated_at": NOW}
    files.update(mark_path, lambda _old: (json.dumps(body) + "\n").encode())

    assert stop.latch("claude", session_id, mark="2x", tokens=200_000,
                      threshold=190_000, model="claude-example", at=NOW, env=env)
    stop.reset()


def _read(env, session_id):
    conn = readings.open_store(env)
    try:
        stored = conn.execute(
            "SELECT session_id, used_percent FROM readings ORDER BY id"
        ).fetchall()
    finally:
        conn.close()
    return stored, mark.read_record(mark.state_file("claude", session_id, env)), (
        stop.latched("claude", session_id, env)
    )


def test_the_published_state_home_keeps_two_account_ledgers_apart(tmp_path):
    found = modules.load("usage", interface=7)
    assert found.ok and found.api.STATE_HOME_ENV == "MOXI_USAGE_STATE_HOME"

    first = _env(tmp_path / "first")
    second = _env(tmp_path / "second")
    _write(first, "session-first", 12.0)
    _write(second, "session-second", 67.0)

    first_state = _read(first, "session-first")
    stop.reset()
    second_state = _read(second, "session-second")
    stop.reset()
    assert first_state[0] == [("session-first", 12.0)]
    assert second_state[0] == [("session-second", 67.0)]
    assert first_state[1]["session_id"] == first_state[2]["session_id"] == "session-first"
    assert second_state[1]["session_id"] == second_state[2]["session_id"] == "session-second"

    assert not mark.state_file("claude", "session-second", first).exists()
    assert not stop.latch_file("claude", "session-second", first).exists()
    assert not mark.state_file("claude", "session-first", second).exists()
    assert not stop.latch_file("claude", "session-first", second).exists()
