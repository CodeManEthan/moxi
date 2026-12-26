"""`moxi services stop` and `restart` of slots' server: what is in use in its slots is
read through a fake slots API, the operator's own run is asked, every other run is
refused unless it gives `--force`, and other rows are acted on as before.

The fake slots module (`fake_slots`) sits in the test's site, so services loads it as it
loads the real one, and the supervisor is the fake `moxi.units`. No test reaches a real
slots server, a supervisor, a slot or tmux.
"""

from __future__ import annotations

import io
import sys

import pytest

from moxi_services import cli, slotsuse

from fake_slots import FakeSlots, Job, Slot, install
from fake_units import Unit

SERVER = "slots/server"
OTHER = "notes/sync"


@pytest.fixture
def slots(site, fake):
    """slots installed, its server running, nothing in its slots; and notes' daemon, a
    row whose stop ends nothing in them."""
    fake.modules[("slots", "server")] = Unit("daemon", enabled=True, active=True)
    site.module("notes", 'SUMMARY = "notes"\n'
                         'DAEMONS = {"sync": {"command": "moxi-notes-sync"}}\n')
    fake.modules[("notes", "sync")] = Unit("daemon", enabled=True, active=True)
    return install(site, FakeSlots())


@pytest.fixture(params=["stop", "restart"])
def verb(request):
    return request.param


class Answers(io.StringIO):
    """Standard input that gives `lines` one at a time, running `then[i]`, when there is
    one, as the i-th line is read, as a slot that fills while the question stands."""

    def __init__(self, lines: str, then=()):
        super().__init__(lines)
        self.then = list(then)
        self.reads = 0

    def readline(self, *args):
        line = super().readline(*args)
        if self.reads < len(self.then):
            self.then[self.reads]()
        self.reads += 1
        return line


def answering(monkeypatch, text: str, then=()) -> Answers:
    stdin = Answers(text, then)
    monkeypatch.setattr(sys, "stdin", stdin)
    return stdin


def run(capsys, *argv):
    code = cli.main(list(argv))
    out, err = capsys.readouterr()
    return code, out, err


def acted(fake, act: str, module: str = "slots") -> list:
    return [c for c in fake.calls if c[0] == act and c[1] == module]


def test_a_stop_with_nothing_in_use_goes_and_asks_nothing(slots, fake, verb, capsys,
                                                          monkeypatch):
    stdin = answering(monkeypatch, "n\n")
    code, out, _ = run(capsys, verb, SERVER)
    assert code == 0
    assert acted(fake, verb)
    assert stdin.reads == 0 and "[y/N]" not in out
    assert slots.calls == ["list_slots", "jobs"]


def test_a_session_in_use_is_counted_and_a_yes_goes(slots, fake, verb, capsys,
                                                    monkeypatch):
    slots.slots = [Slot(1, state="occupied", label="fix the tests")]
    answering(monkeypatch, "y\n")
    code, out, _ = run(capsys, verb, SERVER)
    assert code == 0
    assert ("Stopping slots' server ends 1 session, 0 open slots and 0 jobs in its slots."
            in out)
    assert cli.ENDS_QUESTION[verb] in out
    assert len(acted(fake, verb)) == 1


@pytest.mark.parametrize("answer", ["n\n", "\n", ""], ids=["no", "blank", "end"])
def test_a_no_or_the_end_of_the_input_acts_on_nothing(slots, fake, verb, capsys,
                                                      monkeypatch, answer):
    slots.slots = [Slot(1, state="occupied")]
    answering(monkeypatch, answer)
    code, _, err = run(capsys, verb, SERVER)
    assert code == 3
    assert f"{SERVER}: nothing {cli.ENDS_PAST[verb]}" in err
    assert not acted(fake, verb)


def test_more_in_use_after_the_yes_is_said_and_asked_again(slots, fake, verb, capsys,
                                                          monkeypatch):
    slots.slots = [Slot(1, state="occupied")]

    def second_session():
        slots.slots = [Slot(1, state="occupied"), Slot(2, state="occupied")]

    stdin = answering(monkeypatch, "y\ny\n", then=[second_session])
    code, out, _ = run(capsys, verb, SERVER)
    assert code == 0
    assert stdin.reads == 2
    assert cli.ENDS_CHANGED in out
    assert "ends 2 sessions, 0 open slots and 0 jobs" in out
    assert len(acted(fake, verb)) == 1


def test_more_in_use_after_the_yes_then_a_no_acts_on_nothing(slots, fake, verb, capsys,
                                                            monkeypatch):
    slots.slots = [Slot(1, state="occupied")]

    def a_job():
        slots.running = [Job("build")]

    answering(monkeypatch, "y\nn\n", then=[a_job])
    code, out, _ = run(capsys, verb, SERVER)
    assert code == 3
    assert "ends 1 session, 0 open slots and 1 job" in out
    assert not acted(fake, verb)


def test_less_in_use_after_the_yes_goes(slots, fake, verb, capsys, monkeypatch):
    slots.slots = [Slot(1, state="occupied"), Slot(2, idle=False)]

    def one_left():
        slots.slots = [Slot(1, state="occupied")]

    stdin = answering(monkeypatch, "y\n", then=[one_left])
    code, _, _ = run(capsys, verb, SERVER)
    assert code == 0 and stdin.reads == 1
    assert len(acted(fake, verb)) == 1


