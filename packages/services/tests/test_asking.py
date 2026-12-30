"""The launcher's ask beside services' own request: the request, its code and its readers
stay as they are, the launcher's ask is added, a yes by either way counts, and the
operator's last act on the row ends both; against fake units, a stand-in for the
launcher's API and a stand-in for comms."""

from __future__ import annotations

import re
import sqlite3
import subprocess
import sys
import threading
import time
from types import SimpleNamespace

import moxi.config
import moxi.store
import pytest
from moxi.paths import Layout

from moxi_services import acts, approvals, asking, cli, prompt_approval, store
from moxi_services.rows import MODULE

from fake_units import Unit
from services_kit import add, adopted
from test_approvals import KINDS, LINUX, FakeComms, Form, a_timer, approve_at_terminal
from test_approvals import jotter  # noqa: F401 -- a fixture
from test_approvals import ledger, run, standing, waiting

ROW = "services/nightly"


class FakeLauncher:
    """The launcher's API at interface 12, in memory: each request a dict, answered by
    `answer` as the operator would."""

    def __init__(self):
        self.rows: dict[str, dict] = {}
        self.asked: list[tuple[str, str, list[str]]] = []
        self.ended: list[str] = []
        self.limit = 14000
        self.door = "claude-app"
        self.no_door = False
        self.end_raises: BaseException | None = None
        self.typed = SimpleNamespace(found=False, window=False, why="")
        self.made = 0

    def _state(self, rid):
        row = self.rows[rid]
        return "used" if row["used"] else row["state"]

    def _of(self, rid, outcome, stopped=None):
        row = self.rows[rid]
        state = self._state(rid)
        replies = state == "asked" and not self.no_door
        return SimpleNamespace(
            id=rid, module="services", state=state, outcome=outcome, stopped=stopped,
            digest=row["digest"], by=row.get("by"), at=row.get("at"), why=None,
            lines=((f"no-door: nobody to ask",) if state == "untold"
                   else (f"request {rid}: sent to {self.door}",)),
            replies=replies, door=self.door if replies else None)

    def ask_approval(self, module, words, digest, command):
        self.asked.append((words, digest, list(command)))
        for rid, row in self.rows.items():
            if row["digest"] == digest and self._state(rid) in ("asked", "allowed"):
                return self._of(rid, "again")
            if row["digest"] == digest and self._state(rid) == "untold":
                # An open request that reached no door is sent now, under its own id.
                row["state"] = "untold" if self.no_door else "asked"
                return self._of(rid, "no-door" if self.no_door else "asked")
        self.made += 1
        rid = f"r{self.made:04d}"
        self.rows[rid] = dict(state="untold" if self.no_door else "asked", digest=digest,
                              used=False)
        return self._of(rid, "no-door" if self.no_door else "asked")

    def read_approval(self, module, rid):
        if rid not in self.rows:
            return SimpleNamespace(id=rid, state="unknown", outcome="read", digest=None,
                                   by=None, at=None, lines=(), replies=False, door=None)
        return self._of(rid, "read")

    def use_approval(self, module, rid, digest):
        if rid not in self.rows:
            return SimpleNamespace(id=rid, outcome="refused", stopped="unknown")
        state = self._state(rid)
        if state == "allowed" and self.rows[rid]["digest"] == digest:
            self.rows[rid]["used"] = True
            return self._of(rid, "used")
        return self._of(rid, "refused", stopped=state)

    def free_approval(self, module, rid):
        self.rows[rid]["used"] = False
        return self._of(rid, "freed")

    def end_approval(self, module, rid, why):
        if self.end_raises is not None:
            raise self.end_raises
        self.ended.append(rid)
        if rid in self.rows and self._state(rid) in ("asked", "untold", "allowed"):
            self.rows[rid]["state"] = "ended"
            return self._of(rid, "ended")
        return SimpleNamespace(id=rid, outcome="refused", state="unknown")

    def words_limit(self):
        return self.limit

    def typed_yes(self):
        return self.typed

    def answer(self, rid, word, *, at=None, by="claude-app"):
        """The operator's answer to request `rid`: yes or no."""
        self.rows[rid].update(state="allowed" if word == "yes" else "refused", by=by,
                              at=at or store.now())


