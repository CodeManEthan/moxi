"""browsers' requests for a person act (`requests`): each act's state and its digest, the
words the person is asked, what a refusal names when the state moved, the launcher found
or not, and the yes taken once and given back. Most tests use a stand-in for the
launcher's calls; the last few use the launcher's own `approvals` in the test's home with
a made door, where the launcher is installed beside browsers."""

from __future__ import annotations

import threading
from types import SimpleNamespace

import pytest

from moxi_browsers import approval, audit, caller, holds, requests, stores
from moxi_browsers.records import OpenRecord, Owner

AGENT = caller.AgentSession(session="s-1", harness="claude")


def refusal(found=AGENT):
    return approval.Withheld("moxi browsers: clear is the person's to approve. Nothing "
                             "has changed.", code=3, command="moxi browsers clear work",
                             caller=found)


def a_state(**parts):
    return requests.State(("clear", "work"), {"holds": ["h1"], **parts}, ("holds: h1",))


def long_state():
    """One act whose words are longer than one message, so the launcher sends them in parts."""
    return requests.State(("clear", "work"), {"holds": ["h1"]},
                          ("holds: " + ("h" * 14001),))


#: The launcher's line when another call is still sending this request's parts.
SENDING_NOW = "no-door: another call is sending this request's parts now"


# -- the state and its words -------------------------------------------------------------------


def test_the_digest_covers_the_act_its_arguments_and_every_part():
    one = a_state()
    assert one.digest() == a_state().digest()
    assert one.digest().startswith(requests.DIGEST_PREFIX)
    assert requests.State(("clear", "other"), one.parts).digest() != one.digest()
    assert a_state(holds=["h2"]).digest() != one.digest()
    assert a_state(config={"brand": "Ada"}).digest() != one.digest()


def test_the_words_hold_the_act_its_state_its_session_and_a_check_line():
    words = requests.words_of(a_state(), AGENT)
    assert words.splitlines()[0] == "May an agent lift the holds on browser profile work?"
    assert "command: moxi browsers clear work" in words and "holds: h1" in words
    assert "asked from claude session s-1" in words
    assert requests.hashes_in(words) == a_state().hashes()
    unplaced = requests.words_of(a_state(), caller.Unplaced(caller.NO_TURNS,
                                                            "turns is not installed"))
    assert "can't place in a session (turns is not installed)" in unplaced


def test_what_differs_is_named_by_its_part():
    words = requests.words_of(a_state(accounts=["111"]), AGENT)
    assert requests.differs(words, a_state(accounts=["111"])) == []
    assert requests.differs(words, a_state(accounts=["111", "222"])) == [
        "the accounts signed in to the store"]
    moved = requests.State(("clear", "other"), {"holds": ["h2"], "accounts": ["111"]})
    assert requests.differs(words, moved) == ["the act or its arguments",
                                              "the holds that stand"]
    assert requests.differs("no check line here", a_state()) == ["the state it was asked in"]


