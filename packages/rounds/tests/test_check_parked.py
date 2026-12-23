"""A check whose build is parked, released or moved: the check of a parked build is
refused before anything runs, is pushed or is asked for; a check that waits in the line
reads its build's level again, leaves the line while the build is parked and takes a
ticket again once it is not, and moves its ticket when the level or rank changes; a check
that holds a place runs to its end. What a level declared decides, never its name. Every
lock is in the test's own state folder; the level is read again at a pace of the test's
own."""

from __future__ import annotations

import json
import shlex
import subprocess
import sys
import threading
from pathlib import Path

import pytest
from moxi import proc
from moxi_dev.testing import PROC_WAIT_S, wait_for
from quiet_kit import is_free, update  # noqa: F401 -- fixture
from test_check import PASS, ROUND, _WAITER, build, declare, ran, waiters  # noqa: F401 -- fixtures
from test_check_by_ci import configure, made, stub  # noqa: F401 -- fixtures
from test_check_choice import SILENT, places  # noqa: F401 -- a fixture
from test_check_count import fake  # noqa: F401 -- fixture
from test_check_driver import build_lock, listed  # noqa: F401 -- a fixture
from test_check_wait_ended import ended_by, result  # noqa: F401 -- a fixture
from test_lane_check import WAITING_HERE, lanes  # noqa: F401 -- fixtures
from test_precheck_owed import kit  # noqa: F401 -- fixture
from test_queue_join import no_lander_process, repo  # noqa: F401 -- fixtures

from moxi_rounds import (check_driver, check_line, checking, cloud_check, folders, log,
                         precheck_owed, prechecking, queue_log, quiet, sending, write)
from moxi_rounds import settings as own
from moxi_rounds.cli import main
from moxi_rounds.errors import BadArgument, Refused

PY = sys.executable
#: The line a check says once it leaves the line, and once it takes a ticket again.
LEAVES = "so its check waits out of this machine's check line"
COMES_BACK = "so its check takes a ticket in the line again"
#: The levels of a config whose never level is not called parked, and whose level
#: called parked runs batched.
RENAMED = """
[levels.top]
order = 1
runs = "alone"
[levels.middle]
order = 2
runs = "batched"
plain = true
[levels.parked]
order = 3
runs = "batched"
[levels.stop]
order = 4
runs = "never"
[kinds.work]
level = "middle"
"""


@pytest.fixture(autouse=True)
def fast(monkeypatch):
    """The level read again every 50 ms, and the line read every 20 ms."""
    monkeypatch.setattr(checking, "LEVEL_READ_S", 0.05)
    monkeypatch.setattr(check_line, "LINE_POLL_S", 0.02)


def set_level(path: Path, level: str, runs: str = "batched", *, side: str = "plain",
              rank: int = 0) -> None:
    """Record the build of B1 at `level`, as `build.level` keeps it."""
    log.append(path, queue_log.LEVEL, {
        "stage": "B1", "level": level,
        "as_set": {"runs": runs, "lands_while_paused": False, "side": side},
        "rank": rank, "by": "lead"}, by="lead")


def park(path: Path, name: str = "parked") -> None:
    set_level(path, name, "never", side="after")


def release(path: Path, name: str = "normal") -> None:
    set_level(path, name)


def refusal(name: str = "parked") -> tuple[str, str]:
    return (f"{ROUND} B1 is {name}, so it runs no check",
            f"release it with moxi rounds mark {ROUND} B1 --level LEVEL --reason TEXT")


def lock() -> Path:
    return checking.lock_file()


def nothing_left() -> bool:
    return (not check_line.tickets(lock()) and not check_line.away_tickets(lock())
            and check_line.holder(lock()) is None)


@pytest.fixture
def marked(declare, tmp_path):
    """The check: it writes a marker file when it runs."""
    marker = tmp_path / "check-ran"
    declare(f"from pathlib import Path; Path({str(marker)!r}).write_text('ran')")
    return marker


# -- the refusal ---------------------------------------------------------------------------

@pytest.mark.parametrize("how", [
    {}, {"full": True}, {"step": "staging"}, {"lane": "far"}, {"wait": False},
    {"if_due": True}, {"urgent": True}, {"first": True}],
    ids=["check", "full", "step", "lane", "no-wait", "if-due", "here", "first"])
