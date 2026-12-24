"""Approvals: who may turn a timer or a daemon on, the request and its refusal, the
operator's approve and decline, the message read through comms as an approval, the ends
of an approval, and the state the reads show; through `moxi services` and the acts,
against fake units, a stand-in for comms' API and a stand-in for the person test."""

from __future__ import annotations

import io
import json
import os
import sqlite3
import sys
import time
from types import SimpleNamespace

import pytest

import moxi.config
from moxi_services import acts, alerts, approvals, cli, doctor, rows, store
from moxi_services.rows import MODULE

from fake_units import Unit
from services_kit import add, adopted, written

PY = sys.executable
LINUX = pytest.mark.skipif(sys.platform != "linux", reason="adopted timers are wrapped on Linux")
#: The connector's identity in the comms stand-in.
CONNECTOR = "claude-app"
#: Every run that isn't the operator's, as the person test's parts answer for it: the
#: streams' terminals, the agent test and the walk. `raises` is a test that fails.
NOT_THE_PERSON = {
    "an agent's session": dict(terminals=(True, True), harness="claude", found=None),
    "no terminal": dict(terminals=(False, False), harness=None, found=None),
    "a pipe": dict(terminals=(False, True), harness=None, found=None),
    "a Moxi unit": dict(terminals=(True, True), harness=None, found="unit"),
    "a walk that can't decide": dict(terminals=(True, True), harness=None, found="undecided"),
    "a person test that raises": dict(raises=True),
    "a person test that answers other than True": dict(answer="yes"),
}


class DaemonOffline(Exception):
    """comms' own name for a daemon that is down."""


class DaemonTimeout(Exception):
    """comms' own name for a daemon that did not answer."""


class FakeComms:
    """comms' API at interface 8, as services reads it: `attributed`, `chat_link` and
    `caller_identity`, and interface 11's `keeps_person_mark`. `link` is `chat_link`'s
    answer, or an exception it raises; a `link_delay_s` makes it overrun. `mark` is
    `keeps_person_mark`'s answer, or an exception it raises."""

    def __init__(self):
        self.messages: dict[str, dict] = {}
        self.link = SimpleNamespace(identity=CONNECTOR, held=True, recorded=True,
                                    wake="works", linked=True)
        self.link_delay_s = 0.0
        self.raises: BaseException | None = None
        self.identity: str | None = None
        self.read: list[str] = []
        self.mark: bool | BaseException = False

    def attributed(self, message_id, *, timeout_s=10.0):
        self.read.append(str(message_id))
        if self.raises is not None:
            raise self.raises
        return self.messages.get(str(message_id))

    def chat_link(self, identity=None, *, timeout_s=10.0):
        if self.link_delay_s:
            time.sleep(self.link_delay_s)
        if isinstance(self.link, BaseException):
            raise self.link
        return self.link

    def caller_identity(self, env=None):
        return self.identity

    def keeps_person_mark(self, *, timeout_s=10.0):
        if isinstance(self.mark, BaseException):
            raise self.mark
        return self.mark

    def message(self, ident, text, *, name=CONNECTOR, tier="standing",
                attribution="verified", timestamp=None, **extra):
        self.messages[str(ident)] = dict(
            message_id=str(ident), room="dm", author={"name": name, "tier": tier,
                                                      "attribution": attribution},
            recipients=[], resolved=[], text=text,
            timestamp=timestamp or store.now(), **extra)


@pytest.fixture
def chat(comms):
    """comms present, with a linked chat to the connector's identity."""
    api = FakeComms()
    comms["api"] = api
    return api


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


def answering(monkeypatch, text: str) -> io.StringIO:
    """Standard input holding `text`, for `approve` and `decline`."""
    stdin = io.StringIO(text)
    monkeypatch.setattr(sys, "stdin", stdin)
    return stdin


def ledger() -> store.Ledger:
    return store.read_ledger()


def waiting(row_id: str = "services/nightly") -> store.Request | None:
    return ledger().waiting(row_id)


def standing(row_id: str = "services/nightly") -> store.Approval | None:
    return ledger().standing(row_id)


def a_timer(fake, name: str = "nightly", *, on: bool = False, **fields):
    row = add(**written(name, kind="timer", every="30m", enabled=on, **fields))
    fake.written[name] = Unit("timer", enabled=on)
    return row


def a_daemon(fake, name: str = "web", *, on: bool = False, **fields):
    row = add(**written(name, enabled=on, **fields))
    fake.written[name] = Unit("daemon", enabled=on, active=on)
    return row


def approve_at_terminal(monkeypatch, capsys, ident: str):
    """The operator approves `ident` at their own terminal."""
    answering(monkeypatch, "y\n")
    code, out, err = run(capsys, "approve", ident)
    assert code == 0, (out, err)
    return out


# --- an agent can't approve for the person ----------------------------------------------

def _not_the_person(monkeypatch, person, case):
    """The person test answers as it does for `case`: no, a raise, or something other
    than True. Its parts are the core's own tests; here only its answer counts."""
    person["answer"] = (RuntimeError("the walk failed") if case.get("raises")
                        else case.get("answer", False))


@pytest.mark.parametrize("verb", ["approve", "decline"])
@pytest.mark.parametrize("case", list(NOT_THE_PERSON), ids=list(NOT_THE_PERSON))
def test_approve_and_decline_refuse_every_run_that_is_not_the_person(
        fake, capsys, monkeypatch, person, verb, case, store_path):
    a_timer(fake)
    before = store_path.read_bytes()
    _not_the_person(monkeypatch, person, NOT_THE_PERSON[case])
    stdin = answering(monkeypatch, "y\n")
    code, out, err = run(capsys, verb, "nightly")
    assert code == 3
    assert err.strip() == "moxi services " + verb + ": " + acts.PERSON_ONLY.format(verb=verb)
    assert out == "" and stdin.tell() == 0
    assert store_path.read_bytes() == before


@pytest.mark.parametrize("kind", ["timer", "daemon"])
@pytest.mark.parametrize("case", list(NOT_THE_PERSON), ids=list(NOT_THE_PERSON))
def test_a_turn_on_from_every_run_that_is_not_the_person_takes_the_request_path(
        fake, no_modules, capsys, monkeypatch, person, kind, case):
    (a_timer if kind == "timer" else a_daemon)(fake, "one")
    _not_the_person(monkeypatch, person, NOT_THE_PERSON[case])
    code, _out, err = run(capsys, "enable", "one")
    assert code == 3 and "services/one is not approved to turn on from here" in err
    assert store.get("one").enabled is False and fake.written["one"].enabled is False
    extra = ["--timer", "--every", "1h"] if kind == "timer" else []
    code, _out, err = run(capsys, "add", "two", *extra, "--enable", "--", PY, "-c", "pass")
    assert code == 3 and "services/two is not approved to turn on from here" in err
    assert store.get("two").enabled is False and fake.written["two"].enabled is False
    found = ledger()
    assert [r.row for r in found.requests] == ["services/one", "services/two"]
    assert found.approvals == ()


@pytest.fixture
def no_modules(monkeypatch):
    """No installed module declares a daemon or timer."""
    monkeypatch.setattr(rows, "module_rows", lambda modules=None: ([], []))


@pytest.mark.skipif(not hasattr(os, "openpty"), reason="needs a pseudo-terminal")
def test_the_real_person_test_refuses_approve_in_an_agents_session(
        fake, capsys, monkeypatch, person):
    """The core's own test over its public arguments: terminals on both streams, and a
    run whose start environment holds claude's tool mark."""
    import functools

    import moxi.terminal

    a_timer(fake)
    here = moxi.terminal.Run(os.getpid(), PY, "moxi", None, tool_marks=("CLAUDECODE",))
    first, second = os.openpty()
    with open(second, "rb", buffering=0, closefd=False) as in_fh, \
            open(second, "wb", buffering=0, closefd=False) as out_fh:
        try:
            check = functools.partial(person["real"], stdin=in_fh, stdout=out_fh, run=here)
            monkeypatch.setattr(moxi.terminal, "person", check)
            assert check() is False
            stdin = answering(monkeypatch, "y\n")
            code, _out, err = run(capsys, "approve", "nightly")
        finally:
            os.close(first)
            os.close(second)
    assert code == 3 and "is for the operator at their own terminal" in err
    assert stdin.tell() == 0 and ledger().approvals == ()


def test_the_real_person_test_refuses_approve_with_no_terminal(fake, capsys, monkeypatch,
                                                               person):
    import moxi.terminal

    a_timer(fake)
    monkeypatch.setattr(moxi.terminal, "person", person["real"])
    stdin = answering(monkeypatch, "y\n")
    assert moxi.terminal.person() is False
    code, _out, err = run(capsys, "approve", "nightly")
    assert code == 3 and "is for the operator at their own terminal" in err
    assert stdin.tell() == 0 and ledger().approvals == ()