class Askers(FakeLauncher):
    """The launcher at interface 14 as agents' turn-ons meet it: one request for a digest
    whoever asks, the first agent its asker (`Approval.asker`), each asking agent noted as
    shown it, and a yes typed to an agent counted only once that agent was shown it
    (`said`), as `moxi launcher answer RID yes --said` refuses "no agent asked this here".
    Agents are known by `chat.identity`, their comms name."""

    def __init__(self, chat):
        super().__init__()
        self.chat = chat
        self.shown: set[tuple[str, str]] = set()

    def ask_approval(self, module, words, digest, command):
        found = super().ask_approval(module, words, digest, command)
        self.rows[found.id].setdefault("asker", self.chat.identity)
        self.shown.add((found.id, self.chat.identity))
        return self._with(found)

    def read_approval(self, module, rid):
        return self._with(super().read_approval(module, rid))

    def _with(self, found):
        asker = self.rows.get(found.id, {}).get("asker")
        return SimpleNamespace(**{**vars(found), "asker": asker})

    def said(self, rid, who) -> bool:
        """A plain yes the agent `who` read from the operator: counted only once `who`
        was shown request `rid`."""
        if (rid, who) not in self.shown:
            return False
        self.answer(rid, "yes")
        return True


@pytest.fixture
def api(launcher):
    found = FakeLauncher()
    launcher["api"] = found
    return found


@pytest.fixture
def chat(comms):
    found = FakeComms()
    comms["api"] = found
    return found


@pytest.fixture
def agent_run(person, agent):
    person["answer"] = False
    agent["harness"] = "claude"


def rid() -> str | None:
    return waiting().rid


def on() -> bool:
    return store.get("nightly").enabled is True


@pytest.fixture(params=KINDS)
def a_row(request, fake, site):
    """One row of each kind that differs here: a written timer, a written daemon, an
    adopted daemon and a module's daemon behind its switch."""
    switches = request.getfixturevalue("jotter") if request.param == "module" else None
    return Form(request.param, fake, site, switches)


def asked_earlier(monkeypatch, capsys, ident: str) -> None:
    """An agent's `enable` of `ident`, recorded a few seconds back: the settings
    history's times are whole seconds, so a change made next is after it."""
    monkeypatch.setattr(store, "clock", lambda: time.time() - 5)
    assert run(capsys, "enable", ident)[0] == 75
    monkeypatch.setattr(store, "clock", time.time)


# --- nothing lost ---------------------------------------------------------------------------

def test_an_agents_enable_adds_one_ask_to_the_one_request(fake, capsys, api, agent_run):
    a_timer(fake)
    code, _out, err = run(capsys, "enable", "nightly")
    request = waiting()
    assert code == 75, err
    assert request.rid == "r0001" and request.code
    assert api.asked[0][0] == request.block
    assert api.asked[0][1] == asking.launcher_digest(ROW, request.digest, request.id)
    assert api.asked[0][2] == ["moxi", "services", "enable", ROW]
    assert "They can answer there with a plain yes." in err
    assert "After a yes, run: moxi services enable nightly --request r0001" in err
    code, _out, again = run(capsys, "enable", "nightly")
    assert code == 75 and again == err
    assert len(api.asked) == 1 and len(ledger().requests) == 1
    assert waiting().code == request.code


def test_two_agents_meet_one_request_and_a_yes_typed_to_the_second_counts_after_its_ask(
        fake, capsys, launcher, chat, agent_run):
    a_timer(fake)
    api = launcher["api"] = Askers(chat)
    chat.identity = "agent-a"
    code, _out, first = run(capsys, "enable", "nightly")
    assert code == 75, first
    assert rid() == "r0001" and api.made == 1
    assert "Nobody can tell you when they answer" not in first
    assert not api.said("r0001", "agent-b")
    chat.identity = "agent-b"
    code, _out, second = run(capsys, "enable", "nightly")
    assert code == 75, second
    assert rid() == "r0001" and api.made == 1 and api.rows["r0001"]["asker"] == "agent-a"
    assert "Nobody can tell you when they answer, so run that once they say they have." \
        in second
    assert api.said("r0001", "agent-b")
    code, _out, err = run(capsys, "enable", "nightly", "--request", "r0001")
    assert code == 0, err
    assert on() and standing().pointer == "launcher:r0001" and api.made == 1


def test_a_request_the_watch_made_keeps_its_code_and_gains_an_ask(fake, capsys, api, chat,
                                                                  agent_run):
    row = a_timer(fake)
    made = approvals.ask(row, approvals.read_digest(row), asked_by=approvals.BY_CHANGE,
                         asker=store.ASKER_SERVICES)
    assert run(capsys, "enable", "nightly")[0] == 75
    assert waiting().id == made.id and waiting().code == made.code and rid() == "r0001"
    chat.message(7, f"approve {made.code}")
    code, _out, err = run(capsys, "enable", "nightly", "--approved", "comms:7")
    assert code == 0, err
    assert on() and standing().way == "comms"


