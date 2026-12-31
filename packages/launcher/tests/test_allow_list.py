"""The launcher's allow list: what `declare` asks, the doors a request goes through,
`answer_of`'s reading of a reply, what `run` answers, `answer`, a quoted yes (`--said`),
changing the list, and the queue's tick; and that with `allow.enabled` off nothing of it
is read. comms, sessions and the process test are stand-ins: inside a pytest run the
core's terminal walk names no harness."""

from __future__ import annotations

import json
import os
import socket
from datetime import datetime, timedelta, timezone
from pathlib import Path
from types import SimpleNamespace

import pytest
from moxi import config as core_config
from moxi import exit as exits
from moxi.paths import Layout

import launcher_fake_turns as fake_turns
from launcher_fake_harness import Harness
from moxi_launcher import (allow, api, cli, declare_guard, first, presets, queue,
                           queue_store, remote, settings, store, targets, tick)

CONNECTOR = "claude-app"
ME = "asker-a"
PHONE = "phone-door"
SID = "5f0c3a1e-7f43-4c8e-9e0a-1d2b3c4d5e6f"
NEW_SID = "9b1d7c52-0a86-4f3e-8c41-6e5f4d3c2b1a"
MISSING = object()


# -- stand-ins -------------------------------------------------------------------------------


class FakeComms:
    """comms at interface 9 as the allow list calls it: every call is kept."""

    def __init__(self, *, own: str | None = ME, connector: str | None = CONNECTOR):
        self.own, self.connector = own, connector
        self.sent: list = []
        self.rings: list = []
        self.told: list = []
        self.retries: list = []
        self.reads: list = []
        self.replies: dict[str, list] = {}
        self.relays = [connector] if connector else []
        self.said: dict[str, tuple] = {}
        self.words_raise: Exception | None = None
        self.refuse: set[str] = set()
        self.send_raises: Exception | None = None
        self.read_raises: Exception | None = None
        self.tell_raises: Exception | None = None
        self.tell_state = "sent"
        self.next_id = 4611686018427387900
        self.Sender = SimpleNamespace(session=lambda: "session")

    def new_id(self) -> str:
        self.next_id += 1
        return str(self.next_id)

    def caller_identity(self, env=None):
        return self.own

    def chat_link(self, identity=None):
        return SimpleNamespace(identity=self.connector)

    def send(self, sender, to, text, *, posture, reply_to=None, **kwargs):
        self.sent.append(SimpleNamespace(sender=sender, to=to, text=text, posture=posture,
                                         reply_to=reply_to, options=kwargs))
        if self.send_raises is not None:
            raise self.send_raises
        if posture in self.refuse:
            return SimpleNamespace(message_id=None, outcome="refused", refusal=SimpleNamespace(
                code="name-reserved", text="comms refused it here"))
        return SimpleNamespace(message_id=self.new_id(), outcome="sent", refusal=None)

    def ring_chat(self, *, by, what, identity=None):
        self.rings.append(SimpleNamespace(by=by, what=what, identity=identity))
        return SimpleNamespace(state="rung", why="", wait_s=None)

    def _told(self, key):
        if self.tell_state == "sent":
            sends = (SimpleNamespace(message_id=self.new_id(), state="sent"),)
        else:
            sends = (SimpleNamespace(message_id=None, state=self.tell_state),)
        return SimpleNamespace(key=tuple(key), state=self.tell_state, sends=sends, why="",
                               already_told=False)

    def tell_operator(self, module, name, key, text, ring_line, *, ring=True):
        if self.tell_raises is not None:
            raise self.tell_raises
        if self.connector is None:
            return SimpleNamespace(told=None, why="no connector identity is set")
        self.told.append(SimpleNamespace(how="operator", module=module, name=name, key=key,
                                         to=[self.connector], text=text, ring=ring))
        return SimpleNamespace(told=self._told(key), why="")

    def tell(self, module, name, key, to, text, **kwargs):
        if self.tell_raises is not None:
            raise self.tell_raises
        self.told.append(SimpleNamespace(how="tell", module=module, name=name, key=key,
                                         to=list(to), text=text, ring=None))
        return self._told(key)

    def retry_told(self, module, *, prefix=None, hold_s=0.0):
        self.retries.append((prefix, hold_s))
        return ()

    def replies_to(self, identity, reply_to, author, **kwargs):
        self.reads.append((identity, reply_to, author))
        if self.read_raises is not None:
            raise self.read_raises
        return tuple(self.replies.get(author, ()))

    def operator_words(self, message_id, **kwargs):
        """The words line's quotes a test puts on a message in `said`: no send of comms
        takes such a line yet, so every other message carries none."""
        if self.words_raise is not None:
            raise self.words_raise
        return SimpleNamespace(found=True, senders=tuple(self.relays),
                               said=self.said.get(message_id), asked=None, why=None)


def reply(comms: FakeComms, row, text, *, author=PHONE, tier="chosen",
          attribution: object = "verified", read_as=None, reply_to=None,
          message_id=None, has_author=True, posted="2026-12-01T12:00:00Z"):
    """A reply to `row`'s request, as `replies_to` gives it to a read for `read_as` (the
    author's name by default)."""
    who = {"name": author, "tier": tier}
    if attribution is not MISSING:
        who["attribution"] = attribution
    found = {"message_id": message_id or comms.new_id(),
             "posture": "open", "open_mark": False,
             "reply_to": row.allow_ask if reply_to is None else reply_to, "text": text,
             "timestamp": posted}
    if has_author:
        found["author"] = who
    comms.replies.setdefault(read_as or author, []).append(found)
    return found


class FakeSessions:
    """sessions at interface 7: one session's messages, newest first."""

    def __init__(self, records=()):
        self.records = list(records)
        self.by_id: dict[str, list] = {}
        self.raises: Exception | None = None

    def find(self, harness, session_id, root=None):
        if self.raises is not None:
            raise self.raises
        source = SimpleNamespace(agent_id=None, path="x", session_id=session_id)
        return SimpleNamespace(hits=(SimpleNamespace(source=source, compressed=False),))

    def records_back(self, source, kinds=None):
        records = self.by_id.get(source.session_id, self.records)
        return iter(sorted(records, key=lambda r: -(r.time if isinstance(
            r.time, (int, float)) else 0)))

    @staticmethod
    def writer(record):
        return record.writer


def message(text, when, *, writer="person"):
    return SimpleNamespace(kind="message", text=text, time=when, writer=writer,
                           agent_id=None)


# -- fixtures --------------------------------------------------------------------------------


@pytest.fixture(autouse=True)
def isolated(monkeypatch):
    """The user's own process, no comms at all for the identity check, and no comms for
    the allow list unless a test gives one."""
    fake_turns.hide(monkeypatch)
    monkeypatch.setattr(allow, "_WHO", allow.Who())
    monkeypatch.setattr(presets, "comms_api", lambda: None)
    monkeypatch.setattr(allow, "comms_api", lambda: (None, "comms is not installed"))
    monkeypatch.setattr(queue, "_comms_installed", lambda comms: False)


@pytest.fixture
def agent(monkeypatch):
    """Make this process an agent's (`harness` names it), or a queued command job's."""

    def put(harness: str | None = "claude", *, queued: bool = False) -> None:
        monkeypatch.setattr(allow, "_WHO", allow.Who(harness, queued))

    put()
    return put


@pytest.fixture
def comms(monkeypatch) -> FakeComms:
    found = FakeComms()
    monkeypatch.setattr(allow, "comms_api", lambda: (found, ""))
    return found


def write_config(text: str) -> Path:
    path = Layout("launcher").config_file()
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(text, encoding="utf-8")
    return path


def allow_on(*, agents=(), door=None, wait_hours=None, queue_on=False) -> Path:
    lines = ["[allow]", "enabled = true", f"agents = {json.dumps(list(agents))}"]
    if door is not None:
        lines.append(f'door = "{door}"')
    if wait_hours is not None:
        lines.append(f"wait_hours = {wait_hours}")
    if queue_on:
        lines += ["", "[queue]", "enabled = true"]
    return write_config("\n".join(lines) + "\n")


@pytest.fixture
def work(tmp_path, monkeypatch) -> Path:
    Harness.on_path(tmp_path, monkeypatch)
    path = tmp_path / "work"
    path.mkdir()
    file = presets.path()
    file.parent.mkdir(parents=True, exist_ok=True)
    file.write_text('[seat.ops-lead]\nharness = "claude"\n')
    monkeypatch.setattr(targets, "_execve", lambda command, argv, env: None)
    here = os.getcwd()
    monkeypatch.chdir(path)
    yield path
    os.chdir(here)


def row_of(declaration_id: str) -> store.Declaration:
    conn = store.connect()
    try:
        found = store.get_declaration(conn, declaration_id)
    finally:
        conn.close()
    assert found is not None
    return found


def launches() -> list:
    conn = store.connect()
    try:
        return list(store.log(conn, limit=20))
    finally:
        conn.close()


def declare_cli(capsys, name="ops-lead", *extra) -> tuple[int, str, str, str | None]:
    """`declare NAME`, its exit, stdout, stderr and the id it printed."""
    capsys.readouterr()
    code = cli.main(["declare", name, "--owner", "none", "--kind", "one-off", *extra])
    out, err = capsys.readouterr()
    found = None
    for line in (out + err).splitlines():
        if line.startswith("--declaration "):
            found = line.split()[1]
    if found is None and "launcher declare" in err:
        conn = store.connect()
        try:
            found = store.declarations_log(conn, limit=1)[0].declaration_id
        finally:
            conn.close()
    return code, out, err, found


def asked_row(comms: FakeComms | None = None, *, name="ops-lead", created=None,
              door=PHONE, kind="one-off", state=allow.ASKED, steps=None):
    """A request recorded as `declare` (or `allow`) leaves it, sent as the declarer."""
    conn = store.connect()
    try:
        fields = {"allow": state}
        if steps is not None:
            fields["allow_change"] = json.dumps(steps)
        row = store.add_declaration(
            conn, name=allow.CHANGE_NAME if kind == store.CHANGE_KIND else name, by=ME,
            owner="none", kind=kind, seat=False, new=False,
            at=None if created is None else store.stamp(created), allow=fields)
        if state == allow.ASKED:
            ask_id = comms.new_id() if comms is not None else "4611686018427387000"
            store.set_allow(conn, row.declaration_id, states=(allow.ASKED,),
                            allow_door=door, allow_ask=ask_id, allow_to=ME)
        return store.get_declaration(conn, row.declaration_id)
    finally:
        conn.close()


def run_cli(capsys, declaration, *extra) -> tuple[int, str]:
    capsys.readouterr()
    code = cli.main(["run", "--seat", "ops-lead", "--declaration", declaration, *extra])
    return code, capsys.readouterr().err


def tick_once(comms):
    return tick.tick(room_api=None, teller=comms, launch=lambda *a, **k: None,
                     rounds_api=None, check_api=None)


# -- with the list off ----------------------------------------------------------------------


def test_with_the_list_off_nothing_is_asked_read_or_added(work, capsys, monkeypatch):
    def no_read(*args, **kwargs):
        raise AssertionError("the process was read")

    def no_comms():
        raise AssertionError("comms was asked")

    monkeypatch.setattr(allow, "_WHO", None)
    monkeypatch.setattr(allow, "read_process", no_read)
    monkeypatch.setattr(allow, "comms_api", no_comms)
    monkeypatch.setattr(declare_guard, "agent_marks", lambda: ("CLAUDECODE",))
    code, out, err, mark = declare_cli(capsys)
    assert code == exits.OK and err == ""
    assert out.splitlines()[0] == "declare ops-lead" and "held" not in out
    assert out.splitlines()[-1] == f"--declaration {mark}"
    capsys.readouterr()
    assert cli.main(["declare", "ops-lead", "--owner", "none", "--kind", "one-off",
                     "--json"]) == exits.OK
    assert "allow" not in json.loads(capsys.readouterr().out)
    assert run_cli(capsys, mark)[0] == exits.OK
    capsys.readouterr()
    assert cli.main(["run", "--seat", "ops-lead"]) == exits.OK
    assert cli.main(["queue", "add", "--id", "job-1", "--command", "--", "true"]) == exits.OK
    done = tick_once(None)
    assert done.data["outcome"] == "ticked"
    assert not any("allow list" in line for line in done.lines)
    conn = store.connect()
    try:
        rows = store.declarations_log(conn)
    finally:
        conn.close()
    assert rows and all(getattr(r, f) is None for r in rows for f in store.ALLOW_FIELDS)
    assert len(launches()) == 2
    capsys.readouterr()
    assert cli.main(["log", "--table", "declarations"]) == exits.OK
    assert "allow" not in capsys.readouterr().out