def test_a_call_of_the_acts_that_names_no_caller_takes_the_request_path(fake, no_modules):
    a_timer(fake)
    out = acts.enable("nightly")
    assert out.code == 3 and not store.get("nightly").enabled
    out = acts.add_written("web", [PY], enable=True)
    assert out.code == 3 and not store.get("web").enabled
    fake.foreign["site.service"] = Unit("daemon", enabled=False)
    out = acts.add_adopted("site", "site.service", enable=True)
    assert out.code == 3 and not store.get("site").enabled
    assert not fake.foreign["site.service"].enabled
    assert [r.row for r in ledger().requests] == ["services/nightly", "services/web",
                                                  "services/site"]


# --- the refusal and the block --------------------------------------------------------------

def refusal_text(row_id: str, name: str, block: list[str], *, chat_code: str | None = None,
                 identity: str = CONNECTOR) -> str:
    """The refusal, word for word."""
    how = [f"at their own terminal: moxi services approve {name}"]
    if chat_code is not None:
        how.append(f'through {identity}: it sends you a message that says "approve '
                   f'{chat_code}", and you run moxi services enable {name} --approved '
                   "comms:<id>")
    chat = [] if chat_code is not None else [
        "Moxi can't reach your chat from here. If this changes, you will see it in moxi "
        "doctor."]
    return "\n".join([
        f"{row_id} is not approved to turn on from here. The operator approves it once.",
        "Put this to them exactly as it stands, block and all:", "", *block, *chat, "",
        "They can approve in any of these ways:", *how, "",
        "Then run this command again."])


WRITTEN_TIMER = ["services/nightly, a timer",
                 "  runs:  /usr/bin/python3 -m http.server",
                 "  when:  every 30m"]
WRITTEN_DAEMON = ["services/web, a program that stays on",
                  "  runs:  /usr/bin/python3 -m http.server",
                  "  when:  at login, and kept running"]
ADOPTED_TIMER = ["services/backup, a timer",
                 "  unit:  backup.timer",
                 "  runs:  { path=/usr/bin/backup ; argv[]=/usr/bin/backup }",
                 "  when:  { OnCalendar=*-*-* 02:00:00 }",
                 "  also:  Triggers=backup.service"]
ADOPTED_DAEMON = ["services/site, a program that stays on",
                  "  unit:  site.service",
                  "  runs:  { path=/usr/bin/site ; argv[]=/usr/bin/site }",
                  "  when:  at login, and kept running"]
MODULE_TIMER = ["jotter/sweep, a timer",
                "  runs:  moxi-jotter-sweep --all",
                "  when:  every 5m",
                "  its switch sweep.enabled also turns on:",
                "jotter/watch, a program that stays on",
                "  runs:  moxi-jotter-watch",
                "  when:  at login, and kept running"]
MODULE_DAEMON = ["jotter/relay, a program that stays on",
                 "  runs:  moxi-jotter-relay",
                 "  when:  at login, and kept running"]

JOTTER = '''
SUMMARY = "jotter"
TIMERS = {"sweep": {"command": "moxi-jotter-sweep", "args": ["--all"], "every": "5m",
                    "switch": "sweep.enabled", "doc": "sweep"}}
DAEMONS = {"watch": {"command": "moxi-jotter-watch", "switch": "sweep.enabled",
                     "doc": "watch"},
           "relay": {"command": "moxi-jotter-relay", "switch": "relay.enabled",
                     "doc": "relay"},
           "keep": {"command": "moxi-jotter-keep", "doc": "no switch"}}
'''


@pytest.fixture
def jotter(site, fake, monkeypatch):
    """A Moxi module, jotter: a timer and a daemon behind one switch, a daemon behind a
    switch of its own, and one with no switch. `switches` is its settings, which the
    switch's reads and writes go through, each write leaving its line in the settings
    history. The timer's schedule stays armed whatever its switch says, as the core's."""
    from moxi_services import state

    site.module("jotter", JOTTER)
    for name, kind in (("sweep", "timer"), ("watch", "daemon"), ("relay", "daemon"),
                       ("keep", "daemon")):
        fake.modules[("jotter", name)] = Unit(kind, enabled=kind == "timer")
    changes = []
    switches = {"sweep.enabled": False, "relay.enabled": False}
    covers = {"sweep.enabled": ("sweep", "watch"), "relay.enabled": ("relay",)}

    def config_set(module, key, value, *, by):
        # As the core applies a switch: its daemons are turned on or off with it.
        switches[key] = value
        changes.append({"module": module, "key": key, "by": by, "at": store.now()})
        for name in covers[key]:
            unit = fake.modules[("jotter", name)]
            if unit.kind == "daemon":
                unit.enabled = unit.active = value
        return []

    def history(module, key=None, *, tail=200):
        # As the core's: `tail=None` gives every change.
        found = [c for c in changes if c["module"] == module and c["key"] == key]
        return found if tail is None else found[-tail:]

    monkeypatch.setattr(moxi.config, "set_value", config_set)
    monkeypatch.setattr(moxi.config, "history", history)
    monkeypatch.setattr(state, "switch_on", lambda module, switch: True if switch is None
                        else switches.get(switch))
    return switches


@pytest.mark.parametrize("ident, name, block, setup", [
    ("services/nightly", "nightly", WRITTEN_TIMER, "timer"),
    ("services/web", "web", WRITTEN_DAEMON, "daemon"),
    ("services/backup", "backup", ADOPTED_TIMER, "adopted timer"),
    ("services/site", "site", ADOPTED_DAEMON, "adopted daemon"),
    ("jotter/sweep", "jotter/sweep", MODULE_TIMER, "module timer"),
    ("jotter/relay", "jotter/relay", MODULE_DAEMON, "module daemon"),
])
def test_the_refusal_word_for_word(fake, site, capsys, monkeypatch, agent_run, ident, name,
                                   block, setup, request):
    if setup == "timer":
        a_timer(fake)
    elif setup == "daemon":
        a_daemon(fake)
    elif setup == "adopted timer":
        fake.foreign["backup.timer"] = Unit("timer", enabled=False)
        add(**adopted("backup", unit="backup.timer"))
    elif setup == "adopted daemon":
        fake.foreign["site.service"] = Unit("daemon", enabled=False)
        add(**adopted("site", kind="daemon", unit="site.service"))
    else:
        request.getfixturevalue("jotter")
    code, out, err = run(capsys, "enable", name)
    assert code == 3 and out == ""
    assert err.rstrip("\n") == refusal_text(ident, name, block)
    found = waiting(ident)
    assert found is not None and found.block.split("\n") == block
    assert len(found.code.split()) == 2
    # show and list --json give the same block.
    code, out, _ = run(capsys, "show", name, "--json")
    assert json.loads(out)["approval"]["request"]["block"] == block
    code, out, _ = run(capsys, "show", name)
    assert all(line in out for line in block)


def test_the_refusal_names_the_chat_when_it_is_linked(fake, capsys, chat, agent_run):
    a_timer(fake)
    code, _out, err = run(capsys, "enable", "nightly")
    assert code == 3
    assert err.rstrip("\n") == refusal_text("services/nightly", "nightly", WRITTEN_TIMER,
                                            chat_code=waiting().code)


def test_a_value_prints_on_one_line(fake, capsys, agent_run):
    add(**written("odd", kind="timer", every="30m",
                  argv=["/usr/bin/python3", "-c", "a\nb\r\x1b[2J\u202ec\u2066\u2028"],
                  cwd="/srv/one\ntwo"))
    fake.written["odd"] = Unit("timer", enabled=False)
    code, _out, err = run(capsys, "enable", "odd")
    assert code == 3
    block = waiting("services/odd").block.split("\n")
    assert block == ["services/odd, a timer",
                     "  runs:  /usr/bin/python3 -c 'a\\nb\\r\\x1b[2J\\u202ec\\u2066\\u2028'",
                     "  in:    /srv/one\\ntwo",
                     "  when:  every 30m"]
    assert "\u202e" not in err and "\x1b" not in err and "\u2028" not in err