def test_a_block_over_the_limit_is_asked_three_times_with_one_code_and_no_ask(
        fake, capsys, api, agent_run):
    a_timer(fake)
    api.limit = 10
    outs = [run(capsys, "enable", "nightly") for _ in range(3)]
    assert {code for code, _o, _e in outs} == {3}
    assert len(ledger().requests) == 1 and rid() is None and api.asked == []
    assert "The launcher was not asked: the request is" in outs[0][2]
    assert outs[0][2] == outs[1][2] == outs[2][2] and waiting().code


def test_an_untold_ask_stays_and_its_later_yes_counts(fake, capsys, api, agent_run):
    a_timer(fake)
    api.no_door = True
    code, _out, err = run(capsys, "enable", "nightly")
    assert code == 3 and "reached no door" in err
    assert run(capsys, "enable", "nightly")[0] == 3
    assert len(api.asked) == 2 and rid() == "r0001"
    api.answer("r0001", "yes")
    code, _out, err = run(capsys, "enable", "nightly")
    assert code == 0, err
    assert on() and standing().way == "launcher" and standing().pointer == "launcher:r0001"


@pytest.mark.parametrize("over", ["expired", "unknown"])
def test_an_expired_or_unknown_ask_is_asked_again_with_the_same_code(fake, capsys, api,
                                                                     agent_run, over):
    a_timer(fake)
    run(capsys, "enable", "nightly")
    code_words = waiting().code
    if over == "expired":
        api.rows["r0001"]["state"] = "expired"
    else:
        del api.rows["r0001"]
    assert run(capsys, "enable", "nightly")[0] == 75
    assert len(api.asked) == 2 and rid() == "r0002"
    assert waiting().code == code_words and len(ledger().requests) == 1


def test_each_kind_of_row_asks_once_and_a_plain_yes_turns_it_on_once(a_row, capsys, api,
                                                                     agent_run):
    row = a_row
    code, _out, err = run(capsys, "enable", row.name)
    assert code == 75, err
    assert waiting(row.id).rid == "r0001"
    assert api.asked[0][2] == ["moxi", "services", "enable", row.id]
    assert not row.is_on()
    api.answer("r0001", "yes")
    code, _out, err = run(capsys, "enable", row.name, "--request", "r0001")
    assert code == 0, err
    assert row.is_on() and standing(row.id).pointer == "launcher:r0001"
    # An agent's disable then enable asks nothing.
    assert run(capsys, "disable", row.name)[0] == 0 and not row.is_on()
    code, _out, err = run(capsys, "enable", row.name)
    assert code == 0, err
    assert row.is_on() and len(api.asked) == 1 and len(ledger().approvals) == 1


# --- a yes, and the operator's last act -----------------------------------------------------

def test_a_plain_yes_turns_it_on_once_with_or_without_request(fake, capsys, api, agent_run):
    a_timer(fake)
    run(capsys, "enable", "nightly")
    api.answer("r0001", "yes")
    code, _out, err = run(capsys, "enable", "nightly", "--request", "r0001")
    assert code == 0, err
    assert on() and api.rows["r0001"]["used"] and waiting() is None
    assert len(ledger().approvals) == 1


@pytest.mark.parametrize("act", ["revoke", "decline", "disable", "remove"])
@pytest.mark.parametrize("read", [True, False])
def test_the_operators_last_act_ends_a_yes_of_either_way(fake, capsys, monkeypatch, api,
                                                         chat, person, agent, act, read):
    a_timer(fake)
    person["answer"], agent["harness"] = False, "claude"
    run(capsys, "enable", "nightly")
    asked = waiting()
    api.answer("r0001", "yes")
    chat.message(7, f"approve {asked.code}")
    if read:
        asking.heard(api, ROW)
    person["answer"], agent["harness"] = True, None
    if act == "decline":
        from test_approvals import answering

        answering(monkeypatch, "y\n")
    assert run(capsys, act, "nightly")[0] == 0
    assert ledger().request(asked.id).ended is not None
    assert api.rows["r0001"]["state"] == "ended"
    if act == "remove":
        return
    person["answer"], agent["harness"] = False, "claude"
    assert run(capsys, "enable", "nightly", "--request", "r0001")[0] == 3
    assert run(capsys, "enable", "nightly", "--approved", "comms:7")[0] == 3
    assert run(capsys, "enable", "nightly")[0] in (3, 75)
    assert not on() and fake.written["nightly"].enabled is False


