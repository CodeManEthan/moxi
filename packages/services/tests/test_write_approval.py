"""The approval of a unit's write: a module's timer with no switch, whose unit the core
writes at `moxi install MODULE --units-only` only for the person at the keyboard, is
written by `moxi services enable` for any other run on the operator's approval of that
timer as declared, and never without one. Every write here is the fake writer's."""

from __future__ import annotations

import io
import json
import sys
from types import SimpleNamespace

import pytest

from moxi_services import acts, approvals, cli, prompt_approval, rows, store

from fake_units import Unit

#: A module with two timers that have no switch, declared at run time as such a timer is,
#: and one behind a switch.
SCRIBE = '''
SUMMARY = "scribe"
SETTINGS = "settings.toml"
TIMERS = {"sweep": {"command": "moxi-scribe-sweep", "every": "12h",
                    "switch": "sweep.enabled", "doc": "sweep"}}
UNITS_FROM = "moxi_scribe.declared:units"
'''
SCRIBE_UNITS = '''
def units():
    return {"timers": {"tick": {"command": "moxi-scribe-tick", "every": "5m"},
                       "tock": {"command": "moxi-scribe-tock", "every": "1h"}}}
'''
SCRIBE_SETTINGS = '''
[sweep.enabled]
type = "bool"
default = false
doc = "run the sweep"
'''
#: Another module that declares a timer of the same name.
ALMANAC = '''
SUMMARY = "almanac"
UNITS_FROM = "moxi_almanac.declared:units"
'''
ALMANAC_UNITS = '''
def units():
    return {"timers": {"tick": {"command": "moxi-almanac-tick", "every": "5m"}}}
'''
TICK = "scribe/tick"
BLOCK = ["scribe/tick, a timer",
         "  runs:  moxi-scribe-tick",
         "  when:  every 5m",
         approvals.WRITE_LINE]
#: The person the approvals here are recorded as given by: nobody real.
SOMEBODY = "Robin Example"


@pytest.fixture
def scribe(site, fake):
    """scribe and almanac installed, with none of their units written."""
    site.module("scribe", SCRIBE)
    site.write("moxi_scribe/settings.toml", SCRIBE_SETTINGS)
    site.write("moxi_scribe/declared.py", SCRIBE_UNITS)
    site.module("almanac", ALMANAC)
    site.write("moxi_almanac/declared.py", ALMANAC_UNITS)
    return fake


@pytest.fixture
def agent_run(person, agent):
    """This run is an agent's session: the person test says no, and the harness is
    claude."""
    person["answer"] = False
    agent["harness"] = "claude"


def run(capsys, *argv):
    code = cli.main(list(argv))
    out, err = capsys.readouterr()
    return code, out, err


def ledger() -> store.Ledger:
    return store.read_ledger()


def approved_by_somebody(ident: str = TICK) -> None:
    """An approval of `ident` as it is declared now, on record as a person's."""
    row = acts.resolve(ident)
    digest = approvals.read_digest(row)
    approvals.record(row, digest.value, way="terminal", pointer=None, by=SOMEBODY,
                     block=digest.block)


def written(fake) -> set:
    return {key for key in fake.modules}


def cleared(fake) -> list:
    """The cleared set of each write of another module's timer; services' own applies,
    which give none, are left out."""
    return [names for names in fake.cleared if names is not None]


# --- which rows --------------------------------------------------------------------------

def test_only_another_modules_timer_with_no_switch_is_a_write_row(scribe):
    assert approvals.writes(acts.resolve(TICK))
    assert not approvals.applies(acts.resolve(TICK))
    assert not approvals.writes(acts.resolve("scribe/sweep"))
    assert approvals.applies(acts.resolve("scribe/sweep"))
    own = rows.ModuleRow(module=rows.MODULE, name="tick", kind="timer", switch=None,
                         doc="", platforms=None)
    daemon = rows.ModuleRow(module="scribe", name="keep", kind="daemon", switch=None,
                            doc="", platforms=None)
    assert not approvals.writes(own) and not approvals.writes(daemon)


def test_the_digest_is_of_that_timer_alone(scribe):
    tick = approvals.read_digest(acts.resolve(TICK))
    assert list(tick.block) == BLOCK
    others = {approvals.read_digest(acts.resolve(ident)).value
              for ident in ("scribe/tock", "almanac/tick", "scribe/sweep")}
    assert tick.value is not None and tick.value not in others and len(others) == 3


# --- an ask with no approval -------------------------------------------------------------