def test_an_adopted_units_env_shows_its_names_and_no_values(fake, capsys,
                                                                    agent_run):
    fake.foreign["site.service"] = Unit("daemon", enabled=False)
    fake.definitions["site.service"] = (
        ("site.service", "ExecStart", "/usr/bin/site --port 8080"),
        ("site.service", "WorkingDirectory", "/srv/site"),
        ("site.service", "Environment", 'TOKEN=hunter2 "GREETING=hello there" MODE=x'),
        ("site.service", "NeedDaemonReload", "no"))
    add(**adopted("site", kind="daemon", unit="site.service", launches_session=True))
    code, _out, err = run(capsys, "enable", "site")
    assert code == 3
    assert waiting("services/site").block.split("\n") == [
        "services/site, a program that stays on",
        "  unit:  site.service",
        "  runs:  /usr/bin/site --port 8080",
        "  in:    /srv/site",
        "  when:  at login, and kept running",
        "  also:  NeedDaemonReload=no",
        "  env:   GREETING, MODE, TOKEN",
        "  starts an agent session"]
    assert "hunter2" not in err and "hello there" not in err
    # The digest covers the values: a changed value is a changed row.
    before = approvals.read_digest(store.get("site")).value
    fake.definitions["site.service"] = (
        *fake.definitions["site.service"][:2],
        ("site.service", "Environment", 'TOKEN=other "GREETING=hello there" MODE=x'),
        fake.definitions["site.service"][3])
    assert approvals.read_digest(store.get("site")).value != before


def test_a_module_switch_that_covers_two_units_shows_both(fake, jotter, capsys, agent_run):
    code, _out, err = run(capsys, "enable", "jotter/watch")
    assert code == 3
    block = waiting("jotter/watch").block.split("\n")
    assert block[0] == "jotter/watch, a program that stays on"
    assert "jotter/sweep, a timer" in block and "  runs:  moxi-jotter-sweep --all" in block
    assert jotter["sweep.enabled"] is False


# --- ask, approve, run again ---------------------------------------------------------------

def test_ask_approve_at_the_terminal_and_run_again(fake, capsys, monkeypatch, person,
                                                   agent_run):
    a_timer(fake)
    assert run(capsys, "enable", "nightly")[0] == 3
    asked = waiting()
    person["answer"] = True
    out = approve_at_terminal(monkeypatch, capsys, "nightly")
    assert out.splitlines()[:3] == WRITTEN_TIMER
    assert "Approve? [y/N] " in out
    assert out.rstrip().endswith("this turns it on: moxi services enable nightly")
    assert store.get("nightly").enabled is False  # approve turns nothing on
    approval = standing()
    assert approval.digest == asked.digest and approval.way == "terminal"
    assert approval.used is None and waiting() is None
    assert ledger().request(asked.id).end_reason == approvals.ENDED_APPROVED
    person["answer"] = False
    code, out, err = run(capsys, "enable", "nightly")
    assert code == 0, err
    assert store.get("nightly").enabled is True and fake.written["nightly"].enabled
    used = standing()
    assert used.used is not None and used.used_by == "claude"


def test_asking_twice_gives_one_request_and_one_code(fake, capsys, agent_run):
    a_timer(fake)
    first = run(capsys, "enable", "nightly")[2]
    second = run(capsys, "enable", "nightly")[2]
    assert first == second
    assert len(ledger().requests) == 1


def test_a_changed_row_gets_a_new_code_and_the_old_one_approves_nothing(
        fake, capsys, chat, agent_run):
    a_timer(fake)
    run(capsys, "enable", "nightly")
    old = waiting()
    store.write(lambda c: c.execute("UPDATE services SET every = '5m' WHERE name = ?",
                                    ("nightly",)))
    code, _out, err = run(capsys, "enable", "nightly")
    new = waiting()
    assert code == 3 and new.id != old.id and new.code != old.code
    assert ledger().request(old.id).end_reason == approvals.ENDED_CHANGED
    assert "  when:  every 5m" in err
    chat.message(7, f"approve {old.code}")
    code, _out, err = run(capsys, "enable", "nightly", "--approved", "comms:7")
    assert code == 3 and "does not approve it" in err
    assert standing() is None and not store.get("nightly").enabled


def test_the_persons_own_turn_on_acts_at_once_and_records_an_approval(fake, capsys):
    a_timer(fake)
    code, _out, err = run(capsys, "enable", "nightly")
    assert code == 0, err
    assert store.get("nightly").enabled
    approval = standing()
    assert approval.way == "terminal" and approval.given_by == approvals.BY_PERSON
    assert approval.digest == approvals.read_digest(store.get("nightly")).value
    code, _out, err = run(capsys, "add", "web", "--enable", "--", PY, "-c", "pass")
    assert code == 0, err
    assert standing("services/web") is not None


def test_the_persons_turn_on_that_failed_records_no_approval(fake, capsys):
    a_daemon(fake)
    fake.apply_fails = True
    code, _out, _err = run(capsys, "enable", "web")
    assert code == 1
    assert standing("services/web") is None


def test_approve_with_no_request_approves_the_row_as_it_is(fake, capsys, monkeypatch):
    a_timer(fake)
    out = approve_at_terminal(monkeypatch, capsys, "nightly")
    assert out.splitlines()[:3] == WRITTEN_TIMER
    assert standing().digest == approvals.read_digest(store.get("nightly")).value
    assert ledger().requests == ()


@pytest.mark.parametrize("answer", ["n\n", "\n", "maybe\n", ""],
                         ids=["no", "blank", "other", "end of input"])
def test_approve_answered_anything_but_yes_approves_nothing(fake, capsys, monkeypatch,
                                                            answer):
    a_timer(fake)
    answering(monkeypatch, answer)
    code, out, err = run(capsys, "approve", "nightly")
    assert code == 3 and "services/nightly: nothing approved" in err
    assert ledger().approvals == ()


def test_approve_of_a_row_that_changed_while_the_question_stood_approves_nothing(
        fake, capsys, monkeypatch, agent_run, person):
    a_timer(fake)
    run(capsys, "enable", "nightly")
    old = waiting()
    person["answer"] = True

    class Changing(io.StringIO):
        def readline(self, *args):
            store.write(lambda c: c.execute(
                "UPDATE services SET every = '2h' WHERE name = 'nightly'"))
            return "y\n"

    monkeypatch.setattr(sys, "stdin", Changing())
    code, out, err = run(capsys, "approve", "nightly")
    assert code == 3
    assert "changed while the question stood, so nothing is approved" in err
    assert standing() is None
    new = waiting()
    assert new.id != old.id and "  when:  every 2h" in new.block.split("\n")


def test_an_approval_of_one_row_turns_on_no_other(fake, capsys, monkeypatch, agent_run,
                                                 person):
    a_timer(fake)
    a_timer(fake, "hourly")
    run(capsys, "enable", "nightly")
    run(capsys, "enable", "hourly")
    person["answer"] = True
    approve_at_terminal(monkeypatch, capsys, "nightly")
    person["answer"] = False
    code, _out, _err = run(capsys, "enable", "hourly", "nightly")
    assert code == 3
    assert store.get("nightly").enabled and not store.get("hourly").enabled


def test_a_digest_that_moves_when_the_lock_is_taken_turns_nothing_on(
        fake, capsys, monkeypatch, agent_run, person):
    a_timer(fake)
    person["answer"] = True
    approve_at_terminal(monkeypatch, capsys, "nightly")
    person["answer"] = False
    real = acts._locked
    from contextlib import contextmanager

    @contextmanager
    def moving():
        with real():
            store.write(lambda c: c.execute(
                "UPDATE services SET argv = ? WHERE name = 'nightly'",
                (json.dumps(["/usr/bin/python3", "-c", "other"]),)))
            yield

    monkeypatch.setattr(acts, "_locked", moving)
    code, _out, err = run(capsys, "enable", "nightly")
    assert code == 3 and "is not approved to turn on from here" in err
    assert not store.get("nightly").enabled and not fake.written["nightly"].enabled
    assert standing() is None


# --- what ends an approval ----------------------------------------------------------------