def test_an_end_the_launcher_refuses_is_let_go_by_the_next_command(fake, capsys, api,
                                                                    person, agent):
    a_timer(fake)
    person["answer"], agent["harness"] = False, "claude"
    run(capsys, "enable", "nightly")
    api.answer("r0001", "yes")
    api.end_raises = OSError("comms is down")
    person["answer"], agent["harness"] = True, None
    assert run(capsys, "revoke", "nightly")[0] == 0
    assert [r.rid for r in ledger().to_let_go()] == ["r0001"]
    person["answer"], agent["harness"] = False, "claude"
    assert run(capsys, "enable", "nightly", "--request", "r0001")[0] == 3
    assert not on()
    api.end_raises = None
    run(capsys, "enable", "nightly")
    assert ledger().to_let_go() == () and api.rows["r0001"]["state"] == "ended"


def test_approve_at_the_terminal_then_request_turns_it_on(fake, capsys, monkeypatch, api,
                                                          person, agent):
    a_timer(fake)
    person["answer"], agent["harness"] = False, "claude"
    run(capsys, "enable", "nightly")
    person["answer"], agent["harness"] = True, None
    approve_at_terminal(monkeypatch, capsys, "nightly")
    person["answer"], agent["harness"] = False, "claude"
    code, _out, err = run(capsys, "enable", "nightly", "--request", "r0001")
    assert code == 0, err
    assert on()


def test_an_agents_pause_ends_nothing(fake, capsys, api, agent_run):
    a_timer(fake)
    run(capsys, "enable", "nightly")
    api.answer("r0001", "yes")
    assert run(capsys, "enable", "nightly")[0] == 0
    assert run(capsys, "disable", "nightly")[0] == 0
    code, _out, err = run(capsys, "enable", "nightly")
    assert code == 0, err
    assert on() and len(api.asked) == 1


# --- answers --------------------------------------------------------------------------------

def test_a_no_declines_and_sends_nothing_more(fake, capsys, api, agent_run):
    a_timer(fake)
    run(capsys, "enable", "nightly")
    api.answer("r0001", "no")
    code, _out, err = run(capsys, "enable", "nightly")
    assert code == 3 and "declined" in err and "Don't ask again" in err
    assert len(api.asked) == 1 and waiting() is None
    assert ledger().decline(ROW).declined_by == "claude-app"
    assert run(capsys, "enable", "nightly")[0] == 3 and len(api.asked) == 1


def test_a_no_nobody_read_is_kept_when_the_row_changes(fake, capsys, api, agent_run):
    a_timer(fake)
    run(capsys, "enable", "nightly")
    api.answer("r0001", "no")
    store.write(lambda c: c.execute("UPDATE services SET every = '5m' WHERE name = ?",
                                    ("nightly",)))
    code, _out, err = run(capsys, "enable", "nightly")
    assert code == 75, err
    assert ledger().decline(ROW) is not None
    assert "you declined this on" in waiting().block


def test_a_no_nobody_read_is_kept_after_remove_and_add(fake, capsys, api, person, agent):
    a_timer(fake)
    person["answer"], agent["harness"] = False, "claude"
    run(capsys, "enable", "nightly")
    api.answer("r0001", "no")
    assert run(capsys, "remove", "nightly")[0] == 0
    assert ledger().decline(ROW) is not None and ledger().to_let_go() == ()
    a_timer(fake)
    code, _out, err = run(capsys, "enable", "nightly")
    assert code == 3 and "declined" in err and len(api.asked) == 1


def test_both_ways_saying_yes_turn_it_on_once(fake, capsys, api, chat, agent_run):
    a_timer(fake)
    run(capsys, "enable", "nightly")
    chat.message(7, f"approve {waiting().code}")
    api.answer("r0001", "yes")
    assert run(capsys, "enable", "nightly", "--approved", "comms:7")[0] == 0
    assert run(capsys, "enable", "nightly", "--request", "r0001")[0] == 0
    assert len(ledger().approvals) == 1 and on()


@pytest.mark.parametrize("later", ["no", "yes"])
def test_of_a_yes_and_a_no_the_later_counts(fake, capsys, api, chat, agent_run, later):
    a_timer(fake)
    run(capsys, "enable", "nightly")
    first, second = "2026-01-01T00:00:00Z", "2099-01-01T00:00:00Z"
    chat.message(7, f"approve {waiting().code}",
                 timestamp=first if later == "no" else second)
    api.answer("r0001", "no", at=second if later == "no" else first)
    code, _out, _err = run(capsys, "enable", "nightly", "--approved", "comms:7")
    assert (code == 0) is (later == "yes")
    assert on() is (later == "yes")


# --- the switch -----------------------------------------------------------------------------