def test_each_acts_state_holds_the_parts_its_act_depends_on(account_places, make_store,
                                                           tmp_path):
    from moxi_browsers import network, settings

    store = make_store(tmp_path / "work", {"Default": ["111"]})
    check = stores.copy_check(store, own=[], others={})
    profile = settings.check_profile(settings.read_at(account_places), "work", {
        "engine": "chrome", "dir": str(store), "sites": ["example.com"]})
    assert set(requests.add_state(("add", "work"), free=True, store=str(store),
                                  engine="chrome", check=check,
                                  machine_id="m").parts) == {
        "name_free", "store", "engine", "accounts", "copy_check", "machine"}
    assert set(requests.retire_state(("retire", "work"), profile).parts) == {"config"}
    hold = holds.Hold(hold="h1", profile="work", at="2026-12-24T10:00:00.000Z", reason="x")
    cleared = requests.clear_state(("clear", "work"), profile, [hold])
    assert cleared.parts["holds"] == ["h1"] and cleared.parts["accounts"] == ["111"]
    assert "accepts" not in cleared.parts
    by_hand = requests.clear_state(("clear", "work", "--signed-in-by-hand"), profile, [],
                                   accepts=[stores.Account("7")])
    assert by_hand.parts["accepts"] == ["7"]
    record = OpenRecord(profile="work", generation="g1", phase="opening",
                        command=None, owner=Owner("person"),
                        opened_at="2026-12-24T10:00:00.000Z")
    assert requests.open_state(("open",), profile, record).parts["open"]["generation"] == "g1"
    assert requests.open_state(("open",), profile, None).parts["open"] is None
    assert requests.open_state(("open",), profile, "can't be read").parts["open"] == {
        "unreadable": "can't be read"}
    assert set(requests.close_state(("close", "work"), record).parts) == {"open"}
    reading = network.Reading((network.Route("ipv4", "eth0", "192.0.2.1", "aa:bb"),))
    assert set(requests.network_state(("record-network",), profile, reading).parts) == {
        "routes", "networks"}
    history = audit.History(audit.DAMAGED, problem="line 2", digest="d1")
    repaired = requests.repair_state(("repair-audit",), history, None, ["work"], ["work"],
                                     [])
    assert repaired.parts["audit"]["digest"] == "d1"
    assert repaired.parts["damaged_holds"] == ["work"]
    shim_dir = tmp_path / "shims"
    shim_dir.mkdir()
    (shim_dir / "chrome").write_bytes(b"#!/bin/sh\n")
    assert requests.shim_state(("shim",), shim_dir).parts["files"][0][:2] == ["chrome", 10]


def test_a_whole_audits_digest_is_not_part_of_a_repairs_state():
    first = audit.History(audit.INTACT, digest="d1")
    later = audit.History(audit.INTACT, digest="d2")
    one = requests.repair_state(("repair-audit",), first, None, ["work"], ["work"], [])
    two = requests.repair_state(("repair-audit",), later, None, ["work"], ["work"], [])
    assert one.digest() == two.digest()


# -- the launcher ----------------------------------------------------------------------------


def test_the_launcher_not_installed_too_old_or_without_the_calls(monkeypatch, no_launcher):
    from moxi import modules

    found = {}
    monkeypatch.setattr(modules, "load", lambda name, interface=None: found["it"])
    monkeypatch.setattr(requests, "launcher", no_launcher)
    found["it"] = modules.Found(name="launcher", state=modules.ABSENT, reason="absent")
    assert requests.launcher() == (None, "the launcher is not installed")
    found["it"] = modules.Found(name="launcher", state=modules.BROKEN,
                                reason="it offers interfaces 1-11")
    api, why = requests.launcher()
    assert api is None and "doesn't offer interface 12 (it offers interfaces 1-11)" in why
    partial = SimpleNamespace(**{name: (lambda *a, **k: None)
                                 for name in requests.CALLS if name != "use_approval"})
    found["it"] = modules.Found(name="launcher", state=modules.PRESENT, api=partial)
    assert requests.launcher() == (None, "the launcher offers no use_approval; upgrade it")
    whole = SimpleNamespace(**{name: (lambda *a, **k: None) for name in requests.CALLS})
    found["it"] = modules.Found(name="launcher", state=modules.PRESENT, api=whole)
    assert requests.launcher() == (whole, "")


def test_reach_needs_the_launcher_and_comms(monkeypatch, launcher_stand_in):
    from moxi import modules

    monkeypatch.setattr(modules, "available", lambda name: name == "comms")
    assert requests.reach()[0] is True
    monkeypatch.setattr(modules, "available", lambda name: False)
    assert requests.reach() == (False, "comms is not installed, so the launcher has no "
                                       "door to the person")
    monkeypatch.setattr(requests, "launcher", lambda: (None, "the launcher is not installed"))
    assert requests.reach() == (False, "the launcher is not installed")


