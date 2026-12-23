"""The launcher's ask beside services' own request: the request, its code and its readers
stay as they are, the launcher's ask is added, a yes by either way counts, and the
operator's last act on the row ends both; against fake units, a stand-in for the
launcher's API and a stand-in for comms."""

from __future__ import annotations

import sqlite3
from types import SimpleNamespace

import moxi.store
import pytest

from moxi_services import approvals, asking, cli, store

from test_approvals import FakeComms, a_timer, approve_at_terminal, ledger, run, standing
from test_approvals import waiting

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
    assert len(api.asked) == 1 and rid() == "r0001"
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

def test_a_second_agent_during_the_asking_sends_nothing(fake, capsys, monkeypatch, api,
                                                        agent_run):
    a_timer(fake)

    def held(row_id):
        raise asking.moxi.files.LockTimeout("asking.lock", 1234)
    monkeypatch.setattr(asking, "_row_lock", held)
    code, _out, err = run(capsys, "enable", "nightly")
    assert code == 75 and "another agent is asking" in err and api.asked == []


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
    assert conn.execute("PRAGMA user_version").fetchone()[0] == store.VERSION == 8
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