def test_a_switch_changed_since_the_request_is_asked_again(fake, capsys, monkeypatch, api,
                                                           agent_run):
    a_timer(fake)
    monkeypatch.setattr(approvals, "_switch_of", lambda row: ("services", "adopted.x"))
    history = []
    monkeypatch.setattr(approvals.moxi.config, "history", lambda *a, **k: history)
    run(capsys, "enable", "nightly")
    old = waiting()
    api.answer("r0001", "yes")
    history.append({"by": "settings page", "at": "2099-01-01T00:00:00Z"})
    assert run(capsys, "enable", "nightly")[0] == 75
    assert not on() and waiting().id != old.id
    assert ledger().request(old.id).end_reason == approvals.ENDED_SWITCHED


@pytest.mark.parametrize("form", ["module", pytest.param("adopted timer", marks=LINUX)])
def test_a_yes_then_on_and_off_in_settings_is_asked_again(fake, site, capsys, monkeypatch,
                                                          api, agent_run, request, form):
    if form == "module":
        switches = request.getfixturevalue("jotter")
        ident, module, key = "jotter/relay", "jotter", "relay.enabled"
    else:
        switches = None
        fake.foreign["backup.timer"] = Unit("timer", enabled=False)
        add(**adopted("backup", unit="backup.timer"))
        ident, module, key = "services/backup", MODULE, "adopted.backup"
    asked_earlier(monkeypatch, capsys, ident)
    old = waiting(ident)
    api.answer("r0001", "yes")
    for value in (True, False):
        moxi.config.set_value(module, key, value, by="someone")
    code, _out, err = run(capsys, "enable", ident)
    assert code == 75, err
    assert standing(ident) is None and waiting(ident).id != old.id
    assert ledger().request(old.id).end_reason == approvals.ENDED_SWITCHED
    assert run(capsys, "enable", ident, "--request", "r0001")[0] == 3
    assert standing(ident) is None
    if switches is not None:
        assert switches["relay.enabled"] is False


def test_the_switch_history_read(monkeypatch):
    row = SimpleNamespace()
    monkeypatch.setattr(approvals, "_switch_of", lambda r: ("m", "k"))
    changes = [{"by": approvals.BY_ACTS, "at": "2099-01-01T00:00:00Z"},
               {"by": "you", "at": "2000-01-01T00:00:00Z"}]
    monkeypatch.setattr(approvals.moxi.config, "history", lambda *a, **k: changes)
    assert approvals.switched_since(row, "2026-01-01T00:00:00Z") is False
    changes.append({"by": "you", "at": "2099-01-01T00:00:00Z"})
    assert approvals.switched_since(row, "2026-01-01T00:00:00Z") is True

    def unreadable(*a, **k):
        raise OSError("gone")
    monkeypatch.setattr(approvals.moxi.config, "history", unreadable)
    assert approvals.switched_since(row, "2026-01-01T00:00:00Z") is True


# --- two at once and stops ------------------------------------------------------------------

HOLDER = """
import sys
import moxi.files

with moxi.files.lock(sys.argv[1]):
    print("held", flush=True)
    sys.stdin.readline()
"""


class Holder:
    """Another process that holds row `row_id`'s asking lock, as a first agent's asking
    does, until `release`."""

    def __init__(self, row_id: str):
        state_dir = Layout(MODULE).state_dir()
        state_dir.mkdir(parents=True, exist_ok=True)
        path = state_dir / asking.ASK_LOCK.format(re.sub(r"[^a-z0-9_-]", "_", row_id))
        self.proc = subprocess.Popen([sys.executable, "-c", HOLDER, str(path)],
                                     stdin=subprocess.PIPE, stdout=subprocess.PIPE,
                                     text=True)
        assert self.proc.stdout.readline() == "held\n"

    def release(self) -> None:
        if self.proc.poll() is None:
            self.proc.stdin.write("\n")
            self.proc.stdin.flush()
        self.proc.wait(timeout=30)

    def close(self) -> None:
        if self.proc.poll() is None:
            self.proc.kill()
            self.proc.wait(timeout=30)
        for stream in (self.proc.stdin, self.proc.stdout):
            stream.close()


@pytest.fixture
def holder():
    made: list[Holder] = []

    def hold(row_id: str = ROW) -> Holder:
        made.append(Holder(row_id))
        return made[-1]
    yield hold
    for one in made:
        one.close()


def test_a_second_agent_that_waits_past_the_bound_sends_nothing(fake, capsys, monkeypatch,
                                                                 api, agent_run, holder):
    a_timer(fake)
    monkeypatch.setattr(asking, "ASK_WAIT_S", 0.3)
    held = holder()
    code, _out, err = run(capsys, "enable", "nightly")
    held.release()
    assert code == 75 and "another agent is asking" in err and api.asked == []
    assert waiting() is not None and rid() is None