def test_an_agents_ask_with_no_approval_is_refused_and_names_the_ways(scribe, capsys,
                                                                     agent_run):
    code, out, err = run(capsys, "enable", TICK)
    assert code == 3 and out == ""
    request = ledger().waiting(TICK)
    assert request is not None and request.asked_by == "claude"
    lines = err.splitlines()
    assert lines[:3] == [
        "scribe/tick is not approved to be written from here. The operator approves it "
        "once.",
        "Put this to them exactly as it stands, block and all:",
        ""]
    assert lines[3:7] == BLOCK
    assert lines[-4:] == ["They can approve in any of these ways:",
                          "at their own terminal: moxi services approve scribe/tick",
                          "",
                          "Then run this command again."]
    assert "is not approved to be written from here" in err
    assert BLOCK[0] in err and approvals.WRITE_LINE in err
    assert written(scribe) == set() and cleared(scribe) == []
    assert ledger().standing(TICK) is None


def test_asking_twice_keeps_one_request_and_writes_nothing(scribe, capsys, agent_run):
    assert run(capsys, "enable", TICK)[0] == 3
    first = ledger().waiting(TICK)
    assert run(capsys, "enable", TICK)[0] == 3
    assert ledger().waiting(TICK).id == first.id and len(ledger().requests) == 1
    assert written(scribe) == set()


def test_a_call_that_names_no_caller_is_no_person(scribe):
    out = acts.enable(TICK)
    assert out.code == 3 and written(scribe) == set()
    assert ledger().waiting(TICK) is not None


# --- no agent approves its own ask ------------------------------------------------------

@pytest.mark.parametrize("verb", ["approve", "decline"])
def test_an_agent_cannot_approve_or_decline_its_own_ask(scribe, capsys, monkeypatch,
                                                         agent_run, verb):
    assert run(capsys, "enable", TICK)[0] == 3
    monkeypatch.setattr(sys, "stdin", io.StringIO("y\n"))
    code, out, err = run(capsys, verb, TICK)
    assert code == 3 and "Approve?" not in out + err and "Decline?" not in out + err
    assert ledger().standing(TICK) is None and ledger().decline(TICK) is None
    assert run(capsys, "enable", TICK)[0] == 3
    assert written(scribe) == set()


def test_the_code_said_by_the_agent_itself_approves_nothing(scribe, capsys, agent_run):
    assert run(capsys, "enable", TICK)[0] == 3
    code = ledger().waiting(TICK).code
    again, _out, _err = run(capsys, "enable", TICK, "--approved", f"approve {code}")
    assert again != 0
    assert ledger().standing(TICK) is None and written(scribe) == set()


class _Comms:
    """comms as services reads a message through it: one message, by `author`."""

    def __init__(self):
        self.messages: dict[str, dict] = {}

    def attributed(self, message_id, *, timeout_s=10.0):
        return self.messages.get(str(message_id))

    def chat_link(self, identity=None, *, timeout_s=10.0):
        return SimpleNamespace(identity="claude-app", held=True, recorded=True,
                               wake="works", linked=True)

    def caller_identity(self, env=None):
        return "claude-7"

    def keeps_person_mark(self, *, timeout_s=10.0):
        return False

    def message(self, ident, text, *, name, tier="standing", **extra):
        self.messages[str(ident)] = dict(
            message_id=str(ident), room="dm", recipients=[], resolved=[], text=text,
            author={"name": name, "tier": tier, "attribution": "verified"},
            timestamp=store.now().replace("Z", ".999999+00:00"), **extra)


@pytest.mark.parametrize("author", [dict(name="claude-7", tier="chosen"),
                                    dict(name="helper"),
                                    dict(name="operator", tier="chosen", person=True)])
def test_a_message_of_an_agents_own_approves_nothing(scribe, capsys, agent_run, comms,
                                                     author):
    api = comms["api"] = _Comms()
    assert run(capsys, "enable", TICK)[0] == 3
    api.message(1, f"approve {ledger().waiting(TICK).code}", **author)
    code, _out, err = run(capsys, "enable", TICK, "--approved", "comms:1")
    assert code == 3 and "comms:1 does not approve it" in err
    assert "Nothing is recorded or written." in err
    assert ledger().standing(TICK) is None and written(scribe) == set()


def test_a_message_from_the_linked_chat_approves_and_the_write_runs(scribe, capsys,
                                                                    agent_run, comms):
    api = comms["api"] = _Comms()
    assert run(capsys, "enable", TICK)[0] == 3
    api.message(1, f"approve {ledger().waiting(TICK).code}", name="claude-app")
    code, _out, err = run(capsys, "enable", TICK, "--approved", "comms:1")
    assert code == 0, err
    assert written(scribe) == {("scribe", "tick")}
    used = ledger().last_ended(TICK)
    assert used.way == "comms" and used.pointer == "comms:1"
    assert used.given_by == "claude-app" and used.end_reason == approvals.ENDED_WRITTEN