class Form:
    """One row of a form, approved and turned on by an agent: how to change it, turn it
    on and off outside `moxi services`, and read whether it is on."""

    def __init__(self, form, fake, site, jotter_switches=None):
        self.form, self.fake, self.site = form, fake, site
        self.switches = jotter_switches
        if form == "written":
            a_timer(fake)
            self.name, self.id = "nightly", "services/nightly"
        elif form == "adopted":
            fake.foreign["site.service"] = Unit("daemon", enabled=False)
            add(**adopted("site", kind="daemon", unit="site.service"))
            self.name, self.id = "site", "services/site"
        elif form == "daemon":
            a_daemon(fake)
            self.name, self.id = "web", "services/web"
        else:
            self.name = self.id = "jotter/relay"

    def change(self):
        if self.form == "written":
            store.write(lambda c: c.execute(
                "UPDATE services SET every = '5m' WHERE name = 'nightly'"))
        elif self.form == "adopted":
            self.fake.definitions["site.service"] = (
                ("site.service", "ExecStart", "/usr/bin/site --other"),)
        else:
            import moxi.modules

            self.site.write("moxi_jotter/module.py", JOTTER.replace(
                "moxi-jotter-relay", "moxi-jotter-relay2"))
            sys.modules.pop("moxi_jotter.module", None)
            moxi.modules.reset()

    def off_outside(self):
        self._outside(on=False)

    def on_outside(self):
        self._outside(on=True)

    def _outside(self, *, on: bool):
        """The row's unit, or a module's switch, set without `moxi services`: the store's
        flag stays as it was."""
        if self.form == "module":
            moxi.config.set_value("jotter", "relay.enabled", value=on, by="someone")
            return
        unit = (self.fake.foreign["site.service"] if self.form == "adopted"
                else self.fake.written[self.name])
        unit.enabled, unit.active = on, on and unit.kind == "daemon"

    def is_on(self) -> bool:
        if self.form == "written":
            return bool(store.get("nightly").enabled and self.fake.written["nightly"].enabled)
        if self.form == "daemon":
            return bool(store.get("web").enabled and self.fake.written["web"].enabled)
        if self.form == "adopted":
            return bool(self.fake.foreign["site.service"].enabled)
        return bool(self.switches["relay.enabled"])


FORMS = ["written", "adopted", "module"]
#: The forms with a written daemon beside them, for the ends that apply to each kind.
KINDS = ["written", "daemon", "adopted", "module"]


@pytest.fixture
def on_approved(request, fake, site, capsys, monkeypatch, person, agent):
    """A row of the form `request.param`, asked for by an agent, approved at the
    terminal, and turned on by the agent; this run is the agent's."""
    switches = request.getfixturevalue("jotter") if request.param == "module" else None
    row = Form(request.param, fake, site, switches)
    person["answer"], agent["harness"] = False, "claude"
    assert run(capsys, "enable", row.name)[0] == 3
    person["answer"] = True
    approve_at_terminal(monkeypatch, capsys, row.name)
    person["answer"] = False
    code, _out, err = run(capsys, "enable", row.name)
    assert code == 0, err
    assert row.is_on() and standing(row.id).used is not None
    return row


def state_of(capsys, name: str) -> dict:
    code, out, _err = run(capsys, "show", name, "--json")
    assert code == 0
    return json.loads(out)["approval"]


@pytest.mark.parametrize("on_approved", FORMS, indirect=True)
def test_a_change_ends_the_approval(on_approved, capsys):
    row = on_approved
    row.change()
    seen = state_of(capsys, row.name)
    assert seen["state"] == approvals.CHANGED
    assert standing(row.id) is not None  # a read changes nothing
    assert row.is_on()  # nothing is turned off by itself
    code, _out, err = run(capsys, "enable", row.name)
    assert code == 3 and "is not approved to turn on from here" in err
    if row.form == "module":
        # A daemon a Moxi module ships is left alone: its approval stands, it reads
        # changed, and a turn-on of the new version asks again.
        assert standing(row.id) is not None
        assert state_of(capsys, row.name)["state"] == approvals.CHANGED
        return
    assert standing(row.id) is None
    assert ledger().last_ended(row.id).end_reason == approvals.ENDED_CHANGED


@pytest.mark.parametrize("on_approved", FORMS, indirect=True)
def test_the_persons_off_ends_the_approval(on_approved, capsys, person):
    row = on_approved
    person["answer"] = True
    assert run(capsys, "disable", row.name)[0] == 0
    person["answer"] = False
    assert standing(row.id) is None
    assert state_of(capsys, row.name)["state"] == approvals.ENDED
    assert run(capsys, "enable", row.name)[0] == 3 and not row.is_on()


@pytest.mark.parametrize("on_approved", FORMS, indirect=True)
def test_an_off_outside_moxi_services_ends_the_approval(on_approved, capsys):
    row = on_approved
    row.off_outside()
    seen = state_of(capsys, row.name)
    assert seen["state"] == approvals.ENDED
    assert seen["reason"] == approvals.ENDED_OFF_OUTSIDE
    assert standing(row.id) is not None  # recorded by the next act
    code, _out, err = run(capsys, "enable", row.name)
    assert code == 3 and "is not approved to turn on from here" in err
    assert ledger().last_ended(row.id).end_reason == approvals.ENDED_OFF_OUTSIDE


@pytest.mark.parametrize("on_approved", FORMS, indirect=True)
def test_revoke_ends_the_approval_and_leaves_the_row_on(on_approved, capsys):
    row = on_approved
    code, out, _err = run(capsys, "revoke", row.name)
    assert code == 0
    assert "is still on, as it was; turn it off with: moxi services disable" in out
    assert row.is_on() and standing(row.id) is None
    assert state_of(capsys, row.name)["state"] == approvals.UNAPPROVED
    assert run(capsys, "disable", row.name)[0] == 0
    assert run(capsys, "enable", row.name)[0] == 3 and not row.is_on()


@pytest.mark.parametrize("on_approved", FORMS, indirect=True)
def test_decline_ends_the_approval(on_approved, capsys, monkeypatch, person):
    row = on_approved
    assert run(capsys, "disable", row.name)[0] == 0
    person["answer"] = True
    answering(monkeypatch, "y\n")
    code, out, _err = run(capsys, "decline", row.name)
    assert code == 0 and "Decline? [y/N] " in out
    person["answer"] = False
    assert standing(row.id) is None
    code, _out, err = run(capsys, "enable", row.name)
    assert code == 3 and err.startswith(f"The operator declined {row.id} on ")
    assert err.rstrip().endswith("Don't ask again unless they bring it up.")
    assert not row.is_on() and waiting(row.id) is None


@pytest.mark.parametrize("on_approved", ["written", "adopted"], indirect=True)
def test_remove_ends_the_approval(on_approved, capsys, fake):
    row = on_approved
    assert run(capsys, "remove", row.name)[0] == 0
    assert standing(row.id) is None
    assert ledger().last_ended(row.id).end_reason == approvals.ENDED_REMOVED
    if row.form == "written":
        assert run(capsys, "add", "nightly", "--timer", "--every", "30m", "--", PY,
                   "-c", "pass")[0] == 0
    else:
        fake.foreign["site.service"].enabled = False
        fake.foreign["site.service"].active = False
        assert run(capsys, "add", "site", "--unit", "site.service", "--disable")[0] == 0
    assert run(capsys, "enable", row.name)[0] == 3


@pytest.mark.parametrize("on_approved", KINDS, indirect=True)
def test_an_agents_off_is_a_pause_and_the_approval_turns_it_on_again(on_approved,
                                                                     capsys, agent):
    row = on_approved
    assert run(capsys, "disable", row.name)[0] == 0
    assert not row.is_on()
    paused = standing(row.id)
    assert paused is not None and paused.paused is not None and paused.paused_by == "claude"
    assert state_of(capsys, row.name)["state"] == approvals.APPROVED
    agent["harness"] = "codex"  # another agent may turn it on
    code, _out, err = run(capsys, "enable", row.name)
    assert code == 0, err
    assert row.is_on() and standing(row.id).paused is None
    assert len(ledger().requests) == 1


def test_an_approval_the_row_has_not_used_is_not_ended_by_the_row_being_off(
        fake, capsys, monkeypatch, agent_run, person):
    a_timer(fake)
    person["answer"] = True
    approve_at_terminal(monkeypatch, capsys, "nightly")
    person["answer"] = False
    assert state_of(capsys, "nightly")["state"] == approvals.APPROVED
    assert run(capsys, "enable", "nightly")[0] == 0


def test_the_marked_pages_off_ends_the_approval(fake, capsys, monkeypatch, person):
    a_timer(fake)
    assert run(capsys, "enable", "nightly")[0] == 0
    out = acts.disable("nightly", caller=approvals.PAGE_PERSON)
    assert out.ok and standing() is None
    assert ledger().last_ended("services/nightly").end_reason == approvals.ENDED_OFF_PAGE


# --- no write turns an off outside into a standing approval -------------------------------

@pytest.fixture
def form_off(request, fake, site):
    """A row of the form `request.param`, off, with no approval or request."""
    switches = request.getfixturevalue("jotter") if request.param == "module" else None
    return Form(request.param, fake, site, switches)


def _refused_and_asked(capsys, row) -> None:
    """An agent's enable of `row` is refused, a new request is recorded, and the row
    stays off."""
    before = {r.id for r in ledger().requests}
    code, _out, err = run(capsys, "enable", row.name)
    assert code == 3 and "is not approved to turn on from here" in err
    assert waiting(row.id) is not None and waiting(row.id).id not in before
    assert not row.is_on() and standing(row.id) is None