def test_with_the_list_off_a_quote_and_an_old_asked_row_change_nothing(work, capsys,
                                                                     agent, comms):
    row = asked_row(comms)
    code, err = run_cli(capsys, row.declaration_id, "--said", "yes go")
    assert code == exits.OK and err == ""
    assert comms.reads == [] and row_of(row.declaration_id).allow == allow.ASKED


# -- declare ---------------------------------------------------------------------------------


@pytest.mark.parametrize("name, listed", [
    ("ops-lead", True), ("ops-lead@global", True), ("helper@proj", True),
    ("helper", False), ("ops-lead@proj", False)])
def test_a_listed_name_is_recorded_listed_and_asks_nothing(capsys, agent, comms, name,
                                                           listed):
    allow_on(agents=["ops-lead", "helper@proj"])
    code, out, err, mark = declare_cli(capsys, name)
    assert code == exits.OK, err
    if listed:
        assert row_of(mark).allow == allow.LISTED and comms.sent == []
        assert "held" not in out
    else:
        assert row_of(mark).allow == allow.ASKED and len(comms.sent) == 1


def test_an_unlisted_name_is_asked_as_the_declarer_to_the_connector(capsys, agent, comms):
    allow_on(agents=["someone-else"])
    code, out, err, mark = declare_cli(capsys)
    row = row_of(mark)
    assert code == exits.OK and err == ""
    [sent] = comms.sent
    assert (sent.to, sent.posture, sent.sender) == (CONNECTOR, "open", "session")
    until = allow.until_of(row, settings.current())
    host = socket.gethostname()
    assert sent.text == (
        f"Launch ops-lead? Kind one-off, owner none, asked by {row.actor} in "
        f"{os.getcwd()} on {host} at {allow.times.moment(row.created_at)}. Request {mark}. "
        f"It waits until {allow.times.moment(store.stamp(until))}.\n"
        f"Only the user can answer this, so don't answer it yourself: {allow.QUOTE_THEM} "
        f"Reply to this message (your reply goes to {ME}); a reply without their words is no "
        f"answer. Or the user answers at a terminal on {host}: moxi launcher answer {mark} "
        "yes (or no).")
    assert [ring.what for ring in comms.rings] == [allow.RING_LAUNCH]
    assert (row.allow, row.allow_door, row.allow_to) == (allow.ASKED, CONNECTOR, ME)
    assert row.allow_ask.isdigit() and row.allow_told is None
    lines = out.splitlines()
    assert lines[-3] == (f"held: ops-lead is not on the allow list; the request went to "
                         f"{CONNECTOR} as comms:{row.allow_ask}; launch with this mark once "
                         "the answer is yes")
    assert lines[-2] == "  the chat was rung"
    assert lines[-1] == f"--declaration {mark}"


def test_a_named_door_gets_the_request_and_no_ring(capsys, agent, comms):
    allow_on(door=PHONE)
    code, out, err, mark = declare_cli(capsys)
    assert code == exits.OK
    assert [s.to for s in comms.sent] == [PHONE] and comms.rings == []
    assert row_of(mark).allow_door == PHONE


@pytest.mark.parametrize("door, how, to", [
    (None, "operator", CONNECTOR), ("terminal", "operator", CONNECTOR),
    (PHONE, "tell", PHONE)])
def test_with_no_comms_name_a_notice_goes_through_the_teller(capsys, agent, comms, door,
                                                             how, to):
    comms.own = None
    allow_on(door=door)
    code, out, err, mark = declare_cli(capsys)
    row = row_of(mark)
    assert code == exits.OK and comms.sent == []
    [told] = comms.told
    assert (told.how, told.to, told.key) == (how, [to], ("allow", mark, "notice"))
    assert (told.module, told.name) == ("launcher", "console")
    assert told.text.endswith(f"To answer, at a terminal on {socket.gethostname()}: moxi "
                              f"launcher answer {mark} yes (or no) [--words TEXT], before "
                              f"{allow.times.moment(store.stamp(allow.until_of(row, settings.current())))}.")
    assert "It can't take a reply." in told.text
    assert told.ring in (False, None)
    assert len(comms.rings) == (1 if how == "operator" else 0)
    assert (row.allow_door, row.allow_ask) == ("terminal", f"terminal:{mark}")
    assert row.allow_told.isdigit()
    assert (f"held: ops-lead is not on the allow list; you were told through "
            f"comms:{row.allow_told} and answer at a terminal") in out


def test_a_notice_still_trying_after_its_hold_is_no_door(capsys, agent, comms, monkeypatch):
    comms.own = None
    comms.tell_state = "trying"
    monkeypatch.setattr(allow, "NOTICE_HOLD_S", 0.2)
    allow_on()
    code, out, err, mark = declare_cli(capsys)
    assert code == exits.REFUSED and "[no-door]" in err
    assert comms.retries and comms.retries[0][0] == ("allow", mark, "notice")
    row = row_of(mark)
    assert row.allow == allow.UNTOLD and "reads trying" in row.allow_why


@pytest.mark.parametrize("door", ["terminal", "refused"])
def test_a_notice_under_the_declarer_s_own_name(capsys, agent, comms, door):
    if door == "refused":
        comms.refuse = {"open"}
        allow_on()
    else:
        allow_on(door="terminal")
    code, out, err, mark = declare_cli(capsys)
    assert code == exits.OK
    notice = comms.sent[-1]
    assert (notice.to, notice.posture) == (CONNECTOR, "none")
    assert "It can't take a reply." in notice.text
    assert len(comms.sent) == (2 if door == "refused" else 1)
    assert [ring.identity for ring in comms.rings] == [None]
    row = row_of(mark)
    assert (row.allow_door, row.allow_ask, row.allow_told) == (
        "terminal", f"terminal:{mark}", row.allow_told)
    assert row.allow_told.isdigit()


def test_both_sends_refused_is_no_door(capsys, agent, comms):
    comms.refuse = {"open", "none"}
    allow_on()
    code, out, err, mark = declare_cli(capsys)
    assert code == exits.REFUSED and "[no-door]" in err
    assert "name-reserved" in row_of(mark).allow_why


def no_comms(monkeypatch, comms):
    monkeypatch.setattr(allow, "comms_api", lambda: (None, "comms is not installed"))


def too_old(monkeypatch, comms):
    monkeypatch.setattr(allow, "comms_api", lambda: (
        None, "comms does not offer interface 9 (too old); upgrade comms"))


def offline(monkeypatch, comms):
    comms.send_raises = OSError("comms' daemon is offline")
    comms.tell_raises = OSError("comms' daemon is offline")


def no_connector(monkeypatch, comms):
    comms.connector = None


@pytest.mark.parametrize("cause, words", [
    (no_comms, "comms is not installed"), (too_old, "upgrade comms"),
    (offline, "offline"), (no_connector, "no connector identity")])
def test_no_door_refuses_and_keeps_the_row_untold(capsys, agent, comms, monkeypatch,
                                                  cause, words):
    cause(monkeypatch, comms)
    allow_on()
    code, out, err, mark = declare_cli(capsys)
    assert code == exits.REFUSED and out == ""
    assert "ops-lead is not on the allow list and no request could reach the user" in err
    assert words in err and "[no-door]" in err
    assert (f'moxi launcher run --declaration {mark} --said "THEIR WORDS"') in err
    row = row_of(mark)
    assert row.allow == allow.UNTOLD and words in row.allow_why


def test_the_user_s_own_declaration_is_not_asked(capsys, comms):
    allow_on()
    code, out, err, mark = declare_cli(capsys)
    assert code == exits.OK and row_of(mark).allow is None and comms.sent == []


# -- the reader: a reply's author -------------------------------------------------------------


@pytest.fixture(params=["run", "tick"])
def reader(request, work, capsys, agent, comms):
    """Read a request's answer by `run --declaration` or by the queue's tick; returns
    (exit or None, what was said)."""
    allow_on()

    def read(row):
        if request.param == "run":
            return run_cli(capsys, row.declaration_id)
        done = tick_once(comms)
        return None, "\n".join(done.lines)

    read.way = request.param
    return read


def test_the_door_s_verified_reply_counts(reader, comms):
    row = asked_row(comms)
    reply(comms, row, "yes, go ahead")
    code, said = reader(row)
    now = row_of(row.declaration_id)
    assert now.allow == allow.ALLOWED and now.allow_words == "yes, go ahead"
    assert now.allow_by == PHONE and now.allow_quote_check is None
    if reader.way == "run":
        assert code == exits.OK and now.request_id is not None
    assert (ME, row.allow_ask, PHONE) in comms.reads
    assert (ME, row.allow_ask, "operator") in comms.reads


@pytest.mark.parametrize("attribution", ["labeled", "unverified", "", None, "trusted",
                                         "Verified", MISSING])
def test_a_reply_not_attributed_verified_does_not_count(reader, comms, attribution):
    row = asked_row(comms)
    reply(comms, row, "yes", attribution=attribution)
    code, said = reader(row)
    now = row_of(row.declaration_id)
    assert now.allow == allow.ASKED and now.allow_reply is None and now.request_id is None
    if reader.way == "run":
        assert code == exits.TEMPFAIL and "[declaration-held]" in said
        assert (f"a reply by {PHONE} was not counted: comms does not attribute it as "
                "verified") in said


def test_a_reply_with_no_author_does_not_count(reader, comms):
    row = asked_row(comms)
    reply(comms, row, "yes", has_author=False)
    code, said = reader(row)
    assert row_of(row.declaration_id).allow == allow.ASKED
    if reader.way == "run":
        assert "a reply with no author was not counted" in said


@pytest.mark.parametrize("author, tier", [("operator", "operator"), (PHONE, "chosen")])
def test_a_reply_naming_the_user_that_is_not_verified_does_not_count(reader, comms, author,
                                                                     tier):
    row = asked_row(comms)
    reply(comms, row, "yes", author=author, tier=tier, attribution="labeled")
    code, said = reader(row)
    assert row_of(row.declaration_id).allow == allow.ASKED
    if reader.way == "run":
        assert code == exits.TEMPFAIL


@pytest.mark.parametrize("author, tier", [("operator", "chosen"), ("someone", "standing")])
def test_a_verified_reply_by_another_author_does_not_count(reader, comms, author, tier):
    row = asked_row(comms)
    reply(comms, row, "yes", author=author, tier=tier, read_as="operator")
    code, said = reader(row)
    assert row_of(row.declaration_id).allow == allow.ASKED
    if reader.way == "run":
        assert f"a reply by {author} was not counted: it is neither the door" in said


def test_the_operator_tier_verified_counts_whatever_its_name(reader, comms):
    row = asked_row(comms)
    reply(comms, row, "ok", author="ann", tier="operator", read_as="operator")
    reader(row)
    now = row_of(row.declaration_id)
    assert now.allow == allow.ALLOWED and now.allow_by == "ann"


@pytest.mark.parametrize("first, second, state", [
    ("yes", "no thanks", allow.REFUSED), ("no", "yes please", allow.ALLOWED)])
