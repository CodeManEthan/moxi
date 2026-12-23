"""The alert of a run that has waited too long in the machine's check line: once per wait
past `check_lock.stall_notice_minutes`, to the round's lead (a lander's run: the
director), with the line read as the doctor reads it and each unreachable lane named;
through a fake comms and a moved clock, the line in the test's own state folder."""

from __future__ import annotations

import json
import os
import re
import time
from pathlib import Path
from types import SimpleNamespace

import pytest
from moxi import proc

from test_queue_batch import repo  # noqa: F401 -- fixtures

from moxi_rounds import (batching, check_line, check_wait, checking, opening, settings,
                         write)

MINUTES = 120
ROUND = "proj-a/x"


class Clock:
    def __init__(self, at: float = 1_000_000.0):
        self.at = at

    def __call__(self) -> float:
        return self.at


class Comms:
    """A fake comms API: `tell` records each call and answers `state` (`sent` by
    default); `retry_told` answers `retried` once; `told_records` answers `records`."""

    def __init__(self, state: str = "sent"):
        self.state = state
        self.tells: list[dict] = []
        self.retries: list[tuple] = []
        self.retried: tuple = ()
        self.records: tuple = ()
        self.reads: list = []

    def tell(self, module, name, key, to, text, **options):
        self.tells.append({"module": module, "name": name, "key": key, "to": to,
                           "text": text, **options})
        return SimpleNamespace(key=key, state=self.state, why="offline said",
                               reached=tuple(to) if self.state == "sent" else ())

    def retry_told(self, module, *, prefix=None):
        self.retries.append((module, prefix))
        out, self.retried = self.retried, ()
        return out

    def told_records(self, module, *, key=None, prefix=None):
        self.reads.append((module, key))
        return self.records


def lock() -> Path:
    path = checking.lock_file()
    path.parent.mkdir(parents=True, exist_ok=True)
    return path


def fields(name: str = ROUND, stage: str = "B2", **more) -> dict:
    return {**check_line.me(), write.ROUND: name, "stage": stage, "step": "check",
            "repo": "proj-a", **more}


def alert(comms, clock, said=None, **options) -> check_wait.Alert:
    options.setdefault("recipient", lambda _fields: "x-lead")
    return check_wait.Alert(lock(), minutes=MINUTES, comms=comms, clock=clock,
                            say=(said.append if said is not None else None), **options)


def waited(one, ticket, clock, *, minutes=MINUTES, unreached=None):
    """Poll once at the start, then once `minutes` later."""
    one(ticket, unreached)
    clock.at += minutes * 60
    one(ticket, unreached)


def holding(k: int, *, name="proj-a/y", stage="B1", output=None, since=None):
    """A holder record for place `k` naming this process, so it reads live."""
    record = {**check_line.me(), write.ROUND: name, "stage": stage, "step": "check",
              "repo": "proj-a", "check_lock": k}
    if output is not None:
        record["output"] = str(output)
    check_line.write_holder(check_line.slot_path(lock(), k), {
        **record, "since": since or time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime())})


# -- when it tells -------------------------------------------------------------------------

def test_a_wait_past_the_threshold_tells_its_rounds_lead_once_with_a_heads_up(fenced):
    comms, clock = Comms(), Clock()
    ticket = check_line.take(lock(), fields())
    one = alert(comms, clock)
    waited(one, ticket, clock)
    for _ in range(3):
        clock.at += 600
        one(ticket)
    [told] = comms.tells
    assert (told["module"], told["name"], told["to"]) == ("rounds", "rounds", ["x-lead"])
    since = check_line.ticket_at(ticket).fields["since"]
    assert told["key"] == ("check-wait", "proj-a", str(int(ticket.stem)), since)
    assert told["heads_up"] == "check of proj-a/x B2 waiting"
    assert told["text"].startswith("proj-a/x B2: its check has waited 2h in this "
                                   "machine's check line: 0 ahead, none running.")
    assert told["text"].endswith("Read the line: moxi doctor rounds")


def test_a_wait_that_ends_before_the_threshold_tells_nothing(fenced):
    comms, clock = Comms(), Clock()
    ticket = check_line.take(lock(), fields())
    waited(alert(comms, clock), ticket, clock, minutes=MINUTES - 1)
    assert comms.tells == []


def test_the_threshold_runs_from_the_waits_first_poll(fenced):
    comms, clock = Comms(), Clock()
    ticket = check_line.take(lock(), fields())
    one = alert(comms, clock)
    clock.at += 10 * MINUTES * 60
    one(ticket)
    assert comms.tells == []