@pytest.mark.parametrize("form_off", KINDS, indirect=True)
def test_the_persons_own_turn_on_then_an_off_outside_ends_the_approval(
        form_off, capsys, person, agent):
    row = form_off
    person["answer"] = True
    assert run(capsys, "enable", row.name)[0] == 0
    assert row.is_on() and standing(row.id) is not None
    row.off_outside()
    person["answer"], agent["harness"] = False, "claude"
    _refused_and_asked(capsys, row)
    assert ledger().last_ended(row.id).end_reason == approvals.ENDED_OFF_OUTSIDE


@pytest.mark.parametrize("kind", ["timer", "daemon", "adopted"])
def test_the_persons_add_with_enable_then_an_off_outside_ends_the_approval(
        fake, capsys, person, agent, kind):
    if kind == "adopted":
        fake.foreign["site.service"] = Unit("daemon", enabled=False)
        argv = ["add", "site", "--unit", "site.service", "--enable"]
    else:
        argv = ["add", "nightly", *(["--timer", "--every", "30m"] if kind == "timer" else []),
                "--enable", "--", PY, "-c", "pass"]
    code, _out, err = run(capsys, *argv)
    assert code == 0, err
    name = argv[1]
    assert standing(f"services/{name}") is not None
    if kind == "adopted":
        fake.foreign["site.service"].enabled = fake.foreign["site.service"].active = False
    else:
        fake.written["nightly"].enabled = fake.written["nightly"].active = False
    person["answer"], agent["harness"] = False, "claude"
    code, _out, err = run(capsys, "enable", name)
    assert code == 3 and "is not approved to turn on from here" in err
    assert waiting(f"services/{name}") is not None and standing(f"services/{name}") is None


@pytest.mark.parametrize("form_off", KINDS, indirect=True)
def test_the_persons_approve_of_a_row_that_is_on_then_an_off_outside_ends_it(
        form_off, capsys, monkeypatch, person, agent):
    row = form_off
    run(capsys, "enable", row.name)  # turned on by the person: on, and approved
    person["answer"] = True
    assert run(capsys, "revoke", row.name)[0] == 0  # on without approval now
    approve_at_terminal(monkeypatch, capsys, row.name)
    assert row.is_on() and standing(row.id) is not None
    row.off_outside()
    person["answer"], agent["harness"] = False, "claude"
    _refused_and_asked(capsys, row)


@pytest.mark.parametrize("on_approved", KINDS, indirect=True)
def test_an_agents_disable_of_a_row_turned_off_outside_does_not_pause_it(on_approved,
                                                                       capsys):
    row = on_approved
    row.off_outside()
    assert run(capsys, "disable", row.name)[0] == 0
    assert standing(row.id) is None
    assert ledger().last_ended(row.id).end_reason == approvals.ENDED_OFF_OUTSIDE
    _refused_and_asked(capsys, row)


@pytest.mark.parametrize("form_off", KINDS, indirect=True)
def test_after_the_persons_turn_on_an_agents_off_is_a_pause(form_off, capsys, person,
                                                            agent):
    row = form_off
    person["answer"] = True
    assert run(capsys, "enable", row.name)[0] == 0
    person["answer"], agent["harness"] = False, "claude"
    assert run(capsys, "disable", row.name)[0] == 0
    assert standing(row.id).paused is not None and not row.is_on()
    code, _out, err = run(capsys, "enable", row.name)
    assert code == 0, err
    assert row.is_on() and ledger().requests == ()


# --- a pause lasts while the row stays off -----------------------------------------------

@pytest.fixture
def paused(on_approved, capsys):
    """`on_approved`'s row, turned off by an agent's own disable."""
    assert run(capsys, "disable", on_approved.name)[0] == 0
    assert standing(on_approved.id).paused is not None and not on_approved.is_on()
    return on_approved


def alert_pass(**kwargs) -> None:
    """One alert pass over every row, with no doctor child, comms or operator's chat."""
    alerts.run(doctor=lambda: ([], None), comms=None, say=lambda text: None, **kwargs)


@pytest.mark.parametrize("on_approved", KINDS, indirect=True)
def test_a_pause_an_on_and_an_off_outside_ends_the_approval(paused, capsys):
    row = paused
    row.on_outside()
    alert_pass()
    assert standing(row.id).paused is None
    row.off_outside()
    assert state_of(capsys, row.name)["state"] == approvals.ENDED
    _refused_and_asked(capsys, row)
    assert ledger().last_ended(row.id).end_reason == approvals.ENDED_OFF_OUTSIDE


@pytest.mark.parametrize("on_approved", KINDS, indirect=True)
def test_an_alert_pass_records_an_off_outside_before_the_row_is_on_again(on_approved,
                                                                         capsys):
    row = on_approved
    row.off_outside()
    alert_pass(dry_run=True)
    assert standing(row.id) is not None  # a dry run records nothing
    alert_pass()
    assert standing(row.id) is None
    row.on_outside()
    assert state_of(capsys, row.name)["state"] == approvals.UNAPPROVED


@pytest.mark.parametrize("on_approved", KINDS, indirect=True)
def test_a_pause_with_nothing_done_outside_still_turns_on_twice_over(on_approved, capsys):
    row = on_approved
    for _ in range(2):
        assert run(capsys, "disable", row.name)[0] == 0
        alert_pass()
        assert standing(row.id).paused is not None and not row.is_on()
        code, _out, err = run(capsys, "enable", row.name)
        assert code == 0, err
        assert row.is_on()
    assert len(ledger().requests) == 1


@pytest.mark.parametrize("seen", [False, True], ids=["unseen", "seen by a pass"])
@pytest.mark.parametrize("on_approved", KINDS, indirect=True)
def test_a_paused_row_on_again_outside_keeps_its_approval_until_the_next_off_outside(
        paused, capsys, seen):
    row = paused
    row.on_outside()
    if seen:
        alert_pass()
    shown = state_of(capsys, row.name)
    assert shown["state"] == approvals.APPROVED and shown["approval"]["paused"] is None
    code, _out, err = run(capsys, "enable", row.name)
    assert code == 0, err
    assert row.is_on() and len(ledger().requests) == 1
    row.off_outside()
    _refused_and_asked(capsys, row)


@pytest.mark.parametrize("on_approved", KINDS, indirect=True)
def test_an_agents_disable_of_a_row_on_again_outside_is_a_pause(paused, capsys):
    row = paused
    row.on_outside()
    assert run(capsys, "disable", row.name)[0] == 0
    assert standing(row.id).paused is not None
    assert run(capsys, "enable", row.name)[0] == 0


@pytest.mark.parametrize("on_approved", ["module"], indirect=True)
def test_a_switch_shows_an_on_and_an_off_outside_that_nothing_saw(paused, capsys):
    row = paused
    row.on_outside()
    row.off_outside()
    assert state_of(capsys, row.name)["reason"] == approvals.ENDED_OFF_OUTSIDE
    _refused_and_asked(capsys, row)


@pytest.mark.parametrize("on_approved", ["written", "daemon", "adopted"], indirect=True)
def test_an_on_and_an_off_outside_that_nothing_saw_leave_the_pause(paused, capsys):
    row = paused
    row.on_outside()
    row.off_outside()
    assert run(capsys, "enable", row.name)[0] == 0


@pytest.fixture
def backup_paused(fake, capsys, person, agent):
    """An adopted Linux timer, turned on by the person and paused by an agent; its key is
    in services' real config, and the key's changes in the core's real history."""
    fake.foreign["backup.timer"] = Unit("timer", enabled=True)
    assert run(capsys, "add", "backup", "--unit", "backup.timer", "--enable")[0] == 0
    person["answer"], agent["harness"] = False, "claude"
    assert run(capsys, "disable", "backup")[0] == 0
    assert standing("services/backup").paused is not None
    assert state_of(capsys, "backup")["state"] == approvals.APPROVED
    return fake.foreign["backup.timer"]


@LINUX
def test_an_adopted_timers_key_switched_outside_in_a_pause_ends_the_approval(
        backup_paused, capsys):
    for on in (True, False):
        moxi.config.set_value(MODULE, "adopted.backup", on, by="cli")
    assert run(capsys, "enable", "backup")[0] == 3
    assert ledger().last_ended("services/backup").end_reason == approvals.ENDED_OFF_OUTSIDE


@LINUX
def test_an_adopted_timers_schedule_disabled_outside_in_a_pause_ends_the_approval(
        backup_paused, capsys):
    backup_paused.enabled = False
    assert run(capsys, "enable", "backup")[0] == 3
    assert ledger().last_ended("services/backup").end_reason == approvals.ENDED_OFF_OUTSIDE