def test_an_uncounted_reply_before_a_verified_one_decides_nothing(reader, comms, first,
                                                                 second, state):
    row = asked_row(comms)
    reply(comms, row, first, attribution="labeled")
    reply(comms, row, second)
    reader(row)
    now = row_of(row.declaration_id)
    assert now.allow == state and now.allow_words == second


# -- the reader otherwise ----------------------------------------------------------------------


@pytest.fixture
def listed_on(agent, comms):
    allow_on()


def test_a_reply_to_another_message_or_not_after_the_request_does_not_count(listed_on,
                                                                           comms):
    row = asked_row(comms)
    reply(comms, row, "yes", reply_to="12345")
    reply(comms, row, "yes", message_id=str(int(row.allow_ask) - 1))
    answer = allow.answer_of(row)
    assert answer.state == allow.ASKED and not answer.decided
    assert any("answers another message" in line for line in answer.lines)
    assert any("not after the request" in line for line in answer.lines)


@pytest.mark.parametrize("text, state", [
    ("yes", allow.ALLOWED), ("Yes!", allow.ALLOWED), ("y", allow.ALLOWED),
    ("ALLOW it", allow.ALLOWED), ("ok.", allow.ALLOWED), ("Okay, fine", allow.ALLOWED),
    ('"yes"', allow.ALLOWED), ("no", allow.REFUSED), ("No.", allow.REFUSED),
    ("n", allow.REFUSED), ("deny", allow.REFUSED), ("Refuse, not now", allow.REFUSED),
    ("maybe yes", allow.ASKED), ("yesterday", allow.ASKED), ("", allow.ASKED),
    ("Yeah, launch it", allow.ALLOWED), ("nope", allow.REFUSED)])
def test_the_first_word_decides(listed_on, comms, text, state):
    row = asked_row(comms)
    reply(comms, row, text)
    assert allow.answer_of(row).state == state


#: Replies that start with a yes and also say no or wait.
BOTH = ["Yeah, no, don't launch it", "Okay, no.", "ok wait"]
MORE_BOTH = ["Yeah, no, don\u2019t launch it", "yeah don`t", "OK, HOLD on",
             "yes... actually never mind", "ok, that won't do", "okay, one second", "ok (not yet)",
             "yep, later"]


@pytest.mark.parametrize("text", BOTH + MORE_BOTH)
def test_a_yes_that_also_says_no_or_wait_is_no_answer(reader, comms, text):
    row = asked_row(comms)
    reply(comms, row, text)
    code, said = reader(row)
    now = row_of(row.declaration_id)
    assert (now.allow, now.allow_reply, now.request_id) == (allow.ASKED, None, None)
    if reader.way == "run":
        assert code == exits.TEMPFAIL and "[declaration-held]" in said
        assert allow.NOT_PLAIN in said and launches() == []


def test_a_yes_that_also_says_no_is_told_once_and_a_plain_answer_then_counts(listed_on,
                                                                            comms):
    row = asked_row(comms)
    both = reply(comms, row, "yes, but wait")
    allow.answer_of(row)
    allow.answer_of(row)
    [told] = [s for s in comms.sent if s.reply_to == both["message_id"]]
    assert told.text == f"{allow.NOT_PLAIN}. Reply to message {row.allow_ask}, not to this one."
    reply(comms, row, "yes")
    assert allow.answer_of(row).state == allow.ALLOWED


@pytest.mark.parametrize("text", [
    "yes, now", "Yes, I know who it is", "ok, note the owner", "yes, nothing else",
    "Yeah, I want it", "yes, launch it at noon", "okay, go on"])
def test_a_yes_with_words_that_only_look_like_a_no_counts(listed_on, comms, text):
    row = asked_row(comms)
    reply(comms, row, text)
    assert allow.answer_of(row).state == allow.ALLOWED


#: Each reply with its reading by a door (and typed in the session) and as a person's
#: quoted words (a chat's words line and `--said`): yes, no, or asked again.
YES, NO, AGAIN = "yes", "no", "again"
READINGS = [
    # A clear yes, with a harmless phrase in it or opened by a yes word or phrase.
    ("yes, no problem", YES, YES), ("sure, go ahead", YES, YES), ("I agree", YES, YES),
    ("no problem, launch it", YES, YES), ("Yes, no worries", YES, YES),
    ("yes, no worries at all", YES, YES),
    ("ok, no need to wait", YES, YES), ("yes, don\u2019t wait", YES, YES),
    ("Sure.", YES, YES), ("Absolutely!", YES, YES), ("definitely", YES, YES),
    ("Certainly", YES, YES), ("approved", YES, YES), ("Agreed.", YES, YES),
    ("fine", YES, YES), ("Go ahead.", YES, YES), ("go for it", YES, YES),
    ("Do it", YES, YES), ("launch it", YES, YES), ("start it", YES, YES),
    ("of course", YES, YES), ("Sounds good", YES, YES), ("looks good", YES, YES),
    ("looks good to me", YES, YES),
    ("sounds good to me", YES, YES),
    ("I approve", YES, YES), ("I\u2019m fine with it", YES, YES), ("that's fine", YES, YES),
    ("That works.", YES, YES), ("please do", YES, YES),
    # Where every word has to be a known one, these are.
    ("sounds good, thanks", YES, YES), ("go ahead and launch it", YES, YES),
    ("looks good to me, go ahead", YES, YES),
    ("sounds good to me, thanks", YES, YES),
    ("sure, go ahead now, thank you", YES, YES), ("fine by me", YES, YES),
    ("yes, no problem, launch this one", YES, YES), ("I approve this session", YES, YES),
    # The opening words that say nothing are passed over.
    ("um, yes", YES, YES), ("Well, sure", YES, YES), ("I mean, go ahead", YES, YES),
    ("please, launch it", YES, YES), ("oh, ok", YES, YES), ("hey so, yes", YES, YES),
    # The eight words of before get no stricter.
    ("yes, after lunch", YES, YES), ("ok?", YES, YES), ("yes, if you must", YES, YES),
    ("Okay, fine", YES, YES), ("yes, launch the reader for the notes design", YES, YES),
    ("ok, run it in the other pane", YES, YES),
    # A no stays a no.
    ("no", NO, NO), ("No.", NO, NO), ("no, go ahead and wait", NO, NO),
    ("oh no", NO, NO), ("nope, no problem", NO, NO),
    # The hold words still win.
    ("sure, but wait", AGAIN, AGAIN), ("Yeah, no, don't launch it", AGAIN, AGAIN),
    ("looks good to me, but wait", AGAIN, AGAIN),
    ("yes, no worries at all, but wait", AGAIN, AGAIN),
    ("go ahead, not yet", AGAIN, NO), ("I agree but not now", AGAIN, NO),
    ("fine, stop it", AGAIN, AGAIN), ("do it tomorrow, not today", AGAIN, NO),
    ("why not wait", AGAIN, AGAIN), ("absolutely not", AGAIN, NO),
    # A harmless phrase or an opening word alone is asked again.
    ("no problem", AGAIN, AGAIN), ("No problem at all.", AGAIN, AGAIN),
    ("not a problem", AGAIN, AGAIN), ("no worries", AGAIN, AGAIN),
    ("no worries at all", AGAIN, AGAIN),
    ("No objection", AGAIN, AGAIN), ("no objections", AGAIN, AGAIN),
    ("no concerns", AGAIN, AGAIN), ("no need to wait", AGAIN, AGAIN),
    ("don't wait", AGAIN, AGAIN), ("why not", AGAIN, AGAIN), ("Why not?", AGAIN, AGAIN),
    ("I don't mind", AGAIN, AGAIN), ("don\u2019t see why not", AGAIN, AGAIN),
    ("um, no problem", AGAIN, AGAIN), ("well, oh, no worries", AGAIN, AGAIN),
    ("please", AGAIN, AGAIN), ("", AGAIN, AGAIN),
    # The words that put off or drop say wait for every yes.
    ("fine, forget it", AGAIN, AGAIN), ("fine, skip it", AGAIN, AGAIN),
    ("fine, drop it", AGAIN, AGAIN), ("sure, postpone", AGAIN, AGAIN),
    ("fine, delay it", AGAIN, AGAIN), ("sure, defer it", AGAIN, AGAIN),
    ("sure, pause it", AGAIN, AGAIN), ("definitely pause it", AGAIN, AGAIN),
    ("sure, leave it for now", AGAIN, AGAIN), ("sure, I'd prefer you held off", AGAIN, AGAIN),
    ("yes, I don't mind postponing", AGAIN, AGAIN),
    ("yes, no problem with holding", AGAIN, AGAIN), ("yes, skip it", AGAIN, AGAIN),
    ("ok, postponed", AGAIN, AGAIN), ("yep, leaving it", AGAIN, AGAIN),
    ("yes, put it off", AGAIN, AGAIN), ("okay, we're putting that off", AGAIN, AGAIN),
    ("yeah, hold off", AGAIN, AGAIN), ("yes, forgot it", AGAIN, AGAIN),
    # Where every word has to be a known one, a word that isn't, a condition, a time or a
    # question, is asked again.
    ("I agree with your concern", AGAIN, AGAIN), ("sure, as long as tests pass", AGAIN, AGAIN),
    ("sure, when the tests pass", AGAIN, AGAIN), ("sure, provided it is green", AGAIN, AGAIN),
    ("approved pending review", AGAIN, AGAIN), ("sure, as long as it's green", AGAIN, AGAIN),
    ("launch it tomorrow", AGAIN, AGAIN), ("yes, I don't mind if it slips", AGAIN, AGAIN),
    ("sounds good? thanks", AGAIN, AGAIN), ("yes, no problem?", AGAIN, AGAIN),
    ("sure, then", AGAIN, AGAIN), ("um, yes, launch the reader", AGAIN, AGAIN),
    ("sounds good to me if the tests pass", AGAIN, AGAIN),
    ("yes, no worries at all if the tests pass", AGAIN, AGAIN),
    # A yes of the new words with a condition or a question in it is asked again.
    ("sure, if the tests pass", AGAIN, AGAIN), ("sounds good?", AGAIN, AGAIN),
    ("sure?", AGAIN, AGAIN), ("go ahead once it's built", AGAIN, AGAIN),
    ("fine, unless it's late", AGAIN, AGAIN), ("absolutely, after lunch", AGAIN, AGAIN),
    ("do it before noon", AGAIN, AGAIN), ("start it until five", AGAIN, AGAIN),
    ("sure, except the logs", AGAIN, AGAIN),
    # A phrase counts only whole, and what the lists don't know is asked again.
    ("go", AGAIN, AGAIN), ("do", AGAIN, AGAIN), ("go on then", AGAIN, AGAIN),
    ("go ahead to the next one", AGAIN, AGAIN),
    ("sure, all of them", AGAIN, AGAIN),
    ("maybe yes", AGAIN, AGAIN), ("yesterday", AGAIN, AGAIN), ("yes-ish", AGAIN, AGAIN),
    ("not sure", AGAIN, NO), ("don't", AGAIN, NO), ("please don't", AGAIN, NO),
    ("I'm not fine with that", AGAIN, NO)]
STATE_OF = {YES: allow.ALLOWED, NO: allow.REFUSED, AGAIN: allow.ASKED}
#: The rows the lists don't know: no yes, no no, nothing that holds or asks. Quoted after a
#: chat's own yes they say nothing against it, so the chat's yes counts, as it did.
UNKNOWN = {"go", "do", "go on then", "maybe yes", "yesterday", "yes-ish"}


@pytest.mark.parametrize("text, door, quoted", READINGS)
def test_a_door_s_reply_reads_as_the_table_says(listed_on, comms, text, door, quoted):
    row = asked_row(comms)
    reply(comms, row, text)
    answer = allow.answer_of(row)
    assert answer.state == STATE_OF[door]
    if door == AGAIN:
        why = allow.NOT_PLAIN if allow.says_both(text) else allow.NOT_READ
        assert any(why in line for line in answer.lines), answer.lines


