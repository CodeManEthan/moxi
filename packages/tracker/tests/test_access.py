"""The tracker CLI asks both witnesses before it admits a command."""

import pytest

from moxi import modules, terminal
from moxi_tracker import access, cli


@pytest.mark.parametrize("stamp, expected", [
    ("on", access.Caller.SWITCHED_ON),
    ("true", access.Caller.SWITCHED_ON),
    (None, access.Caller.PERSON_SIDE),
])
def test_status_from_a_switched_on_or_hand_opened_agent(monkeypatch, capsys, stamp, expected):
    if stamp is not None:
        monkeypatch.setenv(access.TRACKER_ACCESS_ENV, stamp)
    assert access.who().caller is expected
    assert cli.main(["status"]) == 0
    assert "Reports: 0" in capsys.readouterr().out


def test_present_person_is_a_separate_row(monkeypatch):
    monkeypatch.setattr(terminal, "person", lambda: True)
    assert access.who().caller is access.Caller.PERSON


@pytest.mark.parametrize("env, found, reason", [
    ({"MOXI_TRACKER_ACCESS": "false"}, None, "not switched on"),
    ({"MOXI_TRACKER_ACCESS": "off"}, None, "not switched on"),
    ({"MOXI_TRACKER_ACCESS": ""}, None, "not switched on"),
    ({"MOXI_LAUNCHER_REQUEST": "launch"}, None, "not switched on"),
    ({"MOXI_STARTED_BY": ""}, None, "not switched on"),
    ({"MOXI_LAUNCHER_QUEUE_RUN": "job", "MOXI_TRACKER_ACCESS": "on"}, None, "queued job"),
    ({}, terminal.Evidence("E4", 12, "codex", "moxi"), "stamp did not reach this shell"),
    ({}, terminal.Undecided("N1", "cut", 12), "Use a terminal of your own"),
])
def test_a_refused_run_gets_one_line_and_no_output(monkeypatch, capsys, env, found, reason):
    for key, value in env.items():
        monkeypatch.setenv(key, value)
    monkeypatch.setattr(terminal, "walk_moxi", lambda: found)
    assert access.who().caller is access.Caller.REFUSED
    for argv in (["status", "--json"], ["--help"], []):
        assert cli.main(argv) == 3
        out, err = capsys.readouterr()
        assert out == ""
        line, = err.splitlines()
        assert line.startswith("moxi tracker: refused:")
        assert reason in line


@pytest.mark.parametrize("state, session_env, code", [
    (modules.ABSENT, {}, 0),
    (modules.PRESENT, {}, 3),
    (modules.BROKEN, {}, 3),
    (modules.PRESENT, {access.TRACKER_ACCESS_ENV: "The launcher preserves its stamps"}, 0),
])
def test_blocked_view_depends_on_the_launcher_announcement(
    monkeypatch, capsys, state, session_env, code,
):
    monkeypatch.setattr(terminal, "walk_moxi", lambda: terminal.Blocked(1, "codex"))
    monkeypatch.setattr(modules, "announced", lambda name: modules.Found(
        name=name, state=state, session_env=session_env,
    ))
    assert cli.main(["status"]) == code
    out, err = capsys.readouterr()
    if code:
        assert out == ""
        line, = err.splitlines()
        assert "Update the launcher" in line
    else:
        assert "Reports: 0" in out
        assert not err


def test_the_cores_stamp_for_its_own_children_is_not_a_launch_stamp(monkeypatch, capsys):
    run = terminal.Run.here({})
    monkeypatch.setattr(terminal.Run, "here", lambda facts=None: run)
    monkeypatch.setenv(terminal.STARTED_BY_ENV, "moxi")
    assert cli.main(["status"]) == 0
    assert "Reports: 0" in capsys.readouterr().out