def test_the_doctor_names_both_ways_only_while_a_request_can_reach_the_person(
        account_places, monkeypatch):
    from moxi import modules

    from moxi_browsers import doctor, settings

    account_places.state_dir.mkdir(parents=True, exist_ok=True)
    audit.audit_path(account_places).write_text("garbage\n", encoding="utf-8")
    policy = settings.read_at(account_places)
    from moxi.terminal import pasted_line

    repair = pasted_line(doctor.REPAIR)
    effects = ("Repair closes every agent's open browser. Rebuilding the audit puts every "
               "registered profile on hold for review. Review and clear each hold before "
               "reopening its profile")
    row = doctor.check_audit(account_places, policy)
    assert "own terminal" in row.fix and "--request ID" not in row.fix
    assert doctor.NO_TERMINAL in row.fix
    assert (row.problem, row.fix_words, row.fix_command) == (
        "Browsers' audit is damaged, so the profiles stay shut",
        f"Repair the audit with {repair}: {doctor.PERSON_RUNS}. {effects}; "
        f"{doctor.NO_TERMINAL}", None)
    assert doctor.check_requests(account_places, policy).state == "off"
    fake = SimpleNamespace(**{name: (lambda *a, **k: None) for name in requests.CALLS})
    monkeypatch.setattr(requests, "launcher", lambda: (fake, ""))
    monkeypatch.setattr(modules, "available", lambda name: name == "comms")
    assert doctor.check_requests(account_places, policy).state == "ok"
    row = doctor.check_audit(account_places, policy)
    assert "own terminal" in row.fix and "--request ID" in row.fix
    assert doctor.NO_TERMINAL not in row.fix
    assert (row.problem, row.fix_words, row.fix_command) == (
        "Browsers' audit is damaged, so the profiles stay shut",
        f"Repair the audit with {repair}: {doctor.PERSON_RUNS}; {doctor.AGENT_ASKS}. {effects}",
        None)


# -- taking and giving back --------------------------------------------------------------------


def granted(fake, state, *, places=None):
    asked = fake.ask_approval("browsers", requests.words_of(state, AGENT), state.digest(),
                              state.command())
    fake.answer(asked.id, "yes", "yes please")
    return requests.read(asked.id, state, refusal(), places=places, comms="agent-a")


def test_a_yes_is_taken_once_with_the_agent_and_the_persons_answer(launcher_stand_in):
    state = a_state()
    ticket = granted(launcher_stand_in, state)
    who = ticket.take(state)
    assert (who.by, who.session, who.harness) == ("agent-a", "s-1", "claude")
    assert (who.approval.kind, who.approval.words, who.approval.answered_by) == (
        "request", "yes please", "claude-app")
    with pytest.raises(approval.Withheld) as second:
        ticket.take(state)
    assert second.value.code == 3 and "used already" in second.value.text


def test_of_two_tickets_of_one_yes_one_acts(launcher_stand_in):
    state = a_state()
    one = granted(launcher_stand_in, state)
    two = requests.read(one.request, state, refusal(), comms="agent-a")
    one.take(state)
    with pytest.raises(approval.Withheld, match="used already"):
        two.take(state)


def test_a_moved_state_is_refused_naming_it_and_nothing_is_used(launcher_stand_in):
    ticket = granted(launcher_stand_in, a_state())
    with pytest.raises(approval.Withheld) as refused:
        ticket.take(a_state(holds=["h9"]))
    assert "the holds that stand" in refused.value.text and refused.value.code == 3
    assert not launcher_stand_in.rows[ticket.request].get("used")


def test_free_gives_the_yes_back_only_once_it_was_used(launcher_stand_in):
    state = a_state()
    ticket = granted(launcher_stand_in, state)
    assert ticket.free() == ""
    ticket.take(state)
    assert "unused again" in ticket.free()
    assert launcher_stand_in.rows[ticket.request]["used"] is False


def test_an_agent_with_no_comms_name_is_named_by_its_session():
    assert requests.agent_who(AGENT, "").by == "session:s-1"
    assert requests.agent_who(caller.Unplaced(caller.NO_TURNS, "x"), "").by == "agent"
    assert requests.agent_who(AGENT, "agent-a").by == "agent-a"


def test_the_person_ticket_reads_no_state():
    approved = approval.gate(["clear", "work"], person=lambda: True,
                             find=lambda: caller.Unplaced(caller.NO_SESSION, "none"),
                             host="desk", now=0.0)
    ticket = approval.Pending(approved=approved).settle(lambda: pytest.fail("read"))
    assert ticket.take(lambda: pytest.fail("read")).approval is approved