def test_a_parked_builds_check_is_refused_with_nothing_run(build, marked, how):
    path, _tree, _made = build
    park(path)

    with pytest.raises(Refused) as caught:
        checking.check(ROUND, "B1", by="coder", **how)

    [unmet] = caught.value.unmet
    assert (unmet.reason, unmet.fix) == refusal()
    assert not marked.exists() and ran(path) == [] and nothing_left()


def test_the_verb_refuses_a_parked_builds_check(build, marked, capsys):
    path, _tree, _made = build
    park(path)
    assert main(["check", ROUND, "B1"]) != 0
    assert refusal()[0] in capsys.readouterr().err
    assert not marked.exists() and ran(path) == []


def test_the_refusal_names_the_builds_own_level(build, marked, write_config):
    path, _tree, _made = build
    command = shlex.join([PY, "-c", "print('ran')"])
    write_config(f"[projects.proj-a]\ncheck = {{ command = {json.dumps(command)} }}\n"
                 f"{RENAMED}")
    park(path, "stop")
    with pytest.raises(Refused) as caught:
        checking.check(ROUND, "B1", by="coder")
    assert (caught.value.unmet[0].reason, caught.value.unmet[0].fix) == refusal("stop")
    set_level(path, "parked", side="after")
    assert checking.check(ROUND, "B1", by="coder").passed


def test_a_level_that_runs_lets_the_check_run_and_a_release_ends_the_refusal(
        build, marked):
    path, _tree, _made = build
    park(path)
    with pytest.raises(Refused):
        checking.check(ROUND, "B1", by="coder")
    release(path)
    assert checking.check(ROUND, "B1", by="coder").passed and marked.exists()


def test_if_due_answers_with_a_run_at_the_tip_before_the_refusal(build, marked):
    path, tree, _made = build
    assert checking.check(ROUND, "B1", by="coder").passed
    marked.unlink()
    park(path)

    found = checking.check(ROUND, "B1", by="coder", if_due=True)

    assert isinstance(found, checking.NotRun) and found.commit == tree.rev()
    assert found.run is not None and not marked.exists() and len(ran(path)) == 1
    with pytest.raises(Refused):
        checking.check(ROUND, "B1", by="coder")


def test_a_parked_builds_check_by_ci_pushes_and_reads_nothing(made, tmp_path, stub):
    path, tree, bare = made()
    park(path)

    with pytest.raises(Refused) as caught:
        checking.check(ROUND, "B1", by="coder")

    assert (caught.value.unmet[0].reason, caught.value.unmet[0].fix) == refusal()
    assert [one for one in log.read(path) if one["type"] in ("ci.read", checking.RAN)] == []
    pushed = subprocess.run(["git", "-C", str(bare), "for-each-ref", "refs/heads/ci"],
                            capture_output=True, text=True, check=True).stdout
    assert pushed == ""
    assert not (tmp_path / "local-ran").exists() and not (tmp_path / "scoped-ran").exists()


@pytest.mark.parametrize("how", [{}, {"if_due": True}, {"ask_again": True}],
                         ids=["check", "if-due", "again"])
def test_a_parked_builds_check_in_a_cloud_session_asks_for_nothing(
        made, write_config, tmp_path, how):
    scoped = shlex.join([PY, "-c", "print('scoped')"])
    write_config(f'[projects.proj-a]\nland = "queue"\ncheck_by = "cloud"\n'
                 f'check = {{ command = "make check", scoped = {json.dumps(scoped)}, '
                 f'precheck = "false", precheck_run = "false", settings = "false" }}\n')
    path, _tree, _bare = made()
    park(path)

    with pytest.raises(Refused) as caught:
        checking.check(ROUND, "B1", by="coder", **how)

    assert (caught.value.unmet[0].reason, caught.value.unmet[0].fix) == refusal()
    assert [one for one in log.read(path) if one["type"] == cloud_check.REQUESTED] == []