# --- with a recorded approval ------------------------------------------------------------

def test_with_a_recorded_approval_it_writes_that_unit_and_records_who_approved(
        scribe, capsys, agent_run):
    assert run(capsys, "enable", TICK)[0] == 3
    asked = ledger().waiting(TICK)
    approved_by_somebody()
    assert ledger().request(asked.id).end_reason == approvals.ENDED_APPROVED
    code, out, err = run(capsys, "enable", TICK)
    assert code == 0, err
    assert out.splitlines() == ["scribe/tick add",
                                f"scribe/tick: written on the approval {SOMEBODY} gave"]
    # That timer alone went to the writer, cleared by name, under the core lock.
    assert written(scribe) == {("scribe", "tick")}
    assert cleared(scribe) == [{TICK}]
    assert [call for call in scribe.calls if call[0] == "apply"] == [
        ("apply", (("tick", "add"),))]
    used = ledger().last_ended(TICK)
    assert used.given_by == SOMEBODY and used.way == "terminal"
    assert used.digest == asked.digest
    assert used.used is not None and used.used_by == "claude"
    assert used.end_reason == approvals.ENDED_WRITTEN
    assert ledger().standing(TICK) is None and ledger().waiting(TICK) is None


def test_the_operator_approves_at_their_terminal_and_the_agent_runs_again(
        scribe, capsys, monkeypatch, person, agent_run):
    assert run(capsys, "enable", TICK)[0] == 3
    person["answer"] = True
    monkeypatch.setattr(sys, "stdin", io.StringIO("y\n"))
    code, out, err = run(capsys, "approve", TICK)
    assert code == 0, err
    assert out.splitlines()[:4] == BLOCK and "Approve? [y/N] " in out
    assert out.rstrip().endswith("Its unit is not written; this writes it: moxi services "
                                 "enable scribe/tick")
    assert written(scribe) == set()  # approve writes nothing
    standing = ledger().standing(TICK)
    assert standing.given_by == approvals.BY_PERSON and standing.used is None
    person["answer"] = False
    code, _out, err = run(capsys, "enable", TICK)
    assert code == 0, err
    assert written(scribe) == {("scribe", "tick")}
    assert ledger().last_ended(TICK).given_by == approvals.BY_PERSON


def test_an_approval_is_used_by_one_write(scribe, capsys, agent_run):
    approved_by_somebody()
    assert run(capsys, "enable", TICK)[0] == 0
    del scribe.modules[("scribe", "tick")]  # the unit is gone again
    code, _out, err = run(capsys, "enable", TICK)
    assert code == 3 and "is not approved to be written from here" in err
    assert written(scribe) == set() and len(cleared(scribe)) == 1


@pytest.mark.parametrize("other", ["almanac/tick", "scribe/tock"])
def test_an_approval_of_one_timer_covers_no_other(scribe, capsys, agent_run, other):
    approved_by_somebody()
    code, _out, err = run(capsys, "enable", other)
    assert code == 3 and f"{other} is not approved to be written from here" in err
    assert written(scribe) == set() and cleared(scribe) == []
    # And the approved one is still written, alone.
    assert run(capsys, "enable", TICK)[0] == 0
    assert written(scribe) == {("scribe", "tick")}


def test_an_approval_of_a_turn_on_is_no_approval_of_a_write(scribe, capsys, agent_run):
    row = acts.resolve(TICK)
    sweep = approvals.read_digest(acts.resolve("scribe/sweep"))
    approvals.record(row, sweep.value, way="terminal", pointer=None, by=SOMEBODY,
                     block=sweep.block)
    code, _out, _err = run(capsys, "enable", TICK)
    assert code == 3 and written(scribe) == set()
    assert ledger().last_ended(TICK).end_reason == approvals.ENDED_CHANGED


def test_a_declaration_changed_since_the_approval_is_asked_again(scribe, site, capsys,
                                                                 agent_run):
    import moxi.modules

    approved_by_somebody()
    site.write("moxi_scribe/declared.py", SCRIBE_UNITS.replace('"5m"', '"1m"'))
    for name in [name for name in sys.modules if name.startswith("moxi_scribe")]:
        del sys.modules[name]
    moxi.modules.reset()
    code, _out, err = run(capsys, "enable", TICK)
    assert code == 3 and "every 1m" in err
    assert written(scribe) == set()
    assert ledger().standing(TICK) is None
    assert ledger().last_ended(TICK).end_reason == approvals.ENDED_CHANGED


