"""Gated verbs under the quiet gate: check from its slot, finish and verdict announce,
restart fresh on a live pending or a changed record (POSIX `exec` and the Windows
child), and the nested-ticket rule (`quiet.TICKET_ENV`)."""

from __future__ import annotations

import json
import os
import shlex
import subprocess
import sys
import textwrap
from pathlib import Path

import pytest
from moxi import times

from quiet_kit import Update

from moxi_rounds import (check_line, checking, commissioning, finishing, log, opening, quiet,
                         verdicts)

ROUND = "proj-a/a-round"
PY = sys.executable


@pytest.fixture
def repo(git_repo, tmp_path):
    from moxi import cli

    assert cli.main(["projects", "add", "proj-a", "--root", str(git_repo.root)]) == 0
    assert cli.main(["projects", "set", "proj-a", "--notes-root",
                     str(tmp_path / "notes")]) == 0
    return git_repo


@pytest.fixture
def declare(write_config, tmp_path):
    def set_check(code: str, *words: str) -> Path:
        script = tmp_path / "check.py"
        script.write_text(textwrap.dedent(code), encoding="utf-8")
        command = shlex.join([PY, str(script), *words])
        write_config(f'[projects.proj-a]\ncheck = {{ command = {json.dumps(command)} }}\n')
        return script

    return set_check


@pytest.fixture
def build(repo, tmp_path, capsys):
    opening.open_round(ROUND, description="a placeholder round", by="planner",
                       flow="fix")
    path = log.round_log(tmp_path / "notes" / "rounds" / "a-round")
    log.append(path, "stage.declared",
               {"id": "B1", "repo": "proj-a", "branch": "work", "after": []},
               by="planner")
    made = commissioning.commission(ROUND, "B1", builder="coder", by="planner")
    tree = type(repo)(made.worktree)
    tree.commit("work.txt", "the work")
    capsys.readouterr()
    return path, tree, made


def _blocked_restart(monkeypatch, code: int = 99):
    """Make `quiet.restart` record its call and return the Windows child's code;
    clear pending on `wait_clear`."""
    calls: list = []

    def fake_restart(argv=None, *, env=None):
        calls.append(argv)
        return code

    def fake_wait_clear(*, env=None, prefix=None, poll_s=quiet.POLL_S):
        pending = quiet.read_pending(env=env)
        if pending is not None:
            quiet.remove(pending.path)

    monkeypatch.setattr(quiet, "restart", fake_restart)
    monkeypatch.setattr(quiet, "wait_clear", fake_wait_clear)
    return calls


@pytest.fixture(params=[False, True], ids=["posix", "windows"])
def update(request, monkeypatch):
    found = Update(monkeypatch, windows=request.param)
    yield found
    found.end()


# -- restart mechanics -------------------------------------------------------------------


def test_restart_posix_execs_same_arguments_without_the_nested_ticket(monkeypatch):
    seen: list = []
    monkeypatch.setattr(quiet, "_WINDOWS", False)
    monkeypatch.setattr(quiet, "_exec",
                        lambda argv, env: seen.append((list(argv), dict(env))))
    with pytest.raises(quiet.Restarted):
        quiet.restart(["moxi", "rounds", "check", ROUND, "B1"],
                      env={quiet.TICKET_ENV: "/gone/ticket.json", "KEEP": "1"})
    [(argv, env)] = seen
    assert argv == ["moxi", "rounds", "check", ROUND, "B1"]
    assert quiet.TICKET_ENV not in env and env["KEEP"] == "1"


def test_restart_windows_runs_itself_as_a_child_and_returns_its_code(monkeypatch):
    seen: list = []
    monkeypatch.setattr(quiet, "_WINDOWS", True)
    monkeypatch.setattr(quiet, "_run_child",
                        lambda argv, env: (seen.append(list(argv)), 7)[1])
    monkeypatch.setattr(quiet, "_exec",
                        lambda argv, env: pytest.fail("exec must not run on Windows"))
    code = quiet.restart(["moxi", "rounds", "finish", ROUND, "B1"])
    assert code == 7
    assert seen == [["moxi", "rounds", "finish", ROUND, "B1"]]