@LINUX
def test_an_adopted_timers_pause_with_nothing_done_outside_turns_on_again(
        backup_paused, capsys):
    assert run(capsys, "enable", "backup")[0] == 0
    assert ledger().requests == ()


@pytest.mark.parametrize("on_approved", KINDS, indirect=True)
def test_the_marked_pages_enable_of_a_paused_row_ends_the_pause(paused, capsys):
    row = paused
    assert acts.enable(row.name, caller=approvals.PAGE_PERSON).ok
    assert row.is_on() and standing(row.id).paused is None
    row.off_outside()
    _refused_and_asked(capsys, row)


@pytest.mark.parametrize("on_approved", KINDS, indirect=True)
def test_the_marked_pages_enable_of_a_row_turned_off_outside_records_its_approval(
        on_approved, capsys):
    row = on_approved
    row.off_outside()
    assert acts.enable(row.name, caller=approvals.PAGE_PERSON).ok
    found = standing(row.id)
    assert row.is_on() and found.way == approvals.WAY_PAGE and found.paused is None
    assert found.given_by == found.used_by == approvals.BY_PAGE_PERSON


@pytest.mark.parametrize("on_approved", KINDS, indirect=True)
def test_an_unmarked_pages_enable_of_a_row_turned_off_outside_is_asked(on_approved,
                                                                      capsys):
    row = on_approved
    row.off_outside()
    out = acts.enable(row.name, caller=approvals.other(name="the services page"))
    assert out.code == 3 and not row.is_on()
    assert ledger().waiting(row.id).asked_by == "the services page"


# --- a decline ---------------------------------------------------------------------------

def test_a_decline_refuses_the_retry_and_after_remove_and_add_is_only_shown(
        fake, capsys, monkeypatch, agent_run, person):
    a_timer(fake)
    run(capsys, "enable", "nightly")
    person["answer"] = True
    answering(monkeypatch, "y\n")
    code, out, _err = run(capsys, "decline", "nightly")
    assert code == 0 and "services/nightly declined" in out
    assert waiting() is None
    decline = ledger().decline("services/nightly")
    assert decline.declined_by == approvals.BY_PERSON and decline.live
    person["answer"] = False
    code, _out, err = run(capsys, "enable", "nightly")
    assert code == 3
    assert err.startswith("The operator declined services/nightly on ")
    assert err.rstrip().endswith(". Don't ask again unless they bring it up.")
    assert ledger().requests[-1].end_reason == approvals.ENDED_DECLINED
    assert len(ledger().requests) == 1  # nothing new recorded
    assert state_of(capsys, "nightly")["state"] == approvals.DECLINED
    # Removed and added again: the decline is kept, shown, and holds nothing back.
    assert run(capsys, "remove", "nightly")[0] == 0
    assert ledger().decline("services/nightly").live is False
    code, _out, err = run(capsys, "add", "nightly", "--timer", "--every", "30m",
                          "--enable", "--", PY, "-m", "http.server")
    assert code == 3 and "is not approved to turn on from here" in err
    assert waiting().block.split("\n")[-1].startswith("  you declined this on ")
    # The person's approve clears the decline.
    person["answer"] = True
    approve_at_terminal(monkeypatch, capsys, "nightly")
    assert ledger().decline("services/nightly") is None


def test_a_changed_row_after_a_decline_asks_again_with_the_declines_line(
        fake, capsys, monkeypatch, agent_run, person):
    a_timer(fake)
    person["answer"] = True
    answering(monkeypatch, "y\n")
    assert run(capsys, "decline", "nightly")[0] == 0
    person["answer"] = False
    store.write(lambda c: c.execute("UPDATE services SET every = '1h' WHERE name = 'nightly'"))
    code, _out, err = run(capsys, "enable", "nightly")
    assert code == 3 and "is not approved to turn on from here" in err
    assert "  you declined this on " in err


# --- a unit that runs already ------------------------------------------------------------

@pytest.mark.parametrize("ref, unit", [
    ("backup.timer", Unit("timer", enabled=True)),
    ("site.service", Unit("daemon", enabled=True, active=True)),
])
def test_registering_a_running_unit_changes_nothing_and_runs_without_approval(
        fake, no_modules, capsys, agent_run, ref, unit):
    if fake.supervisor != "systemd" or (ref.endswith(".timer") and sys.platform != "linux"):
        fake.supervisor = "systemd"
    fake.foreign[ref] = unit
    before = (unit.enabled, unit.active)
    code, out, err = run(capsys, "add", "one", "--unit", ref, "--enable")
    assert code == 0, err
    assert "on: it was on already, and it runs without approval" in out
    assert fake.acts() == [] and (unit.enabled, unit.active) == before
    assert store.get("one").enabled is True
    assert state_of(capsys, "one")["state"] == approvals.UNAPPROVED
    # No approval; the one request is services' own, for the code its message gives.
    assert ledger().approvals == ()
    assert [r.asker for r in ledger().requests] == [store.ASKER_SERVICES]
    assert len(store.read_messages()) == 1
    # Once off, turning it on again needs an approval.
    assert run(capsys, "disable", "one")[0] == 0
    assert run(capsys, "enable", "one")[0] == 3
    assert not store.get("one").enabled


def test_an_agents_enable_of_a_row_that_is_on_without_approval_asks_and_leaves_it_on(
        fake, capsys, agent_run):
    a_timer(fake, on=True)
    code, _out, err = run(capsys, "enable", "nightly")
    assert code == 3 and "is not approved to turn on from here" in err
    assert store.get("nightly").enabled and fake.written["nightly"].enabled
    assert waiting() is not None
    assert state_of(capsys, "nightly")["state"] == approvals.UNAPPROVED


def test_the_persons_add_of_a_running_unit_is_an_approval(fake, capsys):
    fake.foreign["site.service"] = Unit("daemon", enabled=True, active=True)
    code, _out, err = run(capsys, "add", "site", "--unit", "site.service", "--enable")
    assert code == 0, err
    assert standing("services/site") is not None
    assert state_of(capsys, "site")["state"] == approvals.APPROVED


def test_a_daemon_that_runs_but_does_not_start_at_login_is_stored_off_and_not_stopped(
        fake, capsys, agent_run):
    fake.foreign["site.service"] = Unit("daemon", enabled=False, active=True)
    code, out, err = run(capsys, "add", "site", "--unit", "site.service", "--enable")
    assert code == 3 and "is not approved to turn on from here" in err
    assert "site.service is left as the supervisor has it" in err
    assert fake.acts() == [] and fake.foreign["site.service"].active
    assert store.get("site").enabled is False and waiting("services/site") is not None


@LINUX
def test_an_adopted_timer_that_is_off_is_still_wrapped_with_its_key_off(fake, capsys,
                                                                        agent_run):
    from moxi_services import state

    fake.foreign["backup.timer"] = Unit("timer", enabled=False)
    code, _out, _err = run(capsys, "add", "backup", "--unit", "backup.timer", "--enable")
    assert code == 3
    assert "backup.timer" in fake.wrapped and fake.acts() == []
    assert state.key_on("backup") is False and not store.get("backup").enabled


def test_a_unit_whose_definition_cant_be_read_is_refused_with_its_problem(fake, capsys,
                                                                         agent_run):
    fake.foreign["site.service"] = Unit("daemon", enabled=False)
    add(**adopted("site", kind="daemon", unit="site.service"))
    fake.definitions["site.service"] = "systemctl show failed: bus closed"
    code, _out, err = run(capsys, "enable", "site")
    assert code == 3
    assert "site.service can't be read: systemctl show failed: bus closed" in err
    assert "no request is recorded and nothing is turned on" in err
    assert ledger().requests == () and not fake.foreign["site.service"].enabled


# --- the ways named -----------------------------------------------------------------------

def _ways(capsys) -> list[str]:
    code, _out, err = run(capsys, "enable", "nightly")
    assert code == 3
    lines = err.splitlines()
    start = lines.index("They can approve in any of these ways:") + 1
    return lines[start:lines.index("", start)]


TERMINAL_ONLY = ["at their own terminal: moxi services approve nightly"]


def _link(**fields):
    base = dict(identity=CONNECTOR, held=True, recorded=True, wake="works", linked=True)
    base.update(fields)
    return SimpleNamespace(**base)