# -- the launcher's own approvals, with a made door --------------------------------------------


def launcher_module(name):
    """The launcher's module `name`, imported by name: browsers reaches the launcher only
    through moxi.modules.load, and these tests drive its approvals with a made door."""
    import importlib

    return importlib.import_module(f"moxi_launcher.{name}")


class Door:
    """comms as the launcher's allow list calls it: every send kept, and the replies the
    test gives, with the person's mark."""

    def __init__(self):
        self.sent, self.replies, self.marked, self.next = [], [], set(), 100
        self.Sender = SimpleNamespace(session=lambda: "session")

    def _id(self):
        self.next += 1
        return str(self.next)

    def caller_identity(self, env=None):
        return "agent-a"

    def chat_link(self, identity=None):
        return SimpleNamespace(identity="claude-app")

    def send(self, sender, to, text, *, posture, reply_to=None, **kwargs):
        self.sent.append(SimpleNamespace(to=to, text=text))
        return SimpleNamespace(message_id=self._id(), outcome="sent", refusal=None)

    def ring_chat(self, *, by, what, identity=None):
        return SimpleNamespace(state="rung", why="", wait_s=None)

    def tell(self, module, name, key, to, text, **kwargs):
        return SimpleNamespace(key=tuple(key), state="sent", why="", sends=())

    def retry_told(self, module, *, prefix=None, hold_s=0.0):
        return ()

    def replies_to(self, identity, reply_to, author, **kwargs):
        return tuple(one for one in self.replies if one["reply_to"] == reply_to)

    def operator_words(self, message_id, **kwargs):
        return SimpleNamespace(found=True, senders=(), said=None, asked=None, why=None)

    def attributed(self, message_id, **kwargs):
        return {"message_id": message_id, "person": message_id in self.marked}

    def keeps_person_mark(self, **kwargs):
        return True

    def say(self, request_message, text):
        found = {"message_id": self._id(), "posture": "open", "open_mark": False,
                 "reply_to": request_message, "text": text,
                 "timestamp": "2099-01-01T00:00:00Z",
                 "author": {"name": "claude-app", "tier": "operator",
                            "attribution": "verified"}}
        self.marked.add(found["message_id"])
        self.replies.append(found)


@pytest.fixture
def real(monkeypatch):
    """The launcher's own approvals in the test's home, its door `Door`, no turns, and
    this process an agent's named agent-a."""
    pytest.importorskip("moxi_launcher.approvals")
    from moxi import modules

    allow, api, first, presets, queue = (launcher_module(name) for name in (
        "allow", "api", "first", "presets", "queue"))

    door = Door()
    real_available = modules.available
    monkeypatch.setattr(modules, "available",
                        lambda name: False if name == "turns" else real_available(name))
    monkeypatch.setattr(allow, "_WHO", allow.Who("claude"))
    monkeypatch.setattr(allow, "person", lambda: False)
    monkeypatch.setattr(allow, "comms_api", lambda *a, **k: (door, ""))
    monkeypatch.setattr(presets, "comms_api", lambda: None)
    monkeypatch.setattr(queue, "_comms_installed", lambda comms: False)
    monkeypatch.setattr(first, "actor", lambda env=None: "agent-a")
    monkeypatch.setattr(first, "comms_name", lambda env=None: "agent-a")
    monkeypatch.setattr(requests, "launcher", lambda: (api, ""))
    monkeypatch.setattr(caller, "comms_name", lambda: "agent-a")
    door.api = api
    return door


def ask_real(state):
    with pytest.raises(approval.Withheld) as asked:
        requests.ask(state, refusal())
    assert asked.value.code == 75, asked.value.text
    return asked.value.command.rsplit("--request ", 1)[1].strip("'\"")