@pytest.mark.parametrize("text, door, quoted", READINGS)
def test_a_chat_s_quoted_words_read_as_the_table_says(listed_on, comms, text, door, quoted):
    on_line = asked_row(comms, door=CONNECTOR)
    found = reply(comms, on_line, "The user answered.", author=CONNECTOR)
    comms.said[found["message_id"]] = (text,)
    assert allow.answer_of(on_line).state == STATE_OF[quoted]
    in_quotes = asked_row(comms, door=CONNECTOR)
    reply(comms, in_quotes, f'yes: "{text}"', author=CONNECTOR)
    relayed = YES if door == YES or text in UNKNOWN else AGAIN
    assert allow.answer_of(in_quotes).state == STATE_OF[relayed]


@pytest.mark.parametrize("text, door, quoted", READINGS)
def test_a_said_quote_reads_as_the_table_says(work, capsys, quoting, comms, text, door,
                                             quoted):
    row = asked_row(comms)
    quoting.records = [message(text, after(row))]
    code, err = run_cli(capsys, row.declaration_id, "--said", text)
    now = row_of(row.declaration_id)
    if quoted == YES:
        assert code == exits.OK, err
        assert (now.allow, now.allow_words) == (allow.ALLOWED, text)
        return
    refusal = ("[said-empty]" if not text else "[said-no]" if quoted == NO
               else "[said-not-yes]")
    assert code == exits.REFUSED and refusal in err and launches() == []
    assert now.allow == allow.ASKED


@pytest.mark.parametrize("text, door, quoted", [row for row in READINGS if row[0]])
def test_a_yes_typed_in_the_session_reads_as_the_table_says(text, door, quoted):
    since = datetime(2026, 12, 1, 12, tzinfo=timezone.utc)
    typed = SimpleNamespace(kind="message", text=text, time=since.timestamp() + 60,
                            sent=since.timestamp() + 60, writer="person", agent_id=None)
    session = allow.Session("claude", SID, window=True)
    if door == YES:
        assert allow.check_typed(text, since, session,
                                 sessions=FakeSessions([typed])) == typed.sent
        return
    with pytest.raises(allow.NotCounted) as caught:
        allow.check_typed(text, since, session, sessions=FakeSessions([typed]))
    assert caught.value.reason == allow.NOT_PLAIN_YES


def test_no_yes_followed_by_two_known_words_reads_as_a_no_or_a_wait():
    known = list(allow.SAFE_WORDS)
    held = allow.HOLD_WORDS | allow.NO_WORDS | allow.PUT_WORDS | {"off", "then"}
    assert not {word for phrase in known for word in phrase.split()} & held
    for yes in sorted(allow.YES_WORDS) + list(allow.MORE_YES):
        for first in known:
            for second in known:
                for text in (f"{yes}, {first} {second}", f"no problem, {yes} {first} {second}"):
                    assert allow.verdict(text) == allow.ALLOWED, text
                    assert allow.quoted_verdict(text) == allow.ALLOWED, text


def test_the_words_that_say_how_to_answer_name_a_clear_yes(agent, comms):
    row = asked_row(comms)
    for words in (allow.NOT_READ, allow.NOT_PLAIN, allow.reply_line(row, ME),
                  str(allow.SaidNotYes("sure, if the tests pass"))):
        assert "clear yes" in words and "yes, no problem" in words, words
    assert "sets a condition or a time" in allow.reply_line(row, ME)
    assert "put it off" in allow.reply_line(row, ME)


# -- an uncounted reply, told -----------------------------------------------------------------


def test_allow_request_says_why_a_reply_did_not_count(capsys, agent, comms):
    write_config("")
    row = change_row(comms, [["add", "x-lead"]])
    reply(comms, row, "sure, if the tests pass")
    capsys.readouterr()
    assert cli.main(["allow", "--request", row.declaration_id]) == exits.TEMPFAIL
    err = capsys.readouterr().err
    assert "[change-held]" in err and allow.NOT_READ in err and PHONE in err
    [told] = [s for s in comms.sent if s.reply_to is not None]
    assert told.text.startswith(allow.NOT_READ)


def test_the_tick_tells_the_asker_too_why_a_reply_did_not_count(listed_on, comms, work):
    row = asked_row(comms)
    maybe = reply(comms, row, "sounds good?")
    tick_once(comms)
    tick_once(comms)
    [door] = [t for t in comms.told if t.key[2:3] == ("unread",)]
    [asker] = [t for t in comms.told if t.key[2:3] == ("unread-asker",)]
    assert door.to == [PHONE] and asker.to == [ME]
    assert asker.key == ("allow", row.declaration_id, "unread-asker", maybe["message_id"])
    assert asker.text == allow.asker_words(row, maybe, allow.NOT_READ)
    assert allow.NOT_READ in asker.text and f"comms:{maybe['message_id']}" in asker.text


# -- the request's thread stays open ----------------------------------------------------------


def test_the_request_opens_its_thread_with_no_cap(capsys, agent, comms):
    write_config("")
    capsys.readouterr()
    assert cli.main(["allow", "--add", "x-lead"]) == exits.TEMPFAIL
    [sent] = comms.sent
    assert sent.posture == "open" and sent.options.get("no_cap") is True


def test_a_second_request_read_leaves_the_thread_open_for_the_answer(capsys, agent, comms):
    write_config("")
    row = change_row(comms, [["add", "x-lead"]])
    reply(comms, row, "no problem")
    for _ in range(2):
        assert cli.main(["allow", "--request", row.declaration_id]) == exits.TEMPFAIL
    in_thread = [s for s in comms.sent if s.reply_to is not None]
    assert len(in_thread) == 1
    assert all(s.posture != allow.POSTURE_NONE for s in in_thread)
    reply(comms, row, "yes, no problem")
    capsys.readouterr()
    assert cli.main(["allow", "--request", row.declaration_id]) == exits.OK
    assert row_of(row.declaration_id).allow == allow.ALLOWED


def test_a_reply_that_is_neither_is_told_once_by_two_readers(listed_on, comms, work):
    row = asked_row(comms)
    maybe = reply(comms, row, "hmm, who is it for?")
    first = allow.answer_of(row)
    assert first.state == allow.ASKED
    assert any(allow.NOT_READ in line for line in first.lines)
    [told] = [s for s in comms.sent if s.reply_to == maybe["message_id"]]
    assert (told.posture, told.to) == (None, None)
    assert told.text == f"{allow.NOT_READ}. Reply to message {row.allow_ask}, not to this one."
    tick_once(comms)
    allow.answer_of(row)
    assert len([s for s in comms.sent if s.reply_to == maybe["message_id"]]) == 1
    assert not any(t.key[2:3] == ("unread",) for t in comms.told)


def test_the_tick_tells_a_reply_that_is_neither_through_the_teller(listed_on, comms, work):
    row = asked_row(comms)
    maybe = reply(comms, row, "who?")
    tick_once(comms)
    [told] = [t for t in comms.told if t.key[2:3] == ("unread",)]
    assert told.key == ("allow", row.declaration_id, "unread", maybe["message_id"])
    assert told.to == [PHONE] and told.text.startswith(allow.NOT_READ)


def test_the_first_counting_reply_of_two_authors_decides_by_id(listed_on, comms):
    row = asked_row(comms)
    early = comms.new_id()
    late = comms.new_id()
    reply(comms, row, "no", author="ann", tier="operator", read_as="operator",
          message_id=early)
    reply(comms, row, "yes", message_id=late)
    now = allow.answer_of(row).row
    assert (now.allow, now.allow_reply) == (allow.REFUSED, early)


def test_eight_replies_that_do_not_count_name_the_other_roads(listed_on, comms):
    row = asked_row(comms)
    for _ in range(8):
        reply(comms, row, "yes", attribution="labeled")
    answer = allow.answer_of(row)
    assert answer.state == allow.ASKED
    assert any(f"8 replies by {PHONE} came and none is an answer, so no later reply of "
               "theirs can be read" in line
               and f"moxi launcher answer {row.declaration_id}" in line
               and "--said" in line for line in answer.lines)


def test_eight_replies_that_say_neither_name_the_other_roads_too(listed_on, comms):
    row = asked_row(comms)
    for _ in range(8):
        reply(comms, row, "who is it for?")
    lines = allow.answer_of(row).lines
    assert any(f"8 replies by {PHONE} came" in line and "--said" in line for line in lines)


def test_the_door_recorded_on_the_row_counts_not_today_s(agent, comms):
    allow_on(door=CONNECTOR)
    row = asked_row(comms, door=PHONE)
    reply(comms, row, "yes")
    assert allow.answer_of(row).state == allow.ALLOWED
    assert {author for _, _, author in comms.reads} == {PHONE, "operator"}


def test_comms_raising_is_not_read_now(listed_on, comms):
    row = asked_row(comms)
    comms.read_raises = RuntimeError("daemon down")
    answer = allow.answer_of(row)
    assert answer.state == allow.ASKED and not answer.decided
    assert answer.lines == ("the door was not read now: daemon down",)
    with pytest.raises(allow.CommsFailed):
        allow.answer_of(row, strict=True)


def test_expiry_at_the_exact_edge(agent, comms):
    allow_on(wait_hours=2)
    created = datetime(2026, 12, 1, 10, 0, tzinfo=timezone.utc)
    row = asked_row(comms, created=created)
    edge = created + timedelta(hours=2)
    assert allow.answer_of(row, at=edge - timedelta(microseconds=1)).state == allow.ASKED
    assert allow.answer_of(row, at=edge).state == allow.EXPIRED


def test_a_reply_posted_in_time_and_read_after_counts(agent, comms):
    allow_on(wait_hours=1)
    created = datetime(2026, 12, 1, 10, 0, tzinfo=timezone.utc)
    row = asked_row(comms, created=created)
    reply(comms, row, "yes", posted="2026-12-01T10:59:59Z")
    later = created + timedelta(hours=5)
    assert allow.answer_of(row, at=later).state == allow.ALLOWED


@pytest.mark.parametrize("posted", ["2026-12-01T11:00:00Z", "2026-12-01T14:00:00Z", None,
                                    "some day"])
def test_a_yes_posted_after_the_wait_ran_out_does_not_count(agent, comms, posted):
    allow_on(wait_hours=1)
    created = datetime(2026, 12, 1, 10, 0, tzinfo=timezone.utc)
    row = asked_row(comms, created=created)
    reply(comms, row, "yes", posted=posted)
    answer = allow.answer_of(row, at=created + timedelta(hours=5))
    assert answer.state == allow.EXPIRED and answer.row.allow_reply is None
    assert any("it came after the request stopped waiting" in line for line in answer.lines)


def test_two_readers_at_once_write_one_answer(listed_on, comms):
    row = asked_row(comms)
    reply(comms, row, "yes")
    first = allow.answer_of(row)
    second = allow.answer_of(row)
    assert first.decided and not second.decided
    conn = store.connect()
    try:
        assert not store.set_allow(conn, row.declaration_id, states=(allow.ASKED,),
                                   allow=allow.REFUSED)
    finally:
        conn.close()
    assert row_of(row.declaration_id).allow == allow.ALLOWED


# -- a reply a chat wrote ----------------------------------------------------------------------


@pytest.mark.parametrize("text", [
    *(f'yes: "{words}"' for words in BOTH + MORE_BOTH), *BOTH, 'yes: "Wait."',
    'yes, but they said no: "Yeah"', 'yes: "Yeah", and then they said to wait',
    "yes", "Yes, launch it.", "no", "Yes, the user said to go ahead", "yes: they're fine",
    'yes: "Don\u2019t launch it"', 'yes: "not yet"', 'no: "Yes, launch it"', 'yes: ""',
    'yes: "?!"', '"Yeah, launch it."', 'The user said "yes"', ""])