@pytest.mark.parametrize("flags", [("-P",), ("-I",), ("-X", "utf8")])
def test_restart_runs_a_real_second_interpreter_with_its_original_invocation(
        tmp_path, flags):
    seen = tmp_path / "restarted.json"
    probe = "\n".join([
        "import json, os, sys",
        "from pathlib import Path",
        "from moxi_rounds import quiet",
        "target = Path(sys.argv[1])",
        "if os.environ.get('MOXI_RESTART_PROBE') != 'second':",
        "    os.environ['MOXI_RESTART_PROBE'] = 'second'",
        "    quiet.restart()",
        "target.write_text(json.dumps({'argv': sys.argv, 'orig': sys.orig_argv}), "
        "encoding='utf-8')",
    ])
    argv = [PY, *flags, "-c", probe, str(seen), "same argument"]

    done = subprocess.run(argv, check=False, capture_output=True, text=True, timeout=30)

    assert done.returncode == 0, done.stderr
    restarted = json.loads(seen.read_text(encoding="utf-8"))
    assert restarted["argv"] == ["-c", str(seen), "same argument"]
    assert any(restarted["orig"][at:at + len(flags)] == list(flags)
               for at in range(len(restarted["orig"])))
    assert restarted["orig"][-2:] == [str(seen), "same argument"]


def test_python_m_gated_verb_restarts_in_a_real_second_interpreter(
        build, declare, tmp_path):
    declare("print('check ran after restart')")
    starts = tmp_path / "starts.jsonl"
    startup = tmp_path / "startup"
    startup.mkdir()
    (startup / "sitecustomize.py").write_text(textwrap.dedent(f"""
        import json
        import os
        import sys
        from pathlib import Path
        from moxi_rounds import quiet

        with Path({str(starts)!r}).open("a", encoding="utf-8") as stream:
            stream.write(json.dumps({{
                "orig": sys.orig_argv,
                "pending": quiet.read_pending() is not None,
                "ticket": os.environ.get(quiet.TICKET_ENV),
            }}) + "\\n")
        original_wait_clear = quiet.wait_clear

        def clear_then_wait(**kwargs):
            pending = quiet.read_pending(env=kwargs.get("env"))
            if pending is not None:
                quiet.remove(pending.path)
            return original_wait_clear(**kwargs)

        quiet.wait_clear = clear_then_wait
        """), encoding="utf-8")
    env = dict(os.environ)
    env["PYTHONPATH"] = os.pathsep.join(
        [str(startup), *([env["PYTHONPATH"]] if env.get("PYTHONPATH") else [])])
    pending = quiet.write_pending(["update"])
    try:
        done = subprocess.run(
            [PY, "-m", "moxi", "rounds", "check", ROUND, "B1"],
            check=False, capture_output=True, text=True, timeout=30, env=env)
    finally:
        quiet.remove(pending.path)

    assert done.returncode == 0, done.stderr
    invocations = [json.loads(line) for line in starts.read_text(
        encoding="utf-8").splitlines()]
    expected = ["-m", "moxi", "rounds", "check", ROUND, "B1"]
    gated = [one for one in invocations if one["orig"][-6:] == expected]
    assert len(gated) == 2, (invocations, done.stdout, done.stderr)
    assert [one["pending"] for one in gated] == [True, False]
    assert [one["ticket"] for one in gated] == [None, None]


# -- nested tickets ------------------------------------------------------------------------


def test_enter_nested_under_a_live_ticket_writes_none_and_does_not_wait(monkeypatch):
    outer = quiet.write_ticket("finish", round_name=ROUND, stage="B1")
    monkeypatch.setenv(quiet.TICKET_ENV, str(outer.path))
    try:
        assert quiet.nested_ticket() == outer
        assert quiet.enter("check", None, round_name=ROUND, stage="B1") is None
        assert quiet.live_tickets() == [outer]
    finally:
        quiet.remove(outer.path)