@pytest.mark.parametrize("flag", ["--here", "--urgent"])
def test_here_and_urgent_are_refused_for_a_check_in_a_cloud_session(
        made, write_config, capsys, flag):
    write_config('[projects.proj-a]\nland = "queue"\ncheck_by = "cloud"\n'
                 'check = { command = "make check", scoped = "make check --base {base}", '
                 'precheck = "false", precheck_run = "false", settings = "false" }\n')
    path, _tree, _bare = made()
    with pytest.raises(BadArgument, match=r"takes no --here \(or --urgent\) or --lane"):
        checking.check(ROUND, "B1", by="coder", urgent=True)
    assert main(["check", ROUND, "B1", flag]) == 2
    assert "takes no --here (or --urgent) or --lane" in capsys.readouterr().err
    assert [one for one in log.read(path) if one["type"] == cloud_check.REQUESTED] == []


def test_a_parked_builds_precheck_is_refused_with_no_ticket(build, kit, capsys):
    path, _tree, _made = build
    kit.plan("tests:a")
    park(path)

    with pytest.raises(Refused) as caught:
        precheck_owed.one_part(ROUND, "B1", by="coder")

    assert (caught.value.unmet[0].reason, caught.value.unmet[0].fix) == refusal()
    assert main(["precheck", ROUND, "B1"]) != 0
    assert refusal()[0] in capsys.readouterr().err
    assert kit.calls() == [] and nothing_left()
    assert [one for one in log.read(path) if one["type"] == prechecking.RAN] == []


def test_a_parked_builds_precheck_inside_a_held_place_is_refused_too(
        build, kit, capsys, monkeypatch):
    path, _tree, _made = build
    kit.plan("tests:a")
    park(path)
    with check_line.slot(lock(), {**check_line.me(), "step": "hold", "name": "mine",
                                  "repo": "proj-a"}) as taken:
        monkeypatch.setenv(proc.RUN_TAG_ENV, taken.tag)

        with pytest.raises(Refused) as caught:
            precheck_owed.one_part(ROUND, "B1", by="coder")

        assert (caught.value.unmet[0].reason, caught.value.unmet[0].fix) == refusal()
        assert main(["precheck", ROUND, "B1"]) != 0
        assert refusal()[0] in capsys.readouterr().err
        assert kit.calls() == [] and check_line.tickets(lock()) == []
        assert [one for one in log.read(path) if one["type"] == prechecking.RAN] == []
        release(path)
        assert precheck_owed.one_part(ROUND, "B1", by="coder").exit_code == prechecking.PASSED


# -- the level on every ticket -------------------------------------------------------------

@pytest.mark.parametrize("given, stands", [
    ("priority", (-1, 3)), ("urgent", (None, None)), (None, (None, None))],
    ids=["priority", "old-urgent", "none"])
def test_each_part_of_an_owed_precheck_carries_the_builds_level(build, kit, given, stands):
    path, _tree, _made = build
    kit.plan("static:tags", "tests:a")
    if given == "priority":
        set_level(path, "priority", side="before", rank=3)
    elif given == "urgent":
        log.append(path, queue_log.URGENT, {"stage": "B1", "by": "fixer"}, by="fixer")

    done = checking.check(ROUND, "B1", by="coder", if_due=True)

    assert done.passed and kit.ran() == ["static:tags", "tests:a", "check"]
    for call in kit.calls():
        [held] = call["held"]
        assert (held.get("level_order"), held.get("rank")) == stands


def test_a_parts_ticket_carries_the_builds_level_as_it_waits(build, kit, holder):
    path, _tree, _made = build
    kit.plan("tests:a")
    set_level(path, "low", side="after", rank=-4)
    held = holder(lock())
    seen: list[dict] = []

    def say(line: str) -> None:
        if line.startswith("waiting for the machine's check lock") and not seen:
            [mine] = check_line.tickets(lock())
            seen.append(dict(mine.fields))
            held.stdin.close()

    assert checking.check(ROUND, "B1", by="coder", if_due=True, say=say).passed
    [fields] = seen
    assert (fields["step"], fields["level_order"], fields["rank"]) == ("precheck", 1, -4)


def test_a_wait_with_lanes_carries_the_builds_level(build, lanes, holder):
    path, _tree, _made = build
    lanes.configure()
    set_level(path, "priority", side="before", rank=2)
    held = holder(lock())
    holder(lanes.lane.lock)
    seen: list[dict] = []

    def say(line: str) -> None:
        if line.startswith(WAITING_HERE) and not seen:
            [mine] = check_line.tickets(lock())
            seen.append(dict(mine.fields))
            held.stdin.close()

    done = checking.check(ROUND, "B1", by="coder", say=say)

    assert done.passed and done.lane is None
    [fields] = seen
    assert (fields["lanes"], fields["level_order"], fields["rank"]) == (["far"], -1, 2)