@pytest.mark.parametrize("setup", [
    "comms absent", "no interface 8", "default identity, no connector", "connector down",
    "no chat on record", "an address nothing has rung", "a stale address",
    "a read that raises", "a read that overruns",
])
def test_only_the_terminal_is_named_unless_the_chat_is_linked(fake, capsys, monkeypatch,
                                                             comms, agent_run, setup):
    a_timer(fake)
    api = FakeComms()
    comms["api"] = api
    if setup == "comms absent":
        comms["api"] = None
    elif setup == "no interface 8":
        import moxi.modules

        # services' own loader, over a comms that offers no interface 8.
        load = moxi.modules.load
        monkeypatch.setattr(moxi.modules, "load", lambda name, interface=None: (
            SimpleNamespace(ok=False, api=None) if name == "comms" and interface == 8
            else load(name) if interface is None else load(name, interface=interface)))
        assert comms["real"]() is None
        comms["api"] = None
    elif setup == "default identity, no connector":
        api.link = _link(held=False, recorded=False, wake="missing", linked=False)
    elif setup == "connector down":
        api.link = _link(held=False, linked=False)
    elif setup == "no chat on record":
        api.link = _link(recorded=False, wake="missing", linked=False)
    elif setup == "an address nothing has rung":
        api.link = _link(wake="works", linked=False)
    elif setup == "a stale address":
        api.link = _link(wake="stale", linked=False)
    elif setup == "a read that raises":
        api.link = DaemonOffline("comms daemon is not running")
    else:
        monkeypatch.setattr(approvals, "COMMS_SECONDS", 0.05)
        api.link_delay_s = 1.0
    assert _ways(capsys) == TERMINAL_ONLY


def test_the_chat_is_named_when_comms_reads_it_as_linked(fake, capsys, chat, agent_run):
    a_timer(fake)
    chat.link = _link(identity="phone-app")
    found = _ways(capsys)
    assert found == [*TERMINAL_ONLY,
                     f'through phone-app: it sends you a message that says "approve '
                     f'{waiting().code}", and you run moxi services enable nightly '
                     "--approved comms:<id>"]


OWN_MESSAGE = ('in a comms message of their own that says "approve {code}", and you run '
               "moxi services enable nightly --approved comms:<id>")


def test_a_message_of_their_own_is_named_when_comms_keeps_the_person_mark(
        fake, capsys, chat, agent_run):
    a_timer(fake)
    chat.mark = True
    found = _ways(capsys)
    assert found[-1] == OWN_MESSAGE.format(code=waiting().code)
    assert len(found) == 3


@pytest.mark.parametrize("setup", ["an older daemon", "a read that raises",
                                   "a read that overruns", "no interface 11"])
def test_a_message_of_their_own_is_not_named_without_the_mark(fake, capsys, chat,
                                                              monkeypatch, comms,
                                                              agent_run, setup):
    a_timer(fake)
    if setup == "a read that raises":
        chat.mark = DaemonOffline("comms daemon is not running")
    elif setup == "a read that overruns":
        monkeypatch.setattr(approvals, "COMMS_SECONDS", 0.05)

        def slow(*, timeout_s=10.0):
            time.sleep(1.0)
            return True
        chat.keeps_person_mark = slow
    elif setup == "no interface 11":
        chat.mark = True
        monkeypatch.setattr(approvals, "comms_api", lambda interface=None: (
            None if interface == approvals.MARK_INTERFACE else chat))
    found = _ways(capsys)
    assert not any("of their own" in line for line in found)
    assert len(found) == 2


def test_no_text_names_a_way_that_is_not_built(fake, capsys, monkeypatch, chat, agent_run):
    # The refusal quotes the request's code, two words of the list, and "planet" holds
    # "lane": the words are looked for in Moxi's own text, the code taken out.
    monkeypatch.setattr(approvals, "code", lambda request_id, digest: "planet castle")
    a_timer(fake)
    chat.mark = True
    code, _out, err = run(capsys, "enable", "nightly")
    text = err.casefold()
    assert "approve planet castle" in text
    text = text.replace("planet castle", "")
    for word in ("page", "settings", "browser", "will be told", "notif", "type ", "lane"):
        assert word not in text


# --- the code and the phrase --------------------------------------------------------------

@pytest.mark.parametrize("text, approves", [
    ("approve amber fox", True),
    ("yes, approve amber fox", True),
    ("Approve: Amber Fox.", True),
    ("approve amber fox!", True),
    ("disapprove amber fox", False),
    ("don't approve amber fox", False),
    ("don\u2019t approve amber fox", False),
    ("do not approve amber fox", False),
    ("never approve amber fox", False),
    ("no, approve amber fox", False),
    ("approve amber", False),
    ("approve amber cat", False),
    ("approve amberfox", False),
    ("approved amber fox", False),
    ("approve fox amber", False),
    ("approve amber-fox", True),
])
def test_the_phrase(text, approves):
    assert approvals.phrase_approves(text, "amber fox") is approves


def test_the_words():
    words = approvals.WORDS
    assert len(words) >= 256 and len(set(words)) == len(words)
    assert all(w.isalpha() and w == w.lower() and w.isascii() for w in words)
    read = approvals.NEGATIONS | {approvals.APPROVE, "don't"}
    assert not read & set(words)
    assert "amber" in words and "fox" in words


def test_a_code_is_two_different_words_of_the_list():
    for n in range(200):
        first, second = approvals.code(f"{n:016x}", "d" * 64).split()
        assert first != second and first in approvals.WORDS and second in approvals.WORDS


def test_two_waiting_requests_never_share_a_code(fake, capsys, monkeypatch, agent_run):
    a_timer(fake)
    a_timer(fake, "hourly")
    drawn = iter(["amber fox", "amber fox", "cobalt wren"])
    monkeypatch.setattr(approvals, "code", lambda request_id, digest: next(drawn))
    run(capsys, "enable", "nightly")
    run(capsys, "enable", "hourly")
    assert waiting().code == "amber fox"
    assert waiting("services/hourly").code == "cobalt wren"


# --- a message as the approval -----------------------------------------------------------

@pytest.fixture
def asked(fake, capsys, chat, agent_run):
    """A timer, off, an agent's request for it waiting, and comms linked."""
    a_timer(fake)
    assert run(capsys, "enable", "nightly")[0] == 3
    return waiting()


def _approved(capsys, ident="1"):
    return run(capsys, "enable", "nightly", "--approved", f"comms:{ident}")


def _nothing_recorded(fake):
    assert standing() is None and not store.get("nightly").enabled
    assert not fake.written["nightly"].enabled
    assert len(ledger().requests) == 1 and waiting() is not None


def test_a_message_from_the_connectors_identity_approves_and_turns_it_on(asked, capsys,
                                                                         chat, fake):
    chat.message(1, f"yes, approve {asked.code}")
    code, _out, err = _approved(capsys)
    assert code == 0, err
    approval = standing()
    assert approval.way == "comms" and approval.pointer == "comms:1"
    assert approval.given_by == CONNECTOR and approval.used is not None
    assert store.get("nightly").enabled and waiting() is None


def test_a_message_for_a_request_whose_row_changed_since_approves_nothing(asked, capsys,
                                                                         chat, fake):
    store.write(lambda c: c.execute("UPDATE services SET every = '5m' WHERE name = ?",
                                    ("nightly",)))
    chat.message(1, f"approve {asked.code}")
    code, _out, err = _approved(capsys)
    assert code == 3 and "the row changed since the request" in err
    assert standing() is None and not store.get("nightly").enabled
    assert not fake.written["nightly"].enabled


def test_a_message_from_the_operator_with_the_person_mark_approves(asked, capsys, chat):
    chat.message(1, f"approve {asked.code}", name="operator", tier="operator", person=True)
    code, _out, err = _approved(capsys)
    assert code == 0, err
    assert standing().pointer == "comms:1"


@pytest.mark.parametrize("why, message", [
    ("the same name in another scope", dict(name=f"{CONNECTOR}@proj")),
    ("without the code", dict(text="approve it")),
    ("older than the request", dict(timestamp="2001-01-01T00:00:00Z")),
    ("unverified", dict(attribution="labeled")),
    ("the operator with no mark", dict(name="operator", tier="operator")),
    ("a mark that isn't True", dict(name="operator", tier="operator", person="true")),
    ("a mark of 1", dict(name="operator", tier="operator", person=1)),
    ("an agent named operator", dict(name="operator", tier="chosen", person=True)),
    ("the asking agent's own", dict(name="claude-7", tier="chosen")),
    ("another agent's", dict(name="helper", tier="standing")),
])
def test_a_message_that_does_not_count_records_and_turns_on_nothing(asked, capsys, chat,
                                                                    fake, why, message):
    chat.identity = "claude-7"
    fields = dict(text=f"approve {asked.code}")
    fields.update(message)
    text = fields.pop("text")
    chat.message(1, text, **fields)
    code, _out, err = _approved(capsys)
    assert code == 3 and "comms:1 does not approve it" in err
    assert "at their own terminal: moxi services approve nightly" in err
    _nothing_recorded(fake)