def test_a_second_agent_waits_for_the_first_and_finds_its_ask(fake, api, agent_run, holder):
    row = a_timer(fake)
    request = approvals.ask(row, approvals.read_digest(row), asked_by="first",
                            asker=store.ASKER_SERVICES)
    held = holder()
    found = {}
    waiter = threading.Thread(target=lambda: found.update(
        asked=asking.ask(api, row, request, locked=acts._locked)))
    waiter.start()
    try:
        time.sleep(0.3)
        assert waiter.is_alive()  # it waits on the lock the first holds
        # The first agent's asking, done while it holds the lock: one ask, its id noted.
        first = api.ask_approval(asking.ASKER, request.block,
                                 asking.launcher_digest(ROW, request.digest, request.id),
                                 ["moxi", "services", "enable", ROW])
        assert store.write(lambda c: store.set_rid(c, request.id, first.id)) is True
        held.release()
    finally:
        waiter.join(timeout=30)
    assert not waiter.is_alive()
    asked = found["asked"]
    assert not asked.busy and asked.approval is not None and asked.approval.id == "r0001"
    assert len(api.asked) == 1 and rid() == "r0001"


def test_a_request_ended_before_its_id_was_noted_ends_the_launchers_ask(fake, capsys, api,
                                                                        agent_run):
    a_timer(fake)
    asks = api.ask_approval

    def ask_then_revoked(*args):
        # The operator's revoke lands while the launcher is being asked.
        made = asks(*args)
        store.write(lambda c: store.end_request(c, ROW, "revoked"))
        return made
    api.ask_approval = ask_then_revoked
    code, _out, err = run(capsys, "enable", "nightly")
    assert code == 3, err
    assert "The launcher was not asked: the request ended while it was being asked." in err
    assert api.ended == ["r0001"] and api.rows["r0001"]["state"] == "ended"
    (ended,) = ledger().requests
    assert ended.rid is None and ended.end_reason == "revoked"
    assert ledger().to_let_go() == ()
    api.ask_approval = asks
    assert run(capsys, "enable", "nightly", "--request", "r0001")[0] == 3
    assert not on()


def test_a_stop_before_the_id_was_noted_keeps_the_yes(fake, capsys, api, agent_run):
    a_timer(fake)
    api.limit = 0
    run(capsys, "enable", "nightly")
    request = waiting()
    api.rows["r9999"] = dict(state="allowed", digest=asking.launcher_digest(
        ROW, request.digest, request.id), used=False, by="claude-app", at=store.now())
    code, _out, err = run(capsys, "enable", "nightly", "--request", "r9999")
    assert code == 0, err


def test_a_stop_after_the_use_frees_and_uses_it_again(fake, capsys, api, agent_run):
    a_timer(fake)
    run(capsys, "enable", "nightly")
    api.answer("r0001", "yes")
    api.rows["r0001"]["used"] = True
    code, _out, err = run(capsys, "enable", "nightly")
    assert code == 0, err
    assert on() and standing().pointer == "launcher:r0001"


def test_a_stop_after_the_use_then_the_operators_off_turns_nothing_on(
        fake, capsys, api, person, agent):
    a_timer(fake)
    person["answer"], agent["harness"] = False, "claude"
    run(capsys, "enable", "nightly")
    api.answer("r0001", "yes")
    api.rows["r0001"]["used"] = True
    person["answer"], agent["harness"] = True, None
    assert run(capsys, "disable", "nightly")[0] == 0
    person["answer"], agent["harness"] = False, "claude"
    assert run(capsys, "enable", "nightly", "--request", "r0001")[0] == 3
    assert not on()


def test_a_yes_for_one_row_is_refused_for_another_with_the_same_command(
        fake, capsys, api, agent_run):
    a_timer(fake)
    a_timer(fake, "other")
    run(capsys, "enable", "nightly")
    run(capsys, "enable", "other")
    api.answer("r0001", "yes")
    code, _out, err = run(capsys, "enable", "other", "--request", "r0001")
    assert code == 3 and "Run it without --request to ask again" in err
    assert store.get("other").enabled is False


def test_request_takes_one_id(fake, capsys, api, agent_run):
    a_timer(fake)
    assert run(capsys, "enable", "nightly", "other", "--request", "r0001")[0] == 2


# --- the text -------------------------------------------------------------------------------