# -- a waiting check whose build is parked, released or moved ------------------------------

@pytest.mark.parametrize("never", ["parked", "stop"], ids=["shipped", "renamed"])
def test_a_waiting_check_leaves_the_line_while_parked_and_comes_back(
        build, declare, holder, waiters, write_config, never):
    path, _tree, _made = build
    script = declare(PASS)
    if never != "parked":
        command = shlex.join([PY, str(script)])
        write_config(f"[projects.proj-a]\ncheck = {{ command = {json.dumps(command)} }}\n"
                     f"{RENAMED}")
    held = holder(lock())
    said: list[str] = []
    other: list = []

    def say(line: str) -> None:
        said.append(line)
        if line.startswith("waiting for the machine's check lock") and not other:
            other.append(waiters.start("proj-a/other"))
            park(path, never)
        elif LEAVES in line:
            assert [one.fields["round"] for one in check_line.tickets(lock())] == [
                "proj-a/other"]
            held.stdin.close()
            assert other[0].wait(timeout=PROC_WAIT_S) == 0
            assert waiters.taken() == ["proj-a/other"]
            release(path, "middle" if never != "parked" else "normal")

    done = checking.check(ROUND, "B1", by="coder", say=say)

    assert done.passed and len(ran(path)) == 1
    assert [line for line in said if LEAVES in line] == [
        f"{ROUND} B1 is {never}, {LEAVES}, reading its level every 0.05 s"]
    assert sum(COMES_BACK in line for line in said) == 1
    assert nothing_left()


def test_a_waiting_check_with_lanes_gives_its_lanes_up_while_parked(build, lanes, holder):
    path, _tree, _made = build
    lanes.configure()
    held = holder(lock())
    holder(lanes.lane.lock)
    said: list[str] = []
    seen: list = []

    def say(line: str) -> None:
        said.append(line)
        if line.startswith(WAITING_HERE) and not seen:
            seen.append(check_line.ticket_at(check_line.tickets(lock())[0].path).fields)
            park(path)
        elif LEAVES in line:
            seen.append((check_line.tickets(lock()), check_line.lane_owners(lock())))
            release(path)
        elif COMES_BACK in line:
            held.stdin.close()

    done = checking.check(ROUND, "B1", by="coder", say=say)

    assert done.passed and done.lane is None and len(ran(path)) == 1
    _first, (tickets, owners) = seen
    assert tickets == [] and owners == {}
    assert sum(LEAVES in line for line in said) == 1
    assert nothing_left()


def test_between_two_parts_of_a_precheck_a_parked_build_waits_and_is_not_refused(
        build, kit):
    path, _tree, _made = build
    kit.plan("static:tags", "tests:a")
    said: list[str] = []

    def say(line: str) -> None:
        said.append(line)
        if line == "static:tags: let check lock 1 go":
            park(path)
        elif LEAVES in line:
            assert nothing_left()
            release(path)

    done = checking.check(ROUND, "B1", by="coder", if_due=True, say=say)

    assert done.passed and kit.ran() == ["static:tags", "tests:a", "check"]
    assert sum(LEAVES in line for line in said) == 1
    assert sum(COMES_BACK in line for line in said) == 1


def test_a_build_parked_between_two_parts_waits_out_of_the_queues_command_count(
        build, kit, fake):
    path, _tree, _made = build
    kit.plan("static:tags", "tests:a")
    asked: list[list[str]] = []

    def say(line: str) -> None:
        if line == "static:tags: let check lock 1 go":
            park(path)
        elif LEAVES in line:
            asked.append(list(fake.calls))
            release(path)

    done = checking.check(ROUND, "B1", by="coder", if_due=True, say=say)

    assert done.passed and kit.ran() == ["static:tags", "tests:a", "check"]
    # Out of the count before the wait, and back in, its place held, before the part runs.
    assert asked == [["leave"]] and fake.calls == ["leave", "rejoin:True"]