def test_a_write_that_fails_keeps_the_approval(scribe, capsys, agent_run):
    approved_by_somebody()
    scribe.apply_fails = True
    code, _out, err = run(capsys, "enable", TICK)
    assert code == 1 and "Job failed" in err
    assert ledger().standing(TICK) is not None and written(scribe) == set()


def test_a_decline_is_kept_and_refuses_the_ask(scribe, capsys, monkeypatch, person,
                                               agent_run):
    assert run(capsys, "enable", TICK)[0] == 3
    person["answer"] = True
    monkeypatch.setattr(sys, "stdin", io.StringIO("y\n"))
    assert run(capsys, "decline", TICK)[0] == 0
    person["answer"] = False
    code, _out, err = run(capsys, "enable", TICK)
    assert code == 3 and "The operator declined scribe/tick" in err
    assert written(scribe) == set() and ledger().waiting(TICK) is None


def test_a_prompt_typed_to_the_asking_session_approves(scribe, capsys, agent_run):
    assert run(capsys, "enable", TICK)[0] == 3
    prompt_approval._record(acts.resolve(TICK), ledger().waiting(TICK), pointer="s@1")
    assert ledger().standing(TICK).way == "prompt"
    assert run(capsys, "enable", TICK)[0] == 0
    assert written(scribe) == {("scribe", "tick")}


# --- the person's own run ---------------------------------------------------------------

def test_the_persons_own_enable_writes_at_once_and_is_recorded(scribe, capsys):
    code, out, err = run(capsys, "enable", TICK)
    assert code == 0, err
    assert out.splitlines() == ["scribe/tick add"]
    assert written(scribe) == {("scribe", "tick")} and cleared(scribe) == [{TICK}]
    done = ledger().last_ended(TICK)
    assert done.given_by == approvals.BY_PERSON and done.used_by == approvals.BY_PERSON
    assert done.end_reason == approvals.ENDED_WRITTEN
    assert ledger().standing(TICK) is None


# --- nothing else changes ---------------------------------------------------------------

@pytest.mark.parametrize("who", ["person", "agent"])
def test_a_timer_written_as_declared_is_refused_as_before(scribe, capsys, person, agent,
                                                          who):
    scribe.modules[("scribe", "tick")] = Unit("timer", enabled=True)
    if who == "agent":
        person["answer"] = False
        agent["harness"] = "claude"
    code, _out, err = run(capsys, "enable", TICK)
    assert code == 3 and "scribe/tick declares no switch" in err
    assert ledger().waiting(TICK) is None and cleared(scribe) == []
    code, _out, err = run(capsys, "approve", TICK)
    assert code == 3
    if who == "person":
        assert "nothing to approve or decline" in err


def test_an_ask_left_open_ends_once_the_unit_is_written_elsewhere(scribe, capsys,
                                                                  agent_run):
    assert run(capsys, "enable", TICK)[0] == 3
    scribe.modules[("scribe", "tick")] = Unit("timer", enabled=True)
    code, _out, err = run(capsys, "enable", TICK)
    assert code == 3 and "declares no switch" in err
    assert ledger().waiting(TICK) is None


def test_disable_of_it_is_refused_as_before(scribe, capsys, agent_run):
    code, _out, err = run(capsys, "disable", TICK)
    assert code == 3 and "declares no switch" in err


def test_a_timer_with_a_switch_keeps_its_switch(scribe, capsys, monkeypatch, agent_run):
    import moxi.config

    sets = []
    monkeypatch.setattr(moxi.config, "set_value",
                        lambda module, key, value, *, by: sets.append((module, key)) or [])
    code, _out, err = run(capsys, "enable", "scribe/sweep")
    assert code == 3 and "scribe/sweep is not approved to turn on from here" in err
    # An approved write of another timer turns no switch on and writes no switched timer.
    approved_by_somebody()
    assert run(capsys, "enable", TICK)[0] == 0
    assert sets == [] and written(scribe) == {("scribe", "tick")}


# --- what the reads show -----------------------------------------------------------------

def test_show_gives_the_asks_state_and_none_with_nothing_on_record(scribe, capsys,
                                                                   agent_run):
    def shown() -> dict | None:
        code, out, _err = run(capsys, "show", TICK, "--json")
        assert code == 0
        return json.loads(out)["approval"]

    assert shown() is None
    assert run(capsys, "enable", TICK)[0] == 3
    assert shown()["state"] == approvals.WAITING
    approved_by_somebody()
    assert shown()["state"] == approvals.APPROVED
    assert run(capsys, "enable", TICK)[0] == 0
    assert shown() is None