def test_the_launchers_approvals_carry_a_request_and_its_yes_is_used_once(real):
    state = a_state()
    rid = ask_real(state)
    [sent] = real.sent
    assert "browsers asks: May an agent lift the holds on browser profile work?" in sent.text
    assert requests.CHECK_PREFIX in sent.text
    with pytest.raises(approval.Withheld) as waiting:
        requests.read(rid, state, refusal())
    assert waiting.value.code == 75
    row = real.api.read_approval("browsers", rid)
    real.say(_asked_message(rid), "yes")
    ticket = requests.read(rid, state, refusal())
    who = ticket.take(state)
    assert who.approval.request == rid and who.approval.words == "yes"
    assert row.digest == state.digest()
    with pytest.raises(approval.Withheld, match="used already"):
        requests.read(rid, state, refusal()).take(state)


def test_the_launchers_approvals_refuse_another_modules_id(real):
    rid = ask_real(a_state())
    real.say(_asked_message(rid), "yes")
    assert real.api.read_approval("services", rid).state == "unknown"
    with pytest.raises(approval.Withheld, match="no request of browsers'"):
        requests.read("not-an-id", a_state(), refusal())


def test_the_launchers_approvals_of_two_takers_at_once_one_acts(real):
    state = a_state()
    rid = ask_real(state)
    real.say(_asked_message(rid), "yes")
    tickets = [requests.read(rid, state, refusal()) for _ in range(2)]
    results, start = [], threading.Barrier(2)

    def take(ticket):
        start.wait()
        try:
            results.append(ticket.take(state).approval.request)
        except approval.Withheld as exc:
            results.append(exc.text)
    threads = [threading.Thread(target=take, args=(one,)) for one in tickets]
    for one in threads:
        one.start()
    for one in threads:
        one.join(30)
    assert sorted(results, key=len)[0] == rid
    assert sum(1 for one in results if one == rid) == 1
    assert any("used already" in one for one in results)


def hurry_parts(monkeypatch):
    """The parts wait, shortened: a second caller meets the lock at once, and no test
    waits out the launcher's own wait."""
    approvals = launcher_module("approvals")
    monkeypatch.setattr(approvals, "PARTS_WAIT_S", 0.25)
    return approvals


def watch_asks(real, monkeypatch):
    """The approvals `requests.ask` got back, in the order the launcher returned them."""
    seen = []
    own = real.api.ask_approval

    def wrapped(*args, **kwargs):
        got = own(*args, **kwargs)
        seen.append(got)
        return got

    monkeypatch.setattr(real.api, "ask_approval", wrapped)
    return seen


def ask_box(state, box):
    """Run `requests.ask` for `state` and keep what it raised, for a second thread."""
    try:
        requests.ask(state, refusal())
    except approval.Withheld as exc:
        box["got"] = exc
    except Exception as exc:  # noqa: BLE001 -- the test thread reports it and the join sees it
        box["error"] = exc


def test_a_second_caller_of_one_long_request_asks_again_and_leaves_the_first_open(
        real, monkeypatch):
    allow = launcher_module("allow")
    state = long_state()
    assert len(requests.words_of(state, AGENT)) > allow.PART_CAP
    hurry_parts(monkeypatch)
    seen = watch_asks(real, monkeypatch)
    held, release = threading.Event(), threading.Event()
    own_send = real.send

    def send(sender, to, text, *, posture, reply_to=None, **kwargs):
        if text.startswith("Part ") and not held.is_set():
            held.set()
            release.wait(10)
        return own_send(sender, to, text, posture=posture, reply_to=reply_to, **kwargs)

    real.send = send
    first = {}
    thread = threading.Thread(target=ask_box, args=(state, first))
    thread.start()
    assert held.wait(10), first
    try:
        with pytest.raises(approval.Withheld) as second:
            requests.ask(state, refusal())
        asked = second.value
    finally:
        release.set()
    thread.join(15)
    assert not thread.is_alive()
    assert "error" not in first, first.get("error")
    busy = seen[0]
    assert busy.later is True and busy.outcome == "no-door" and busy.id
    assert SENDING_NOW in busy.lines
    assert asked.code == 75, asked.text
    assert "the same act is being asked for right now" in asked.text
    assert "Ask again in a minute" in asked.text
    assert "No request was made" not in asked.text
    assert asked.command == "moxi browsers clear work"
    assert real.api.read_approval("browsers", busy.id).state != "ended"
    assert first["got"].code == 75, first["got"].text
    rid = first["got"].command.rsplit("--request ", 1)[1].strip("'\"")
    assert rid == busy.id
    assert real.api.read_approval("browsers", rid).state == "asked"
    real.say(_asked_message(rid), "yes")
    assert requests.read(rid, state, refusal()).take(state).approval.request == rid