def test_another_run_is_refused_and_told_the_flag(slots, fake, verb, capsys, monkeypatch,
                                                  person):
    person["answer"] = False
    slots.running = [Job("build")]
    stdin = answering(monkeypatch, "y\n")
    code, out, err = run(capsys, verb, SERVER)
    assert code == 3
    assert stdin.reads == 0 and out == ""
    assert "ends 0 sessions, 0 open slots and 1 job" in err
    assert f"moxi services {verb} --force {SERVER}" in err
    assert not acted(fake, verb)


def test_another_run_with_the_flag_goes_without_reading(slots, fake, verb, capsys,
                                                         person):
    person["answer"] = False
    slots.slots = [Slot(1, state="occupied")]
    code, _, _ = run(capsys, verb, SERVER, "--force")
    assert code == 0
    assert len(acted(fake, verb)) == 1
    assert slots.calls == []


def test_a_person_test_that_fails_is_another_run(slots, fake, verb, capsys, person):
    person["answer"] = RuntimeError("no process walk")
    slots.slots = [Slot(1, state="occupied")]
    code, _, err = run(capsys, verb, SERVER)
    assert code == 3 and "--force" in err
    assert not acted(fake, verb)


def test_unread_slots_are_refused_to_another_run_with_no_number(slots, fake, verb,
                                                                capsys, person):
    person["answer"] = False
    slots.ok, slots.why = False, "tmux did not answer"
    code, _, err = run(capsys, verb, SERVER)
    assert code == 3
    assert slotsuse.SLOTS_UNREAD in err and "tmux did not answer" in err
    assert "session" not in err.replace("end sessions", "")
    assert "--force" in err
    assert not acted(fake, verb)
    code, _, _ = run(capsys, verb, SERVER, "--force")
    assert code == 0 and len(acted(fake, verb)) == 1


def test_unread_slots_are_asked_of_the_person(slots, fake, verb, capsys, monkeypatch):
    slots.jobs_raise = RuntimeError("no server")
    answering(monkeypatch, "n\n")
    code, out, _ = run(capsys, verb, SERVER)
    assert code == 3 and slotsuse.SLOTS_UNREAD in out
    assert not acted(fake, verb)
    answering(monkeypatch, "y\n")
    code, _, _ = run(capsys, verb, SERVER)
    assert code == 0 and len(acted(fake, verb)) == 1


def test_a_count_shown_that_can_no_longer_be_read_is_asked_again(slots, fake, verb,
                                                                 capsys, monkeypatch):
    slots.slots = [Slot(1, state="occupied")]

    def unread():
        slots.ok = False

    stdin = answering(monkeypatch, "y\ny\n", then=[unread])
    code, out, _ = run(capsys, verb, SERVER)
    assert code == 0 and stdin.reads == 2
    assert slotsuse.SLOTS_UNREAD in out
    assert len(acted(fake, verb)) == 1


def test_a_refusal_with_several_ids_acts_on_none(slots, fake, verb, capsys, person):
    person["answer"] = False
    slots.slots = [Slot(1, state="occupied")]
    code, _, err = run(capsys, verb, OTHER, SERVER)
    assert code == 3
    assert f"--force {OTHER} {SERVER}" in err
    assert not acted(fake, verb) and not acted(fake, verb, "notes")


def test_the_question_comes_before_any_id_is_acted_on(slots, fake, verb, capsys,
                                                      monkeypatch):
    slots.slots = [Slot(1, state="occupied")]
    seen = []

    def look():
        seen.append(len(acted(fake, verb, "notes")))

    answering(monkeypatch, "n\n", then=[look])
    code, _, _ = run(capsys, verb, OTHER, SERVER)
    assert code == 3 and seen == [0]
    assert not acted(fake, verb) and not acted(fake, verb, "notes")


def test_a_yes_with_several_ids_acts_on_each(slots, fake, verb, capsys, monkeypatch):
    slots.slots = [Slot(1, state="occupied")]
    answering(monkeypatch, "y\n")
    code, _, _ = run(capsys, verb, OTHER, SERVER)
    assert code == 0
    assert len(acted(fake, verb)) == 1 and len(acted(fake, verb, "notes")) == 1


@pytest.mark.parametrize("flag", [(), ("--force",)], ids=["plain", "force"])
def test_another_row_reads_no_slots_and_acts_as_before(slots, fake, verb, capsys, person,
                                                       flag):
    person["answer"] = False
    slots.running = [Job("build")]
    code, _, _ = run(capsys, verb, OTHER, *flag)
    assert code == 0
    assert len(acted(fake, verb, "notes")) == 1
    assert slots.calls == []


def test_an_unknown_id_beside_the_server_is_its_own_refusal(slots, fake, verb, capsys,
                                                            monkeypatch):
    answering(monkeypatch, "")
    code, _, err = run(capsys, verb, "nosuch", SERVER)
    assert code == 3 and "no service is named nosuch" in err
    assert len(acted(fake, verb)) == 1


def test_start_takes_no_force(slots, capsys):
    code, _, err = run(capsys, "start", SERVER, "--force")
    assert code == 2 and "--force" in err


@pytest.mark.parametrize(("count", "ends", "ends_unread", "why"), [
    (0, None, False, None),
    (2, None, False, slotsuse.SLOTS_IN_USE),
    (2, 2, False, None),
    (3, 2, False, slotsuse.SLOTS_IN_USE),
    (None, None, False, slotsuse.SLOTS_UNREAD),
    (None, 2, False, slotsuse.SLOTS_UNREAD),
    (None, None, True, None),
    (1, None, True, slotsuse.SLOTS_IN_USE),
    (0, None, True, None),
])
def test_the_rule_the_page_and_the_command_share(count, ends, ends_unread, why):
    assert slotsuse.refusal(count, ends=ends, ends_unread=ends_unread) == why