def test_enter_nested_under_a_dead_ticket_writes_its_own(monkeypatch, tmp_path):
    dead = tmp_path / "dead.json"
    dead.write_text(json.dumps({"pid": os.getpid(), "started": 1.0, "verb": "finish"}),
                    encoding="utf-8")
    monkeypatch.setenv(quiet.TICKET_ENV, str(dead))
    ticket = quiet.enter("check", None, round_name=ROUND, stage="B1")
    assert ticket is not None and ticket.path != dead
    quiet.remove(ticket.path)


# -- one process's gate, and the fresh start of a verb ---------------------------------------


def test_a_gate_looks_with_no_ticket_and_holds_one_from_enter_to_leave(update):
    gate = quiet.Gate("check", round_name=ROUND, stage="B1")
    for _run in range(2):
        gate.look()
        assert quiet.live_tickets() == []
        gate.enter()
        gate.enter()
        [ticket] = quiet.live_tickets()
        assert ticket.describe().startswith(f"check {ROUND} B1")
        assert quiet.ticket_name() == str(ticket.path)
        # An update that comes now waits for this ticket, so the look says nothing.
        update.start()
        gate.look()
        update.end()
        gate.leave()
        gate.leave()
        assert quiet.live_tickets() == [] and quiet.ticket_name() is None


def test_a_gate_is_blocked_by_a_pending_update_at_the_look_and_at_the_place(update):
    gate = quiet.Gate("check", round_name=ROUND, stage="B1")
    update.start()
    for act in (gate.look, gate.enter):
        with pytest.raises(quiet.Blocked):
            act()
        assert quiet.live_tickets() == [] and quiet.ticket_name() is None


def test_a_gate_inside_a_live_ticket_neither_looks_nor_takes_one(update, monkeypatch):
    outer = quiet.write_ticket("finish", round_name=ROUND, stage="B1")
    monkeypatch.setenv(quiet.TICKET_ENV, str(outer.path))
    gate = quiet.Gate("check", round_name=ROUND, stage="B1")
    update.start()
    gate.look()
    gate.enter()
    assert quiet.live_tickets() == [outer] and quiet.ticket_name() == str(outer.path)
    gate.leave()
    assert quiet.live_tickets() == [outer] and quiet.ticket_name() == str(outer.path)
    quiet.remove(outer.path)


def test_a_verb_that_starts_again_has_let_go_of_all_it_held_first(update, tmp_path):
    from moxi import files

    update.locks = [tmp_path / "held.lock"]

    @quiet.restarts
    def verb(*, env=None):
        with files.lock(update.locks[0]):
            gate = quiet.Gate("check")
            update.start()
            gate.look()

    with pytest.raises(quiet.Restarted) as raised:
        verb()
    assert raised.value.code == update.code and update.was_met()


# -- check: gated from its slot ------------------------------------------------------------


def test_check_holds_a_ticket_while_it_runs_and_removes_it_after(build, declare, tmp_path):
    seen = tmp_path / "ticket-seen.json"
    declare(f"""
        import json, os
        from pathlib import Path
        named = os.environ.get({quiet.TICKET_ENV!r})
        Path({str(seen)!r}).write_text(json.dumps({{
            "named": named, "exists": bool(named) and Path(named).exists()}}),
            encoding="utf-8")
        """)
    done = checking.check(ROUND, "B1", by="coder")
    assert done.passed
    data = json.loads(seen.read_text(encoding="utf-8"))
    assert data["exists"] is True and data["named"], data
    assert quiet.live_tickets() == []