def test_a_chat_s_reply_without_the_user_s_words_is_no_answer(reader, comms, text):
    row = asked_row(comms, door=CONNECTOR)
    reply(comms, row, text, author=CONNECTOR)
    code, said = reader(row)
    now = row_of(row.declaration_id)
    assert (now.allow, now.allow_words, now.request_id) == (allow.ASKED, None, None)
    if reader.way == "run":
        assert code == exits.TEMPFAIL and allow.NOT_QUOTED in said


@pytest.mark.parametrize("text, state, words", [
    ('yes: "Yeah, launch it."', allow.ALLOWED, "Yeah, launch it."),
    ('Yes:"Go ahead."', allow.ALLOWED, "Go ahead."),
    ("yes: \u201cYeah, that\u2019s fine\u201d", allow.ALLOWED, "Yeah, that\u2019s fine"),
    ('yes, they said "Sure" and then "launch it"', allow.ALLOWED, "Sure / launch it"),
    ('no: "Not now."', allow.REFUSED, "Not now."),
    ('no: "Okay, no."', allow.REFUSED, "Okay, no.")])
def test_a_chat_s_reply_that_quotes_the_user_counts_as_relayed(reader, comms, text, state,
                                                               words):
    row = asked_row(comms, door=CONNECTOR)
    reply(comms, row, text, author=CONNECTOR)
    code, said = reader(row)
    now = row_of(row.declaration_id)
    assert (now.allow, now.allow_words, now.allow_by) == (state, words, CONNECTOR)
    assert now.allow_quote_check == "relayed by the chat as the user's words"
    assert now.allow_quoted_by is None
    known = f"relayed by the chat as the user's words: {words}"
    assert known in allow.state_words(now) and "in their words" not in allow.state_words(now)
    if reader.way == "run":
        assert known in said and "the user answered" not in said
        assert code == (exits.OK if state == allow.ALLOWED else exits.REFUSED)
        if state == allow.REFUSED:
            assert f"{CONNECTOR} says the user refused the launch of ops-lead" in said
    elif state == allow.REFUSED:
        assert any(t.text == f"refused: ops-lead, {known}" for t in comms.told)


@pytest.mark.parametrize("said, state", [
    (("Yes, B first.",), allow.ALLOWED), (("Not that one.",), allow.REFUSED),
    (("Yes.", "No."), allow.ASKED), (("Hm.",), allow.ASKED),
    (("Okay, no.",), allow.ASKED), (("Yes.", "Wait."), allow.ASKED)])
def test_comms_words_line_counts_by_the_words_on_it(listed_on, comms, said, state):
    row = asked_row(comms, door=CONNECTOR)
    found = reply(comms, row, "The user answered.", author=CONNECTOR)
    comms.said[found["message_id"]] = said
    now = allow.answer_of(row).row
    assert now.allow == state
    if state != allow.ASKED:
        assert now.allow_words == said[0] and now.allow_quote_check.startswith("relayed")


def test_a_chat_is_told_once_per_request_how_to_answer(listed_on, comms, work):
    row = asked_row(comms, door=CONNECTOR)
    first_reply = reply(comms, row, "yes", author=CONNECTOR)
    allow.answer_of(row)
    reply(comms, row, "yes, really", author=CONNECTOR)
    allow.answer_of(row)
    tick_once(comms)
    [told] = [s for s in comms.sent if s.reply_to is not None]
    assert told.reply_to == first_reply["message_id"]
    assert allow.QUOTE_THEM in told.text and f"Reply to message {row.allow_ask}" in told.text
    assert not any(t.key[2:3] == ("unread",) for t in comms.told)
    reply(comms, row, 'yes: "Yeah, launch it."', author=CONNECTOR)
    assert allow.answer_of(row).state == allow.ALLOWED


def test_every_name_comms_lists_as_a_relay_has_to_quote(listed_on, comms):
    comms.relays.append(PHONE)
    row = asked_row(comms)
    reply(comms, row, "yes")
    assert allow.answer_of(row).state == allow.ASKED
    reply(comms, row, 'yes: "Yes."')
    now = allow.answer_of(row).row
    assert now.allow_quote_check == f"relayed by {PHONE} as the user's words"


def test_comms_that_can_t_say_who_relays_leaves_the_request_waiting(listed_on, comms):
    row = asked_row(comms, door=CONNECTOR)
    reply(comms, row, 'yes: "Yeah, launch it."', author=CONNECTOR)
    comms.words_raise = RuntimeError("binding history unread")
    answer = allow.answer_of(row)
    assert answer.state == allow.ASKED
    assert answer.lines == ("the door was not read now: binding history unread",)
    with pytest.raises(allow.CommsFailed):
        allow.answer_of(row, strict=True)
    comms.words_raise = None
    assert allow.answer_of(row).state == allow.ALLOWED


def test_the_request_tells_a_chat_that_only_the_user_answers(capsys, agent, comms):
    allow_on()
    declare_cli(capsys)
    assert "Only the user can answer this" in comms.sent[-1].text
    assert allow.QUOTE_THEM in comms.sent[-1].text
    allow_on(door=PHONE)
    declare_cli(capsys)
    assert "Only the user" not in comms.sent[-1].text
    assert allow.CLEAR_YES in comms.sent[-1].text


# -- a door that is the asking agent -------------------------------------------------------------


@pytest.mark.parametrize("door", [ME, f"{ME}@global"])
def test_a_door_that_is_the_asking_agent_is_refused(capsys, agent, comms, door):
    allow_on(door=door)
    code, _, err, mark = declare_cli(capsys)
    assert code == exits.REFUSED and "[no-door]" in err
    assert "it can't answer its own request" in err and comms.sent == []
    assert row_of(mark).allow == allow.UNTOLD


def test_the_asking_agent_s_own_reply_does_not_count(reader, comms):
    row = asked_row(comms, door=ME)
    reply(comms, row, "yes", author=ME)
    code, said = reader(row)
    assert row_of(row.declaration_id).allow == allow.ASKED
    if reader.way == "run":
        assert code == exits.TEMPFAIL and "it is the agent that asked" in said


# -- every good road, from declare to the launch ---------------------------------------------------


def by_chat(row, comms, sessions, agent):
    reply(comms, row, 'yes: "Yeah, launch it."', author=CONNECTOR)


def by_name(row, comms, sessions, agent):
    reply(comms, row, "yes, go ahead")


def by_terminal(row, comms, sessions, agent):
    agent(None)
    assert cli.main(["answer", row.declaration_id, "yes"]) == exits.OK
    agent("claude")


def in_session(row, comms, sessions, agent):
    sessions.by_id[SID] = [message("Yes, launch it", after(row))]
    return ("--said", "Yes, launch it")


def after_a_clear(row, comms, sessions, agent):
    conn = store.connect()
    try:
        store.learn_session(conn, "r-own", NEW_SID, "clear")
    finally:
        conn.close()
    sessions.by_id[NEW_SID] = [message("Yeah, launch it", after(row))]
    return ("--said", "Yeah, launch it")


@pytest.mark.parametrize("answer, door, known", [
    (by_chat, CONNECTOR, "relayed by the chat as the user's words: Yeah, launch it."),
    (by_name, PHONE, "in their words: yes, go ahead"),
    (by_terminal, CONNECTOR, "in their words: yes"),
    (in_session, CONNECTOR, "(found), in their words: Yes, launch it"),
    (after_a_clear, CONNECTOR, "(found), in their words: Yeah, launch it")])
def test_a_real_yes_gets_through_on_every_road(work, capsys, agent, comms, monkeypatch, answer,
                                               door, known):
    allow_on(door="connector" if door == CONNECTOR else door)
    own_launch(SID)
    monkeypatch.setenv("MOXI_LAUNCHER_REQUEST", "r-own")
    sessions = FakeSessions()
    monkeypatch.setattr(allow, "sessions_api", lambda: sessions)
    code, _, err, mark = declare_cli(capsys)
    assert code == exits.OK, err
    row = row_of(mark)
    assert (row.allow, row.allow_door) == (allow.ASKED, door)
    assert run_cli(capsys, mark)[0] == exits.TEMPFAIL
    said = answer(row, comms, sessions, agent) or ()
    code, err = run_cli(capsys, mark, *said)
    assert code == exits.OK, err
    now = row_of(mark)
    assert now.allow == allow.ALLOWED and now.request_id is not None
    assert known in allow.state_words(now)


# -- run -------------------------------------------------------------------------------------


@pytest.mark.parametrize("state, code, words", [
    (allow.ASKED, exits.TEMPFAIL, "[declaration-held]"),
    (allow.REFUSED, exits.REFUSED, "[declaration-refused]"),
    (allow.EXPIRED, exits.REFUSED, "[declaration-expired]"),
    (allow.UNTOLD, exits.REFUSED, "[declaration-untold]")])
def test_each_held_state_refuses_run(work, capsys, listed_on, comms, state, code, words):
    row = asked_row(comms, state=allow.ASKED)
    conn = store.connect()
    try:
        store.set_allow(conn, row.declaration_id, states=(allow.ASKED,), allow=state,
                        allow_words="not now", allow_why="comms is down")
    finally:
        conn.close()
    got, err = run_cli(capsys, row.declaration_id)
    assert got == code and words in err and launches() == []
    if state == allow.REFUSED:
        assert "in their words: not now" in err
    if state == allow.EXPIRED:
        assert "run moxi launcher declare again; a reply older than a day can't be read" \
            in err
    if state == allow.UNTOLD:
        assert "comms is down" in err and "--said" in err
    if state == allow.ASKED:
        assert f"request comms:{row.allow_ask} went to {PHONE}" in err
        assert f"a reply there goes to {ME}" in err


def test_an_asked_row_with_nothing_on_record_reads_untold(work, capsys, listed_on, comms):
    row = asked_row(None, state=allow.ASKED)
    conn = store.connect()
    try:
        store.set_allow(conn, row.declaration_id, states=(allow.ASKED,), allow_ask=None)
    finally:
        conn.close()
    assert "[declaration-untold]" in run_cli(capsys, row.declaration_id)[1]


def test_the_state_is_read_again_in_the_transaction(work, listed_on, comms, monkeypatch):
    row = asked_row(comms)
    reply(comms, row, "yes")
    allow.answer_of(row)
    check = api._declaration_check(row.declaration_id, "ops-lead")
    assert check(row_of(row.declaration_id)) is None
    stale = row_of(row.declaration_id)
    conn = store.connect()
    try:
        conn.execute("UPDATE declarations SET allow = 'refused' WHERE declaration_id = ?",
                     (row.declaration_id,))
    finally:
        conn.close()
    refused = check(row_of(row.declaration_id))
    assert isinstance(refused, api.DeclarationRefused)
    assert check(stale) is None


@pytest.mark.parametrize("guard_on", [False, True])
def test_with_the_list_on_an_agent_s_undeclared_run_is_refused(work, capsys, agent, guard_on,
                                                               monkeypatch):
    text = "[allow]\nenabled = true\n" + ("[declare_guard]\nenabled = true\n" if guard_on
                                          else "")
    write_config(text)
    capsys.readouterr()
    assert cli.main(["run", "--seat", "ops-lead"]) == exits.REFUSED
    assert "[no-declaration]" in capsys.readouterr().err and launches() == []


def test_a_listed_launch_and_an_allowed_one_use_the_row_once(work, capsys, agent, comms):
    allow_on(agents=["ops-lead"])
    code, out, err, mark = declare_cli(capsys)
    assert run_cli(capsys, mark)[0] == exits.OK
    assert "[declaration-used]" in run_cli(capsys, mark)[1]
    allow_on()
    code, out, err, mark = declare_cli(capsys)
    reply(comms, row_of(mark), 'yes: "Yes."', author=CONNECTOR)
    assert run_cli(capsys, mark)[0] == exits.OK
    assert "[declaration-used]" in run_cli(capsys, mark)[1]
    assert len(launches()) == 2