def test_an_update_while_a_waiting_checks_build_is_parked_goes_first_once_it_is_released(
        build, declare, holder, update):
    """Started again while its build is parked, the check would be refused: it waits on."""
    path, _tree, _made = build
    declare(PASS)
    update.locks = []
    holder(lock())
    seen: list[str] = []

    def say(line: str) -> None:
        if line.startswith("waiting for the machine's check lock") and not seen:
            seen.append("waits")
            park(path)
        elif LEAVES in line:
            seen.append("leaves")
            assert quiet.live_tickets() == [] and not check_line.tickets(lock())
            update.start()
            threading.Timer(0.3, release, [path]).start()
        elif COMES_BACK in line:
            seen.append("comes back")
            assert update.held == []

    with pytest.raises(quiet.Restarted):
        checking.check(ROUND, "B1", by="coder", say=say)

    assert seen == ["waits", "leaves", "comes back"]
    assert update.was_met() and ran(path) == []


def test_a_waiting_checks_ticket_moves_with_its_builds_level_and_rank(
        build, declare, holder):
    path, _tree, _made = build
    declare(PASS)
    held = holder(lock())
    seen: list[dict] = []

    def say(line: str) -> None:
        if line.startswith("waiting for the machine's check lock") and not seen:
            seen.append(dict(check_line.tickets(lock())[0].fields))
            set_level(path, "priority", side="before", rank=5)
        elif "so its ticket moves there in the check line" in line:
            seen.append(dict(check_line.tickets(lock())[0].fields))
            held.stdin.close()

    done = checking.check(ROUND, "B1", by="coder", say=say)

    assert done.passed
    before, after = seen
    assert "level_order" not in before and (after["level_order"], after["rank"]) == (-1, 5)
    assert {key: value for key, value in after.items()
            if key not in ("level_order", "rank", "waiting_on", "waiting_since")} == {
        key: value for key, value in before.items()
        if key not in ("waiting_on", "waiting_since")}


def test_a_read_of_the_level_that_fails_keeps_the_level_read_last(build, holder):
    path, _tree, _made = build
    set_level(path, "priority", side="before", rank=2)
    home = folders.home("proj-a", own.load())
    where = write.Where(home.project, home.rounds_dir, path.parent.name)
    watch = checking._LevelWatch(where, ROUND, "B1", own.load(), wait_s=0.1)
    watch.read()
    assert watch.stands() == (-1, 2) and not watch.parked
    round_lock = write.round_lock("proj-a", path.parent.name)
    round_lock.parent.mkdir(parents=True, exist_ok=True)
    locked = holder(round_lock)
    park(path)

    watch.read()

    assert watch.stands() == (-1, 2) and not watch.parked
    locked.stdin.close()
    locked.wait(timeout=PROC_WAIT_S)
    watch.read()
    assert watch.parked and watch.stands() == (2, 0)


def test_the_time_out_of_the_line_starts_no_stall_clock(build, declare, holder,
                                                         monkeypatch):
    """Parked past the line's stall limit, a wait is not ended by it: the clocks of
    the line and of the check move on by each sleep, none of it slept."""
    path, _tree, _made = build
    declare(PASS)
    held = holder(lock())
    clock = [0.0]
    parked_at: list[float] = []

    def sleep(seconds: float) -> None:
        clock[0] += seconds
        threading.Event().wait(0.001)
        if (len(parked_at) == 1
                and clock[0] - parked_at[0] >= check_line.STALL_S + 600):
            parked_at.append(clock[0])
            release(path)

    for module in (check_line, checking):
        monkeypatch.setattr(module, "_monotonic", lambda: clock[0])
        monkeypatch.setattr(module, "_sleep", sleep)
    monkeypatch.setattr(checking, "LEVEL_READ_S", 30.0)
    monkeypatch.setattr(check_line, "LINE_POLL_S", 0.5)
    said: list[str] = []

    def say(line: str) -> None:
        said.append(line)
        if line.startswith("waiting for the machine's check lock") and not parked_at:
            park(path)
            parked_at.append(clock[0])
        elif COMES_BACK in line:
            threading.Timer(0.2, held.stdin.close).start()

    done = checking.check(ROUND, "B1", by="coder", say=say)

    assert done.passed and len(ran(path)) == 1
    assert parked_at[1] - parked_at[0] >= check_line.STALL_S
    assert not any("stalled" in line or "has waited" in line for line in said)