def test_the_plain_yes_shuts_out_the_code_for_the_same_way(fake, capsys, monkeypatch, api,
                                                          comms, agent_run):
    a_timer(fake)
    chat = FakeComms()
    chat.mark = True
    comms["api"] = chat
    api.typed = SimpleNamespace(found=True, window=True, why="")
    _code, _out, err = run(capsys, "enable", "nightly")
    assert "They can answer there with a plain yes." in err
    assert 'moxi launcher answer r0001 yes --said "THEIR WORDS"' in err
    assert "in the chat" not in err and "comms message of their own" not in err
    assert "At their own terminal: moxi services approve nightly" in err


def test_the_code_is_named_where_the_ask_takes_no_reply(fake, capsys, api, comms, agent_run):
    a_timer(fake)
    chat = FakeComms()
    chat.mark = True
    comms["api"] = chat
    api.no_door = True
    _code, _out, err = run(capsys, "enable", "nightly")
    code_words = waiting().code
    assert "plain yes" not in err and "THEIR WORDS" not in err
    assert f'They can say "approve {code_words}" in the chat.' in err
    assert f'They can say "approve {code_words}" in a comms message of their own.' in err
    assert "Nobody can tell you when they answer" in err


#: The lines of a refusal that name a way: with a plain yes, or with the code.
P_THERE = "They can answer there with a plain yes."
P_AGENT = 'They can say yes to you here. Then run: moxi launcher answer r0001 yes --said'
C_AGENT = 'They can say "approve {code}" to you here. Then run this command again.'
C_CHAT = 'They can say "approve {code}" in the chat. Then run: moxi services enable nightly'
C_LANE = 'They can say "approve {code}" in a comms message of their own.'
#: What each kind of machine and session has, where the launcher asks: comms, a linked
#: chat and the person mark; the launcher's door (None for none); `typed_yes()`'s find;
#: the prompt-approval guard's read; and the lines the refusal names.
MACHINES = {
    "comms with a door, a session typed_yes finds": dict(
        comms=True, door="claude-app", typed=True, guard=True, named={P_THERE, P_AGENT}),
    "the same without comms": dict(
        comms=False, door=None, typed=True, guard=True, named={P_AGENT}),
    "the same with no door": dict(
        comms=True, linked=False, mark=False, door=None, typed=True, guard=True,
        named={P_AGENT}),
    "comms, no sessions or an older one": dict(
        comms=True, door="claude-app", typed=False, guard=True, named={P_THERE, C_AGENT}),
    "comms, the ask takes no reply": dict(
        comms=True, door=None, typed=True, guard=True, named={P_AGENT, C_CHAT, C_LANE}),
    "comms, allow.door names an agent": dict(
        comms=True, door="personal-assistant", typed=True, guard=True,
        named={P_THERE, P_AGENT, C_CHAT}),
    "Codex, Pi, a headless run: the ask takes a reply": dict(
        comms=True, door="claude-app", typed=False, guard=False, named={P_THERE}),
    "Codex, Pi, a headless run: the ask takes no reply": dict(
        comms=True, door=None, typed=False, guard=False, named={C_CHAT, C_LANE}),
}


def a_machine(monkeypatch, comms, api, case: dict) -> FakeComms | None:
    chat = None
    if case["comms"]:
        chat = FakeComms()
        chat.link.linked = case.get("linked", True)
        chat.mark = case.get("mark", True)
        comms["api"] = chat
    api.no_door = case["door"] is None
    api.door = case["door"] or "claude-app"
    api.typed = SimpleNamespace(found=case["typed"], window=case["typed"], why="")
    monkeypatch.setattr(prompt_approval, "typed_yes_works", lambda env=None: case["guard"])
    return chat


@pytest.mark.parametrize("case", list(MACHINES), ids=list(MACHINES))
def test_each_machine_names_the_ways_it_has(fake, capsys, monkeypatch, api, comms,
                                            agent_run, case):
    a_timer(fake)
    chat = a_machine(monkeypatch, comms, api, MACHINES[case])
    code, _out, err = run(capsys, "enable", "nightly")
    code_words = waiting().code
    assert code == (75 if MACHINES[case]["door"] else 3), err
    for line in (P_THERE, P_AGENT, C_AGENT, C_CHAT, C_LANE):
        said = line.format(code=code_words)
        assert (said in err) is (line in MACHINES[case]["named"]), said
    assert "At their own terminal: moxi services approve nightly" in err
    if chat is not None and chat.link.linked:
        # A code nobody was offered still works.
        chat.message(7, f"approve {code_words}")
        code, _out, err = run(capsys, "enable", "nightly", "--approved", "comms:7")
        assert code == 0, err
        assert on()


#: main's own ways, each with the code.
MAIN_WAYS = (
    "at their own terminal: moxi services approve nightly",
    'through claude-app: it sends you a message that says "approve {code}"',
    'in a comms message of their own that says "approve {code}"',
    'by saying "approve {code}" to you in this session',
)