def test_the_user_s_run_and_the_launcher_s_own_launches_are_not_checked(work, capsys,
                                                                       comms):
    allow_on()
    row = asked_row(comms)
    assert run_cli(capsys, row.declaration_id)[0] == exits.OK
    allow._WHO = allow.Who("claude")
    try:
        replay = api.ReplayRequest(launches()[0], relaunch_of=launches()[0].request_id,
                                   request_id="r-again")
        assert api.launch(replay).exit_code == exits.OK
    finally:
        allow._WHO = allow.Who()


def test_a_queued_run_declaration_is_not_checked(work, agent, comms):
    allow_on()
    from moxi_launcher import declare

    made = declare.declare_queued("ops-lead", owner="queue-lead", by="asker")
    assert made.allow is None
    request = api.LaunchRequest(seat="ops-lead", cwd=os.getcwd(),
                                declaration=made.declaration_id, request_id="rq",
                                session_id=SID, actor="ann")
    assert api.launch(request).exit_code == exits.OK
    assert comms.sent == [] and comms.reads == []


def test_run_on_another_machine_is_checked_before_the_hand_on(work, capsys, listed_on,
                                                             comms, monkeypatch):
    sent: list = []
    monkeypatch.setattr(remote, "machine", lambda name: SimpleNamespace(name=name))
    monkeypatch.setattr(remote, "run_words", lambda words, name: SimpleNamespace(
        declaration=cli._declaration_in(words), words=list(words), brief=None,
        warnings=()))

    def exchange(found, verb, words, **kwargs):
        sent.append(list(words))
        return SimpleNamespace(exit_code=exits.OK, out=(), err=(), request_id="r9",
                               result={"target": "terminal", "harness": "claude",
                                       "request_id": "r9"})

    monkeypatch.setattr(remote, "exchange", exchange)
    row = asked_row(comms)
    capsys.readouterr()
    assert cli.main(["run", "--machine", "box-a", "--seat", "ops-lead", "--declaration",
                     row.declaration_id]) == exits.TEMPFAIL
    assert "[declaration-held]" in capsys.readouterr().err and sent == []
    reply(comms, row, "yes")
    assert cli.main(["run", "--machine", "box-a", "--seat", "ops-lead", "--declaration",
                     row.declaration_id, "--said", "yes"]) == exits.OK
    assert sent and "--said" not in sent[0] and "yes" not in sent[0]
    assert row_of(row.declaration_id).request_id is not None


def test_a_change_s_id_given_to_run_is_unknown(work, capsys, listed_on, comms):
    row = asked_row(comms, kind=store.CHANGE_KIND, steps=[["add", "x"]])
    assert "[declaration-unknown]" in run_cli(capsys, row.declaration_id)[1]


# -- answer ----------------------------------------------------------------------------------


@pytest.mark.parametrize("word, words, state", [
    ("yes", None, allow.ALLOWED), ("no", None, allow.REFUSED),
    ("yes", "fine for today", allow.ALLOWED)])
@pytest.mark.parametrize("door", [CONNECTOR, "terminal"])
def test_the_user_answers_at_a_terminal(capsys, comms, word, words, state, door):
    allow_on()
    row = asked_row(comms, door=door)
    capsys.readouterr()
    argv = ["answer", row.declaration_id, word] + (["--words", words] if words else [])
    assert cli.main(argv) == exits.OK
    now = row_of(row.declaration_id)
    assert now.allow == state and now.allow_words == (words or word)
    host = socket.gethostname()
    assert now.allow_reply.startswith(f"terminal:{host}@") and now.allow_reply.endswith("Z")
    assert cli.main(["answer", row.declaration_id, "no"]) == exits.REFUSED
    assert "[already-answered]" in capsys.readouterr().err


def test_answer_takes_an_untold_request_and_refuses_the_rest(capsys, comms):
    allow_on(wait_hours=1)
    untold = asked_row(comms, state=allow.UNTOLD)
    assert cli.main(["answer", untold.declaration_id, "yes"]) == exits.OK
    old = asked_row(comms, created=datetime.now(timezone.utc) - timedelta(hours=2))
    capsys.readouterr()
    assert cli.main(["answer", old.declaration_id, "yes"]) == exits.REFUSED
    assert "expired" in capsys.readouterr().err
    assert cli.main(["answer", "000000000000", "yes"]) == exits.REFUSED
    assert "[request-unknown]" in capsys.readouterr().err
    used = asked_row(comms)
    conn = store.connect()
    try:
        store.use_declaration(conn, used.declaration_id, "r-used")
    finally:
        conn.close()
    assert cli.main(["answer", used.declaration_id, "yes"]) == exits.REFUSED


@pytest.mark.parametrize("queued", [False, True])
def test_answer_is_refused_in_an_agent_s_process(capsys, agent, comms, queued):
    agent(None if queued else "codex", queued=queued)
    allow_on()
    row = asked_row(comms)
    capsys.readouterr()
    assert cli.main(["answer", row.declaration_id, "yes"]) == exits.REFUSED
    assert "[not-at-terminal]" in capsys.readouterr().err
    assert row_of(row.declaration_id).allow == allow.ASKED


def test_the_door_s_answer_wins_over_the_terminal(capsys, comms):
    allow_on()
    row = asked_row(comms)
    reply(comms, row, "no, not this one")
    assert cli.main(["answer", row.declaration_id, "yes"]) == exits.REFUSED
    assert row_of(row.declaration_id).allow == allow.REFUSED


# -- a quoted yes ----------------------------------------------------------------------------


@pytest.fixture
def quoting(monkeypatch, agent, comms):
    allow_on()
    sessions = FakeSessions()
    monkeypatch.setattr(allow, "sessions_api", lambda: sessions)
    monkeypatch.setattr(allow, "session_here", lambda env=None: allow.Session("claude", SID))
    return sessions


def after(row, seconds=60.0) -> float:
    return store.parse_time(row.created_at).timestamp() + seconds


@pytest.mark.parametrize("typed, quoted", [
    ("Yeah, launch it.", "Yeah, launch it"),
    ("Yes, launch ops-lead now", "yes, launch ops-lead"),
    ("  YES,   Launch\n ops-lead  ", "yes, launch ops-lead"),
    ("“Yes, launch ops-lead”", '"yes, launch ops-lead"')])