def test_a_check_that_holds_its_place_runs_to_its_end_though_its_build_is_parked(
        build, declare, tmp_path):
    path, _tree, _made = build
    started, go = tmp_path / "started", tmp_path / "go"
    declare(f"""
        import time
        from pathlib import Path
        Path({str(started)!r}).write_text("started")
        while not Path({str(go)!r}).exists():
            time.sleep(0.02)
        print("the check passed")
        """)

    def park_meanwhile() -> None:
        wait_for(started.exists, PROC_WAIT_S, what="the check's start")
        park(path)
        go.write_text("go")

    thread = threading.Thread(target=park_meanwhile, daemon=True)
    thread.start()
    done = checking.check(ROUND, "B1", by="coder")
    thread.join(PROC_WAIT_S)

    assert done.passed and len(ran(path)) == 1 and nothing_left()
    with pytest.raises(Refused):
        checking.check(ROUND, "B1", by="coder")


def test_no_build_level_line_reads_no_level_config(build, declare, monkeypatch):
    """With no level on record, the levels' config is never read."""
    from moxi_rounds import levels

    path, _tree, _made = build
    declare(PASS)

    def configured(_settings=None):
        raise AssertionError("the levels' config was read")

    monkeypatch.setattr(levels, "configured", configured)
    assert checking.check(ROUND, "B1", by="coder").passed


# -- in a project that names the machines of its checks ------------------------------------

def test_a_parked_builds_check_is_refused_before_it_waits_for_the_builds_lock(
        listed, holder):
    holder(build_lock())
    park(listed)
    with pytest.raises(Refused) as caught:
        checking.check(ROUND, "B1", by="coder")
    assert caught.value.unmet[0].reason == refusal()[0]
    assert ran(listed) == [] and nothing_left()


def test_a_result_ends_the_wait_of_a_parked_builds_check(
        listed, holder, result, monkeypatch):
    """Out of the line too, a result another command records at the tip ends the wait."""
    monkeypatch.setattr(check_driver, "RESULT_POLL_S", 0.0)
    holder(lock())
    added: list[dict] = []
    said: list[str] = []

    def say(line: str) -> None:
        said.append(line)
        if line.startswith("waiting for the machine's check lock"):
            park(listed)
        elif LEAVES in line:
            added.append(result(4))

    assert ended_by(checking.check(ROUND, "B1", by="coder", say=say), added[0])
    assert len(ran(listed)) == 1 and is_free(build_lock())
    assert not any(COMES_BACK in line for line in said)


def test_a_result_ends_the_wait_of_a_build_parked_before_its_check_took_a_ticket(
        listed, holder, result, monkeypatch):
    monkeypatch.setattr(check_driver, "RESULT_POLL_S", 0.0)
    other = holder(build_lock())
    added: list[dict] = []

    def say(line: str) -> None:
        if line.startswith("waiting for another check of"):
            park(listed)
            other.stdin.close()
        elif LEAVES in line:
            assert nothing_left()
            added.append(result())

    assert ended_by(checking.check(ROUND, "B1", by="coder", say=say), added[0])
    assert len(ran(listed)) == 1


def test_a_lane_not_yet_heard_as_its_build_is_parked_still_goes_before_this_machine(
        build, places, monkeypatch):
    """The lane's time to answer ran while its poll was closed: it is asked afresh, and
    holds this machine back until it has had its say."""
    path, _tree, _made = build
    places.first.ssh = SILENT
    allowance_s = 5.0

    def answers_within(seconds: float) -> None:
        monkeypatch.setattr(sending, "ANSWER_WAIT_S",
                            seconds - places.first.table["connect_timeout_s"])

    answers_within(allowance_s)
    places.set('["first", "here"]')
    ask = sending.PollSession.ask
    asked: list[float] = []
    said: list[str] = []

    def asking(self, *args):
        ask(self, *args)
        asked.append(checking._monotonic())
        if len(asked) == 1:
            park(path)

    monkeypatch.setattr(sending.PollSession, "ask", asking)

    def say(line: str) -> None:
        said.append(line)
        if LEAVES in line:
            answers_within(0.5)
            threading.Timer(allowance_s + 0.1, release, [path]).start()

    done = checking.check(ROUND, "B1", by="coder", say=say)

    assert done.passed and sum(LEAVES in line for line in said) == 1
    [event] = ran(path)
    assert event["place"] == "here" and len(asked) == 2
    [over] = event["passed_over"]
    assert over["place"] == "first" and "gave no answer" in over["why"]