@pytest.mark.parametrize("case", ["over its limit", "no launcher"])
def test_where_the_launcher_asks_nothing_every_way_of_mains_is_named(
        fake, capsys, monkeypatch, launcher, comms, agent_run, case):
    a_timer(fake)
    found = FakeLauncher()
    launcher["api"] = found if case == "over its limit" else None
    found.limit = 0
    a_machine(monkeypatch, comms, found, dict(comms=True, door="claude-app", typed=True,
                                              guard=True))
    code, _out, err = run(capsys, "enable", "nightly")
    assert code == 3 and found.asked == []
    code_words = waiting().code
    for line in MAIN_WAYS:
        assert line.format(code=code_words) in err
    assert "plain yes" not in err and "moxi launcher answer" not in err


@pytest.mark.parametrize("loaded, present", [
    (SimpleNamespace(state="present", api="the api"), True),
    (SimpleNamespace(state="too-old", api=None), False),
    (SimpleNamespace(state="absent", api=None), False),
    (OSError("broken"), False),
], ids=["at interface 12", "older", "absent", "won't load"])
def test_the_launcher_is_loaded_at_its_interface_or_not_at_all(monkeypatch, launcher,
                                                                loaded, present):
    import moxi.modules

    asked = []

    def load(name, *, interface=None):
        asked.append((name, interface))
        if isinstance(loaded, BaseException):
            raise loaded
        return loaded
    monkeypatch.setattr(moxi.modules, "load", load)
    assert launcher["real"]() == ("the api" if present else None)
    assert asked == [("launcher", 12)]


def test_show_and_list_give_the_launcher_request(fake, capsys, api, agent_run):
    a_timer(fake)
    run(capsys, "enable", "nightly")
    _code, out, _err = run(capsys, "show", "nightly")
    assert "launcher request r0001" in out
    import json

    _code, out, _err = run(capsys, "list", "--json")
    assert '"rid": "r0001"' in out or "r0001" in json.dumps(json.loads(out))


# --- the store ------------------------------------------------------------------------------

def test_a_step_seven_store_with_an_open_request_migrates(store_path):
    store_path.parent.mkdir(parents=True, exist_ok=True)
    conn = moxi.store.connect(str(store_path))
    moxi.store.migrate(conn, store.STEPS[:7])
    conn.execute("INSERT INTO requests (id, row, digest, code, block, asked_by, asked, "
                 "asker) VALUES ('q1', 'services/a', 'd', 'apple pear', 'b', 'x', 'a', "
                 "'comms')")
    conn.execute("INSERT INTO approvals (row, digest, way, pointer, given, given_by) "
                 "VALUES ('services/b', 'd', 'prompt', 's@t', 'g', 'x')")
    conn.commit()
    conn.close()
    before = store.read_ledger()
    assert before.waiting("services/a").rid is None
    assert store.migrate_existing() is True
    conn = sqlite3.connect(store_path)
    assert conn.execute("PRAGMA user_version").fetchone()[0] == store.VERSION == 10
    conn.close()
    after = store.read_ledger()
    assert after.waiting("services/a") == before.waiting("services/a")
    assert after.approvals == before.approvals
    assert store.write(lambda c: store.set_rid(c, "q1", "r1")) is True
    assert store.read_ledger().waiting("services/a").rid == "r1"
    store.write(lambda c: store.insert_approval(c, row="services/c", digest="d",
                                                way="launcher", pointer="launcher:r1",
                                                by="x"))
    store.write(lambda c: store.end_request(c, "services/a", "revoked"))
    assert store.write(lambda c: store.set_rid(c, "q1", "r2")) is False
    assert [r.rid for r in store.read_ledger().to_let_go()] == ["r1"]


def test_without_the_launcher_nothing_is_asked(fake, capsys, agent_run):
    a_timer(fake)
    code, _out, err = run(capsys, "enable", "nightly")
    assert code == 3 and "is not approved to turn on from here" in err
    assert waiting().rid is None
    assert run(capsys, "enable", "nightly", "--request", "r1")[0] == 3
    assert cli.CHANGING >= {"enable"}


@pytest.mark.parametrize("offered", [True, False])
def test_the_page_line_follows_the_terminals_only_where_it_is_offered(
        fake, capsys, api, agent_run, page_offered, offered):
    a_timer(fake)
    page_offered["on"] = offered
    _code, _out, err = run(capsys, "enable", "nightly")
    lines = err.splitlines()
    at = lines.index("At their own terminal: moxi services approve nightly")
    assert (lines[at + 1] == "On the services page.") is offered
    assert ("On the services page." in lines) is offered