def test_check_gives_back_its_slot_waits_and_restarts_on_a_live_pending(
        build, declare, monkeypatch, tmp_path):
    marker = tmp_path / "ran.txt"
    declare(f"from pathlib import Path; Path({str(marker)!r}).write_text('ran')")
    pending = quiet.write_pending(["update"])
    calls = _blocked_restart(monkeypatch)
    try:
        with pytest.raises(quiet.Restarted) as raised:
            checking.check(ROUND, "B1", by="coder")
    finally:
        quiet.remove(pending.path)
    assert raised.value.code == 99
    assert calls, "the check did not start again fresh"
    assert not marker.exists(), "the check ran while an update was pending"
    assert quiet.live_tickets() == []
    # Its slot is free again: a fresh check runs.
    declare("print('ok')")
    assert checking.check(ROUND, "B1", by="coder").passed


def test_a_check_asks_for_no_place_while_an_update_is_pending(build, declare, update,
                                                             monkeypatch):
    declare("print('ok')")
    monkeypatch.setattr(check_line, "slot",
                        lambda *_args, **_options: pytest.fail("a place was asked for"))
    update.start()
    with pytest.raises(quiet.Restarted) as raised:
        checking.check(ROUND, "B1", by="coder")
    assert raised.value.code == update.code and update.was_met()


def test_a_check_given_its_place_as_an_update_comes_lets_it_go_and_runs_nothing(
        build, declare, update, monkeypatch, tmp_path):
    marker = tmp_path / "ran.txt"
    declare(f"from pathlib import Path; Path({str(marker)!r}).write_text('ran')")
    now_held = checking._now_held

    def as_it_comes(held):
        update.start()
        now_held(held)

    monkeypatch.setattr(checking, "_now_held", as_it_comes)
    with pytest.raises(quiet.Restarted) as raised:
        checking.check(ROUND, "B1", by="coder")
    assert raised.value.code == update.code and update.was_met()
    assert not marker.exists()


def test_check_gives_back_its_slot_and_restarts_on_a_changed_record(
        build, declare, monkeypatch, tmp_path):
    marker = tmp_path / "ran.txt"
    declare(f"from pathlib import Path; Path({str(marker)!r}).write_text('ran')")
    stamps = iter([
        quiet.RecordStamp("done", "first", ("a" * 40,)),
        quiet.RecordStamp("done", "second", ("b" * 40,)),
    ])
    monkeypatch.setattr(quiet, "record_stamp", lambda **_more: next(stamps))
    calls = _blocked_restart(monkeypatch)
    with pytest.raises(quiet.Restarted) as raised:
        checking.check(ROUND, "B1", by="coder")
    assert raised.value.code == 99 and calls
    assert not marker.exists(), "the check ran after the install record changed"
    assert quiet.live_tickets() == []


def test_check_runs_past_a_record_left_updating_by_a_gone_update(
        build, declare, monkeypatch, tmp_path, capsys):
    from moxi import source

    record = tmp_path / "env" / source.FILE_NAME
    record.parent.mkdir()
    since = log.stamp(quiet._now() - 11 * 60)
    record.write_text(json.dumps({
        "format": source.FORMAT, "state": source.UPDATING, "at": "2026-12-12T10:00:00Z",
        "since": since, "host": "test-host", "update": "update it by hand",
        "sources": [{"root": str(tmp_path), "repo": str(tmp_path), "branch": "main",
                     "commit": "a" * 40, "dirty": False, "paths": ["packages"]}],
    }), encoding="utf-8")
    monkeypatch.setattr(source, "record_path", lambda prefix=None: record)
    monkeypatch.setattr(quiet, "_told", set())
    marker = tmp_path / "ran.txt"
    declare(f"from pathlib import Path; Path({str(marker)!r}).write_text('ran')")
    calls = _blocked_restart(monkeypatch)

    assert checking.check(ROUND, "B1", by="coder").passed
    assert marker.exists() and not calls
    told = [line for line in capsys.readouterr().err.splitlines() if "updating" in line]
    assert len(told) == 1 and str(record) in told[0] and times.moment(since) in told[0], told
    assert quiet.live_tickets() == []