def test_the_text_counts_ahead_and_running_from_the_line(fenced, tmp_path):
    for n in range(3):
        check_line.take(lock(), fields(f"proj-a/ahead{n}"))
    ticket = check_line.take(lock(), fields())
    check_line.take(lock(), fields("proj-a/behind"))
    output = tmp_path / "check-1.log"
    output.write_text("running\n", encoding="utf-8")
    holding(1, output=output)
    comms, clock = Comms(), Clock(time.time() - MINUTES * 60)
    waited(alert(comms, clock), ticket, clock)
    first = comms.tells[0]["text"].splitlines()[0]
    assert ": 3 ahead, 1 running (proj-a/y B1, since " in first
    assert ", last output " in first and "may be hung" not in first


def test_a_lander_ticket_ahead_counts_and_a_dead_one_does_not(fenced):
    check_line.take(lock(), fields("queue/proj-a", "b-1", first=True))
    check_line.take(lock(), {**fields("proj-a/gone"), "pid": 2 ** 22 + 7})
    ticket = check_line.take(lock(), fields())
    comms, clock = Comms(), Clock()
    waited(alert(comms, clock), ticket, clock)
    assert ": 1 ahead, none running." in comms.tells[0]["text"]


def test_a_holder_quiet_past_the_bound_reads_may_be_hung(fenced, tmp_path):
    output = tmp_path / "check-1.log"
    output.write_text("started\n", encoding="utf-8")
    old = time.time() - check_line.QUIET_S - 60
    os.utime(output, (old, old))
    holding(1, output=output)
    ticket = check_line.take(lock(), fields())
    comms, clock = Comms(), Clock(time.time())
    waited(alert(comms, clock), ticket, clock)
    assert "1 running (proj-a/y B1, since " in comms.tells[0]["text"]
    assert ", may be hung)." in comms.tells[0]["text"]


def test_a_held_command_is_named_and_never_reads_hung_from_its_start_alone(fenced):
    long_ago = time.gmtime(time.time() - check_line.QUIET_S - 60)
    check_line.write_holder(lock(), {**check_line.me(), "step": "hold", "name": "static",
                                     "repo": "proj-a"})
    path = check_line.holder_file(lock())
    path.write_text(json.dumps({**json.loads(path.read_text(encoding="utf-8")),
                                "since": time.strftime("%Y-%m-%dT%H:%M:%SZ", long_ago)}),
                    encoding="utf-8")
    ticket = check_line.take(lock(), fields())
    comms, clock = Comms(), Clock(time.time())
    waited(alert(comms, clock), ticket, clock)
    first = comms.tells[0]["text"].splitlines()[0]
    assert re.search(r"1 running \(hold static, since [^,]*\)\.$", first), first


def test_a_coordinated_wait_names_each_unreachable_lane(fenced):
    ticket = check_line.take(lock(), fields(lanes=["mini-1", "mini-3"]))
    comms, clock = Comms(), Clock()
    reason = "lane mini-1: ssh could not reach mini-1: Connection refused"
    waited(alert(comms, clock), ticket, clock, unreached={"mini-1": reason})
    lines = comms.tells[0]["text"].splitlines()
    assert lines[1] == ("Lanes: mini-1 doesn't answer: ssh could not reach mini-1: "
                        "Connection refused.")
    wait = check_line.ticket_at(ticket).fields["wait"]
    assert comms.tells[0]["key"][2] == wait


def test_a_wait_with_no_lane_unreached_has_no_lanes_line(fenced):
    ticket = check_line.take(lock(), fields(lanes=["mini-1"]))
    comms, clock = Comms(), Clock()
    waited(alert(comms, clock), ticket, clock, unreached={})
    assert not any(line.startswith("Lanes:")
                   for line in comms.tells[0]["text"].splitlines())


def test_a_landers_wait_goes_to_the_director_with_its_own_words(fenced):
    ticket = check_line.take(lock(), fields("queue/proj-a", "b-7", first=True))
    comms, clock = Comms(), Clock()
    seen = []

    def director(found):
        seen.append(found.get(write.ROUND))
        return "proj-director"

    waited(alert(comms, clock, recipient=director, lander=True), ticket, clock)
    [told] = comms.tells
    assert told["to"] == ["proj-director"] and seen == ["queue/proj-a"]
    assert told["text"].startswith("The lander of proj-a: its ci.local run of batch b-7 "
                                   "has waited 2h in this machine's check line")
    assert told["heads_up"] == "lander check of proj-a waiting"


# -- comms --------------------------------------------------------------------------------