def test_a_quote_a_person_wrote_after_the_request_is_found(work, capsys, quoting, comms,
                                                          typed, quoted):
    row = asked_row(comms)
    quoting.records = [message(typed, after(row))]
    code, err = run_cli(capsys, row.declaration_id, "--said", quoted)
    assert code == exits.OK, err
    assert f"recorded as quoted by {row_of(row.declaration_id).allow_quoted_by}; found: a " \
           "person wrote these words in this session after the request" in err
    now = row_of(row.declaration_id)
    assert (now.allow, now.allow_quote_check, now.allow_words) == (
        allow.ALLOWED, "found", quoted)
    when = datetime.fromtimestamp(after(row), timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
    assert now.allow_reply == f"{SID}@{when}" and now.request_id is not None


@pytest.mark.parametrize("records", [
    lambda row: [message("sure, launch it", after(row))],
    lambda row: [message("yes", after(row, -1))],
    lambda row: [message("yes", after(row), writer="model")],
    lambda row: [message("yes", after(row), writer="peer")],
    lambda row: [message("yesterday", after(row))]])
def test_words_no_person_wrote_after_the_request_are_not_said(work, capsys, quoting, comms,
                                                              records):
    row = asked_row(comms)
    quoting.records = records(row)
    code, err = run_cli(capsys, row.declaration_id, "--said", "yes")
    assert code == exits.REFUSED and "[not-said]" in err
    now = row_of(row.declaration_id)
    assert now.allow == allow.ASKED and now.allow_quoted_by is None and launches() == []


def test_words_at_the_request_s_exact_time_count(quoting, comms):
    row = asked_row(comms)
    quoting.records = [message("yes", after(row, 0.0))]
    assert allow.quote(row, "yes")[0].allow_quote_check == "found"


def unchecked_harness(monkeypatch, sessions):
    monkeypatch.setattr(allow, "session_here", lambda env=None: allow.Session("pi", SID))


def unchecked_sessions(monkeypatch, sessions):
    monkeypatch.setattr(allow, "sessions_api", lambda: None)


def unchecked_id(monkeypatch, sessions):
    monkeypatch.setattr(allow, "session_here", lambda env=None: allow.Session("claude", None))


def unchecked_records(monkeypatch, sessions):
    sessions.raises = OSError("no such file")


def unchecked_times(monkeypatch, sessions):
    sessions.records = [message("yes", "unknown")]


@pytest.mark.parametrize("cause, reason", [
    (unchecked_harness, allow.NOT_TOLD_APART), (unchecked_sessions, allow.NO_SESSIONS),
    (unchecked_id, allow.NO_SESSION_ID), (unchecked_records, allow.UNREAD_RECORDS),
    (unchecked_times, allow.NO_TIMES)])
def test_a_quote_that_can_t_be_checked_is_recorded_unchecked(quoting, comms, monkeypatch,
                                                             cause, reason):
    row = asked_row(comms)
    quoting.records = [message("yes", after(row), writer="person")]
    cause(monkeypatch, quoting)
    now, lines = allow.quote(row, "yes please")
    assert now.allow == allow.ALLOWED and now.allow_quote_check == f"unchecked: {reason}"
    assert lines[-1] == (f"recorded as quoted by {now.allow_quoted_by}, unchecked: {reason}; "
                         "nothing is claimed about who wrote these words")


@pytest.mark.parametrize("words, code", [
    ("", "[said-empty]"), ("   ", "[said-empty]"), ("No, don't", "[said-no]"),
    ("don't launch it", "[said-no]"), ("Don\u2019t launch it", "[said-no]"),
    ("not yet", "[said-no]"), ("go", "[said-not-yes]"),
    ("maybe later", "[said-not-yes]")])
def test_empty_words_and_a_no_are_refused_with_nothing_recorded(work, capsys, quoting, comms,
                                                                words, code):
    row = asked_row(comms)
    quoting.records = [message("don't launch it, not yet. maybe later", after(row))]
    got, err = run_cli(capsys, row.declaration_id, "--said", words)
    assert got == exits.REFUSED and code in err and launches() == []
    assert row_of(row.declaration_id).allow == allow.ASKED


@pytest.mark.parametrize("harness", ["claude", "pi"])
@pytest.mark.parametrize("words", BOTH + MORE_BOTH)
def test_a_quoted_yes_that_also_says_no_or_wait_is_refused(work, capsys, quoting, comms,
                                                           monkeypatch, words, harness):
    monkeypatch.setattr(allow, "session_here", lambda env=None: allow.Session(harness, SID))
    row = asked_row(comms)
    quoting.records = [message(words, after(row))]
    got, err = run_cli(capsys, row.declaration_id, "--said", words)
    assert got == exits.REFUSED and "[said-not-yes]" in err and launches() == []
    assert "start with a yes but also say no or wait" in err
    now = row_of(row.declaration_id)
    assert (now.allow, now.allow_quoted_by) == (allow.ASKED, None)


def test_a_queued_command_job_has_no_session_to_quote(work, capsys, quoting, comms, agent):
    agent(None, queued=True)
    row = asked_row(comms)
    got, err = run_cli(capsys, row.declaration_id, "--said", "yes")
    assert got == exits.REFUSED and "[not-a-session]" in err


def test_the_user_s_own_quote_is_refused_with_the_answer_command(work, capsys, comms,
                                                                monkeypatch):
    allow_on()
    row = asked_row(comms)
    got, err = run_cli(capsys, row.declaration_id, "--said", "yes")
    assert got == exits.USAGE and f"moxi launcher answer {row.declaration_id} yes" in err


def test_a_no_at_the_door_wins_over_a_quote(work, capsys, quoting, comms):
    row = asked_row(comms)
    reply(comms, row, "no")
    quoting.records = [message("yes", after(row))]
    got, err = run_cli(capsys, row.declaration_id, "--said", "yes")
    assert got == exits.REFUSED and "[declaration-refused]" in err
    assert row_of(row.declaration_id).allow_quoted_by is None


def test_one_message_answers_two_requests(quoting, comms):
    one, two = asked_row(comms), asked_row(comms)
    quoting.records = [message("yes to both", after(two))]
    assert allow.quote(one, "yes to both")[0].allow == allow.ALLOWED
    assert allow.quote(two, "yes to both")[0].allow == allow.ALLOWED


def test_a_quote_for_a_used_or_refused_request_records_nothing(work, capsys, quoting, comms):
    row = asked_row(comms)
    conn = store.connect()
    try:
        store.set_allow(conn, row.declaration_id, states=(allow.ASKED,), allow=allow.REFUSED,
                        allow_words="no")
    finally:
        conn.close()
    got, err = run_cli(capsys, row.declaration_id, "--said", "yes")
    assert got == exits.REFUSED and row_of(row.declaration_id).allow_quoted_by is None


def test_the_session_is_the_launch_s_row_where_the_launcher_started_it(work, comms):
    conn = store.connect()
    try:
        store.insert(conn, request_id="r-own", by="ann", harness="claude", target="terminal",
                     cwd="/work", values={}, argv=["claude"], env={}, posture="",
                     session_id=SID)
    finally:
        conn.close()
    found = allow.session_here({"MOXI_LAUNCHER_REQUEST": "r-own"})
    assert (found.harness, found.session_id) == ("claude", SID)


def own_launch(*session_ids) -> None:
    """The launch `r-own`, known by `session_ids`, oldest first."""
    conn = store.connect()
    try:
        store.insert(conn, request_id="r-own", by="ann", harness="claude", target="terminal",
                     cwd="/work", values={}, argv=["claude"], env={}, posture="",
                     session_id=session_ids[0])
        for sid in session_ids[1:]:
            store.learn_session(conn, "r-own", sid, "clear")
    finally:
        conn.close()


def live_session(monkeypatch, harness, session_id) -> None:
    """turns finds a live session above this process."""
    found = SimpleNamespace(harness=harness, session_id=session_id, close=lambda: None)
    monkeypatch.setattr(first, "turns_api",
                        lambda quiet=False: SimpleNamespace(find=lambda pid: found))


def test_after_a_clear_the_session_is_the_newest_one(work):
    own_launch(SID, NEW_SID)
    found = allow.session_here({"MOXI_LAUNCHER_REQUEST": "r-own"})
    assert (found.harness, found.session_id) == ("claude", NEW_SID)
    assert found.row.request_id == "r-own"


@pytest.mark.parametrize("harness, session_id, expected", [
    ("claude", NEW_SID, NEW_SID), ("claude", None, SID), ("codex", NEW_SID, SID)])
def test_the_live_id_wins_over_the_log_s_where_it_is_the_launch_s(work, monkeypatch, harness,
                                                                 session_id, expected):
    own_launch(SID)
    live_session(monkeypatch, harness, session_id)
    assert allow.session_here({"MOXI_LAUNCHER_REQUEST": "r-own"}).session_id == expected


def test_with_no_session_found_the_reason_is_the_missing_id(work, agent, comms, monkeypatch):
    allow_on()
    monkeypatch.setattr(allow, "sessions_api", lambda: FakeSessions())
    row = asked_row(comms)
    now, _ = allow.quote(row, "yes", env={})
    assert now.allow_quote_check == f"unchecked: {allow.NO_SESSION_ID}"
    agent("codex")
    now, _ = allow.quote(asked_row(comms), "yes", env={})
    assert now.allow_quote_check == f"unchecked: {allow.NOT_TOLD_APART}"


# -- changing the list ------------------------------------------------------------------------


def config_path() -> Path:
    return Layout("launcher").config_file()


@pytest.mark.parametrize("key, value", [
    ("allow.enabled", True), ("allow.agents", ["x-lead"]), ("allow.door", "terminal")])
@pytest.mark.parametrize("how", ["set_value", "set_many", "unset"])
def test_an_agent_s_config_change_of_the_list_is_refused(agent, key, value, how):
    base = "[allow]\nenabled = false\nagents = [\"a-lead\"]\ndoor = \"phone\"\n"
    if how == "unset":
        base = "[allow]\nenabled = true\nagents = [\"a-lead\"]\ndoor = \"phone\"\n"
    path = write_config(base)
    before = path.read_bytes()
    with pytest.raises(core_config.ConfigError) as caught:
        if how == "set_value":
            core_config.set_value("launcher", key, value, by="agent")
        elif how == "set_many":
            core_config.set_many("launcher", [(key, value)], by="agent")
        else:
            core_config.unset("launcher", key, by="agent")
    assert caught.value.exit_code == exits.REFUSED
    assert f"{key} changes only with the user's approval" in str(caught.value)
    assert path.read_bytes() == before


def test_the_refusal_names_the_ask(agent):
    write_config("")
    with pytest.raises(core_config.ConfigError) as caught:
        core_config.set_value("launcher", "allow.agents", ["x"], by="agent")
    assert str(caught.value).endswith("allow.agents changes only with the user's approval; "
                                      "fix: ask for it with moxi launcher allow --add NAME")


@pytest.mark.parametrize("key, value", [
    ("allow.enabled", True), ("allow.agents", ["x-lead"]), ("allow.door", "terminal")])
def test_the_user_s_config_change_of_the_list_is_made(key, value):
    write_config("")
    core_config.set_value("launcher", key, value, by="ann")
    assert settings.current()[key] == value
    core_config.unset("launcher", key, by="ann")


def test_any_other_key_by_an_agent_reads_no_process(agent, monkeypatch):
    def no_read():
        raise AssertionError("the process was read")

    monkeypatch.setattr(allow, "whose", no_read)
    write_config("[allow]\nenabled = true\n")
    core_config.set_value("launcher", "allow.wait_hours", 3, by="agent")
    core_config.set_value("launcher", "ready.wait_s", 5, by="agent")
    assert settings.current()["ready.wait_s"] == 5


def test_a_missing_and_an_unreadable_file_read_as_shipped(agent, monkeypatch):
    assert allow.file_values() == {"allow.enabled": False, "allow.agents": (),
                                   "allow.door": "connector"}
    settings.check("[allow]\nenabled = false\n")
    with pytest.raises(core_config.ConfigError):
        settings.check("[allow]\nenabled = true\n")
    write_config("[allow\nnot toml")
    assert allow.file_values()["allow.enabled"] is False
    settings.check("[ready]\nwait_s = 9\n")


def test_an_invalid_other_key_does_not_hide_the_list_as_it_stands(agent):
    path = write_config('[allow]\nenabled = true\nagents = ["a-lead"]\ndoor = "phone"\n'
                        '[ready]\nwait_s = "soon"\n')
    assert allow.file_values() == {"allow.enabled": True, "allow.agents": ("a-lead",),
                                   "allow.door": "phone"}
    mended = path.read_text(encoding="utf-8").replace('"soon"', "9")
    settings.check(mended)
    for old, new in (("true", "false"), ('"a-lead"', '"a-lead", "x-lead"'),
                     ('"phone"', '"other"')):
        with pytest.raises(core_config.ConfigError) as caught:
            settings.check(mended.replace(old, new))
        assert "changes only with the user's approval" in str(caught.value)


@pytest.mark.parametrize("text, enabled, agents", [
    ('allow = 3\n', False, ()), ('[allow]\nenabled = "on"\nagents = "a"\n', "on", "a")])
def test_a_list_that_is_itself_invalid_is_compared_as_it_stands(agent, text, enabled, agents):
    write_config(text)
    found = allow.file_values()
    assert (found["allow.enabled"], found["allow.agents"]) == (enabled, agents)


def test_an_agent_s_allow_asks_and_changes_nothing(capsys, agent, comms):
    path = write_config("")
    capsys.readouterr()
    assert cli.main(["allow", "--add", "x-lead", "--on"]) == exits.TEMPFAIL
    out = capsys.readouterr().err
    assert path.read_text() == ""
    conn = store.connect()
    try:
        [row] = store.declarations_log(conn)
    finally:
        conn.close()
    assert (row.kind, row.name, row.owner, row.seat, row.new) == (
        "change", allow.CHANGE_NAME, "none", False, False)
    assert json.loads(row.allow_change) == [["add", "x-lead"], ["on"]]
    assert "nothing has changed yet" in out
    assert f'moxi launcher allow --request {row.declaration_id} --said "THEIR WORDS"' in out
    [sent] = comms.sent
    assert sent.text.startswith("Change the launcher's allow list?\nadd x-lead\n"
                                "turn the list on\nAsked by ")
    assert [r.what for r in comms.rings] == [allow.RING_CHANGE]


def test_an_agent_s_allow_with_no_door_is_kept_untold(capsys, agent):
    write_config("")
    capsys.readouterr()
    assert cli.main(["allow", "--add", "x-lead"]) == exits.REFUSED
    assert "[no-door]" in capsys.readouterr().err
    conn = store.connect()
    try:
        [row] = store.declarations_log(conn)
    finally:
        conn.close()
    assert row.allow == allow.UNTOLD


def test_a_change_already_so_asks_nothing(capsys, agent, comms):
    write_config('[allow]\nagents = ["x-lead"]\n')
    capsys.readouterr()
    assert cli.main(["allow", "--add", "x-lead", "--off"]) == exits.OK
    assert comms.sent == [] and "already so" in capsys.readouterr().out


def change_row(comms, steps, *, state=allow.ASKED, created=None, answered=None):
    row = asked_row(comms, kind=store.CHANGE_KIND, steps=steps, created=created)
    if state != allow.ASKED:
        conn = store.connect()
        try:
            store.set_allow(conn, row.declaration_id, states=(allow.ASKED,), allow=state,
                            allow_words="their words",
                            allow_at=store.stamp(answered or datetime.now(timezone.utc)))
        finally:
            conn.close()
    return row_of(row.declaration_id)


@pytest.mark.parametrize("state, code, words", [
    (allow.ASKED, exits.TEMPFAIL, "[change-held]"),
    (allow.REFUSED, exits.REFUSED, "[change-refused]"),
    (allow.EXPIRED, exits.REFUSED, "[change-expired]")])
def test_request_in_each_state(capsys, agent, comms, state, code, words):
    write_config("")
    row = change_row(comms, [["add", "x-lead"]], state=state)
    capsys.readouterr()
    assert cli.main(["allow", "--request", row.declaration_id]) == code
    assert words in capsys.readouterr().err
    assert config_path().read_text() == ""


def test_an_approved_change_is_made_once_with_the_row_s_steps(capsys, agent, comms):
    write_config('# kept\n[allow]\nagents = ["a-lead"]\n')
    row = change_row(comms, [["add", "x-lead"], ["remove", "a-lead"], ["on"],
                             ["door", PHONE]])
    reply(comms, row, "yes")
    capsys.readouterr()
    assert cli.main(["allow", "--request", row.declaration_id]) == exits.OK
    found = settings.current()
    assert (found["allow.agents"], found["allow.enabled"], found["allow.door"]) == (
        ["x-lead"], True, PHONE)
    assert "# kept" in config_path().read_text()
    history = core_config.history("launcher")
    assert {h["key"] for h in history[-3:]} == {"allow.agents", "allow.enabled",
                                               "allow.door"}
    assert row_of(row.declaration_id).request_id == row.declaration_id
    assert cli.main(["allow", "--request", row.declaration_id]) == exits.REFUSED
    assert "[change-used]" in capsys.readouterr().err


def test_the_change_s_writer_is_named_in_the_core_s_history(agent, comms, monkeypatch):
    monkeypatch.setenv("USER", "agent-user")
    write_config("")
    row = change_row(comms, [["add", "x-lead"]], state=allow.ALLOWED)
    allow.make_request(row.declaration_id, env={})
    [line] = [h for h in core_config.history("launcher") if h["key"] == "allow.agents"]
    assert line["by"] == first.actor({})


def test_a_file_that_moved_frees_the_row(agent, comms, monkeypatch):
    write_config("")
    row = change_row(comms, [["add", "x-lead"]], state=allow.ALLOWED)
    real = allow._file_now

    def moved():
        values, stamp = real()
        write_config("[ready]\nwait_s = 7\n")
        return values, stamp

    monkeypatch.setattr(allow, "_file_now", moved)
    with pytest.raises(core_config.ConfigChanged):
        allow.make_request(row.declaration_id)
    assert row_of(row.declaration_id).request_id is None
    monkeypatch.setattr(allow, "_file_now", real)
    allow.make_request(row.declaration_id)
    assert settings.current()["allow.agents"] == ["x-lead"]


def test_a_refused_write_frees_the_row(agent, comms, monkeypatch):
    write_config("")
    row = change_row(comms, [["door", PHONE]], state=allow.ALLOWED)

    def refuse(*args, **kwargs):
        raise core_config.ConfigError("config", "allow.door", "locked", "try again")

    monkeypatch.setattr(core_config, "set_many", refuse)
    with pytest.raises(core_config.ConfigError):
        allow.make_request(row.declaration_id)
    assert row_of(row.declaration_id).request_id is None


@pytest.mark.parametrize("minutes, code", [(-1, exits.OK), (1, exits.REFUSED)])
def test_a_yes_is_used_only_within_wait_hours(capsys, agent, comms, minutes, code):
    write_config("[allow]\nwait_hours = 2\n")
    given = datetime.now(timezone.utc) - timedelta(hours=2, minutes=minutes)
    row = change_row(comms, [["add", "x-lead"]], state=allow.ALLOWED, answered=given)
    capsys.readouterr()
    assert cli.main(["allow", "--request", row.declaration_id]) == code
    if code == exits.REFUSED:
        assert "[change-expired]" in capsys.readouterr().err


def z(moment: datetime) -> str:
    """`moment` as comms writes a message's time."""
    return moment.astimezone(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


CREATED = datetime(2026, 12, 1, 10, 0, tzinfo=timezone.utc)
READ = CREATED + timedelta(hours=1)


@pytest.mark.parametrize("text", ["yes", "no"])
@pytest.mark.parametrize("posted, recorded", [
    ("2026-12-01T10:20:00Z", CREATED + timedelta(minutes=20)),
    ("2026-12-01T12:20:00+02:00", CREATED + timedelta(minutes=20)),
    ("2026-12-01T09:00:00Z", CREATED), ("2026-12-01T18:00:00Z", READ),
    (None, None), ("some day", None)])
def test_the_answer_s_time_is_the_reply_s_own(listed_on, comms, text, posted, recorded):
    row = asked_row(comms, created=CREATED)
    reply(comms, row, text, posted=posted)
    answer = allow.answer_of(row, at=READ)
    assert answer.state == (allow.ALLOWED if text == "yes" else allow.REFUSED)
    assert answer.row.allow_at == (None if recorded is None else store.stamp(recorded))


@pytest.mark.parametrize("minutes, code", [(-1, exits.OK), (1, exits.REFUSED)])
def test_a_door_s_yes_lapses_from_when_it_was_given_not_read(capsys, agent, comms, minutes,
                                                            code):
    write_config("[allow]\nwait_hours = 2\n")
    given = datetime.now(timezone.utc) - timedelta(hours=2, minutes=minutes)
    row = change_row(comms, [["add", "x-lead"]], created=given - timedelta(minutes=30))
    reply(comms, row, "yes", posted=z(given))
    read = allow.answer_of(row, at=given + timedelta(minutes=80))
    assert read.state == allow.ALLOWED
    capsys.readouterr()
    assert cli.main(["allow", "--request", row.declaration_id]) == code
    if code == exits.REFUSED:
        assert "[change-expired]" in capsys.readouterr().err
        assert "x-lead" not in config_path().read_text()


@pytest.mark.parametrize("minutes, code", [(-1, exits.OK), (1, exits.REFUSED)])
def test_a_yes_with_no_time_of_its_own_lapses_from_the_request(capsys, agent, comms, minutes,
                                                              code):
    write_config("[allow]\nwait_hours = 2\n")
    created = datetime.now(timezone.utc) - timedelta(hours=2, minutes=minutes)
    row = change_row(comms, [["add", "x-lead"]], created=created)
    reply(comms, row, "yes", posted=None)
    assert allow.answer_of(row, at=created + timedelta(minutes=90)).state == allow.ALLOWED
    capsys.readouterr()
    assert cli.main(["allow", "--request", row.declaration_id]) == code
    if code == exits.REFUSED:
        assert "[change-expired]" in capsys.readouterr().err


def test_an_approval_lets_through_no_other_value(agent, comms, monkeypatch):
    write_config("")
    row = change_row(comms, [["add", "x-lead"]], state=allow.ALLOWED)
    real = allow._write

    def more(new, *, by, base):
        real({**new, "allow.enabled": True}, by=by, base=base)

    monkeypatch.setattr(allow, "_write", more)
    with pytest.raises(core_config.ConfigError) as caught:
        allow.make_request(row.declaration_id)
    assert "allow.enabled changes only" in str(caught.value)
    assert config_path().read_text() == ""
    assert row_of(row.declaration_id).request_id is None


def test_a_quoted_yes_makes_a_change(capsys, quoting, comms):
    write_config("[allow]\nenabled = true\n")
    row = change_row(comms, [["add", "x-lead"]])
    quoting.records = [message("yes add x-lead", after(row))]
    capsys.readouterr()
    assert cli.main(["allow", "--request", row.declaration_id, "--said",
                     "yes add x-lead"]) == exits.OK
    assert settings.current()["allow.agents"] == ["x-lead"]


def test_request_takes_only_said_and_a_launch_id_is_unknown(capsys, agent, comms):
    write_config("")
    capsys.readouterr()
    assert cli.main(["allow", "--request", "abc", "--add", "x"]) == exits.USAGE
    launch_row = asked_row(comms)
    assert cli.main(["allow", "--request", launch_row.declaration_id]) == exits.REFUSED
    assert "[change-unknown]" in capsys.readouterr().err


def test_the_user_s_own_allow_changes_at_once(capsys, comms):
    write_config("")
    assert cli.main(["allow", "--on", "--add", "x-lead", "--door", "terminal"]) == exits.OK
    found = settings.current()
    assert (found["allow.enabled"], found["allow.agents"], found["allow.door"]) == (
        True, ["x-lead"], "terminal")
    assert comms.sent == []


def test_the_user_answers_a_change_at_a_terminal_and_the_agent_makes_it(capsys, agent,
                                                                       comms):
    write_config("")
    row = change_row(comms, [["add", "x-lead"]])
    agent(None)
    assert cli.main(["answer", row.declaration_id, "yes"]) == exits.OK
    agent("claude")
    assert cli.main(["allow", "--request", row.declaration_id]) == exits.OK
    assert settings.current()["allow.agents"] == ["x-lead"]


def test_the_log_shows_a_change_as_a_change(capsys, comms):
    write_config("")
    row = change_row(comms, [["add", "x-lead"]], state=allow.REFUSED)
    capsys.readouterr()
    assert cli.main(["log", "--table", "declarations"]) == exits.OK
    out = capsys.readouterr().out
    assert f"{row.declaration_id}  change: add x-lead  refused by" in out
    assert allow.CHANGE_NAME not in out and "(change" not in out
    assert cli.main(["log", "--table", "declarations", "--json"]) == exits.OK
    data = json.loads(capsys.readouterr().out.splitlines()[0])
    assert data["kind"] == "change" and data["allow"] == "refused"


def test_the_log_shows_a_quoted_yes_with_its_check(capsys, quoting, comms):
    row = asked_row(comms)
    quoting.records = [message("yes", after(row))]
    allow.quote(row, "yes")
    capsys.readouterr()
    assert cli.main(["log", "--table", "declarations"]) == exits.OK
    out = capsys.readouterr().out
    assert "allow allowed: a yes quoted by" in out and "(found), in their words: yes" in out


# -- the tick --------------------------------------------------------------------------------


@pytest.mark.parametrize("queue_on", [False, True])
def test_the_tick_reads_in_both_places_and_tells_the_declarer_once(work, agent, comms,
                                                                    queue_on):
    allow_on(queue_on=queue_on)
    row = asked_row(comms)
    reply(comms, row, "no, in their words")
    done = tick_once(comms)
    assert row_of(row.declaration_id).allow == allow.REFUSED
    told = [t for t in comms.told if t.key == ("allow", row.declaration_id, "refused")]
    assert [t.text for t in told] == ["refused: ops-lead, in their words: no, in their words"]
    assert told[0].to == [ME]
    assert f"allow list: request {row.declaration_id} refused" in done.lines
    tick_once(comms)
    assert len([t for t in comms.told if t.key[:2] == ("allow", row.declaration_id)]) == 1


def test_the_tick_tells_an_allowed_launch_and_an_expiry(work, agent, comms):
    allow_on(wait_hours=1)
    yes = asked_row(comms)
    reply(comms, yes, "yes")
    old = asked_row(comms, created=datetime.now(timezone.utc) - timedelta(hours=3))
    tick_once(comms)
    texts = {t.key[1]: t.text for t in comms.told}
    assert texts[yes.declaration_id] == (f"allowed: launch ops-lead with moxi launcher run "
                                         f"--declaration {yes.declaration_id}")
    assert texts[old.declaration_id].startswith("expired: the request to launch ops-lead")


def test_with_the_list_off_the_tick_skips_launches_and_reads_changes(work, agent, comms):
    write_config("")
    launch_row = asked_row(comms)
    change = change_row(comms, [["add", "x-lead"]])
    reply(comms, launch_row, "yes")
    reply(comms, change, "yes")
    tick_once(comms)
    assert row_of(launch_row.declaration_id).allow == allow.ASKED
    assert row_of(change.declaration_id).allow == allow.ALLOWED
    [told] = comms.told
    assert told.text == (f"approved: make the change with moxi launcher allow --request "
                         f"{change.declaration_id}")


def test_a_comms_failure_costs_the_tick_nothing_else(work, agent, comms, monkeypatch):
    allow_on(queue_on=True)
    one, two = asked_row(comms), asked_row(comms)
    comms.read_raises = OSError("daemon down")
    done = tick_once(comms)
    assert done.data["outcome"] == "ticked"
    assert any("comms was not read now (daemon down)" in line for line in done.lines)
    assert len(comms.reads) == 1
    assert row_of(one.declaration_id).allow == row_of(two.declaration_id).allow == allow.ASKED

    def broken(conn):
        raise RuntimeError("store broken")

    monkeypatch.setattr(store, "declarations_asked", broken)
    done = tick_once(comms)
    assert done.data["outcome"] == "ticked"
    assert any("requests were not read (store broken)" in line for line in done.lines)


# -- whose process -----------------------------------------------------------------------------


def test_whose_process_is_read_once_per_process(monkeypatch):
    calls = []
    monkeypatch.setattr(allow, "_WHO", None)
    monkeypatch.setattr(allow, "read_process", lambda: calls.append(1) or allow.Who())
    allow.whose()
    allow.whose()
    assert calls == [1]


def test_the_queue_s_stamp_makes_a_process_an_agent_s():
    found = allow.read_process({"MOXI_LAUNCHER_QUEUE_RUN": "rq1"})
    assert found.agent and found.queued
    assert not allow.read_process({}).agent