def test_check_nested_under_a_live_ticket_writes_none(build, declare, monkeypatch, tmp_path):
    outer = quiet.write_ticket("finish", round_name=ROUND, stage="B1")
    monkeypatch.setenv(quiet.TICKET_ENV, str(outer.path))
    seen = tmp_path / "nested-seen.txt"
    declare(f"""
        import os
        from pathlib import Path
        Path({str(seen)!r}).write_text(os.environ.get({quiet.TICKET_ENV!r}, ""),
                                       encoding="utf-8")
        """)
    try:
        assert checking.check(ROUND, "B1", by="coder").passed
        assert quiet.live_tickets() == [outer]
    finally:
        quiet.remove(outer.path)
    assert seen.read_text(encoding="utf-8") == str(outer.path)


# -- finish and verdict: announce, then restart --------------------------------------------


def test_finish_restarts_on_a_live_pending(build, monkeypatch):
    pending = quiet.write_pending(["update"])
    calls = _blocked_restart(monkeypatch)
    try:
        with pytest.raises(quiet.Restarted) as raised:
            finishing.finish(ROUND, "B1", by="coder")
    finally:
        quiet.remove(pending.path)
    assert raised.value.code == 99 and calls
    assert quiet.live_tickets() == []


def test_finish_restarts_before_work_on_a_changed_record(build, monkeypatch):
    stamps = iter([
        quiet.RecordStamp("done", "first", ("a" * 40,)),
        quiet.RecordStamp("done", "second", ("b" * 40,)),
    ])
    monkeypatch.setattr(quiet, "record_stamp", lambda **_more: next(stamps))
    calls = _blocked_restart(monkeypatch)
    monkeypatch.setattr(
        finishing, "_finish_gated",
        lambda *_args, **_more: pytest.fail("finish ran after the install changed"))

    with pytest.raises(quiet.Restarted) as raised:
        finishing.finish(ROUND, "B1", by="coder")

    assert raised.value.code == 99 and calls
    assert quiet.live_tickets() == []


def test_verdict_restarts_on_a_live_pending(build, monkeypatch, tmp_path):
    pending = quiet.write_pending(["update"])
    calls = _blocked_restart(monkeypatch, code=5)
    try:
        with pytest.raises(quiet.Restarted) as raised:
            verdicts.record(ROUND, tmp_path / "report.md", by="critic")
    finally:
        quiet.remove(pending.path)
    assert raised.value.code == 5 and calls
    assert quiet.live_tickets() == []


def test_verdict_restarts_before_work_on_a_changed_record(build, monkeypatch, tmp_path):
    stamps = iter([
        quiet.RecordStamp("done", "first", ("a" * 40,)),
        quiet.RecordStamp("done", "second", ("b" * 40,)),
    ])
    monkeypatch.setattr(quiet, "record_stamp", lambda **_more: next(stamps))
    calls = _blocked_restart(monkeypatch, code=5)
    monkeypatch.setattr(
        verdicts, "_record_gated",
        lambda *_args, **_more: pytest.fail("verdict ran after the install changed"))

    with pytest.raises(quiet.Restarted) as raised:
        verdicts.record(ROUND, tmp_path / "report.md", by="critic")

    assert raised.value.code == 5 and calls
    assert quiet.live_tickets() == []


def test_finish_and_verdict_nested_write_no_ticket(build, monkeypatch, tmp_path):
    outer = quiet.write_ticket("check", round_name=ROUND, stage="B1")
    monkeypatch.setenv(quiet.TICKET_ENV, str(outer.path))
    monkeypatch.setattr(quiet, "wait_clear",
                        lambda **_more: pytest.fail("a nested verb must not wait"))
    monkeypatch.setattr(finishing, "_finish_gated", lambda *_args, **_more: "finished")
    monkeypatch.setattr(verdicts, "_record_gated", lambda *_args, **_more: "recorded")
    try:
        assert finishing.finish(ROUND, "B1", by="coder") == "finished"
        assert verdicts.record(ROUND, tmp_path / "no-report.md", by="critic") == "recorded"
        assert quiet.live_tickets() == [outer]
    finally:
        quiet.remove(outer.path)