def test_a_message_sent_in_the_same_second_as_the_request_counts(asked, capsys, chat):
    stamp = asked.asked.replace("Z", ".000001+00:00")
    chat.message(1, f"approve {asked.code}", timestamp=stamp)
    assert _approved(capsys)[0] == 0


def test_an_id_comms_doesnt_hold_is_refused(asked, capsys, chat, fake):
    code, _out, err = _approved(capsys, "404")
    assert code == 3 and "comms holds no message comms:404" in err
    _nothing_recorded(fake)


@pytest.mark.parametrize("argv", [
    ["enable", "nightly", "--approved", "1"],
    ["enable", "nightly", "--approved", "comms:"],
    ["enable", "nightly", "--approved", "message:1"],
    ["enable", "nightly", "hourly", "--approved", "comms:1"],
])
def test_a_malformed_pointer_or_two_ids_is_asked_wrongly(asked, capsys, chat, fake, argv):
    a_timer(fake, "hourly")
    chat.message(1, f"approve {asked.code}")
    code, _out, _err = run(capsys, *argv)
    assert code == 2 and chat.read == []
    _nothing_recorded(fake)


def test_without_comms_a_message_is_refused_with_the_ways(asked, capsys, comms, fake):
    comms["api"] = None
    code, _out, err = _approved(capsys)
    assert code == 3 and "no message can approve" in err
    assert err.rstrip().endswith("They can approve in any of these ways:\n"
                                 "at their own terminal: moxi services approve nightly")
    _nothing_recorded(fake)


@pytest.mark.parametrize("error", [DaemonOffline("down"), DaemonTimeout("slow")])
def test_with_comms_daemon_down_a_message_is_try_again(asked, capsys, chat, fake, error):
    chat.raises = error
    code, _out, err = _approved(capsys)
    assert code == 75 and "try again" in err
    _nothing_recorded(fake)


def test_the_code_typed_as_an_argument_or_in_the_agents_own_message_approves_nothing(
        asked, capsys, chat, fake, monkeypatch):
    words = asked.code.split()
    code, _out, _err = run(capsys, "enable", "nightly", *words)
    assert code == 3 and not store.get("nightly").enabled
    code, _out, _err = run(capsys, "enable", "nightly", f"approve {asked.code}")
    assert code == 3 and not store.get("nightly").enabled
    chat.identity = "claude-7"
    chat.message(2, f"approve {asked.code}", name="claude-7", tier="chosen")
    assert _approved(capsys, "2")[0] == 3
    for name in ("MOXI_SERVICES_APPROVED", "MOXI_SERVICES_NO_APPROVAL", "MOXI_APPROVE",
                 "MOXI_SERVICES_FORCE"):
        monkeypatch.setenv(name, "1")
    assert run(capsys, "enable", "nightly")[0] == 3
    for flag in ("--force", "--yes", "--approved-by-operator"):
        assert run(capsys, "enable", "nightly", flag)[0] == 2
    _nothing_recorded(fake)


def test_where_the_person_runs_it_the_message_is_not_read(asked, capsys, chat, person):
    person["answer"] = True
    code, _out, err = _approved(capsys, "999")
    assert code == 0, err
    assert chat.read == [] and standing().way == "terminal"


# --- the reads ----------------------------------------------------------------------------

def _seen(capsys, name: str) -> tuple[dict, str]:
    """A row's approval in `list --json` (which must match `show --json`), and `show`'s
    approval line."""
    code, out, _ = run(capsys, "list", "--json")
    listed = {r["id"]: r["approval"] for r in json.loads(out)}
    ident = name if "/" in name else f"services/{name}"
    assert listed[ident] == state_of(capsys, name)
    code, out, _ = run(capsys, "show", name)
    line = next((ln for ln in out.splitlines() if ln.startswith("  approval ")), "")
    return listed[ident], line


def test_each_state_in_show_and_list_json(fake, no_modules, capsys, monkeypatch, person,
                                          agent):
    a_timer(fake)
    seen, line = _seen(capsys, "nightly")
    assert seen == {"state": "none", "reason": None, "request": None, "approval": None,
                    "decline": None}
    assert line.split()[1:] == ["none"]
    person["answer"], agent["harness"] = False, "claude"
    run(capsys, "enable", "nightly")
    seen, line = _seen(capsys, "nightly")
    assert seen["state"] == "waiting" and seen["request"]["asked_by"] == "claude"
    assert seen["request"]["code"] == waiting().code
    assert seen["request"]["block"] == WRITTEN_TIMER
    assert "waiting: asked by claude" in line and waiting().code in line
    person["answer"] = True
    answering(monkeypatch, "y\n")
    run(capsys, "decline", "nightly")
    seen, line = _seen(capsys, "nightly")
    assert seen["state"] == "declined" and seen["decline"]["by"] == approvals.BY_PERSON
    assert "declined by the operator at their terminal" in line
    approve_at_terminal(monkeypatch, capsys, "nightly")
    seen, line = _seen(capsys, "nightly")
    assert seen["state"] == "approved" and seen["approval"]["way"] == "terminal"
    assert "approved at the terminal" in line
    person["answer"] = False
    run(capsys, "enable", "nightly")
    store.write(lambda c: c.execute("UPDATE services SET every = '5m' WHERE name = 'nightly'"))
    seen, line = _seen(capsys, "nightly")
    assert seen["state"] == "changed since approved"
    assert seen["reason"] == approvals.ENDED_CHANGED
    run(capsys, "revoke", "nightly")
    seen, _line = _seen(capsys, "nightly")
    assert seen["state"] == "running without approval"
    run(capsys, "disable", "nightly")
    seen, line = _seen(capsys, "nightly")
    assert seen["state"] == "ended" and seen["reason"] == approvals.ENDED_REVOKED
    assert "ended: revoked" in line


def test_a_module_row_with_no_switch_and_a_triggered_row_have_no_approval_state(
        fake, jotter, capsys, monkeypatch):
    fake.foreign["x@failure.service"] = Unit("daemon", enabled=None)
    add(**adopted("note", kind="triggered", unit="x@failure.service", enabled=True))
    code, out, _ = run(capsys, "list", "--json")
    listed = {r["id"]: r["approval"] for r in json.loads(out)}
    assert listed["jotter/keep"] is None and listed["services/note"] is None
    assert listed["jotter/relay"]["state"] == "none"
    for verb in ("approve", "decline"):
        answering(monkeypatch, "y\n")
        code, _out, err = run(capsys, verb, "jotter/keep")
        assert code == 3 and "has no on and off of its own" in err
    assert ledger() == store.Ledger()


def test_the_reads_write_nothing(fake, no_modules, capsys, monkeypatch, store_path,
                                person, agent):
    a_timer(fake)
    person["answer"], agent["harness"] = False, "claude"
    run(capsys, "enable", "nightly")
    person["answer"] = True
    approve_at_terminal(monkeypatch, capsys, "nightly")
    person["answer"] = False
    run(capsys, "enable", "nightly")
    # An end the reads work out: a change, and an off made elsewhere.
    store.write(lambda c: c.execute("UPDATE services SET every = '5m' WHERE name = 'nightly'"))
    fake.written["nightly"].enabled = False
    files = sorted(store_path.parent.iterdir())
    before = {p: p.read_bytes() for p in files}
    for argv in (["list", "--json"], ["show", "nightly"], ["show", "nightly", "--json"],
                 ["list"]):
        assert run(capsys, *argv)[0] == 0
    list(doctor.rows())
    assert sorted(store_path.parent.iterdir()) == files
    assert {p: p.read_bytes() for p in files} == before



# --- the services page, named only after its read ----------------------------------------

def test_the_page_is_named_among_the_ways_where_the_shell_offers_it(fake, capsys,
                                                                   agent_run,
                                                                   page_offered):
    a_timer(fake)
    page_offered["on"] = True
    assert _ways(capsys) == [*TERMINAL_ONLY, "on the services page"]


@pytest.mark.parametrize("ui", ["absent", "older", "raises", "offers"])
def test_page_offered_reads_ui_at_the_marks_interface(monkeypatch, page_offered, ui):
    import moxi.modules

    asked = []

    def load(name, interface=None):
        asked.append((name, interface))
        if ui == "raises":
            raise OSError("no entry points")
        if ui == "offers":
            return SimpleNamespace(ok=True, api=SimpleNamespace(person=lambda: False))
        return SimpleNamespace(ok=False, api=None, reason=ui)
    monkeypatch.setattr(moxi.modules, "load", load)
    assert page_offered["real"]() is (ui == "offers")
    assert asked == [("ui", approvals.UI_MARK_INTERFACE)]