def test_without_comms_the_lines_go_to_the_output_alone(fenced):
    ticket = check_line.take(lock(), fields())
    said: list[str] = []
    clock = Clock()
    one = alert(None, clock, said)
    waited(one, ticket, clock)
    assert said[0].startswith("proj-a/x B2: its check has waited 2h")
    assert said[-2] == "Read the line: moxi doctor rounds"
    assert said[-1] == "comms is not installed, so x-lead was not told"


def test_against_comms_without_the_heads_up_no_subject_is_passed(fenced):
    ticket = check_line.take(lock(), fields())
    comms, clock = Comms(), Clock()
    waited(alert(comms, clock, interface=4), ticket, clock)
    assert "heads_up" not in comms.tells[0]


def test_no_lead_recorded_tells_nobody_and_says_so(fenced):
    ticket = check_line.take(lock(), fields())
    comms, clock, said = Comms(), Clock(), []
    waited(alert(comms, clock, said, recipient=lambda _fields: None), ticket, clock)
    assert comms.tells == [] and said[-1] == "no lead is recorded, so nobody was told"


def test_a_send_comms_could_not_take_is_tried_again_while_the_wait_goes_on(fenced):
    ticket = check_line.take(lock(), fields())
    comms, clock, said = Comms("trying"), Clock(), []
    one = alert(comms, clock, said)
    waited(one, ticket, clock)
    key = comms.tells[0]["key"]
    clock.at += check_wait.RETRY_S - 1
    one(ticket)
    assert comms.retries == []
    clock.at += 1
    comms.retried = (SimpleNamespace(key=key, state="sent", why="", reached=("x-lead",)),)
    one(ticket)
    assert comms.retries == [("rounds", key)]
    assert said[-1] == "told x-lead"
    clock.at += 10 * check_wait.RETRY_S
    one(ticket)
    assert len(comms.retries) == 1 and len(comms.tells) == 1


def test_a_retry_that_writes_nothing_waits_its_turn(fenced):
    ticket = check_line.take(lock(), fields())
    comms, clock, said = Comms("trying"), Clock(), []
    one = alert(comms, clock, said)
    waited(one, ticket, clock)
    key = comms.tells[0]["key"]
    comms.records = (SimpleNamespace(key=key, state="trying", why="", reached=()),)
    clock.at += check_wait.RETRY_S
    lines = len(said)
    for _ in range(int(check_wait.RETRY_S * 2)):
        one(ticket)
        clock.at += 0.5
    assert comms.retries == [("rounds", key)] and comms.reads == [("rounds", key)]
    assert len(said) == lines
    one(ticket)
    assert len(comms.retries) == 2


def test_a_send_another_caller_posted_is_said_once(fenced):
    ticket = check_line.take(lock(), fields())
    comms, clock, said = Comms("trying"), Clock(), []
    one = alert(comms, clock, said)
    waited(one, ticket, clock)
    key = comms.tells[0]["key"]
    comms.records = (SimpleNamespace(key=key, state="sent", why="", reached=("x-lead",)),)
    clock.at += check_wait.RETRY_S
    one(ticket)
    assert said[-1] == "told x-lead"
    lines = len(said)
    clock.at += 10 * check_wait.RETRY_S
    one(ticket)
    assert len(comms.retries) == 1 and len(said) == lines


def test_an_alert_that_raises_never_ends_the_wait(fenced):
    ticket = check_line.take(lock(), fields())
    clock, said = Clock(), []

    def broken(_fields):
        raise RuntimeError("no round")

    waited(alert(Comms(), clock, said, recipient=broken), ticket, clock)
    assert said[-1] == "the check-line alert could not be made: no round"


# -- the lead, the setting and the wait it is called from ------------------------------------

def test_the_lead_is_the_rounds_own_else_the_projects(add_project, tmp_path, fenced):
    add_project("proj-a", notes_root=tmp_path / "notes")
    opening.open_round(ROUND, description="a placeholder round", by="builder-1",
                       lead="x-lead")
    assert check_wait.lead_name(ROUND) == "x-lead"
    assert check_wait.lead_name("proj-a/nothing-here") is None
    assert check_wait.lead_name("queue/proj-a") is None


def test_the_threshold_reads_its_setting(write_config):
    write_config("")
    assert check_wait.minutes(settings.load()) == 120
    write_config("[check_lock]\nstall_notice_minutes = 10\n")
    assert check_wait.minutes(settings.load()) == 10