def test_a_second_caller_before_the_long_row_exists_asks_again_and_makes_none(
        real, monkeypatch):
    approvals = hurry_parts(monkeypatch)
    seen = watch_asks(real, monkeypatch)
    state = long_state()
    inside, release = threading.Event(), threading.Event()
    own_ask = approvals._ask

    def waited(*args, **kwargs):
        if not inside.is_set():
            inside.set()
            release.wait(10)
        return own_ask(*args, **kwargs)

    monkeypatch.setattr(approvals, "_ask", waited)
    first = {}
    thread = threading.Thread(target=ask_box, args=(state, first))
    thread.start()
    assert inside.wait(10), first
    assert _rows() == []
    try:
        with pytest.raises(approval.Withheld) as second:
            requests.ask(state, refusal())
        asked = second.value
    finally:
        release.set()
    thread.join(15)
    assert not thread.is_alive()
    assert "error" not in first, first.get("error")
    busy = seen[0]
    assert busy.later is True and busy.outcome == "no-door" and busy.id is None
    assert SENDING_NOW in busy.lines
    assert asked.code == 75, asked.text
    assert "Ask again in a minute" in asked.text
    assert "No request was made" not in asked.text
    assert first["got"].code == 75, first["got"].text
    rid = first["got"].command.rsplit("--request ", 1)[1].strip("'\"")
    assert real.api.read_approval("browsers", rid).state == "asked"
    real.say(_asked_message(rid), "yes")
    assert requests.read(rid, state, refusal()).take(state).approval.request == rid


def test_a_long_request_whose_send_fails_is_ended(real, monkeypatch):
    seen = watch_asks(real, monkeypatch)
    own_send = real.send

    def send(sender, to, text, *, posture, reply_to=None, **kwargs):
        if text.startswith("Part "):
            return SimpleNamespace(message_id=None, outcome="refused",
                                   refusal=SimpleNamespace(code="down", text="not taken"))
        return own_send(sender, to, text, posture=posture, reply_to=reply_to, **kwargs)

    real.send = send
    with pytest.raises(approval.Withheld) as none:
        requests.ask(long_state(), refusal())
    got = seen[0]
    assert got.later is True and got.outcome == "no-door" and got.id
    assert SENDING_NOW not in got.lines
    assert none.value.code == 3, none.value.text
    assert "No request was made" in none.value.text
    assert "Ask again in a minute" not in none.value.text
    assert real.api.read_approval("browsers", got.id).state == "ended"


def test_the_launchers_approvals_free_a_use_and_end_an_untold_request(real, monkeypatch):
    state = a_state()
    rid = ask_real(state)
    real.say(_asked_message(rid), "yes")
    ticket = requests.read(rid, state, refusal())
    ticket.take(state)
    assert "unused again" in ticket.free()
    assert requests.read(rid, state, refusal()).take(state).approval.request == rid
    allow = launcher_module("allow")
    monkeypatch.setattr(allow, "comms_api", lambda *a, **k: (None, "comms is not installed"))
    with pytest.raises(approval.Withheld) as none:
        requests.ask(a_state(holds=["h2"]), refusal())
    assert none.value.code == 3
    assert none.value.text.endswith("No request was made: comms is not installed.")
    [untold] = [one for one in _rows() if one.allow_digest == a_state(holds=["h2"]).digest()]
    assert real.api.read_approval("browsers", untold.declaration_id).state == "ended"


def _asked_message(rid):
    store = launcher_module("store")
    conn = store.connect()
    try:
        return store.get_declaration(conn, rid).allow_ask
    finally:
        conn.close()



def _rows():
    store = launcher_module("store")
    conn = store.connect()
    try:
        ids = [one[0] for one in conn.execute(
            "SELECT declaration_id FROM declarations WHERE allow_module = 'browsers'")]
        return [store.get_declaration(conn, one) for one in ids]
    finally:
        conn.close()