@pytest.mark.parametrize("value", ["9", "1441", "0", "60.5", "true"])
def test_a_threshold_out_of_range_is_refused(value):
    with pytest.raises(Exception) as caught:
        settings.check_text(f"[check_lock]\nstall_notice_minutes = {value}\n")
    assert "check_lock.stall_notice_minutes" in str(caught.value)


class Stop(Exception):
    """Ends a wait from inside its poll."""


def test_a_wait_in_the_line_calls_on_poll_with_its_ticket(fenced, holder):
    other = holder(check_line.slot_path(lock(), 1))
    ident = proc.identity(other.pid)
    check_line.write_holder(check_line.slot_path(lock(), 1), {
        "pid": other.pid, "created": ident.started, write.ROUND: "proj-a/y", "stage": "B1",
        "step": "check", "repo": "proj-a", "check_lock": 1})
    comms, clock = Comms(), Clock()
    one = alert(comms, clock)
    polls: list[Path] = []

    def on_poll(ticket):
        polls.append(ticket)
        one(ticket)
        clock.at += MINUTES * 60
        if len(polls) == 2:
            raise Stop

    with pytest.raises(Stop):
        with check_line.slot(lock(), fields(), on_poll=on_poll):
            pass
    assert polls[0] == polls[1] and polls[0].parent == check_line.line_dir(lock())
    [told] = comms.tells
    assert ": 0 ahead, 1 running (proj-a/y B1, since " in told["text"]
    assert check_line.tickets(lock()) == []
    other.stdin.close()


def test_the_landers_alert_goes_to_the_projects_director(repo, write_config):  # noqa: F811
    write_config('[defaults]\ndirector = "proj-director"\n\n[check_lock]\n'
                 'stall_notice_minutes = 30\n\n[projects.proj-a]\nland = "queue"\n'
                 'check = { command = "make check", scoped = "make part {base}" }\n'
                 'ci = { workflows = ["ci.yml"], local = "none" }\n')
    lander = batching._Pass("proj-a", settings=settings.load(), candidate_ci=object(),
                            env=None, comms=None, say=lambda _line: None,
                            clock=lambda: 0.0)
    made = lander.new_alert()
    assert made.lander and made.minutes == 30
    assert made.recipient({write.ROUND: "queue/proj-a"}) == "proj-director"
    assert made.lock_path == checking.lock_file()


# -- time out of the line ------------------------------------------------------------------

def levels_read(readings: list[str | None], clock: Clock, said: list[str]):
    """A build's level as a waiting run reads it, from `readings` in turn (each a runs
    value, or None for no level), the last kept once they are used up; its clock and its
    sleeps are `clock`'s. Made at the test's run, so the module still loads where
    `checking` has no level watch."""

    class Levels(checking._LevelWatch):
        def __init__(self):
            super().__init__(None, ROUND, "B2", None, say=said.append)
            self.readings = list(readings)

        def read(self) -> None:
            self.read_at = clock()
            runs = self.readings.pop(0) if len(self.readings) > 1 else self.readings[0]
            self.placed = None if runs is None else {
                "level": "stop", "as_set": {"runs": runs}, "rank": 0, "less": 2}

    return Levels()


def test_the_alert_counts_none_of_the_time_out_of_the_line_and_starts_again(
        fenced, monkeypatch):
    comms, clock, said = Comms(), Clock(), []
    monkeypatch.setattr(checking, "_monotonic", clock)
    monkeypatch.setattr(checking, "_sleep", lambda seconds: setattr(
        clock, "at", clock.at + seconds))
    out_s = 3 * MINUTES * 60
    reads = int(out_s // checking.LEVEL_READ_S)
    watch = levels_read([None, "never", *["never"] * reads, None], clock, said)
    watch.read()
    one = alert(comms, clock)
    ticket = check_line.take(lock(), fields())
    assert watch.poll(lock(), one, ticket) is None

    clock.at += checking.LEVEL_READ_S
    again = watch.poll(lock(), one, ticket)

    assert again is not None
    assert [one.path for one in check_line.tickets(lock())] == [again]
    assert comms.tells == [] and len(said) == 2
    assert said[0].startswith(f"{ROUND} B2 is stop, so its check waits out of")
    assert said[1] == f"{ROUND} B2 is at no level now, so its check takes a ticket in the " \
                      "line again"
    started = clock.at
    one(again)
    clock.at = started + MINUTES * 60 - 1
    one(again)
    assert comms.tells == []
    clock.at = started + MINUTES * 60
    one(again)
    [told] = comms.tells
    assert told["text"].startswith(f"{ROUND} B2: its check has waited 2h in this")
    assert told["key"][2] == str(int(again.stem))
